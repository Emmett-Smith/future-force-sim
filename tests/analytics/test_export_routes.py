"""Exports (ASSUMPTIONS.md, tables, evidence, figures) and the job/export API routers."""

import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sim.analytics import export, figures, sensitivity
from sim.analytics import montecarlo as mc

FAKE = "sim.analytics.fakes:fake_run"


@pytest.fixture()
def populated(tmp_path, monkeypatch):
    monkeypatch.setenv("FFS_RESULTS_DIR", str(tmp_path))
    mc.run_study(["dA", "dB"], "standard", ["baseline", "ew_contested"], 3, study="x", run_fn=FAKE, workers=1,
                 designs={"dA": None, "dB": None})
    sensitivity.run_oat("dA", params=["pk_mult", "pd_mult", "seize_ratio"], runs_per_point=2, workers=1,
                        run_fn=FAKE, designs={"dA": None})
    return tmp_path


def test_assumptions_md(tmp_path, populated):
    out = tmp_path / "A.md"
    out.write_text("old\n<!-- MANUAL START -->\nkeep me\n<!-- MANUAL END -->\n")
    export.generate_assumptions(out)
    txt = out.read_text()
    assert "keep me" in txt and "A-DET-01" in txt and "A-ATT-01" in txt
    assert "swing" in txt and "not yet analysed" in txt  # analysed + unanalysed params
    assert "Model-ensemble variants" in txt and "Scoring model" in txt


def test_tables_evidence_figures(populated):
    paths = export.write_tables()
    assert {p.name for p in paths} == {"designs_summary.csv", "by_variant.csv", "by_coa.csv"}
    md = export.evidence_markdown("dA")
    assert "Mean total score" in md and "Most influential assumptions" in md
    made = figures.make_all()
    names = {m["name"] for m in made}
    assert {"score_distributions", "criteria_radar", "variant_heatmap", "three_run_average", "tornado_dA"} <= names
    for n in names:
        assert (figures.fig_dir() / f"{n}.png").stat().st_size > 1000 and (figures.fig_dir() / f"{n}.svg").exists()


def test_pareto_figure(tmp_path, monkeypatch):
    monkeypatch.setenv("FFS_RESULTS_DIR", str(tmp_path))
    opt = {"points": [{"design_id": f"opt_x_{i:02d}", "robust_score": 50 + i, "mean_score": 55 + i,
                       "cost_usd": 1e8 * (i + 1), "human_risk": 10 - i, "personnel": 100, "on_front": i % 2 == 0}
                      for i in range(1, 6)], "top_designs": ["opt_x_01"]}
    assert figures.pareto_front(opt)["name"] == "pareto_front"


def _client():
    from sim.api import routes_export, routes_jobs

    app = FastAPI()
    app.include_router(routes_jobs.router)
    app.include_router(routes_export.router)
    return TestClient(app)


def test_routes_mc_job_and_exports(populated, monkeypatch):
    from sim.api import routes_jobs

    dd = populated / "optimizer" / "designs"
    dd.mkdir(parents=True)
    (dd / "dA.yaml").write_text("design:\n  id: dA\n  name: Design A\n  elements:\n    - {id: e1, platform: blue_ifv, "
                                "quantity: 10, mission: defend, position: {named: BP_C1}}\n")
    orig = mc.run_study

    def fake_study(*a, **k):
        k["run_fn"] = FAKE
        k["workers"] = 1
        return orig(*a, **k)

    monkeypatch.setattr(mc, "run_study", fake_study)
    c = _client()
    assert c.post("/api/mc", json={"design_ids": ["nope"]}).status_code == 404
    r = c.post("/api/mc", json={"design_ids": ["dA"], "n_runs": 2, "coa_ids": "standard",
                                "variants": ["baseline"], "include_resilience": False})
    assert r.status_code == 200
    jid = r.json()["job_id"]
    with c.websocket_connect(f"/ws/jobs/{jid}") as ws:
        msgs = []
        while True:
            m = ws.receive_json()
            msgs.append(m)
            if m["type"] in ("done", "error"):
                break
    assert msgs[-1]["type"] == "done", msgs[-1]
    assert msgs[-1]["result"]["designs"][0]["design_id"] == "dA"
    j = c.get(f"/api/jobs/{jid}").json()
    assert j["status"] == "done" and j["done"] == j["total"] == 2
    assert any(x["job_id"] == jid for x in c.get("/api/jobs").json())
    assert c.get("/api/mc/latest").status_code == 200
    assert c.get("/api/sensitivity/latest").json()["design_id"] == "dA"
    assert c.get("/api/optimize/latest").status_code == 404
    assert c.get("/api/jobs/zzz").status_code == 404
    # exports
    figs = c.post("/api/export/figures").json()
    assert figs and c.get(f"/api/export/figures/{figs[0]['name']}.svg").status_code == 200
    assert c.get("/api/export/figures/..%2F..%2Fsecrets").status_code == 404
    assert c.get("/api/export/tables/by_variant.csv").status_code == 200
    ev = c.get("/api/export/dA/evidence.md")
    assert ev.status_code == 200 and ev.text.startswith("# Evidence summary")
    routes_jobs.MANAGER.jobs.clear()


def test_job_manager_cancel():
    from sim.api.routes_jobs import JobManager

    m = JobManager()

    def target(job):
        for i in range(200):
            if job.cancel.is_set():
                return {"stopped_at": i}
            job.progress(i, 200)
            time.sleep(0.01)
        return {}

    j = m.submit("mc", target)
    time.sleep(0.05)
    j.cancel.set()
    j.thread.join(5)
    assert j.status == "cancelled" and j.result["stopped_at"] < 200

    def boom(job):
        raise RuntimeError("x")

    j2 = m.submit("mc", boom)
    j2.thread.join(5)
    assert j2.status == "error" and "RuntimeError" in j2.message
