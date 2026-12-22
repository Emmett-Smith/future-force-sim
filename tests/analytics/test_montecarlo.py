"""Monte Carlo runner: plan, resumability, no duplicates, process pool, cancel, stats."""

import threading

import numpy as np
import pandas as pd
import pytest

from sim.analytics import montecarlo as mc
from sim.analytics import results_db, stats
from sim.analytics.fakes import fake_run

FAKE = "sim.analytics.fakes:fake_run"


@pytest.fixture()
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("FFS_RESULTS_DIR", str(tmp_path))
    return tmp_path


def _plan(n=3, resil=True, designs=("dA", "dB")):
    return mc.build_plan(list(designs), ["frontal_central", "southern_flank"], ["baseline", "ew_contested"], n,
                         include_resilience=resil, standard_coa="frontal_central", h_hour_h=6.0)


def test_plan_shape_and_seeds():
    p = _plan(3)
    main = [s for s in p if s.tag == ""]
    assert len(main) == 2 * 2 * 2 * 3
    assert {s.seed for s in p} == {1000, 1001, 1002}
    tags = {s.tag for s in p}
    assert {"resilience:cp_loss", "resilience:isr_loss", "scale:0.75", "scale:1.25"} <= tags
    assert "resilience:ew" not in tags and "resilience:nominal" not in tags  # main grid already has them
    cp = [s for s in p if s.tag == "resilience:cp_loss"][0]
    assert cp.param_overrides == {"excursion_blue_cp_loss_h": 6.0} and not cp.keep_events
    assert len({s.key() for s in p}) == len(p)
    p2 = mc.build_plan(["dA"], ["southern_flank"], ["baseline"], 2, standard_coa="frontal_central", h_hour_h=6.0)
    assert {"resilience:ew", "resilience:nominal"} <= {s.tag for s in p2}


def test_resumable_no_duplicates(root):
    specs = _plan(3)
    designs = {"dA": None, "dB": None}
    # "interrupt": cancel after the first chunk
    ev = threading.Event()
    calls = []

    def prog(done, total):
        calls.append(done)
        if done >= 5:
            ev.set()

    r1 = mc.execute(specs, study="s", designs=designs, run_fn=FAKE, workers=1, chunk_size=5,
                    on_progress=prog, cancel_event=ev, flush_every=3)
    assert r1.cancelled and 0 < r1.n_done < len(specs)
    r2 = mc.execute(specs, study="s", designs=designs, run_fn=FAKE, workers=1)
    assert r2.n_skipped == r1.n_done and r2.n_done == len(specs) - r1.n_done
    r3 = mc.execute(specs, study="s", designs=designs, run_fn=FAKE, workers=1)
    assert r3.n_done == 0 and r3.n_skipped == len(specs)
    df = results_db.load_runs("s")
    assert len(df) == len(specs) and df["run_id"].is_unique
    assert results_db.completed_keys("s") == set(df["run_id"])
    # extending the study only runs the new seeds
    r4 = mc.execute(_plan(4), study="s", designs=designs, run_fn=FAKE, workers=1)
    assert r4.n_done == len(_plan(4)) - len(specs)


def test_failures_recorded_and_retried(root):
    from sim.core.contracts import RunSpec

    specs = [RunSpec(design_id="dA", coa_id="frontal_central", seed=1, tag="fail"),
             RunSpec(design_id="dA", coa_id="frontal_central", seed=2)]
    r = mc.execute(specs, study="f", designs={"dA": None}, run_fn=FAKE, workers=1)
    assert r.n_failed == 1 and r.n_done == 1
    assert (results_db.study_dir("f") / "errors.jsonl").exists()
    r2 = mc.execute(specs, study="f", designs={"dA": None}, run_fn=FAKE, workers=1)
    assert r2.n_failed == 1 and r2.n_skipped == 1  # failed run retried, good run reused


def test_process_pool_matches_serial(root):
    specs = _plan(2, resil=False, designs=("dA",))
    r = mc.execute(specs, study="pool", designs={"dA": None}, run_fn=fake_run, workers=2, chunk_size=2)
    assert r.n_done == len(specs) and r.n_failed == 0
    mc.execute(specs, study="serial", designs={"dA": None}, run_fn=FAKE, workers=1)
    a = results_db.load_runs("pool").sort_values("run_id").reset_index(drop=True)
    b = results_db.load_runs("serial").sort_values("run_id").reset_index(drop=True)
    assert np.allclose(a["total"], b["total"]) and list(a["event_hash"]) == list(b["event_hash"])


