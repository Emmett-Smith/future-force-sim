"""Uncrewed reliability (logistics.reliability): eligibility, failure law, determinism, metrics."""

from __future__ import annotations

import dataclasses
import math

from sim.core.contracts import EventType, Side
from sim.domains.logistics.reliability import LOG_INTERVAL_S, ReliabilitySystem, is_eligible, mtbf_h


def _sys(w, name="logistics.reliability"):
    return next(s for s in w.systems if s.name == name)


def _advance(w, sys, hours):
    """Step only ``sys`` for ``hours`` of sim time at the world tick."""
    n = int(round(hours * 3600.0 / w.dt))
    for _ in range(n):
        w.tick += 1
        sys.step(w, w.dt)


def test_eligibility(make_world, add_entity):
    w = make_world()
    ugv = add_entity(w, "U", "blue_ugv_armed_medium", (15000, 17000))
    ifv = add_entity(w, "I", "blue_ifv", (15000, 17000))
    lm = add_entity(w, "L", "blue_lm_small", (15000, 17000))
    owa = add_entity(w, "O", "blue_usv_attack", (5000, 18000))
    sat = add_entity(w, "S", "blue_space_isr_service", (15000, 17000))
    quad = add_entity(w, "Q", "blue_uas_g1_quad", (15000, 17000))
    assert is_eligible(ugv) and is_eligible(quad)
    assert not any(is_eligible(e) for e in (ifv, lm, owa, sat))


def test_mtbf_blue_only_multiplier_and_default(make_world, add_entity):
    w = make_world(uxs_reliability_mult=0.5, uxs_default_mtbf_h=77.0)
    b = add_entity(w, "B", "blue_ugv_armed_medium", (15000, 17000))
    r = add_entity(w, "R", "red_uas_isr", (30000, 17000), side=Side.RED)
    assert math.isclose(mtbf_h(w, b), 0.5 * b.platform.reliability_mtbf_h)
    assert math.isclose(mtbf_h(w, r), r.platform.reliability_mtbf_h)  # Red: catalog x 1.0
    b.platform = dataclasses.replace(b.platform, reliability_mtbf_h=None)
    assert math.isclose(mtbf_h(w, b), 0.5 * 77.0)


def test_failure_fraction_matches_exponential_law(make_world, add_entity):
    """Property: fraction failed after T hours ~ 1 - exp(-T / MTBF) (ground: duty 1)."""
    w = make_world(uxs_reliability_mult=0.25)  # UGV armed MTBF 40 h -> 10 h
    ents = [add_entity(w, f"U{i:02d}", "blue_ugv_armed_medium", (15000 + 10 * i, 17000), count=10)
            for i in range(30)]
    sys = _sys(w)
    sys.setup(w)
    _advance(w, sys, 10.0)
    n0 = sum(e.health.initial for e in ents)
    failed = sum(e.state["reliability"]["failed"] for e in ents)
    assert failed == sum(e.health.initial - e.health.count for e in ents)
    expect = 1.0 - math.exp(-10.0 / 10.0)
    sd = math.sqrt(expect * (1 - expect) / n0)
    assert abs(failed / n0 - expect) < 4 * sd


def test_monotonic_events_and_metrics_exclusion(make_world, add_entity):
    w = make_world(uxs_reliability_mult=0.1)
    u = add_entity(w, "U", "blue_ugv_armed_medium", (15000, 17000), count=6)
    red = add_entity(w, "R", "red_uas_isr", (30000, 17000), count=4, side=Side.RED)
    sys = _sys(w)
    sys.setup(w)
    seen = [u.health.count]
    for _ in range(36):
        _advance(w, sys, 1.0)
        seen.append(u.health.count)
    assert all(a >= b for a, b in zip(seen, seen[1:]))  # Health.count monotonic
    ev = [e for e in w.bus.events if e.type is EventType.PLATFORM_FAILURE and e.actor == "U"]
    assert sum(e.data["lost"] for e in ev) == 6 - u.health.count == u.state["reliability"]["failed"] > 0
    m = w.metrics.finalize(w)
    assert m.extra["logistics.blue_uxs_failures"] >= u.state["reliability"]["failed"]
    assert m.blue_uncrewed_platforms_lost == 0 and m.blue_loss_cost_usd == 0.0
    assert m.blue_personnel_cas == 0
    assert m.extra["logistics.red_uxs_failures"] >= red.state["reliability"]["failed"]
    assert m.red_platforms_lost == 0


def test_determinism_and_stream_isolation(make_world, add_entity):
    def failures(extra: bool):
        w = make_world(seed=7, uxs_reliability_mult=0.3)
        a = add_entity(w, "A_UGV", "blue_ugv_armed_medium", (15000, 17000), count=8)
        if extra:
            add_entity(w, "B_UGV", "blue_ugv_isr_small", (15000, 17100), count=8)
        sys = _sys(w)
        sys.setup(w)
        _advance(w, sys, 24.0)
        return [(e.t, e.data["lost"]) for e in w.bus.events if e.type is EventType.PLATFORM_FAILURE
                and e.actor == a.id]

    base = failures(False)
    assert base and base == failures(False)  # same seed -> same failure times
    assert base == failures(True)  # adding an entity does not perturb another entity's stream


def test_cadence_constant():
    assert LOG_INTERVAL_S > 0 and ReliabilitySystem.name == "logistics.reliability"


def test_full_run_determinism_with_logistics():
    from sim.core.contracts import RunSpec
    from sim.core.engine import run

    sp = RunSpec(design_id="skeleton_minimal", coa_id="frontal_central", seed=5, duration_h=12,
                 param_overrides={"uxs_reliability_mult": 0.2})
    prov = ["sim.fidelity", "sim.domains.logistics"]
    a, b = run(sp, providers=prov), run(sp, providers=prov)
    assert a.event_hash == b.event_hash
    assert a.metrics.extra == b.metrics.extra
    assert "logistics.blue_rounds_resupplied" in a.metrics.extra
