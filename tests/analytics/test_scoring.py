"""Scoring: weights, bounds, monotonicity, win definition, missing-data handling."""

import copy

import pytest

from sim.analytics import scoring
from sim.analytics.fakes import fake_run
from sim.core.contracts import CYCLE2_WEIGHTS, RunMetrics, RunResult, RunSpec


def _metrics(**kw):
    base = dict(
        duration_s=36 * 3600.0,
        objective_control={"OBJ_CAMP": 0.9, "OBJ_PORT": 0.9, "OBJ_POWER": 0.8, "OBJ_AIRFIELD": 0.7,
                           "OBJ_BRIDGE_C": 0.5, "OBJ_COMMS": 0.6},
        objective_final={"OBJ_CAMP": "blue", "OBJ_PORT": "blue"},
        red_penetration_frac=0.4,
        phase_lines_crossed={"PL_ALPHA": 20000.0},
        red_culminated_t=50000.0,
        blue_personnel_cas=40,
        blue_crewed_platforms_lost=3,
        blue_uncrewed_platforms_lost=12,
        blue_combat_power_final_frac=0.7,
        red_combat_power_final_frac=0.4,
        blue_force_cost_usd=8e8,
        blue_loss_cost_usd=5e7,
        blue_munitions_cost_usd=2e7,
        sensor_to_shooter_s=[100.0, 200.0, 300.0],
        time_to_defense_s=9000.0,
        decision_latency_s=[400.0],
        comms_uptime_frac=0.9,
        kill_chain_attempts=20,
        kill_chain_completions=12,
    )
    base.update(kw)
    return RunMetrics(**base)


def _score(m):
    return scoring.score_metrics(m)


def test_weights_match_cycle2_and_sum_to_one():
    bd = _score(_metrics())
    assert {k: c.weight for k, c in bd.criteria.items()} == CYCLE2_WEIGHTS
    assert abs(sum(c.weight for c in bd.criteria.values()) - 1.0) < 1e-12
    cfg = scoring.load_config()
    for k, c in cfg["criteria"].items():
        assert abs(sum(c["submetrics"].values()) - 1.0) < 1e-9, k
    assert abs(bd.total - sum(CYCLE2_WEIGHTS[k] * c.score for k, c in bd.criteria.items())) < 1e-9


def test_bad_config_rejected():
    cfg = scoring.load_config()
    cfg["criteria"]["resilience"]["submetrics"]["comms_uptime"] = 0.9
    with pytest.raises(ValueError):
        scoring.validate_config(cfg)


@pytest.mark.parametrize("seed", range(25))
def test_bounded_0_100(seed):
    res = fake_run(RunSpec(design_id=f"d{seed}", coa_id="frontal_central", seed=seed, variant="ew_contested"))
    bd = scoring.score_run(res)
    assert 0.0 <= bd.total <= 100.0
    for c in bd.criteria.values():
        assert 0.0 <= c.score <= 100.0
        for v in c.submetrics.values():
            assert 0.0 <= v <= 1.0


def test_extreme_values_bounded():
    m = _metrics(blue_personnel_cas=10_000, blue_crewed_platforms_lost=999, red_penetration_frac=3.0,
                 blue_force_cost_usd=1e12, blue_loss_cost_usd=1e13, sensor_to_shooter_s=[float("inf"), -5.0],
                 comms_uptime_frac=-1.0, blue_combat_power_final_frac=2.0)
    bd = _score(m)
    assert 0.0 <= bd.total <= 100.0
    assert "OVER BUDGET" in bd.criteria["resource_efficiency"].notes


def test_more_casualties_never_raise_human_risk():
    prev = None
    for cas in range(0, 400, 10):
        s = _score(_metrics(blue_personnel_cas=cas)).criteria["human_risk_survivability"].score
        assert prev is None or s <= prev + 1e-12
        prev = s
    prev = None
    for lost in range(0, 40):
        s = _score(_metrics(blue_crewed_platforms_lost=lost)).criteria["human_risk_survivability"].score
        assert prev is None or s <= prev + 1e-12
        prev = s


