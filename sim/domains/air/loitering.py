"""Loitering munitions and terminal air defence (``air.loitering``, Phase.ENGAGEMENT).

Owns ``WeaponKind.LOITERING`` (claimed in ``provide_systems``); the generic engagement never
fires it. Plain-language model (both sides, both fidelities):

* **Stock.** An LM element is one entity per launch site whose ``count`` = munitions (or swarm
  packages) still available; the launcher teams are abstracted. Each launch removes one from
  ``count`` (single use) and adds 1 to ``state["air"]["expended"]``. (A non-air platform with a
  LOITERING weapon spends weapon ammunition instead.)
* **When it may launch.** Mission STRIKE, not RESERVE / GROUNDED (weather) / LOST_LINK / RTB,
  engagement authority (``autonomy.can_engage`` from c2) for uncrewed stocks.
* **Launch rate.** ``R`` launches per hour for the whole element = ``mission.params
  ["launch_rate_per_h"]`` (Red tasking) or the weapon's ``shots_per_hour`` (Blue catalog). Per
  tick the element gets ``E = R × dt/3600`` launch opportunities (whole part
  + random remainder) shared equally by the element's live entities, so AGGREGATE (one entity)
  and ENTITY (one entity per munition) launch at the same expected rate.
* **Target.** A track of its side that is *current* (detected within ``track_current_s``),
  available (own-unit detection, or shared and ``t ≥ t_shared + decision latency`` — latency
  depends on the autonomy level), approved by ``c2.roe_check``, within reach
  ``min(range_m, v × endurance)`` of the launch site, inside the mission area (sector polygon;
  or, for Red, within ``radius_m`` of the aim point or in ``priority_targets``) and with
  ``pk > 0``. Best score ``pk × (0.2 + combat_value) × quality`` (× 2 for priority targets);
  at most one munition in flight per target platform (AIR-05).
* **Flight.** The effect lands ``distance / cruise speed`` seconds after launch. If the target
  died meanwhile, the munition re-targets the nearest valid track within 2 km of the aim point
  (AIR-04), otherwise it is wasted.
* **Link.** A munition that needs a datalink (``requires_link``) and is not AUTONOMOUS is lost
  if the link quality at the target, ``q = 1 − jam_comms_effect × I_jam`` (the cyber-ew
  formula, enemy JAMMING_COMMS zones), is below ``jam_link_loss_threshold`` [A-EW-02/03].
  (The smooth link factor at the launch site is cyber-ew's PK_SHOOTER modifier.)
* **Terminal air defence.** Enemy SAM / AD gun / C-UAS weapons within their range of the target
  and on a platform with an air-capable sensor each get one shot per arriving munition (in id
  order, stopping when it is killed), limited per tick by their rate (``shots_per_hour × dt ×
  count``, whole + random remainder) and ammunition. Shot Pk = ``pk[munition class] × pk_mult ×
  PK_SHOOTER modifiers`` (incl. ``red_ad_mult`` for Red, applied once by the core modifier);
  RF defeat vs a munition that does not need a link (or is AUTONOMOUS) × 0.3 (AIR-06).
  Mass launches therefore saturate the defence. A defender weapon that intercepted this tick
  does not also fire through the generic engagement.
* **Effect.** Surviving sub-munitions (``salvo:<n>`` tag, default 1) are resolved with the
  fidelity resolver ``resolve_fire`` (same Pk_eff as all aimed fire). ``Engaged`` carries
  ``latency_s`` from ``mark_engaged`` (first engagement of the track).
"""

from __future__ import annotations

import math
from typing import Any

from sim.c2.autonomy import town_blocks
from sim.core.contracts import (
    AutonomyLevel,
    EffectKind,
    EntityStatus,
    EventType,
    MissionKind,
    ModChannel,
    Phase,
    SensorKind,
    Side,
    WeaponKind,
)
from sim.core.engagement import mark_engaged
from sim.domains.air.sortie import NS, point_in_poly, sector_polygon
from sim.fidelity.aggregate import pk_eff

RETARGET_M = 2000.0  # AIR-04
RF_NO_LINK_MULT = 0.3  # AIR-06
AD_KINDS = (WeaponKind.SAM, WeaponKind.AD_GUN, WeaponKind.C_UAS_KINETIC, WeaponKind.C_UAS_EW)
_NO_LAUNCH = (EntityStatus.GROUNDED, EntityStatus.RESERVE, EntityStatus.LOST_LINK, EntityStatus.RTB,
              EntityStatus.DESTROYED)


