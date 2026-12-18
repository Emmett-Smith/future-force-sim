"""Engine-level tests: determinism, builder counts, full skeleton runs, timing (printed)."""

import dataclasses
import math
import time

import pytest

from sim.core.contracts import EVENT_SCHEMA, EventType, Fidelity, RunMetrics, RunSpec, Side, event_log_hash
from sim.core.engine import Engine, build_world, run

CORE = ["sim.fidelity"]


def spec(**kw):
    base = dict(design_id="skeleton_minimal", coa_id="frontal_central", seed=1)
    base.update(kw)
    return RunSpec(**base)


def test_determinism_same_seed_same_hash():
    a = run(spec(duration_h=12), providers=CORE)
    b = run(spec(duration_h=12), providers=CORE)
    assert a.event_hash == b.event_hash
    assert a.event_hash == event_log_hash(a.events)
    c = run(spec(duration_h=12, seed=2), providers=CORE)
    assert c.event_hash != a.event_hash


def test_determinism_entity_and_keep_events_false():
    a = run(spec(duration_h=8, fidelity=Fidelity.ENTITY), providers=CORE)
    b = run(spec(duration_h=8, fidelity=Fidelity.ENTITY, keep_events=False), providers=CORE)
    assert a.event_hash == b.event_hash and b.events == []


def test_builder_counts_aggregate_vs_entity():
    wa = build_world(spec(), providers=[])
    we = build_world(spec(fidelity=Fidelity.ENTITY), providers=[])
    d = wa.design
    blue_a = [e for e in wa.entities.values() if e.side is Side.BLUE]
    blue_e = [e for e in we.entities.values() if e.side is Side.BLUE]
    assert len(blue_a) == len(d.elements) + len(d.c2_nodes)
    assert len(blue_e) == sum(el.quantity for el in d.elements) + len(d.c2_nodes)
    assert sum(e.health.count for e in blue_a) == sum(e.health.count for e in blue_e)
    red_a = sum(e.health.count for e in wa.entities.values() if e.side is Side.RED)
    red_e = sum(e.health.count for e in we.entities.values() if e.side is Side.RED)
    assert red_a == red_e == sum(u.quantity for u in wa.oob.units)
    assert we.entities["MECH_C1-01"].unit_id == "MECH_C1"
    for e in we.entities.values():  # land never on water
        if e.platform.domain.value == "land":
            assert not we.terrain.is_water(e.pos.x, e.pos.y), e.id
    ifv = wa.entities["MECH_C1"]
    assert ifv.health.personnel == 6 * (3 + 6) and ifv.mobility.moving
    assert wa.entities["MECH_RES"].status.value == "reserve"
    # entity-mode dispersion is deterministic
    we2 = build_world(spec(fidelity=Fidelity.ENTITY), providers=[])
    assert we2.entities["MECH_C1-03"].pos == we.entities["MECH_C1-03"].pos
    we3 = build_world(spec(fidelity=Fidelity.ENTITY, seed=99), providers=[])
    assert we3.entities["MECH_C1-03"].pos != we.entities["MECH_C1-03"].pos


def test_force_scale_and_unknown_platform():
    w = build_world(spec(force_scale=1.25), providers=[])
    assert w.entities["MECH_C1"].health.count == 8  # 6 * 1.25 = 7.5 -> 8 (half up)
    w0 = build_world(spec(force_scale=0.0), providers=[])
    assert not [e for e in w0.entities.values() if e.side is Side.BLUE and "c2_node" not in e.tags]
    d = w.design.model_copy(deep=True)
    d.elements[0].platform = "no_such_platform"
    with pytest.raises(KeyError, match="no_such_platform"):
        build_world(spec(), design=d, providers=[])
    w2 = build_world(spec(), design=d, providers=[], strict=False)
    assert "MECH_C1" not in w2.entities
    assert any(ev.type is EventType.NOTE and "no_such_platform" in ev.data["text"] for ev in w2.bus.events)


def test_variant_and_coa_overrides():
    w = build_world(spec(variant="attrition_heavy", param_overrides={"seize_ratio": 2.0},
                         coa_overrides={"h_hour_h": 2.0}), providers=[])
    assert w.params.pk_mult == 1.4 and w.params.seize_ratio == 2.0 and w.coa.h_hour_h == 2.0
    with pytest.raises(KeyError):
        build_world(spec(variant="nope"), providers=[])


@pytest.mark.parametrize("fid", [Fidelity.AGGREGATE, Fidelity.ENTITY])
def test_full_skeleton_run(fid):
    frames = []
    r = run(spec(fidelity=fid, record_frames=True, frame_interval_s=600), providers=CORE,
            on_frame=frames.append)
    ev = r.events
    assert ev[0].type is EventType.SCENARIO_START and ev[-1].type is EventType.SCENARIO_END
    assert [e.seq for e in ev] == list(range(1, len(ev) + 1))
    for e in ev:
        assert all(k in e.data for k in EVENT_SCHEMA[e.type])
    m = r.metrics
    assert isinstance(m, RunMetrics) and m.duration_s == pytest.approx(36 * 3600)
    for f in dataclasses.fields(RunMetrics):
        assert getattr(m, f.name) is not None or f.name in ("red_culminated_t", "time_to_defense_s")
    assert set(m.objective_control) == {o.id for o in build_world(spec(), providers=[]).scenario.objectives}
    assert 0 <= m.red_penetration_frac <= 1 and 0 <= m.loc_open_frac <= 1
    assert m.blue_force_cost_usd > 0 and m.blue_platforms_initial == 6 + 6 + 4 + 3 + 4 + 1
    assert m.kill_chain_completions <= m.kill_chain_attempts
    assert len(r.frames) == len(frames) > 0 and {"t", "entities", "objectives"} <= set(frames[0])
    assert any(e.type is EventType.ENGAGED for e in ev)  # combat happens with the default behaviour


def test_scheduled_excursion_cp_loss():
    r = run(spec(duration_h=3, param_overrides={"excursion_blue_cp_loss_h": 1.0}), providers=CORE)
    assert r.metrics.blue_c2_nodes_lost == 1


def test_engine_step_api():
    w = build_world(spec(duration_h=2), providers=CORE)
    eng = Engine(w)
    eng.run_until(3600.0)
    assert w.t == pytest.approx(3600.0) and w.tick == 60
    res = eng.finish()
    assert res.n_ticks == 60 and eng.finish() is res


def test_timing_report(capsys):
    out = {}
    for fid in (Fidelity.AGGREGATE, Fidelity.ENTITY):
        t0 = time.perf_counter()
        run(spec(fidelity=fid, seed=3), providers=CORE)
        out[fid.value] = time.perf_counter() - t0
    with capsys.disabled():
        print(f"\n[timing] skeleton 36 h: aggregate {out['aggregate']:.2f} s (budget 4), "
              f"entity {out['entity']:.2f} s (budget 60)")
    assert all(math.isfinite(v) for v in out.values())
