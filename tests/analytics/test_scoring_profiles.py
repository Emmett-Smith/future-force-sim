"""Scoring profiles: eval_framework_2026 (four victory conditions) and study re-scoring."""

import pytest

from sim.analytics import rescore, scoring
from sim.analytics.fakes import fake_run
from sim.core.contracts import CYCLE2_WEIGHTS, RunMetrics, RunSpec

P = scoring.EVAL_2026
CONDITIONS = ("retain_key_terrain", "defeat_red_offensive", "preserve_combat_power", "preserve_infrastructure")


def _m(**kw):
    base = dict(
        duration_s=36 * 3600.0,
        objective_control={"OBJ_CAMP": 0.9, "OBJ_PORT": 0.9, "OBJ_POWER": 0.8, "OBJ_AIRFIELD": 0.7,
                           "OBJ_BRIDGE_C": 0.5, "OBJ_COMMS": 0.6},
        objective_final={"OBJ_CAMP": "blue", "OBJ_PORT": "blue", "OBJ_POWER": "blue"},
        red_penetration_frac=0.4,
        phase_lines_crossed={"PL_ALPHA": 20000.0},
        red_culminated_t=50000.0,
        loc_open_frac=0.8,
        port_throughput_frac=0.7,
        blue_personnel_cas=40,
        blue_personnel_exposed=500,
        blue_crewed_platforms_lost=3,
        blue_uncrewed_platforms_lost=12,
        blue_combat_power_final_frac=0.6,
        red_combat_power_final_frac=0.7,
        blue_force_cost_usd=8e8,
        sensor_to_shooter_s=[100.0],
        time_to_defense_s=9000.0,
        decision_latency_s=[400.0],
        comms_uptime_frac=0.9,
        kill_chain_attempts=20,
        kill_chain_completions=12,
    )
    base.update(kw)
    return RunMetrics(**base)


def _subs(m, profile=P):
    return scoring.score_metrics(m, profile=profile).criteria["mission_accomplishment"].submetrics


def test_profile_weights_sum_to_one_and_cycle2_unchanged():
    cfg = scoring.load_config(profile=P)
    assert cfg["active_profile"] == P
    mw = cfg["criteria"]["mission_accomplishment"]["submetrics"]
    assert set(mw) == set(CONDITIONS)
    assert all(abs(w - 0.25) < 1e-12 for w in mw.values())
    for k, c in cfg["criteria"].items():
        assert abs(sum(c["submetrics"].values()) - 1.0) < 1e-9, k
    for k, c in cfg["components"].items():
        assert abs(sum(c.values()) - 1.0) < 1e-9, k
    bd = scoring.score_metrics(_m(), profile=P)
    assert {k: c.weight for k, c in bd.criteria.items()} == CYCLE2_WEIGHTS
    assert abs(bd.total - sum(CYCLE2_WEIGHTS[k] * c.score for k, c in bd.criteria.items())) < 1e-9
    assert set(bd.criteria["mission_accomplishment"].submetrics) == set(CONDITIONS)


def test_default_profile_unchanged_and_independent():
    m = _m()
    a = scoring.score_metrics(m)
    b = scoring.score_metrics(m, profile="default")
    c = scoring.score_metrics(m, config=scoring.load_config(profile=P), profile="default")
    assert a.total == b.total == c.total
    assert "objective_control" in a.criteria["mission_accomplishment"].submetrics
    assert "personnel_exposure" not in a.criteria["human_risk_survivability"].submetrics
    # default config must not be mutated by loading a profile
    assert "active_profile" not in scoring.load_config()


def test_unknown_profile_rejected():
    with pytest.raises(ValueError):
        scoring.load_config(profile="nope")


def test_bad_component_weights_rejected():
    cfg = scoring.load_config(profile=P)
    cfg["components"]["retain_key_terrain"]["end_state"] = 0.9
    with pytest.raises(ValueError):
        scoring.validate_config(cfg)


def test_scenario_field_selects_profile():
    scen = scoring._default_scenario().model_copy(deep=True)
    scen.scoring_profile = P
    bd = scoring.score_metrics(_m(), scenario=scen)
    assert set(bd.criteria["mission_accomplishment"].submetrics) == set(CONDITIONS)
    # the MC worker passes the default config explicitly: the scenario still selects the profile
    bd2 = scoring.score_metrics(_m(), scenario=scen, config=scoring.load_config())
    assert bd2.total == bd.total


def test_retain_key_terrain_direction():
    good = _subs(_m())["retain_key_terrain"]
    lost_port = _subs(_m(objective_final={"OBJ_CAMP": "blue", "OBJ_PORT": "red"},
                         objective_control={"OBJ_CAMP": 0.9, "OBJ_PORT": 0.5}))["retain_key_terrain"]
    less_ctl = _subs(_m(objective_control={"OBJ_CAMP": 0.5, "OBJ_PORT": 0.5}))["retain_key_terrain"]
    assert lost_port < less_ctl < good


