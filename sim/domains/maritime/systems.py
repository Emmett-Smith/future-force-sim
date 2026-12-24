"""Maritime domain systems (owner: maritime-domain). Plain-language model in docs/model_notes/maritime.md.

Three systems, all deterministic (randomness only from ``world.rng`` streams keyed by entity id):

* ``maritime.behavior`` (DECISION) -- Blue SEA/SUBSURFACE behaviour and Red minelaying.
  - Patrol: each mobile Blue craft owns the patrol box nearest its mission position (named position
    of kind ``patrol_box``; else a 1 km disc around the position). It sails to a random water point
    inside the box (``world.pathing.route`` with its SURFACE_VESSEL/SUBSURFACE class, so the path is
    water-only), loiters ``patrol_dwell_s``, then picks the next point. Points inside known sea-mine
    zones are avoided.
  - Intercept (denial): an armed craft (anti-ship / naval gun / direct fire with Pk > 0 vs
    surface_vessel and ammo left) heads for the nearest Blue track of a Red vessel that lies within
    box radius + ``intercept_extra_m`` of its box centre, re-planning every ``replan_s``. Firing is
    left to the generic engagement system.
  - MCM: a craft tagged ``mcm`` sails to the nearest active SEA_MINES zone and searches it
    (random legs inside the zone) until it is cleared, then resumes its patrol.
  - Minelaying (Red): a Red vessel with an OBSTACLE mission whose ``params.effect == "sea_mines"``
    that has spent ``mine_lay_time_s`` inside the mission disc creates one SEA_MINES EffectZone
    (owner RED, affects BLUE, intensity = mission ``params.intensity`` = COA maritime_intensity,
    centre/radius = the mission disc). Mines outlive the layer (no ``source_entity``).
* ``maritime.mines`` (ENGAGEMENT, after core.engagement) --
  - Mine hazard: a Blue surface vessel inside mines of combined intensity I loses platforms
    ~ Binomial(n, 1 - exp(-mine_hazard_per_h * I * dt_h)).
  - Clearance (random-search law): with n MCM platforms inside a zone of area A km^2,
    I <- I * exp(-n * mcm_sweep_km2_per_h * dt_h / A); zone removed when I < mine_clear_threshold.
  - One-way attack craft (tag ``one_way_attack``, either side): every anti-ship shot fired expends
    one platform (queued as a loss with cause ``expended_one_way``).
* ``maritime.port`` (LOGISTICS, before metrics sampling) -- port throughput factor
  ``F = clip(1 - P_craft - P_mines, 0, 1)`` (0 if Red controls the port objective) with
  ``P_craft = min(1, port_craft_penalty * N_red)`` (N_red = live Red sea platforms within
  ``port_radius_m`` of the port) and ``P_mines = port_mine_weight * (1 - prod(1 - I_k))`` over active
  Blue-affecting SEA_MINES zones that reach within ``port_radius_m`` of the port. Published to
  ``blackboard["maritime.port_throughput"]`` (read by core.metrics); details in
  ``blackboard["maritime.port_detail"]`` and ``metrics.extra["maritime.*"]``.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import yaml

from sim.core.contracts import (
    Domain,
    EffectKind,
    EffectZone,
    EntityStatus,
    EventType,
    MissionKind,
    MobilityClass,
    Phase,
    Side,
    WeaponKind,
)
from sim.core.movement import set_path

PARAMS: dict[str, dict[str, Any]] = yaml.safe_load(Path(__file__).with_name("params.yaml").read_text())["maritime"]
SEA = (Domain.SEA, Domain.SUBSURFACE)
_SEA_MOB = (MobilityClass.SURFACE_VESSEL, MobilityClass.SUBSURFACE)
_SKIP = {EntityStatus.RESERVE, EntityStatus.RTB, EntityStatus.LOST_LINK, EntityStatus.GROUNDED,
         EntityStatus.WITHDRAWING, EntityStatus.OUT_OF_SUPPLY, EntityStatus.DESTROYED}
_ANTI_SURFACE = (WeaponKind.ANTI_SHIP, WeaponKind.NAVAL_GUN, WeaponKind.DIRECT_FIRE)
DEFAULT_BOX_R = 1000.0


def mparam(world: Any, key: str) -> float:
    """ModelParams field ``maritime_<key>`` if present, else the notional value in params.yaml."""
    v = getattr(world.params, f"maritime_{key}", None)
    return float(v if v is not None else PARAMS[key]["value"])


def mine_zones(world: Any) -> list[EffectZone]:
    return sorted((z for z in world.effects.zones(EffectKind.SEA_MINES, world.t) if z.affects is Side.BLUE),
                  key=lambda z: z.id)


def _mobile(e: Any) -> bool:
    m = e.mobility
    return m is not None and m.mclass in _SEA_MOB and max(m.speed_road_mps, m.speed_xc_mps) > 0.0


def _armed(e: Any) -> bool:
    return any(w.spec.kind in _ANTI_SURFACE and w.spec.pk.get("surface_vessel", 0.0) > 0.0 and w.ammo > 0
               for w in e.weapons)


class MaritimeBehaviorSystem:
    name = "maritime.behavior"
    phase = Phase.DECISION

    def setup(self, world: Any) -> None:
        self.boxes = sorted((p.id, (float(p.pos[0]), float(p.pos[1])), float(p.radius_m or DEFAULT_BOX_R))
                            for p in world.scenario.named_positions if p.kind == "patrol_box")

    def step(self, world: Any, dt: float) -> None:
        zones = mine_zones(world)
        for e in sorted(world.alive(Side.BLUE), key=lambda x: x.id):
            if e.platform.domain not in SEA or not _mobile(e) or e.status in _SKIP or e.mission is None:
                continue
            if world.t < e.scratch(self.name).get("retry_t", -1.0):
                continue
            if "mcm" in e.tags and zones and self._mcm(world, e, zones):
                continue
            if _armed(e) and self._intercept(world, e):
                continue
            self._patrol(world, e, zones)
        self._minelaying(world, dt)

    # ---- helpers ---------------------------------------------------------------------
    def _box(self, e: Any) -> tuple[tuple[float, float], float]:
        sc = e.scratch(self.name)
        xy = tuple(e.mission.target_xy) if e.mission.target_xy is not None else (e.pos.x, e.pos.y)
        if sc.get("box_for") != xy:
            best = min(self.boxes, key=lambda b: (math.dist(b[1], xy), b[0]), default=None)
            sc["box_for"] = xy
            sc["box"] = (best[1], best[2]) if best and math.dist(best[1], xy) <= best[2] + 500.0 \
                else (xy, DEFAULT_BOX_R)
        return sc["box"]

    def _goto(self, world: Any, e: Any, goal: tuple[float, float], mode: str) -> bool:
        sc = e.scratch(self.name)
        sc["mode"] = mode
        route = world.pathing.route((e.pos.x, e.pos.y), goal, e.mobility.mclass)
        if len(route) >= 2 and set_path(e, route):
            return True
        e.mobility.moving = False
        sc["retry_t"] = world.t + mparam(world, "replan_s")  # unreachable: hold and retry later
        return False

    def _waypoint(self, world: Any, e: Any, center: tuple[float, float], r: float,
                  avoid: list[EffectZone]) -> tuple[float, float] | None:
        rng = world.rng.stream("maritime", "patrol", e.id)
        ter = world.terrain
        for _ in range(12):
            a, u = rng.random() * 2.0 * math.pi, rng.random()
            x, y = center[0] + r * math.sqrt(u) * math.cos(a), center[1] + r * math.sqrt(u) * math.sin(a)
            if ter.in_bounds(x, y) and ter.is_water(x, y) and not any(z.covers(x, y) for z in avoid):
                return (x, y)
        return center if ter.in_bounds(*center) and ter.is_water(*center) else None

    # ---- behaviours ------------------------------------------------------------------
    def _patrol(self, world: Any, e: Any, zones: list[EffectZone]) -> None:
        sc, m = e.scratch(self.name), e.mobility
        if sc.get("mode", "patrol") == "patrol":
            if m.moving:  # builder transit to the box, or the current leg
                sc["mode"] = "patrol"
                return
            du = sc.get("dwell_until")
            if du is None:
                sc["mode"], sc["dwell_until"] = "patrol", world.t + mparam(world, "patrol_dwell_s")
                if e.status is EntityStatus.MOVING:
                    e.status = EntityStatus.ACTIVE
                return
            if world.t < du - 1e-9:
                return
        sc["dwell_until"] = None
        center, r = self._box(e)
        wp = self._waypoint(world, e, center, r, zones)
        if wp is not None:
            self._goto(world, e, wp, "patrol")

    def _intercept(self, world: Any, e: Any) -> bool:
        center, r = self._box(e)
        reach = r + mparam(world, "intercept_extra_m")
        best = None
        for tid, trk in world.tracks.get(Side.BLUE, {}).items():
            tg = world.entities.get(tid)
            if tg is None or not tg.alive or tg.platform.domain not in SEA:
                continue
            if math.hypot(trk.x - center[0], trk.y - center[1]) > reach:
                continue
            key = (math.hypot(trk.x - e.pos.x, trk.y - e.pos.y), tid)
            if best is None or key < best[0]:
                best = (key, trk)
        if best is None:
            return False
        sc = e.scratch(self.name)
        if sc.get("mode") == "intercept" and world.t < sc.get("replan_t", -1.0) - 1e-9:
            return True
        sc["replan_t"] = world.t + mparam(world, "replan_s")
        self._goto(world, e, (best[1].x, best[1].y), "intercept")
        return True

    def _mcm(self, world: Any, e: Any, zones: list[EffectZone]) -> bool:
        here = (e.pos.x, e.pos.y)
        z = min(zones, key=lambda z: (math.dist(z.center, here) if z.center else 0.0, z.id))
        if z.center is None:
            return False
        sc = e.scratch(self.name)
        if sc.get("mode") == "mcm" and sc.get("zone") == z.id and e.mobility.moving:
            return True
        sc["zone"] = z.id
        wp = self._waypoint(world, e, z.center, z.radius_m, []) if z.covers(*here) else z.center
        if wp is not None:
            self._goto(world, e, wp, "mcm")
        return True

    def _minelaying(self, world: Any, dt: float) -> None:
        lay_s = mparam(world, "mine_lay_time_s")
        for e in sorted(world.alive(Side.RED), key=lambda x: x.id):
            mis = e.mission
            if e.platform.domain not in SEA or mis is None or mis.kind is not MissionKind.OBSTACLE \
                    or mis.params.get("effect") != "sea_mines" or mis.target_xy is None:
                continue
            sc = e.scratch(self.name)
            r = float(mis.radius_m or DEFAULT_BOX_R)
            if sc.get("laid") or math.dist((e.pos.x, e.pos.y), mis.target_xy) > r:
                continue
            sc["lay_s"] = sc.get("lay_s", 0.0) + dt
            if sc["lay_s"] < lay_s - 1e-9:
                continue
            sc["laid"] = True
            inten = min(1.0, max(0.0, float(mis.params.get("intensity", 0.0))))
            if inten <= 0.0:
                continue
            world.effects.add(EffectZone(
                id=f"maritime.mines.{e.id}", kind=EffectKind.SEA_MINES, owner=Side.RED, affects=Side.BLUE,
                intensity=inten, t_start=world.t, center=(float(mis.target_xy[0]), float(mis.target_xy[1])),
                radius_m=r, data={"laid_by": e.id, "intensity0": inten}))
            ex = world.metrics.extra
            ex["maritime.mine_zones_laid"] = ex.get("maritime.mine_zones_laid", 0) + 1


class MinesSystem:
    name = "maritime.mines"
    phase = Phase.ENGAGEMENT

    def setup(self, world: Any) -> None:
        pass

    def step(self, world: Any, dt: float) -> None:
        dt_h = dt / 3600.0
        zones = mine_zones(world)
        if zones:
            lam = mparam(world, "mine_hazard_per_h")
            mcm = [e for e in world.alive(Side.BLUE) if "mcm" in e.tags]
            for e in sorted(world.alive(Side.BLUE), key=lambda x: x.id):
                if e.platform.domain is not Domain.SEA:
                    continue
                i = world.effects.intensity(EffectKind.SEA_MINES, e.pos.x, e.pos.y, Side.BLUE, world.t)
                if i <= 0.0:
                    continue
                p = 1.0 - math.exp(-lam * i * dt_h)
                k = int(world.rng.stream("maritime", "mines", e.id).binomial(e.health.count, p))
                if k > 0:
                    world.queue_damage(e.id, k, actor=None, cause="sea_mines")
            q, thr = mparam(world, "mcm_sweep_km2_per_h"), mparam(world, "mine_clear_threshold")
            for z in zones:
                n = sum(e.health.count for e in mcm if z.covers(e.pos.x, e.pos.y))
                if n <= 0 or z.radius_m <= 0.0:
                    continue
                area_km2 = math.pi * (z.radius_m / 1000.0) ** 2
                z.intensity *= math.exp(-n * q * dt_h / area_km2)
                if z.intensity < thr:
                    world.effects.remove(z.id)
                    ex = world.metrics.extra
                    ex["maritime.mine_zones_cleared"] = ex.get("maritime.mine_zones_cleared", 0) + 1
                    world.emit(EventType.NOTE, side=Side.BLUE, text=f"sea-mine zone {z.id} cleared by MCM")
        for e in sorted(world.alive(), key=lambda x: x.id):
            if "one_way_attack" not in e.tags or e.platform.domain not in SEA:
                continue
            fired = int(sum(w.expended for w in e.weapons if w.spec.kind is WeaponKind.ANTI_SHIP) + 1e-9)
            sc = e.scratch(self.name)
            delta = fired - sc.get("spent", 0)
            if delta > 0:
                sc["spent"] = fired
                world.queue_damage(e.id, min(delta, e.health.count), actor=None, cause="expended_one_way")


class PortSystem:
    name = "maritime.port"
    phase = Phase.LOGISTICS

    def setup(self, world: Any) -> None:
        self.port = next((o for o in world.scenario.objectives if o.kind == "port"), None)
        self.w = 0.0
        self.acc = {"craft": 0.0, "mines": 0.0}
        world.blackboard["maritime.port_throughput"] = 1.0

    def step(self, world: Any, dt: float) -> None:
        if self.port is None:
            return
        px, py = float(self.port.pos[0]), float(self.port.pos[1])
        R = mparam(world, "port_radius_m")
        n_red = sum(e.health.count for e in world.alive(Side.RED)
                    if e.platform.domain in SEA and math.hypot(e.pos.x - px, e.pos.y - py) <= R)
        p_craft = min(1.0, mparam(world, "port_craft_penalty") * n_red)
        keep = 1.0
        for z in mine_zones(world):
            if z.center is None or math.hypot(z.center[0] - px, z.center[1] - py) <= R + z.radius_m:
                keep *= 1.0 - min(1.0, max(0.0, z.intensity))
        p_mines = mparam(world, "port_mine_weight") * (1.0 - keep)
        red_ctrl = getattr(world, "objective_control", {}).get(self.port.id) is Side.RED
        f = 0.0 if red_ctrl else min(1.0, max(0.0, 1.0 - p_craft - p_mines))
        for v in world.blackboard.get("port.damage_factors", {}).values():  # drone hits, raids, cyber (D-055)
            f *= float(v)
        world.blackboard["maritime.port_throughput"] = f
        world.blackboard["maritime.port_detail"] = {"red_craft": n_red, "p_craft": p_craft, "p_mines": p_mines,
                                                    "red_controls_port": red_ctrl, "factor": f}
        self.w += dt
        self.acc["craft"] += dt * p_craft
        self.acc["mines"] += dt * p_mines
        ex = world.metrics.extra
        ex["maritime.craft_penalty_avg"] = self.acc["craft"] / self.w
        ex["maritime.mine_penalty_avg"] = self.acc["mines"] / self.w
