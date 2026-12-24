"""Special-forces raids, civilians, cyber with effect, underwater attack, long-range jamming (D-055)."""

from __future__ import annotations

import math
from typing import Any

from sim.core.contracts import (
    AutonomyLevel,
    Domain,
    EffectKind,
    EffectZone,
    EventType,
    ModChannel,
    Phase,
    Side,
    WeaponKind,
)
from sim.domains.gaps.common import BuiltUp, road_distance, set_infra_damage, set_port_damage

AD_KINDS = ("sam", "ad_gun", "c_uas_kinetic", "c_uas_ew")
AT_TARGET_M = 300.0
WORK_S = 1800.0  # one demolition task (A-SOF-03 is per 30 min)
MAX_TASKS = 4
AIRPORT_REACH_M = 1200.0
#: Share of civilians still present who are near a target: in a town, within 500 m of a road, elsewhere (A-CIV-01).
PRESENCE = {"town": 1.0, "road": 0.3, "open": 0.05}


# ---------------------------------------------------------------- special-forces raids
def sof_units(params: Any, scenario: Any) -> list[Any]:
    """Red units to add to the order of battle: teams of 8 hiding about 3 km from the Port or the airport."""
    from sim.core.schemas import PositionRef, RedUnit

    n = int(round(float(params.sof_teams)))
    if n <= 0:
        return []
    port = next(o for o in scenario.objectives if o.kind == "port")
    air = next((o for o in scenario.objectives if "AIR" in o.id.upper()), port)
    out = []
    for i in range(n):
        o, tag = (port, "PORT") if i % 2 == 0 else (air, "AIRPORT")
        side = 1.0 if i % 4 < 2 else -1.0
        xy = (float(o.pos[0]) + 2600.0, float(o.pos[1]) + side * 1500.0)
        out.append(RedUnit(id=f"R_SOF_{tag}_{i // 2 + 1}", name=f"Special-forces team near the {tag.lower()} (assumption)",
                           platform="red_sof_operator", quantity=8, role="sof", echelon="team",
                           start=PositionRef(xy=xy, spread_m=200.0), notes=f"A-SOF-01 target {o.id}"))
    return out


