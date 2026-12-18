"""Unit tests for sim-core building blocks on tiny hand-built worlds."""

import math

import numpy as np
import pytest

from sim.core.builder import make_entity, round_half_up
from sim.core.catalog import platform_runtime
from sim.core.clock import Scheduler
from sim.core.contracts import (
    AutonomyLevel,
    EffectKind,
    EffectZone,
    EntityStatus,
    EventType,
    Fidelity,
    LostLinkBehavior,
    ModChannel,
    RunSpec,
    Side,
)
from sim.core.engine import Engine, build_world
from sim.core.rng import RngTree


def tiny_world(fidelity=Fidelity.AGGREGATE, **params):
    spec = RunSpec(design_id="skeleton_minimal", coa_id="frontal_central", seed=7, fidelity=fidelity,
                   param_overrides=params)
    w = build_world(spec, providers=[])
    w.entities.clear()
    w.units.clear()
    w.invalidate()
    return w


def add(w, pid, side, xy, count=1, eid=None, uid=None, tags=()):
    rt = platform_runtime(w.catalog[pid])
    e = make_entity(w, eid=eid or f"{pid}-{len(w.entities)}", name=pid, side=side, rt=rt,
                    unit_id=uid or eid or f"{pid}-{len(w.entities)}", xy=xy, count=count,
                    level=AutonomyLevel.HUMAN_DIRECTED, lost_link=LostLinkBehavior.HOLD, mission=None,
                    status=EntityStatus.ACTIVE, tags=set(tags), core_state={"spread_m": 400, "unit_initial": count})
    w.add_entity(e)
    return e


# ---- RNG ---------------------------------------------------------------------------------
def test_rng_streams_stable_and_independent():
    a, b = RngTree(5), RngTree(5)
    assert a.child("x", "e1").random() == b.child("x", "e1").random()
    assert a.child("x", "e1").random() != a.child("x", "e2").random()
    s = a.stream("fire", "e1")
    v1, v2 = s.random(), a.stream("fire", "e1").random()
    assert v1 != v2 and v1 == RngTree(5).child("fire", "e1").random()
    # adding another stream does not perturb an existing one
    c = RngTree(5)
    c.stream("fire", "new_entity").random(10)
    assert c.stream("fire", "e1").random() == v1
    assert RngTree(6).child("x", "e1").random() != a.child("x", "e1").random()


def test_hash_uniform_properties():
    r = RngTree(1)
    ka = r.keys([f"o{i}" for i in range(50)])
    kb = r.keys([f"t{i}" for i in range(80)])
    u = r.hash_uniform("sense", ka[:, None], kb[None, :], 3)
    assert u.shape == (50, 80) and (u >= 0).all() and (u < 1).all()
    assert abs(u.mean() - 0.5) < 0.02
    assert np.array_equal(u, RngTree(1).hash_uniform("sense", ka[:, None], kb[None, :], 3))
    assert not np.array_equal(u, r.hash_uniform("sense", ka[:, None], kb[None, :], 4))
    # a column depends only on its own key (adding targets does not change other draws)
    u2 = r.hash_uniform("sense", ka[:, None], kb[None, :40], 3)
    assert np.array_equal(u[:, :40], u2)


def test_scheduler_order():
    s, out = Scheduler(), []
    s.schedule(5.0, lambda w, x: out.append(x), "b")
    s.schedule(5.0, lambda w, x: out.append(x), "c")
    s.schedule(1.0, lambda w, x: out.append(x), "a")
    s.schedule(20.0, lambda w, x: out.append(x), "late")
    s.run_due(10.0, None)
    assert out == ["a", "b", "c"] and len(s) == 1


def test_round_half_up():
    assert [round_half_up(x) for x in (0.4, 0.5, 1.5, 2.5, 7.5 * 1.25)] == [0, 1, 2, 3, 9]