def salvo(e: Any) -> int:
    for t in e.platform.tags:
        if t.startswith("salvo:"):
            return max(1, int(float(t.split(":", 1)[1])))
    return 1


def autonomous(e: Any) -> bool:
    return (not e.platform.crewed and e.autonomy is not None
            and e.autonomy.level is AutonomyLevel.AUTONOMOUS)


def lm_reach_m(e: Any, spec: Any) -> float:
    v, E = e.platform.speed_xc_mps, e.platform.endurance_h
    return min(spec.range_m, v * E * 3600.0) if (v > 0 and E) else spec.range_m


def _air_sensor(p: Any) -> bool:
    return any(s.kind is SensorKind.AIR_RADAR or "air" in s.detects
               or (not s.detects and s.kind is SensorKind.VISUAL) for s in p.sensors)


class LoiteringSystem:
    name = "air.loitering"
    phase = Phase.ENGAGEMENT

    def setup(self, world: Any) -> None:
        self.flights: list[dict[str, Any]] = []
        self.stats: dict[str, dict[str, int]] = {}
        self.ad_range = max([ws.spec.range_m for e in world.entities.values() for ws in e.weapons
                             if ws.spec.kind in AD_KINDS] or [0.0])
        self._budget: dict[tuple[str, str], int] = {}
        self._budget_t = -1.0

    def _stat(self, side: Any, key: str, n: int = 1) -> None:
        d = self.stats.setdefault(side.value, {})
        d[key] = d.get(key, 0) + n

    def step(self, world: Any, dt: float) -> None:
        if world.t != self._budget_t:
            self._budget, self._budget_t = {}, world.t
        world.blackboard["air.lm_inflight"] = ()
        if self.flights:
            due = [f for f in self.flights if f["t_arr"] <= world.t + 1e-9]
            self.flights = [f for f in self.flights if f["t_arr"] > world.t + 1e-9]
            # in-flight munitions (aim point, shooter side, count) for AD saturation (A-EW-13), incl. this tick's arrivals
            world.blackboard["air.lm_inflight"] = [(f["aim"][0], f["aim"][1], world.entities[f["sid"]].side, f["nsub"])
                                                   for f in self.flights + due if f["sid"] in world.entities]
            for f in due:
                self._arrive(world, f, dt)
        self._launch(world, dt)
        if world.metrics is not None:
            for side, d in self.stats.items():
                for k, v in d.items():
                    world.metrics.extra[f"air.lm_{k}_{side}"] = v

    # ---- launch ------------------------------------------------------------------------
    def _launch(self, world: Any, dt: float) -> None:
        reserved = world.blackboard.get("air.swarm_reserved") or ()  # Geran-2s held for waves (air.swarm)
        denied = float(world.params.blue_flight_denial)
        inflight: dict[str, int] = {}
        alive_ents: dict[str, int] = {}
        for f in self.flights:
            inflight[f["tid"]] = inflight.get(f["tid"], 0) + f["nsub"]
        for e in world.alive():
            if not e.weapons or e.status in _NO_LAUNCH or e.id in reserved:
                continue
            wi = next((i for i, ws in enumerate(e.weapons) if ws.spec.kind is WeaponKind.LOITERING), None)
            if wi is None:
                continue
            m = e.mission
            if m is None or m.kind is not MissionKind.STRIKE:
                continue
            if not e.platform.crewed and e.autonomy is not None and not e.autonomy.can_engage:
                continue
            ws = e.weapons[wi]
            stock = e.platform.domain.value == "air"
            if not stock and ws.ammo <= 0:
                continue
            rate = float((m.params or {}).get("launch_rate_per_h", ws.spec.shots_per_hour))
            n_alive = alive_ents.get(e.unit_id)
            if n_alive is None:
                n_alive = alive_ents[e.unit_id] = max(1, sum(1 for x in world.units.get(e.unit_id, (e,)) if x.alive))
            E = rate * dt / 3600.0 / n_alive
            n = int(E)
            if E - n > 0 and world.rng.stream("air.lm", e.id).random() < E - n:
                n += 1
            if n > 0 and denied > 0 and e.side is Side.BLUE:  # A-AIR-10: flights the enemy denies
                k = int(world.rng.stream("gaps.air", e.id).binomial(n, denied))
                n -= k
                if k:
                    self._stat(e.side, "denied_chances", k)
            if n <= 0:
                continue
            cands = self._candidates(world, e, ws.spec, m)
            for _ in range(n):
                if e.health.count <= 0 or (not stock and ws.ammo <= 0):
                    break
                pick = next(((trk, tg, d) for _, trk, tg, d in cands
                             if inflight.get(tg.id, 0) < tg.health.count), None)
                if pick is None:
                    break
                trk, tg, d = pick
                inflight[tg.id] = inflight.get(tg.id, 0) + salvo(e)
                self._fire(world, e, wi, trk, tg, d)

    def _candidates(self, world: Any, e: Any, spec: Any, m: Any) -> list[tuple]:
        t, ents = world.t, world.entities
        cur_s = float(world.params.track_current_s)
        lat = world.decision_latency(e)
        reach = lm_reach_m(e, spec)
        poly = sector_polygon(world, m.area_id)
        prio = set((m.params or {}).get("priority_targets") or ())
        center = tuple(m.target_xy) if (poly is None and m.target_xy is not None and m.radius_m > 0) else None
        roe = world.blackboard.get("c2.roe_check")
        roe = roe if callable(roe) else None
        out = []
        for trk in world.tracks[e.side].values():
            tg = ents.get(trk.target_id)
            if tg is None or not tg.alive or t - trk.t_last > cur_s:
                continue
            pk = float(spec.pk.get(tg.platform.target_class.value, 0.0))
            if pk <= 0.0:
                continue
            d = math.hypot(trk.x - e.pos.x, trk.y - e.pos.y)
            if d > reach:
                continue
            se = ents.get(trk.sensor_entity)
            own = se is not None and se.unit_id == e.unit_id
            if not own and (trk.t_shared is None or t + 1e-9 < trk.t_shared + lat):
                continue
            if poly is not None and not point_in_poly(trk.x, trk.y, poly):
                continue
            if center is not None and trk.target_id not in prio and \
                    math.hypot(trk.x - center[0], trk.y - center[1]) > m.radius_m:
                continue
            if roe is not None and not roe(world, e, spec, tg):
                continue
            score = pk * (0.2 + tg.platform.combat_value) * trk.quality * (2.0 if trk.target_id in prio else 1.0)
            out.append((score, trk, tg, d))
        out.sort(key=lambda c: (-c[0], c[2].id))
        return out

    def _fire(self, world: Any, e: Any, wi: int, trk: Any, tg: Any, d: float) -> None:
        ws = e.weapons[wi]
        if e.platform.domain.value == "air":
            e.health.count -= 1
            if e.health.count <= 0:
                world.invalidate()
        else:
            ws.ammo = max(0.0, ws.ammo - 1.0 / max(1, e.health.count))
        ws.expended += 1
        sc = e.scratch(NS)
        sc["expended"] = sc.get("expended", 0) + 1
        v = e.platform.speed_xc_mps or 30.0
        n = salvo(e)
        self.flights.append({"t_arr": world.t + d / v, "sid": e.id, "wi": wi, "tid": tg.id,
                             "aim": (trk.x, trk.y), "d": d, "nsub": n, "t0": world.t})
        self._stat(e.side, "launched", n)
        if world.metrics is not None and ws.spec.cost_per_shot_usd:
            world.metrics.add_munitions(e.side, ws.spec.cost_per_shot_usd)
        world.emit(EventType.LAUNCHED, side=e.side, actor=e.id, target=tg.id, weapon=ws.spec.id,
                   eta_s=d / v, n=n)

    # ---- arrival -----------------------------------------------------------------------
    def _arrive(self, world: Any, f: dict, dt: float) -> None:
        ents = world.entities
        e = ents.get(f["sid"])
        if e is None:
            return
        spec = e.weapons[f["wi"]].spec
        side, n = e.side, f["nsub"]
        tg = ents.get(f["tid"])
        if tg is None or not tg.alive:
            tg = self._retarget(world, e, spec, f["aim"])
            if tg is None:
                self._stat(side, "wasted", n)
                return
        if town_blocks(world, e, tg):  # A-ROE-01: the target has moved into a town since launch
            self._stat(side, "aborted", n)
            world.emit(EventType.NOTE, side=side, actor=e.id, target=tg.id, kind="town_abort",
                       text="air: autonomous munition aborts, target is in a town")
            return
        if spec.requires_link and not autonomous(e):
            jam = world.effects.intensity(EffectKind.JAMMING_COMMS, tg.pos.x, tg.pos.y, side, world.t)
            q = 1.0 - float(world.params.jam_comms_effect) * jam
            if q < float(world.params.jam_link_loss_threshold):
                self._stat(side, "link_lost", n)
                world.emit(EventType.NOTE, side=side, actor=e.id, target=tg.id,
                           text="air: loitering munition lost link in terminal phase", q=q)
                return
        killed = self._intercept(world, e, spec, tg, n, dt)
        surv = n - killed
        self._stat(side, "intercepted", killed)
        kills = world.resolver.resolve_fire(world, e, spec, tg, surv) if surv > 0 else 0
        self._stat(side, "kills", kills)
        data: dict[str, Any] = {"weapon": spec.id, "kind": spec.kind.value, "range_m": f["d"], "shots": n,
                                "pk": pk_eff(world, e, spec, tg), "kills": kills, "intercepted": killed,
                                "flight_s": world.t - f["t0"]}
        lat = mark_engaged(world, e, world.tracks[side].get(tg.id))
        if lat is not None:
            data["latency_s"] = lat
        world.emit(EventType.ENGAGED, side=side, actor=e.id, target=tg.id, **data)
        world.record_engagement(e, tg.id, spec.kind)
        if kills > 0:
            world.queue_damage(tg.id, kills, actor=e.id, cause=spec.id)

    def _retarget(self, world: Any, e: Any, spec: Any, aim: tuple) -> Any:
        best = None
        for trk in world.tracks[e.side].values():
            tg = world.entities.get(trk.target_id)
            if tg is None or not tg.alive or spec.pk.get(tg.platform.target_class.value, 0.0) <= 0.0:
                continue
            d = math.hypot(trk.x - aim[0], trk.y - aim[1])
            if d <= RETARGET_M and (best is None or (d, tg.id) < best[0]):
                best = ((d, tg.id), tg)
        return best[1] if best else None

    def _budget_of(self, world: Any, d: Any, ws: Any, dt: float) -> int:
        key = (d.id, ws.spec.id)
        b = self._budget.get(key)
        if b is None:
            E = ws.spec.shots_per_hour * dt / 3600.0 * max(1, d.health.count)
            b = int(E)
            if E - b > 0 and world.rng.stream("air.cuas", d.id).random() < E - b:
                b += 1
            self._budget[key] = b
        return b

    def _intercept(self, world: Any, lm: Any, spec: Any, tg: Any, n: int, dt: float) -> int:
        if self.ad_range <= 0.0:
            return 0
        x, y = tg.pos.x, tg.pos.y
        cls = lm.platform.target_class.value
        shooters = []
        for d in sorted(world.spatial.near(x, y, self.ad_range, side=lm.side.enemy), key=lambda q: q.id):
            if not d.alive or d.status in (EntityStatus.GROUNDED, EntityStatus.DESTROYED) or not _air_sensor(d.platform):
                continue
            if not d.platform.crewed and d.autonomy is not None and not d.autonomy.can_engage:
                continue
            r = math.hypot(d.pos.x - x, d.pos.y - y)
            for ws in d.weapons:
                sp = ws.spec
                pk0 = float(sp.pk.get(cls, 0.0))
                if sp.kind in AD_KINDS and pk0 > 0.0 and r <= sp.range_m and ws.ammo > 0:
                    shooters.append((d, ws, pk0, r))
        if not shooters:
            return 0
        rng = world.rng.stream("air.intercept", lm.side.value)
        no_link = not spec.requires_link or autonomous(lm)
        killed = 0
        for _ in range(n):
            for d, ws, pk0, r in shooters:
                key = (d.id, ws.spec.id)
                if ws.ammo <= 0 or self._budget_of(world, d, ws, dt) <= 0:
                    continue
                self._budget[key] -= 1
                cnt = max(1, d.health.count)
                if math.isfinite(ws.ammo):
                    ws.ammo = max(0.0, ws.ammo - 1.0 / cnt)
                ws.expended += 1
                ws.next_ready_t = max(ws.next_ready_t, world.t + dt)
                if world.metrics is not None and ws.spec.cost_per_shot_usd:
                    world.metrics.add_munitions(d.side, ws.spec.cost_per_shot_usd)
                pk = pk0 * float(world.params.pk_mult) * world.modifiers.factor(ModChannel.PK_SHOOTER, d, ws.spec)
                if ws.spec.kind is WeaponKind.C_UAS_EW and no_link:
                    pk *= RF_NO_LINK_MULT
                hit = rng.random() < pk
                world.emit(EventType.ENGAGED, side=d.side, actor=d.id, target=lm.id, weapon=ws.spec.id,
                           kind=ws.spec.kind.value, range_m=r, shots=1, pk=pk, kills=0, intercept=True,
                           intercepted=hit)
                if hit:
                    killed += 1
                    break
        return killed