class RaidSystem:
    """Teams lie still until ``sof_raid_lead_h`` before H-hour, walk to their target and, while they are alive, not
    pinned (suppression < 0.5) and within 300 m, finish one demolition task per 30 minutes, four at most. They can be
    detected and shot like any Red unit; they never count towards seizing an objective (combat value 0)."""

    name = "gaps.raids"
    phase = Phase.DECISION

    def setup(self, world: Any) -> None:
        self.t0 = max(0.0, (float(world.coa.h_hour_h) - float(world.params.sof_raid_lead_h)) * 3600.0)
        objs = {o.id: o for o in world.scenario.objectives}
        self.teams = []
        for u in world.oob.units:
            if u.role == "sof":
                o = objs[u.notes.rsplit(" ", 1)[1]]
                for e in world.units.get(u.id, []):
                    e.tags.add("emcon")
                    self.teams.append({"e": e, "obj": o, "work": 0.0, "tasks": 0, "go": False})
        self.keep = 1.0
        self.tasks = {"port": 0, "airport": 0}
        self._publish(world)

    def _publish(self, world: Any) -> None:
        x = world.metrics.extra
        x["sof.teams"] = float(len(self.teams))
        x["sof.teams_alive"] = float(sum(t["e"].alive for t in self.teams))
        x["sof.tasks_port"], x["sof.tasks_airport"] = float(self.tasks["port"]), float(self.tasks["airport"])

    def step(self, world: Any, dt: float) -> None:
        if world.t < self.t0 - 1e-9:
            return
        for tm in self.teams:
            e, o = tm["e"], tm["obj"]
            if not e.alive or tm["tasks"] >= MAX_TASKS:
                continue
            goal = (float(o.pos[0]), float(o.pos[1]))
            if not tm["go"]:
                tm["go"] = True
                try:
                    path = [tuple(q) for q in world.pathing.route((e.pos.x, e.pos.y), goal, e.mobility.mclass)] or [goal]
                except Exception:  # noqa: BLE001 - no land route: walk straight
                    path = [goal]
                e.mobility.path, e.mobility.path_idx, e.mobility.dest, e.mobility.moving = path, 0, path[-1], True
                world.emit(EventType.NOTE, side=Side.RED, actor=e.id, kind="sof_raid", text=f"Special-forces team moves on {o.name}")
            end = e.mobility.dest or goal
            if min(math.dist((e.pos.x, e.pos.y), goal), math.dist((e.pos.x, e.pos.y), end)) > AT_TARGET_M or e.health.suppression >= 0.5:
                continue
            tm["work"] += dt
            if tm["work"] + 1e-9 < WORK_S:
                continue
            tm["work"] = 0.0
            tm["tasks"] += 1
            self._demolish(world, e, o)
        self._publish(world)

    def _demolish(self, world: Any, e: Any, o: Any) -> None:
        d = float(world.params.sof_sabotage_damage) * e.health.count / max(1, e.health.initial)
        lost = 0
        if o.kind == "port":
            self.tasks["port"] += 1
            self.keep *= 1.0 - d
            set_port_damage(world, "sof", 1.0 - self.keep)
            set_infra_damage(world, "sof", 0.5 * (1.0 - self.keep))  # the port is half of the infrastructure (owa_targets.yaml)
        else:
            self.tasks["airport"] += 1
            for b in sorted(world.alive(Side.BLUE), key=lambda q: q.id):
                if b.platform.domain is Domain.AIR and b.pos.z <= 0.0 and \
                        math.hypot(b.pos.x - o.pos[0], b.pos.y - o.pos[1]) <= AIRPORT_REACH_M:
                    k = int(world.rng.stream("gaps.sof", b.id).binomial(b.health.count, min(1.0, d)))
                    lost += k
                    world.queue_damage(b.id, k, actor=e.id, cause="sof_sabotage")
        world.emit(EventType.NOTE, side=Side.RED, actor=e.id, kind="sof_sabotage", objective=o.id, lost=lost,
                   text=f"Special-forces team destroys part of {o.name}" + (f" ({lost} aircraft or munitions)" if lost else ""))


# ---------------------------------------------------------------- civilians
class CivilianSystem:
    """Counts harm to civilians from Blue ground fires. No civilians are placed on the map: each Blue engagement of a
    ground target is an incident with probability

        civ_present x presence(place) x [civ_id_error x 2 (1 - track quality) + civ_area_harm if area fire in a town]

    It uses its own random stream and changes nothing in the battle (a shot at a civilian still counts as fired at Red,
    which flatters Blue slightly). ``civil.expected_incidents`` is the sum of the probabilities."""

    name = "gaps.civilians"
    phase = Phase.CLEANUP

    def setup(self, world: Any) -> None:
        self.world, self.built_up = world, BuiltUp(world.scenario)
        self.n = {"incidents": 0, "id_errors": 0, "area_fire": 0}
        self.expected = 0.0
        self.notes: list[dict[str, Any]] = []
        world.bus.subscribe(EventType.ENGAGED, self._on_engaged)
        self._publish(world)

    def _on_engaged(self, ev: Any) -> None:
        w = self.world
        if ev.side is not Side.BLUE or ev.data.get("intercept") or ev.data.get("kind") in AD_KINDS:
            return
        tg = w.entities.get(ev.target)
        if tg is None or tg.platform.domain is not Domain.LAND:
            return
        p, x, y = w.params, tg.pos.x, tg.pos.y
        town = self.built_up.name_at(x, y)
        place = "town" if town else ("road" if road_distance(w.scenario, x, y) <= 500.0 else "open")
        here = float(p.civ_present) * PRESENCE[place]
        trk = w.tracks[Side.BLUE].get(ev.target)
        q = float(trk.quality) if trk is not None else 0.5
        p_id = min(1.0, here * float(p.civ_id_error) * 2.0 * (1.0 - q))
        p_area = here * float(p.civ_area_harm) if town and ev.data.get("kind") == WeaponKind.INDIRECT.value else 0.0
        self.expected += p_id + p_area
        u = w.rng.stream("gaps.civil", "harm").random(2)
        for hit, key in ((u[0] < p_id, "id_errors"), (u[1] < p_area, "area_fire")):
            if hit:
                self.n[key] += 1
                self.n["incidents"] += 1
                self.notes.append({"actor": ev.actor, "cause": key, "place": town or place})

    def _publish(self, world: Any) -> None:
        x = world.metrics.extra
        for k, v in self.n.items():
            x[f"civil.{k}"] = float(v)
        x["civil.expected_incidents"] = self.expected
        x["civil.harm_index"] = 1.0 - math.exp(-self.n["incidents"] / float(world.params.civ_harm_ref))

    def step(self, world: Any, dt: float) -> None:
        for n in self.notes:
            world.emit(EventType.NOTE, side=Side.BLUE, kind="civilian_harm", text="Civilians harmed by Blue fire", **n)
        self.notes = []
        self._publish(world)


