"""Lightweight fake world for unit-testing C2 (and other domain) systems without the engine.

Implements the parts of ``contracts.WorldView`` the C2 systems use, with simple behaviour:
straight-line pathing, urban land cover from the scenario's urban features, immediate damage.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from sim.c2._util import point_in_polygon
from sim.core.contracts import (
    Autonomy,
    AutonomyLevel,
    Category,
    Comms,
    Domain,
    EffectKind,
    Entity,
    Event,
    EventType,
    Fidelity,
    Health,
    LostLinkBehavior,
    Mission,
    MissionKind,
    Mobility,
    MobilityClass,
    PlatformRuntime,
    Position,
    SensorSpec,
    SensorState,
    Side,
    TargetClass,
    WeaponSpec,
    WeaponState,
)
from sim.core.schemas import ModelParams, load_scenario


class FakeBus:
    def __init__(self, world: Any):
        self.w = world
        self._events: list[Event] = []
        self._subs: list[tuple[Any, Any]] = []

    def emit(self, type: EventType, *, side=None, actor=None, target=None, **data: Any) -> Event:
        ev = Event(t=self.w.t, type=type, side=side, actor=actor, target=target, data=data, seq=len(self._events))
        self._events.append(ev)
        for ty, fn in self._subs:
            if ty is None or ty is type:
                fn(ev)
        return ev

    def subscribe(self, type, fn) -> None:
        self._subs.append((type, fn))

    @property
    def events(self) -> list[Event]:
        return self._events

    def of(self, type: EventType) -> list[Event]:
        return [e for e in self._events if e.type is type]


class FakeEffects:
    def __init__(self):
        self._z: dict[str, Any] = {}

    def add(self, zone) -> None:
        self._z[zone.id] = zone

    def remove(self, zid: str) -> None:
        self._z.pop(zid, None)

    def zones(self, kind=None, t=None):
        return [z for z in self._z.values() if (kind is None or z.kind is kind) and (t is None or z.active(t))]

    def intensity(self, kind, x, y, affected, t) -> float:
        keep = 1.0
        for z in self.zones(kind, t):
            if z.affects is affected and z.covers(x, y):
                keep *= 1.0 - min(1.0, z.intensity)
        return 1.0 - keep


class FakeModifiers:
    def __init__(self, world: Any):
        self.w = world
        self._fns: dict[Any, list[tuple[str, Any]]] = {}

    def register(self, channel, name, fn) -> None:
        self._fns.setdefault(channel, []).append((name, fn))

    def breakdown(self, channel, entity, spec=None) -> dict[str, float]:
        return {n: float(fn(self.w, entity, spec)) for n, fn in self._fns.get(channel, [])}

    def factor(self, channel, entity, spec=None) -> float:
        return math.prod(self.breakdown(channel, entity, spec).values()) if self._fns.get(channel) else 1.0


class FakeTerrain:
    def __init__(self, spec: Any):
        self.urban_polys = []
        self.urban_circles = []
        for f in spec.terrain.features:
            if f.kind == "urban":
                if len(f.points) >= 3:
                    self.urban_polys.append([tuple(p) for p in f.points])
                else:
                    self.urban_circles.append((f.points[0][0], f.points[0][1], f.params.get("radius_m", 500)))

    def landcover_at(self, x: float, y: float) -> str:
        if any(point_in_polygon(x, y, p) for p in self.urban_polys):
            return "urban"
        if any((x - cx) ** 2 + (y - cy) ** 2 <= r * r for cx, cy, r in self.urban_circles):
            return "urban"
        return "open"

    def elevation_at(self, x: float, y: float) -> float:
        return 10.0

    def is_water(self, x: float, y: float) -> bool:
        return False


class FakePathing:
    def route(self, start, goal, mclass):
        return [tuple(goal)]


class FakeRng:
    def __init__(self, seed: int = 1):
        self.seed = seed

    def child(self, *names: Any) -> np.random.Generator:
        from sim.c2._util import stable_u64

        return np.random.default_rng(np.random.SeedSequence(self.seed, spawn_key=tuple(stable_u64(str(n)) % (2**32) for n in names)))


class FakeMetrics:
    def __init__(self):
        from sim.core.contracts import RunMetrics

        self.run = RunMetrics()


class FakeEnv:
    is_night = False
    visibility_km = 10.0
    wind_mps = 5.0
    ceiling_m = 1000.0
    precip = "none"


class FakeWorld:
    def __init__(self, design: Any = None, params: ModelParams | None = None, seed: int = 1, dt: float = 60.0,
                 fidelity: Fidelity = Fidelity.AGGREGATE, coa: Any = None):
        self.t = 0.0
        self.dt = dt
        self.fidelity = fidelity
        self.entities: dict[str, Entity] = {}
        self.tracks: dict[Side, dict[str, Any]] = {Side.BLUE: {}, Side.RED: {}}
        self.orders: list[Any] = []
        self.params = params or ModelParams()
        self.scenario = load_scenario()
        self.design = design
        self.coa = coa
        self.rng = FakeRng(seed)
        self.bus = FakeBus(self)
        self.effects = FakeEffects()
        self.modifiers = FakeModifiers(self)
        self.metrics = FakeMetrics()
        self.c2 = None
        self.blackboard: dict[str, Any] = {}
        self.terrain = FakeTerrain(self.scenario)
        self.pathing = FakePathing()
        self.spatial = None
        self.env = FakeEnv()
        self.systems: list[Any] = []

    def alive(self, side=None):
        return [e for e in self.entities.values() if e.alive and (side is None or e.side is side)]

    def add_entity(self, e: Entity) -> Entity:
        self.entities[e.id] = e
        return e

    def queue_damage(self, target_id, killed, *, actor, cause, personnel_lost=None) -> None:
        e = self.entities[target_id]
        e.health.count = max(0, e.health.count - killed)
        if e.health.count == 0:
            self.emit(EventType.DESTROYED, target=target_id, actor=actor, killed=killed, personnel_lost=0, cause=cause)

    def los(self, a, b) -> bool:
        return True

    def claim_weapon_kind(self, kind, owner) -> None:
        pass

    def decision_latency(self, e: Entity) -> float:
        p = self.params
        base = {AutonomyLevel.HUMAN_DIRECTED: p.latency_human_directed_s, AutonomyLevel.HUMAN_IN_THE_LOOP: p.latency_hitl_s,
                AutonomyLevel.HUMAN_ON_THE_LOOP: p.latency_hotl_s, AutonomyLevel.AUTONOMOUS: p.latency_autonomous_s}
        lvl = e.autonomy.level if e.autonomy else AutonomyLevel.HUMAN_DIRECTED
        from sim.core.contracts import ModChannel

        return base[lvl] * self.modifiers.factor(ModChannel.DECISION_LATENCY, e)

    def emit(self, type, *, side=None, actor=None, target=None, **data):
        return self.bus.emit(type, side=side, actor=actor, target=target, **data)

    # ---- driving ---------------------------------------------------------------------
    def install(self, systems: list[Any]) -> None:
        self.systems = sorted(systems, key=lambda s: int(s.phase))  # stable: keeps provider order in a phase
        for s in self.systems:
            s.setup(self)

    def tick(self) -> None:
        for s in self.systems:
            s.step(self, self.dt)
        self.t += self.dt

    def run_until(self, t_end: float) -> None:
        while self.t < t_end - 1e-9:
            self.tick()


def platform(pid: str = "test", *, category: Category = Category.MANEUVER, crewed: bool = False, domain: Domain = Domain.LAND,
             mclass: MobilityClass = MobilityClass.WHEELED, comms_range_m: float = 10_000.0, satcom: bool = False,
             mesh_relay: bool = False, weapons: tuple = (), sensors: tuple = (), combat_value: float = 1.0,
             levels: tuple = tuple(AutonomyLevel), cruise_alt_m: float = 0.0, weather_limits: dict | None = None) -> PlatformRuntime:
    return PlatformRuntime(
        id=pid, name=pid, domain=domain, category=category, target_class=TargetClass.LIGHT_ARMOR, mobility_class=mclass,
        crewed=crewed, crew=3 if crewed else 0, dismounts=0, speed_road_mps=10, speed_xc_mps=5, cruise_alt_m=cruise_alt_m,
        endurance_h=None, turnaround_h=0, signature=1.0, combat_value=combat_value, unit_cost_usd=1.0, sensors=sensors,
        weapons=weapons, comms_range_m=comms_range_m, satcom=satcom, mesh_relay=mesh_relay, gnss_dependent=False,
        autonomy_levels=levels, reliability_mtbf_h=None, weather_limits=weather_limits or {})


def entity(eid: str, side: Side, xy: tuple[float, float], plat: PlatformRuntime | None = None, *, count: int = 1,
           level: AutonomyLevel = AutonomyLevel.HUMAN_DIRECTED, lost_link: LostLinkBehavior = LostLinkBehavior.HOLD,
           unit_id: str | None = None, mission: MissionKind | None = None, comms: bool = True) -> Entity:
    plat = plat or platform()
    e = Entity(
        id=eid, name=eid, side=side, platform=plat, unit_id=unit_id or eid, pos=Position(xy[0], xy[1], plat.cruise_alt_m),
        health=Health(count=count, initial=count, personnel=plat.crew * count, personnel_initial=plat.crew * count),
        mobility=Mobility(plat.mobility_class, plat.speed_road_mps, plat.speed_xc_mps),
        sensors=[SensorState(s) for s in plat.sensors], weapons=[WeaponState(w, math.inf) for w in plat.weapons],
        comms=Comms(node_id=eid, range_m=plat.comms_range_m, satcom=plat.satcom, mesh_relay=plat.mesh_relay) if comms else None,
        autonomy=Autonomy(level=level, lost_link=lost_link),
        mission=Mission(mission) if mission else None,
    )
    return e


def weapon(kind, range_m: float = 5000.0) -> WeaponSpec:
    return WeaponSpec(id=f"w_{kind.value}", kind=kind, range_m=range_m, pk={"light_armor": 0.5})


def sensor(range_m: float = 8000.0) -> SensorSpec:
    from sim.core.contracts import SensorKind

    return SensorSpec(kind=SensorKind.EO_IR, range_m=range_m, pd=0.8)


__all__ = ["FakeWorld", "platform", "entity", "weapon", "sensor", "EffectKind"]
