"""Indirect fires (Phase.ENGAGEMENT, name ``land.fires``) -- claims ``WeaponKind.INDIRECT``.

Plain language
--------------
Mortars, howitzers and rocket launchers of BOTH sides are resolved here instead of in the
generic engagement system. Each tick, every ready, stationary ("fire from the halt") fires unit:

1. **Is it allowed to fire?**
   * Blue: has a mission other than RESERVE/WITHDRAW. Uncrewed systems also need
     ``autonomy.can_engage`` (kept by C2).
   * Red: only from the preparatory-fires window (``t >= (h_hour_h - prep_fires_h) x 3600``),
     only under a STRIKE mission (Red tasks fires units RESERVE before the window) and never while
     ``mission.params["displacing"]`` is true (red.md section 4).
2. **What can it shoot at?** Tracks held by its side whose aim point (the track position) is
   inside ``[min_range_m, range_m]`` and whose target class has a Pk > 0. As in the generic system,
   a track is usable if its own unit detected it within ``track_current_s``, or once
   ``t >= t_shared + decision latency`` (when ``require_track_to_engage``).
3. **Which target?** The one with the highest expected value of a fire mission:
   ``score = E[kills] x (0.2 + combat_value) x quality x S x P`` where
   ``E[kills] = n x (1 - exp(-R x pi r^2 x Pk_table / (pi spread^2)))`` (so denser and bigger
   formations are preferred), ``S = unobserved_fire_mult`` for a stale track (selection only:
   current tracks are preferred), and ``P`` = 2 for priority targets (Red: ``priority_targets``
   ids; Blue: aim point inside the mission's ``priority_area``/``area_id`` sector) x 1.5 for Blue
   counter-battery against detected Red fires units.
4. **ROE (Blue).** The aim point must not be in urban land cover (unless
   ``urban_indirect_fire_allowed``) or inside a ``no_strike_objectives`` radius, and
   ``blackboard["c2.roe_check"]`` (when present) must approve the target.
5. **How much?** AGGREGATE: expected rounds ``E = shots_per_hour x dt / 3600 x count`` (whole part +
   one more with probability of the remainder, stream ``land.fires/<id>``); ENTITY: one shot
   interval at a time. Capped by ammunition; munition cost is booked to the side.
6. **Effect.** ``world.resolver.resolve_area_fire`` (aggregate: kills ~ Binomial(n, 1 - exp(-rounds x
   a / A)); entity: per-round Bernoulli). The resolver's ``Pk_eff`` already includes
   ``unobserved_fire_mult`` for stale tracks, ``red_fires_mult``, prepared defence, land-cover
   cover and the urban-defender modifier, so none of them is applied again here.

Every fire mission emits ``Engaged`` (``latency_s`` on a track's first engagement via
``mark_engaged``) and queues damage.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from sim.core.contracts import (
    Category,
    EntityStatus,
    EventType,
    Fidelity,
    MissionKind,
    Phase,
    Side,
    WeaponKind,
)
from sim.core.engagement import mark_engaged
from sim.fidelity.aggregate import pk_eff, unit_footprint_m2

PRIORITY_MULT = 2.0
COUNTER_BATTERY_MULT = 1.5
N_CANDIDATES = 5
_SKIP = (EntityStatus.DESTROYED, EntityStatus.GROUNDED, EntityStatus.RTB, EntityStatus.RESERVE,
         EntityStatus.WITHDRAWING, EntityStatus.LOST_LINK)
_BLUE_NOFIRE = (MissionKind.RESERVE, MissionKind.WITHDRAW)


def point_in_poly(x: float, y: float, poly: list[Any]) -> bool:
    inside, n = False, len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


class RoeAimCheck:
    """Blue ROE on the *aim point*: no indirect fire into urban cover / no-strike objectives."""

    def __init__(self, world: Any):
        sc = world.scenario
        roe = getattr(sc, "roe", None)
        self.urban_ok = bool(getattr(roe, "urban_indirect_fire_allowed", False))
        objs = {o.id: o for o in getattr(sc, "objectives", [])}
        self.no_strike = []
        for oid in getattr(roe, "no_strike_objectives", []) or []:
            o = objs.get(oid)
            if o is not None:
                self.no_strike.append((float(o.pos[0]), float(o.pos[1]), float(getattr(o, "radius_m", 1000.0))))

    def __call__(self, world: Any, x: float, y: float) -> bool:
        if not self.urban_ok and world.terrain.landcover_at(x, y) == "urban":
            return False
        return all((x - ox) ** 2 + (y - oy) ** 2 > r * r for ox, oy, r in self.no_strike)


class IndirectFiresSystem:
    name = "land.fires"
    phase = Phase.ENGAGEMENT

    def setup(self, world: Any) -> None:
        self.sectors = {s.id: [tuple(p) for p in s.polygon] for s in getattr(world.scenario, "sectors", [])}
        self.roe_aim = RoeAimCheck(world)
        coa = world.coa
        h = float(getattr(coa, "h_hour_h", 0.0) or 0.0) if coa is not None else 0.0
        prep = float(getattr(coa, "prep_fires_h", 0.5) or 0.0) if coa is not None else 0.0
        self.red_fire_t = (h - prep) * 3600.0

    # ------------------------------------------------------------------------------------
    def step(self, world: Any, dt: float) -> None:
        for side in (Side.BLUE, Side.RED):
            if side is Side.RED and world.t < self.red_fire_t - 1e-9:
                continue
            shooters = self._shooters(world, side)
            if not shooters:
                continue
            T = []
            for tid in sorted(world.tracks[side]):
                trk = world.tracks[side][tid]
                tg = world.entities.get(trk.target_id)
                if tg is not None and tg.alive:
                    T.append((trk, tg))
            if not T:
                continue
            self._side(world, side, shooters, T, dt)

    def _shooters(self, world: Any, side: Side) -> list[tuple[Any, Any]]:
        t, out = world.t, []
        for e in world.alive(side):
            if not e.weapons or e.status in _SKIP or (e.mobility is not None and e.mobility.moving):
                continue
            if not e.platform.crewed and e.autonomy is not None and not e.autonomy.can_engage:
                continue
            mis = e.mission
            if side is Side.BLUE:
                if mis is None or mis.kind in _BLUE_NOFIRE:
                    continue
            elif mis is not None and (mis.kind is MissionKind.RESERVE or mis.params.get("displacing")):
                continue
            for ws in e.weapons:
                sp = ws.spec
                if sp.kind is WeaponKind.INDIRECT and ws.ammo > 0 and sp.shots_per_hour > 0 and t >= ws.next_ready_t:
                    out.append((e, ws))
        return out

    @staticmethod
    def _supported_xy(world: Any, e: Any) -> Any:
        """Positions of the DS shooter's supported unit: alive Blue ground maneuver entities that share
        its parent C2 node (the unit it is in direct support of)."""
        pts = [(o.pos.x, o.pos.y) for o in world.alive(Side.BLUE)
               if o.parent == e.parent and o is not e and o.platform.category is Category.MANEUVER]
        return np.array(pts, float).reshape(-1, 2)

    def _side(self, world: Any, side: Side, shooters: list, T: list, dt: float) -> None:
        t, ents, p = world.t, world.entities, world.params
        cur_s = float(p.track_current_s)
        stale_mult = float(p.unobserved_fire_mult)
        require = bool(p.require_track_to_engage)
        mult = float(p.area_fire_mult)
        roe = world.blackboard.get("c2.roe_check") if side is Side.BLUE else None
        roe = roe if callable(roe) else None
        tx = np.array([trk.x for trk, _ in T])
        ty = np.array([trk.y for trk, _ in T])
        fresh = np.array([(t - trk.t_last) <= cur_s for trk, _ in T])
        for e, ws in shooters:
            sp = ws.spec
            if not e.alive:
                continue
            d2 = (tx - e.pos.x) ** 2 + (ty - e.pos.y) ** 2
            ok = (d2 <= sp.range_m ** 2) & (d2 >= sp.min_range_m ** 2)
            if not ok.any():
                continue
            rounds_guess = max(1.0, sp.shots_per_hour * dt / 3600.0 * max(1, e.health.count))
            lat = world.decision_latency(e) if require else 0.0
            # Command relationship (D-037): DS answers its supported unit (same parent C2 node) faster
            # and gives close-support priority; GS (and DS on other units' reports) adds a coordination step.
            rel = getattr(getattr(e, "relationship", None), "value", None) if side is Side.BLUE else None
            ds = rel == "DS" and e.parent is not None
            gs_extra = float(p.gs_coord_latency_s) if rel in ("DS", "GS") else 0.0
            supported = self._supported_xy(world, e) if ds else None
            prio_ids = set()
            area = None
            if e.mission is not None:
                prio_ids = set(e.mission.params.get("priority_targets") or ())
                area = self.sectors.get(e.mission.params.get("priority_area") or e.mission.area_id or "")
            cands = []
            for c in np.nonzero(ok)[0].tolist():
                trk, tg = T[c]
                pkb = float(sp.pk.get(tg.platform.target_class.value, 0.0))
                if pkb <= 0.0 or not tg.alive:
                    continue
                if require:
                    src = ents.get(trk.sensor_entity)
                    own = src is not None and src.unit_id == e.unit_id and bool(fresh[c])
                    lat_c = lat
                    if rel is not None and not own:
                        if ds and src is not None and src.parent == e.parent:
                            lat_c = lat * float(p.ds_latency_mult)
                        else:
                            lat_c = lat + gs_extra
                    if not own and (trk.t_shared is None or trk.t_shared + lat_c > t + 1e-9):
                        continue
                a = math.pi * sp.lethal_radius_m ** 2 * pkb * mult
                ek = tg.health.count * (1.0 - math.exp(-rounds_guess * a / unit_footprint_m2(tg)))
                score = ek * (0.2 + tg.platform.combat_value) * trk.quality * (1.0 if fresh[c] else stale_mult)
                prio = tg.id in prio_ids or (area is not None and point_in_poly(trk.x, trk.y, area))
                if supported is not None and not prio and supported.size:
                    r2 = float(p.ds_close_support_m) ** 2
                    prio = bool((((supported[:, 0] - trk.x) ** 2 + (supported[:, 1] - trk.y) ** 2) <= r2).any())
                if prio:
                    score *= PRIORITY_MULT
                if side is Side.BLUE and tg.platform.category is Category.FIRES:
                    score *= COUNTER_BATTERY_MULT
                if score > 0.0:
                    cands.append((-score, trk.target_id, c, prio))
            cands.sort()
            for _, _, c, prio in cands[:N_CANDIDATES]:
                trk, tg = T[c]
                if not tg.alive:
                    continue
                if side is Side.BLUE:
                    if not self.roe_aim(world, trk.x, trk.y):
                        continue
                    if roe is not None and not roe(world, e, sp, tg):
                        continue
                self.fire(world, e, ws, trk, tg, math.sqrt(float(d2[c])), dt, stale=not bool(fresh[c]), prio=prio)
                break

    def fire(self, world: Any, e: Any, ws: Any, trk: Any, tg: Any, rng_m: float, dt: float, *,
             stale: bool = False, prio: bool = False) -> int:
        sp = ws.spec
        rate = sp.shots_per_hour
        cnt = max(1, e.health.count)
        if world.fidelity is Fidelity.ENTITY:
            shots = max(1, int(rate * dt / 3600.0 * cnt))
            ws.next_ready_t = world.t + shots * 3600.0 / (rate * cnt)
        else:
            expct = rate * dt / 3600.0 * cnt
            shots = int(expct)
            frac = expct - shots
            if frac > 0.0 and world.rng.stream("land.fires", e.id).random() < frac:
                shots += 1
        if math.isfinite(ws.ammo):
            shots = min(shots, int(ws.ammo * cnt + 1e-9))
        jets = float(getattr(world.params, "red_jet_denial", 0.0))
        if jets > 0 and shots > 0 and e.side is Side.RED and "crewed_aircraft" in e.platform.tags:  # A-AIR-11
            stopped = int(world.rng.stream("gaps.jets", e.id).binomial(shots, jets))
            world.metrics.extra["air.red_jet_strikes_stopped"] = world.metrics.extra.get("air.red_jet_strikes_stopped", 0.0) + stopped
            shots -= stopped
        if shots <= 0:
            return 0
        if math.isfinite(ws.ammo):
            ws.ammo = max(0.0, ws.ammo - shots / cnt)
        ws.expended += shots
        kills = int(world.resolver.resolve_area_fire(world, e, sp, tg, shots))
        data: dict[str, Any] = {"weapon": sp.id, "kind": sp.kind.value, "range_m": rng_m, "shots": shots,
                                "pk": pk_eff(world, e, sp, tg), "kills": kills, "aim_x": trk.x, "aim_y": trk.y,
                                "stale": stale, "priority": prio, "resolver": "land.fires"}
        latency = mark_engaged(world, e, trk)
        if latency is not None:
            data["latency_s"] = latency
        if world.metrics is not None:
            world.metrics.add_munitions(e.side, shots * sp.cost_per_shot_usd)
        world.emit(EventType.ENGAGED, side=e.side, actor=e.id, target=tg.id, **data)
        world.record_engagement(e, tg.id, sp.kind)
        if kills > 0:
            world.queue_damage(tg.id, kills, actor=e.id, cause=sp.id)
        return kills