# ---- registries --------------------------------------------------------------------------
def test_modifiers_cache_and_breakdown():
    w = tiny_world()
    e = add(w, "blue_ifv", Side.BLUE, (20000, 18000))
    calls = []
    w.modifiers.register(ModChannel.SPEED, "test.half", lambda wv, en, sp: calls.append(1) or 0.5)
    assert w.modifiers.factor(ModChannel.SPEED, e) == pytest.approx(0.5)
    w.modifiers.factor(ModChannel.SPEED, e)
    assert len(calls) == 1  # cached within the tick
    w.modifiers.new_tick()
    w.modifiers.factor(ModChannel.SPEED, e)
    assert len(calls) == 2
    bd = w.modifiers.breakdown(ModChannel.SPEED, e)
    assert bd["test.half"] == 0.5 and "core.red_speed" in bd
    with pytest.raises(ValueError):
        w.modifiers.register(ModChannel.SPEED, "test.half", lambda *a: 1.0)


def test_effects_combination_and_dead_source():
    w = tiny_world()
    src = add(w, "red_ifv", Side.RED, (30000, 18000))
    w.effects.add(EffectZone(id="j1", kind=EffectKind.JAMMING_COMMS, owner=Side.RED, affects=Side.BLUE,
                             intensity=0.5, center=(20000, 18000), radius_m=5000, source_entity=src.id))
    w.effects.add(EffectZone(id="j2", kind=EffectKind.JAMMING_COMMS, owner=Side.RED, affects=Side.BLUE,
                             intensity=0.5))
    assert w.effects.intensity(EffectKind.JAMMING_COMMS, 20000, 18000, Side.BLUE, 0.0) == pytest.approx(0.75)
    assert w.effects.intensity(EffectKind.JAMMING_COMMS, 40000, 18000, Side.BLUE, 0.0) == pytest.approx(0.5)
    assert w.effects.intensity(EffectKind.JAMMING_COMMS, 20000, 18000, Side.RED, 0.0) == 0.0
    src.health.count = 0
    w.effects.update()
    assert [z.id for z in w.effects.zones()] == ["j2"]
    kinds = [e.type for e in w.bus.events]
    assert kinds.count(EventType.EFFECT_STARTED) == 2 and kinds.count(EventType.EFFECT_ENDED) == 1


# ---- damage -----------------------------------------------------------------------------
def test_damage_monotonic_and_events():
    w = tiny_world()
    e = add(w, "blue_ifv", Side.BLUE, (20000, 18000), count=10)
    eng = Engine(w)
    p0 = e.health.personnel
    w.queue_damage(e.id, 3, actor="x", cause="test")
    eng.step()
    assert e.health.count == 7 and e.health.personnel == p0 - round(p0 * 3 / 10)
    assert 0 < e.health.suppression <= 1
    w.queue_damage(e.id, 50, actor="x", cause="test")
    eng.step()
    assert e.health.count == 0 and e.status is EntityStatus.DESTROYED and e.health.personnel == 0
    w.queue_damage(e.id, 5, actor="x", cause="test")
    eng.step()
    assert e.health.count == 0
    types = [ev.type for ev in w.bus.events]
    assert types.count(EventType.DAMAGED) == 1 and types.count(EventType.DESTROYED) == 1


# ---- objectives -------------------------------------------------------------------------
def test_objective_seizure_and_retake():
    w = tiny_world(seize_time_s=600.0)
    port = w.scenario.objective("OBJ_PORT")
    red = add(w, "red_ifv", Side.RED, tuple(port.pos), count=4, tags=("role:maneuver",))
    eng = Engine(w)
    eng.run_until(540.0)
    assert w.objective_control["OBJ_PORT"] is Side.BLUE  # not yet held long enough
    eng.run_until(900.0)
    assert w.objective_control["OBJ_PORT"] is Side.RED
    assert w.metrics.objective_lost_t["OBJ_PORT"] is not None
    # Blue arrives in superior strength and retakes it
    red.health.count = 1
    add(w, "blue_ifv", Side.BLUE, tuple(port.pos), count=6)
    eng.run_until(2400.0)
    assert w.objective_control["OBJ_PORT"] is Side.BLUE
    st = [ev for ev in w.bus.events if ev.type is EventType.OBJECTIVE_STATUS]
    assert [ev.data["controller"] for ev in st] == ["red", "blue"]