def test_defeat_red_offensive_direction():
    base = _subs(_m())["defeat_red_offensive"]
    assert _subs(_m(red_penetration_frac=0.9))["defeat_red_offensive"] < base
    assert _subs(_m(red_combat_power_final_frac=0.3))["defeat_red_offensive"] > base
    crossed = _m(phase_lines_crossed={"PL_DELTA": 30000.0}, red_culminated_t=None)
    assert _subs(crossed)["defeat_red_offensive"] < base
    seized = _m(objective_final={"OBJ_CAMP": "blue", "OBJ_PORT": "blue", "OBJ_POWER": "red"})
    assert _subs(seized)["defeat_red_offensive"] < base


def test_preserve_combat_power_direction_and_anchors():
    vals = [_subs(_m(blue_combat_power_final_frac=f))["preserve_combat_power"] for f in (0.2, 0.4, 0.6, 0.75, 0.95)]
    assert vals[0] == vals[1] == 0.0 and vals[3] == vals[4] == 1.0
    assert all(a <= b for a, b in zip(vals, vals[1:]))
    assert 0.0 < vals[2] < 1.0


def test_preserve_infrastructure_direction_and_civilian_harm():
    base = _subs(_m())["preserve_infrastructure"]
    assert _subs(_m(port_throughput_frac=0.1))["preserve_infrastructure"] < base
    assert _subs(_m(loc_open_frac=0.1))["preserve_infrastructure"] < base
    lost_infra = dict(_m().objective_control, OBJ_POWER=0.0, OBJ_AIRFIELD=0.0)
    assert _subs(_m(objective_control=lost_infra))["preserve_infrastructure"] < base
    harmed = _subs(_m(extra={"civil.harm_index": 1.0}))["preserve_infrastructure"]
    assert harmed == pytest.approx(base * 0.5)
    bd = scoring.score_metrics(_m(), profile=P)
    assert "civilian harm not represented" in bd.criteria["mission_accomplishment"].notes


def test_personnel_exposure_direction():
    def expo(n):
        return scoring.score_metrics(_m(blue_personnel_exposed=n), profile=P).criteria[
            "human_risk_survivability"].submetrics["personnel_exposure"]
    assert expo(0) == 1.0 and expo(1500) == 0.0 and expo(1000) < expo(200)


@pytest.mark.parametrize("seed", range(15))
def test_eval_profile_bounded_and_mission_monotone_in_conditions(seed):
    res = fake_run(RunSpec(design_id=f"d{seed}", coa_id="frontal_central", seed=seed, variant="baseline"))
    bd = scoring.score_run(res, profile=P)
    assert 0.0 <= bd.total <= 100.0
    for c in bd.criteria.values():
        assert 0.0 <= c.score <= 100.0
        assert all(0.0 <= v <= 1.0 for v in c.submetrics.values())
    subs = bd.criteria["mission_accomplishment"].submetrics
    assert bd.criteria["mission_accomplishment"].score == pytest.approx(25.0 * sum(subs[k] for k in CONDITIONS))


def test_row_roundtrip_reproduces_scores():
    from sim.analytics.montecarlo import metrics_row

    for seed in range(5):
        res = fake_run(RunSpec(design_id="x", coa_id="frontal_central", seed=seed, variant="ew_contested"))
        row = {"design_id": "x", "scenario_id": "oland_notional", **metrics_row(res.metrics)}
        m2 = rescore.row_to_metrics(row)
        for prof in ("default", P):
            a = scoring.score_metrics(res.metrics, profile=prof).total
            b = scoring.score_metrics(m2, profile=prof).total
            assert a == pytest.approx(b, abs=1e-9)


def test_rescore_frame_default_matches_stored(tmp_path):
    import pandas as pd

    from sim.analytics.montecarlo import metrics_row

    rows = []
    for seed in range(4):
        res = fake_run(RunSpec(design_id="x", coa_id="frontal_central", seed=seed))
        bd = scoring.score_metrics(res.metrics)
        rows.append({"design_id": "x", "scenario_id": "oland_notional", "tag": "", **metrics_row(res.metrics),
                     **scoring.flatten_breakdown(bd)})
    df = pd.DataFrame(rows)
    out = rescore.rescore_frame(df, "default", designs={"x": None})
    assert (out["total"] - df["total"]).abs().max() < 1e-9
    ev = rescore.rescore_frame(df, P, designs={"x": None})
    assert "sub_mission_accomplishment__retain_key_terrain" in ev
    assert "sub_mission_accomplishment__objective_control" not in ev
