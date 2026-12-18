"""Lightweight fake world for cyber-ew unit tests (real sim.core registries / bus / rng)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from sim.core.contracts import (
    Autonomy,
    AutonomyLevel,
    Category,
    Domain,
    Entity,
    Fidelity,
    Health,
    LostLinkBehavior,
    Mission,
    MissionKind,
    MobilityClass,
    PlatformRuntime,
    Position,
    SensorState,
    Side,
    TargetClass,
)
from sim.core.effects import EffectRegistry
from sim.core.events import EventBus
from sim.core.modifiers import ModifierRegistry
from sim.core.rng import RngTree
from sim.core.schemas import ModelParams, RedCOA


class FakeWorld:
    def __init__(self, seed: int = 0, coa: RedCOA | None = None, **params):
        self.t, self.dt, self.fidelity = 0.0, 60.0, Fidelity.AGGREGATE
        self.entities: dict[str, Entity] = {}
        self.tracks = {Side.BLUE: {}, Side.RED: {}}
        self.orders, self.blackboard = [], {}
        self.params = ModelParams(**params)
        self.coa = coa
        self.rng = RngTree(seed)
        self.bus = EventBus(clock=lambda: self.t)
        self.effects = EffectRegistry(self)
        self.modifiers = ModifierRegistry(self)
        self.design = self.scenario = self.metrics = self.c2 = None

    def emit(self, type, **kw):
        return self.bus.emit(type, **kw)

    def alive(self, side=None):
        return [e for e in self.entities.values() if e.alive and (side is None or e.side is side)]

    def add(self, *ents):
        for e in ents:
            self.entities[e.id] = e
        return ents[0] if len(ents) == 1 else ents

    def run(self, systems, n=1, dt=60.0):
        for s in systems:
            if not getattr(s, "_setup_done", False):
                s.setup(self)
                s._setup_done = True
        for _ in range(n):
            self.effects.update()
            self.modifiers.new_tick()
            for s in sorted(systems, key=lambda s: s.phase):
                s.step(self, dt)
            self.t += dt


def platform(pid="p", category=Category.MANEUVER, mobility=MobilityClass.WHEELED, crewed=True,
             sensors=(), weapons=(), gnss_dependent=False, tags=(), domain=Domain.LAND):
    return PlatformRuntime(
        id=pid, name=pid, domain=domain, category=category, target_class=TargetClass.SOFT_VEHICLE,
        mobility_class=mobility, crewed=crewed, crew=2 if crewed else 0, dismounts=0,
        speed_road_mps=10, speed_xc_mps=5, cruise_alt_m=0, endurance_h=None, turnaround_h=0,
        signature=1.0, combat_value=1.0, unit_cost_usd=1.0, sensors=tuple(sensors),
        weapons=tuple(weapons), comms_range_m=10000, satcom=False, mesh_relay=False,
        gnss_dependent=gnss_dependent, autonomy_levels=(AutonomyLevel.HUMAN_DIRECTED,), reliability_mtbf_h=None,
        tags=tuple(tags))


def entity(eid, side, plat, x=0.0, y=0.0, count=1, mission=None, autonomy=None, unit=None):
    e = Entity(id=eid, name=eid, side=side, platform=plat, unit_id=unit or eid, pos=Position(x, y),
               health=Health(count=count, initial=count), mission=mission,
               sensors=[SensorState(s) for s in plat.sensors])
    if autonomy is not None:
        e.autonomy = Autonomy(level=autonomy, lost_link=LostLinkBehavior.HOLD)
    return e


def red_jammer(eid="rew", x=0.0, y=0.0, count=1, ew=0.5):
    return entity(eid, Side.RED, platform("red_ew_vehicle", Category.EW, tags=("ew", "jammer")), x, y, count,
                  Mission(MissionKind.EW_SUPPORT, params={"ew_intensity": ew}))


def coa(**kw):
    base = dict(id="c", name="c", main_axis="AA_CENTRAL", force_split={"AA_CENTRAL": 0.8},
                h_hour_h=0.0, prep_fires_h=0.0, ew_intensity=0.5, cyber_intensity=0.5)
    base.update(kw)
    return RedCOA(**base)


@pytest.fixture
def h():
    return SimpleNamespace(World=FakeWorld, platform=platform, entity=entity, red_jammer=red_jammer, coa=coa)