def test_objective_not_seized_when_defended():
    w = tiny_world(seize_time_s=600.0)
    camp = w.scenario.objective("OBJ_CAMP")
    add(w, "red_ifv", Side.RED, tuple(camp.pos), count=4, tags=("role:maneuver",))
    add(w, "blue_ifv", Side.BLUE, tuple(camp.pos), count=4)
    eng = Engine(w)
    # suppress combat so only the ratio rule matters
    w.claimed_kinds.update({k: "test" for k in __import__("sim.core.contracts", fromlist=["WeaponKind"]).WeaponKind})
    eng.run_until(3600.0)
    assert w.objective_control["OBJ_CAMP"] is Side.BLUE


# ---- sensing & engagement ---------------------------------------------------------------
@pytest.mark.parametrize("fid", [Fidelity.AGGREGATE, Fidelity.ENTITY])
def test_sensing_and_engagement_close_contact(fid):
    w = tiny_world(fid)
    b = add(w, "blue_ifv", Side.BLUE, (36000, 20000), count=4 if fid is Fidelity.AGGREGATE else 1, eid="B1")
    r = add(w, "red_ifv", Side.RED, (37000, 20000), count=4 if fid is Fidelity.AGGREGATE else 1, eid="R1")
    far = add(w, "red_ifv", Side.RED, (10000, 30000), count=1, eid="FAR")
    eng = Engine(w)
    eng.run_until(1800.0)
    det = [ev for ev in w.bus.events if ev.type is EventType.DETECTED]
    assert any(ev.side is Side.BLUE and ev.target == "R1" for ev in det)
    assert not any(ev.target == "FAR" for ev in det)  # 25+ km away: never detected
    engd = [ev for ev in w.bus.events if ev.type is EventType.ENGAGED]
    assert any(ev.actor == "B1" for ev in engd) and any(ev.actor == "R1" for ev in engd)
    first = [ev for ev in engd if ev.actor == "B1"][0]
    assert first.data["latency_s"] >= 0 and first.data["range_m"] <= 4000
    assert b.health.count < b.health.initial or r.health.count < r.health.initial
    assert far.health.count == 1


def test_claimed_kind_not_fired_by_generic_engagement():
    w = tiny_world()
    add(w, "blue_ifv", Side.BLUE, (20000, 18000), count=4, eid="B1")
    add(w, "red_ifv", Side.RED, (21000, 18000), count=4, eid="R1")
    from sim.core.contracts import WeaponKind

    for k in (WeaponKind.DIRECT_FIRE, WeaponKind.ATGM):
        w.claim_weapon_kind(k, "test")
    with pytest.raises(ValueError):
        w.claim_weapon_kind(WeaponKind.ATGM, "other")
    Engine(w).run_until(1800.0)
    assert not [ev for ev in w.bus.events if ev.type is EventType.ENGAGED]


def test_decision_latency_by_autonomy():
    w = tiny_world()
    crewed = add(w, "blue_ifv", Side.BLUE, (20000, 18000))
    uas = add(w, "blue_uas_g2_isr", Side.BLUE, (20000, 18000))
    p = w.params
    assert w.decision_latency(crewed) == p.latency_human_directed_s
    uas.autonomy.level = AutonomyLevel.AUTONOMOUS
    assert w.decision_latency(uas) == p.latency_autonomous_s
    w.modifiers.register(ModChannel.DECISION_LATENCY, "test.double", lambda *a: 2.0)
    w.modifiers.new_tick()
    assert w.decision_latency(uas) == 2 * p.latency_autonomous_s


def test_movement_follows_path_and_arrives():
    w = tiny_world()
    e = add(w, "blue_ifv", Side.BLUE, (15000, 17000))
    from sim.core.movement import set_path

    set_path(e, [(15000, 17000), (16000, 17000)])
    eng = Engine(w)
    eng.run_until(3600.0)
    assert not e.mobility.moving and math.hypot(e.pos.x - 16000, e.pos.y - 17000) < 1e-6
    assert e.mobility.distance_m == pytest.approx(1000.0, rel=1e-6)
    assert any(ev.type is EventType.ARRIVED and ev.actor == e.id for ev in w.bus.events)