# ---------------------------------------------------------------- cyber
class CyberEffectSystem:
    """Cyber attacks that bite: slower orders and approvals while a command post is affected (A-CY-05, read by
    ``c2.orders``, ``c2.decision_points`` and ``world.decision_latency``) and attacks on the port's systems (A-CY-06)."""

    name = "gaps.cyber"
    phase = Phase.C2

    def setup(self, world: Any) -> None:
        self.until, self.n, self.slow_s, self.port_s = -1.0, 0, 0.0, 0.0
        self.rng = world.rng.stream("gaps.cyber", "port")

    def step(self, world: Any, dt: float) -> None:
        from sim.domains.cyber_ew.cyber import attack_tempo, success_probability

        p, t = world.params, world.t
        hit = any(z.affects is Side.BLUE and z.active(t) for z in world.effects.zones(EffectKind.CYBER_C2, t))
        world.blackboard["gaps.order_delay_s"] = 60.0 * float(p.cyber_order_delay_min) if hit else 0.0
        self.slow_s += dt if hit else 0.0
        if float(p.cyber_port_cut) > 0:
            u = self.rng.random(2)
            tempo, _ = attack_tempo(world, Side.RED, t)
            rate = float(p.cyber_attempt_rate_per_h) * tempo * success_probability(world, Side.BLUE)
            if t >= self.until and u[0] < 1.0 - math.exp(-rate * dt / 3600.0):
                self.until = t + (2.0 + 10.0 * float(u[1])) * 3600.0
                self.n += 1
                world.emit(EventType.NOTE, side=Side.RED, kind="cyber_port", hours=(self.until - t) / 3600.0,
                           text=f"Cyber attack on the port's systems for {(self.until - t) / 3600.0:.1f} h")
            on = t < self.until
            self.port_s += dt if on else 0.0
            set_port_damage(world, "cyber", float(p.cyber_port_cut) if on else 0.0)
        x = world.metrics.extra
        x["cyber.order_delay_h"], x["cyber.port_attack_h"], x["cyber.port_attacks"] = self.slow_s / 3600.0, self.port_s / 3600.0, float(self.n)


