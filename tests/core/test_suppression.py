"""Suppression and morale (NEXT_STEPS P1 realism item 5): suppression rises with incoming fire
(hits or misses) and losses, saturates at 1, decays with a half-life, and reduces Pk and speed."""

from __future__ import annotations

import math

import numpy as np
import pytest

from sim.core.builder import make_entity
from sim.core.catalog import platform_runtime
from sim.core.contracts import (
    AutonomyLevel,
    EntityStatus,
    EventType,
    Fidelity,
    LostLinkBehavior,
    ModChannel,
    RunSpec,
    Side,
)
from sim.core.engine import Engine, build_world
from sim.fidelity import aggregate, entity


def tiny_world(fidelity=Fidelity.AGGREGATE, **params):
    spec = RunSpec(design_id="skeleton_minimal", coa_id="frontal_central", seed=7, fidelity=fidelity,
                   param_overrides=params)
    w = build_world(spec, providers=[])
    w.entities.clear()
    w.units.clear()
    w.invalidate()
    return w


def add(w, pid, side, xy, count=1, eid=None):
    rt = platform_runtime(w.catalog[pid])
    e = make_entity(w, eid=eid or f"{pid}-{len(w.entities)}", name=pid, side=side, rt=rt,
                    unit_id=eid or f"{pid}-{len(w.entities)}", xy=xy, count=count,
                    level=AutonomyLevel.HUMAN_DIRECTED, lost_link=LostLinkBehavior.HOLD, mission=None,
                    status=EntityStatus.ACTIVE, tags=set(), core_state={"spread_m": 400, "unit_initial": count})
    w.add_entity(e)
    return e


def test_incoming_fire_suppresses_without_losses():
    w = tiny_world(suppression_per_fire=3.0)
    e = add(w, "red_ifv", Side.RED, (30000, 18000), count=10, eid="R1")
    eng = Engine(w)
    w.queue_suppression("R1", 0.1, actor="B1")  # fire that would kill 10% on average; nothing died
    eng.step()
    assert e.health.count == 10
    assert e.health.suppression == pytest.approx(1 - math.exp(-0.3), rel=1e-9)
    # it saturates below 1 and emits one Suppressed event when crossing 0.5
    for _ in range(5):
        w.queue_suppression("R1", 0.5, actor="B1")
        eng.step()
    assert 0.5 < e.health.suppression <= 1.0
    sup = [ev for ev in w.bus.events if ev.type is EventType.SUPPRESSED]
    assert len(sup) == 1 and sup[0].target == "R1" and sup[0].actor == "B1"


def test_losses_add_shock_but_expended_munitions_do_not():
    w = tiny_world(suppression_per_loss=0.25)
    a = add(w, "red_ifv", Side.RED, (30000, 18000), count=10, eid="A")
    b = add(w, "blue_lm_small", Side.BLUE, (10000, 18000), count=10, eid="LM")
    eng = Engine(w)
    w.queue_damage("A", 2, actor="x", cause="test")
    w.queue_damage("LM", 2, actor=None, cause="expended_one_way")
    eng.step()
    assert a.health.suppression == pytest.approx(1 - math.exp(-0.25 * 2 / 10), rel=1e-9)
    assert b.health.count == 8 and b.health.suppression == 0.0


def test_half_life_decay_then_linear_floor_reaches_zero():
    w = tiny_world(suppression_half_life_min=10.0, suppression_recovery_per_h=0.6)
    e = add(w, "red_ifv", Side.RED, (30000, 18000), count=10, eid="R1")
    eng = Engine(w)
    w.queue_suppression("R1", 1.0)
    eng.step()
    s0 = e.health.suppression
    n_half = int(round(600.0 / w.dt))  # 10 min of 60 s ticks
    for _ in range(n_half):
        eng.step()
    # exponential decay dominates at high suppression: halved after one half-life
    assert e.health.suppression == pytest.approx(s0 * 0.5, rel=1e-6)
    prev = e.health.suppression
    for _ in range(120):
        eng.step()
        assert e.health.suppression <= prev  # never rises without fire
        prev = e.health.suppression
    assert e.health.suppression == 0.0  # the linear floor finishes the recovery


def test_suppression_stays_in_unit_interval_property():
    rng = np.random.default_rng(11)
    w = tiny_world()
    ents = [add(w, "red_ifv", Side.RED, (30000 + 500 * i, 18000), count=10, eid=f"R{i}") for i in range(4)]
    eng = Engine(w)
    for _ in range(200):
        for e in ents:
            if rng.random() < 0.4:
                w.queue_suppression(e.id, float(rng.exponential(0.3)))
            if rng.random() < 0.05 and e.health.count > 1:
                w.queue_damage(e.id, 1, actor="x", cause="test")
        eng.step()
        for e in ents:
            assert 0.0 <= e.health.suppression <= 1.0


@pytest.mark.parametrize("fid,mod", [(Fidelity.AGGREGATE, aggregate), (Fidelity.ENTITY, entity)])
def test_resolvers_report_expected_kill_fraction_even_on_a_miss(fid, mod):
    w = tiny_world(fid)
    w.los = lambda a, b: True  # isolate the resolver from terrain masking
    b = add(w, "blue_ifv", Side.BLUE, (30000, 18000), count=4 if fid is Fidelity.AGGREGATE else 1, eid="B1")
    r = add(w, "red_ifv", Side.RED, (31000, 18000), count=8 if fid is Fidelity.AGGREGATE else 1, eid="R1")
    sp = next(ws.spec for ws in b.weapons if ws.spec.id == "ifv_autocannon")
    pk = aggregate.pk_eff(w, b, sp, r)
    assert pk > 0
    mod.resolve_fire(w, b, sp, r, 3)
    frac, actor = w.suppression_queue["R1"]
    n = r.health.count
    assert actor == "B1" and frac == pytest.approx(1 - math.exp(-3 * pk / n), rel=1e-9)
    # area fire is reported too
    w.suppression_queue.clear()
    art = add(w, "red_spg_152", Side.RED, (45000, 18000), count=6 if fid is Fidelity.AGGREGATE else 1, eid="ART")
    asp = art.weapons[0].spec
    mod.resolve_area_fire(w, art, asp, b, 6)
    assert w.suppression_queue["B1"][0] > 0.0


def test_suppression_reduces_pk_and_speed():
    w = tiny_world()
    e = add(w, "red_ifv", Side.RED, (30000, 18000), count=10, eid="R1")
    sp = e.weapons[0].spec
    f0 = w.modifiers.factor(ModChannel.PK_SHOOTER, e, sp)
    e.health.suppression = 0.8
    w.modifiers.new_tick()
    assert w.modifiers.factor(ModChannel.PK_SHOOTER, e, sp) == pytest.approx(f0 * (1 - 0.5 * 0.8))
    assert e.combat_power == pytest.approx(10 * e.platform.combat_value * 0.6)


def test_suppression_is_deterministic_in_full_run():
    from sim.core.engine import run

    spec = RunSpec(design_id="skeleton_minimal", coa_id="frontal_central", seed=3, duration_h=10.0, keep_events=True)
    a, b = run(spec), run(spec)
    assert a.event_hash == b.event_hash
    assert any(ev.type is EventType.SUPPRESSED for ev in a.events)