def test_design_edit_invalidates_cache(root):
    from sim.core.schemas import ForceDesign

    d1 = ForceDesign.model_validate({"id": "dX", "name": "x", "elements": [
        {"id": "e1", "platform": "blue_ifv", "quantity": 10, "mission": "defend", "position": {"named": "BP_C1"}}]})
    d2 = d1.model_copy(deep=True)
    d2.elements[0].quantity = 12
    specs = _plan(1, resil=False, designs=("dX",))
    mc.execute(specs, study="e", designs={"dX": d1}, run_fn=FAKE, workers=1)
    r = mc.execute(specs, study="e", designs={"dX": d2}, run_fn=FAKE, workers=1)
    assert r.n_skipped == 0 and r.n_done == len(specs)


def test_run_study_summary(root):
    rep, res = mc.run_study(["dA", "dB"], ["frontal_central", "southern_flank"], "all", 4, study="rs",
                            run_fn=FAKE, workers=1, designs={"dA": None, "dB": None})
    assert rep.n_failed == 0 and len(res.designs) == 2
    d = res.designs[0]
    from sim.core.schemas import load_variants

    ens = {k for k, v in load_variants().items() if not v.excursion}  # calibration excursions are not in "all"
    assert d.n == 2 * len(ens) * 4 and set(d.by_variant) == ens
    assert mc.resolve_variants("excursions")[0] == "baseline" and "night_halving" in mc.resolve_variants("excursions")
    assert d.ci95[0] <= d.mean_total <= d.ci95[1]
    assert 0 <= d.p_win <= 1 and d.worst_variant in d.by_variant
    assert d.extras["design_degraded_ratio"] is not None and d.extras["design_scaling_score"] is not None
    assert (root / "mc" / "latest.json").exists() and (root / "mc" / "rs" / "summary.json").exists()
    assert "design" in stats.summary_table(res)


# ---------------------------------------------------------------- stats on synthetic data


def test_ci_and_convergence_synthetic():
    rng = np.random.default_rng(0)
    x = rng.normal(60, 10, 400)
    lo, hi = stats.ci95_t(x)
    assert lo < 60 < hi and hi - lo < 3
    conv, dev = stats.convergence(x)
    assert conv and dev < 1
    assert not stats.convergence(x[:5])[0]
    assert not stats.convergence(np.r_[np.zeros(30), np.full(30, 100.0)])[0]
    h = stats.histogram(x)
    assert sum(h["counts"]) == 400 and len(h["bins"]) == 21


def test_three_run_average_variance_shrinks():
    rng = np.random.default_rng(1)
    g = rng.normal(50, 12, 500)
    d = stats.three_run_average_dist([g], n_boot=6000, seed=2)
    assert abs(d["mean"] - g.mean()) < 1
    assert abs(d["std"] - g.std() / np.sqrt(3)) < 1.0
    assert d["p10"] < d["p50"] < d["p90"]


def _synthetic_df():
    rows = []
    for v, off in (("baseline", 0), ("ew_contested", -20)):
        for seed in range(10):
            for tag, scale, mission in (("", 1.0, 80 + off), ("scale:0.75", 0.75, 60), ("scale:1.25", 1.25, 90),
                                        ("resilience:cp_loss", 1.0, 40)):
                if v != "baseline" and tag:
                    continue
                po = '{"excursion_blue_cp_loss_h": 6.0}' if tag == "resilience:cp_loss" else "{}"
                rows.append(dict(design_id="d", coa_id="frontal_central", variant=v, seed=seed, tag=tag,
                                 force_scale=scale, param_overrides=po, total=mission * 0.8,
                                 win=(off == 0), crit_mission_accomplishment=float(mission),
                                 crit_human_risk_survivability=70.0, crit_resource_efficiency=50.0,
                                 crit_speed_responsiveness=60.0, crit_resilience=80.0,
                                 crit_force_efficiency_scalability=40.0, blue_force_cost_usd=1e9))
    return pd.DataFrame(rows)


def test_design_level_resilience_scalability_synthetic():
    df = _synthetic_df()
    r, det = stats.design_resilience(df, "frontal_central")
    assert det["ew_ratio"] == pytest.approx(60 / 80) and det["c2_node_loss_ratio"] == pytest.approx(0.5)
    assert r == pytest.approx((0.75 + 0.5) / 2)
    s, sdet = stats.design_scalability(df, "frontal_central")
    assert s == pytest.approx(0.6 * (60 / 80) + 0.4 * ((90 - 80) / 20))
    ds = stats.design_stats(df, "d", standard_coa="frontal_central")
    assert ds.worst_variant == "ew_contested" and not ds.robust and ds.p_win == 0.5
    assert ds.criteria_mean["resilience"] == pytest.approx(0.5 * 80 + 50 * r)
    assert ds.n == 20