def test_holding_more_objectives_never_lowers_mission():
    objs = ["OBJ_CAMP", "OBJ_PORT", "OBJ_POWER", "OBJ_AIRFIELD", "OBJ_BRIDGE_C", "OBJ_COMMS"]
    prev = None
    for k in range(len(objs) + 1):
        held = set(objs[:k])
        m = _metrics(objective_control={o: (1.0 if o in held else 0.0) for o in objs},
                     objective_final={o: ("blue" if o in held else "red") for o in objs})
        s = _score(m).criteria["mission_accomplishment"].score
        assert prev is None or s >= prev - 1e-12
        prev = s
    # control fraction monotone too
    a = _score(_metrics()).criteria["mission_accomplishment"].score
    m2 = _metrics()
    m2.objective_control = {k: min(1.0, v + 0.1) for k, v in m2.objective_control.items()}
    assert _score(m2).criteria["mission_accomplishment"].score >= a


def test_win_definition():
    assert _score(_metrics()).win
    # lost the port
    assert not _score(_metrics(objective_final={"OBJ_CAMP": "blue", "OBJ_PORT": "red"})).win
    # crossed PL DELTA, never culminated
    assert not _score(_metrics(phase_lines_crossed={"PL_DELTA": 40000.0}, red_culminated_t=None)).win
    # crossed PL DELTA after culminating -> still a win
    assert _score(_metrics(phase_lines_crossed={"PL_DELTA": 60000.0}, red_culminated_t=50000.0)).win
    # culminated after crossing -> no win
    assert not _score(_metrics(phase_lines_crossed={"PL_DELTA": 40000.0}, red_culminated_t=50000.0)).win
    # final controller missing -> inferred from objective_lost_t
    assert not _score(_metrics(objective_final={}, objective_lost_t={"OBJ_CAMP": 1000.0})).win


def test_empty_metrics_neutral_with_notes():
    bd = _score(RunMetrics())
    assert 0.0 <= bd.total <= 100.0
    sp = bd.criteria["speed_responsiveness"]
    assert sp.submetrics["sensor_to_shooter"] == 0.5 and "no engagements" in sp.notes
    assert bd.criteria["resilience"].submetrics["kill_chain_completion"] == 0.5
    assert "force cost unknown" in bd.criteria["resource_efficiency"].notes
    assert bd.win  # nothing happened: Blue still holds everything


def test_scenario_refs_override():
    class Sc:
        pass

    from sim.core.schemas import load_scenario

    sc = load_scenario()
    sc2 = sc.model_copy(update={"scoring_refs": {**sc.scoring_refs, "personnel_cas_ref": 1000.0}})
    m = _metrics(blue_personnel_cas=100)
    a = scoring.score_metrics(m, scenario=sc).criteria["human_risk_survivability"].submetrics["personnel_casualties"]
    b = scoring.score_metrics(m, scenario=sc2).criteria["human_risk_survivability"].submetrics["personnel_casualties"]
    assert b > a


def test_design_level_blend_and_scaling():
    bd = _score(_metrics())
    b2 = scoring.blend_design_level(bd, resilience_ratio=1.0, scalability=0.0)
    r0, r1 = bd.criteria["resilience"].score, b2.criteria["resilience"].score
    assert abs(r1 - (0.5 * r0 + 50.0)) < 1e-9
    assert abs(b2.criteria["force_efficiency_scalability"].score - 0.5 * bd.criteria["force_efficiency_scalability"].score) < 1e-9
    assert abs(b2.total - sum(CYCLE2_WEIGHTS[k] * c.score for k, c in b2.criteria.items())) < 1e-9
    assert scoring.scaling_score(80, 80, 100) == pytest.approx(1.0)
    assert scoring.scaling_score(40, 80, 80) == pytest.approx(0.6 * 0.5)
    assert scoring.scaling_score(None, 80, None) is None
    assert scoring.blend(60.0, None) == 60.0


def test_score_run_flatten_roundtrip():
    res = RunResult(spec=RunSpec(design_id="x", coa_id="frontal_central"), metrics=_metrics(), event_hash="h")
    flat = scoring.flatten_breakdown(scoring.score_run(res))
    assert "total" in flat and "crit_resilience" in flat and "sub_mission_accomplishment__end_state" in flat
    d = scoring.breakdown_to_dict(scoring.score_run(res))
    assert len(d["criteria"]) == 6
    _ = copy.deepcopy(d)