# ---------------------------------------------------------------- underwater drones
class UnderwaterSystem:
    """Optional worst case: Red underwater drones that reach the berths damage them for good, or lay mines."""

    name = "gaps.underwater"
    phase = Phase.OBJECTIVES

    def setup(self, world: Any) -> None:
        self.port = next(o for o in world.scenario.objectives if o.kind == "port")
        self.keep, self.arrived, self.mined = 1.0, 0, False

    def step(self, world: Any, dt: float) -> None:
        p = world.params
        for e in sorted(world.alive(Side.RED), key=lambda q: q.id):
            if e.platform.domain is not Domain.SUBSURFACE:
                continue
            if math.hypot(e.pos.x - self.port.pos[0], e.pos.y - self.port.pos[1]) > 1500.0:
                continue
            n = e.health.count
            if float(p.uuv_mine_intensity) > 0 and not self.mined:
                self.mined = True
                world.effects.add(EffectZone(id="uuv_mines", kind=EffectKind.SEA_MINES, owner=Side.RED, affects=Side.BLUE,
                                             intensity=float(p.uuv_mine_intensity), t_start=world.t,
                                             center=(float(self.port.pos[0]), float(self.port.pos[1])), radius_m=1500.0))
            if float(p.uuv_port_damage) > 0:
                self.arrived += n
                self.keep *= (1.0 - float(p.uuv_port_damage)) ** n
                sc = e.scratch("air")
                sc["expended"] = sc.get("expended", 0) + n  # used up, not a combat loss (D-016)
                world.queue_damage(e.id, n, actor=None, cause="expended_one_way")
                set_port_damage(world, "uuv", 1.0 - self.keep)
                set_infra_damage(world, "uuv", 0.5 * (1.0 - self.keep))
                world.emit(EventType.NOTE, side=Side.RED, actor=e.id, kind="uuv_strike", n=n, text=f"{n} armed underwater drone(s) hit the port")
        world.metrics.extra["uuv.reached_port"] = float(self.arrived)
        world.metrics.extra["uuv.mines_laid"] = float(self.mined)


# ---------------------------------------------------------------- jamming, air, lasers
def schedule_long_range_jamming(world: Any) -> None:
    """One zone from the start of the preparatory fires, centred on the middle of the obstacle sites (the front line)."""
    sites = [q.pos for q in world.scenario.named_positions if q.kind == "obstacle_site"] or [world.scenario.objectives[0].pos]
    c = (sum(float(q[0]) for q in sites) / len(sites), sum(float(q[1]) for q in sites) / len(sites))
    t0 = max(0.0, (float(world.coa.h_hour_h) - float(world.coa.prep_fires_h)) * 3600.0)

    def start(w: Any) -> None:
        w.effects.add(EffectZone(id="lr_jam", kind=EffectKind.JAMMING_COMMS, owner=Side.RED, affects=Side.BLUE,
                                 intensity=float(w.params.lr_jam_intensity), t_start=w.t, center=c,
                                 radius_m=float(w.params.lr_jam_radius_m), data={"source": "long-range jammer (assumption)"}))

    world.schedule(t0, start)


def air_denial_factor(world: Any, e: Any, spec: Any = None) -> float:
    if e.side is Side.BLUE and e.platform.domain is Domain.AIR:
        return 1.0 - float(world.params.blue_flight_denial)
    return 1.0


def laser_weather_factor(world: Any, e: Any, spec: Any = None) -> float:
    """Lasers lose power in haze, rain and fog: hit chance x min(1, visibility / 10 km), halved in rain or snow (A-LAS-01)."""
    if "laser" not in e.platform.tags or spec is None or spec.kind is not WeaponKind.C_UAS_KINETIC:
        return 1.0
    f = min(1.0, max(0.0, float(getattr(world.env, "visibility_km", 10.0)) / 10.0))
    return f * (0.5 if str(getattr(world.env, "precip", "none")) not in ("none", "fog") else 1.0)


HUMAN_LEVELS = (AutonomyLevel.HUMAN_DIRECTED, AutonomyLevel.HUMAN_IN_THE_LOOP)
__all__ = ["CivilianSystem", "CyberEffectSystem", "HUMAN_LEVELS", "ModChannel", "RaidSystem", "UnderwaterSystem", "sof_units"]
