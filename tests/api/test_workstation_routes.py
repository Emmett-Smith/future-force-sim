"""Workstation helper routes (sim/api/routes_workstation.py): scenario list/switch, provenance, params,
MC study listing, adaptive Red listing, expert run validation."""

import json

import pytest
from fastapi.testclient import TestClient

from sim.api.app import create_app
from sim.core.schemas import ModelParams


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("FF_SCENARIO", "notional")  # restored (unset) after the test
    monkeypatch.setenv("FFS_RESULTS_DIR", str(tmp_path))
    (tmp_path / "mc" / "s1").mkdir(parents=True)
    (tmp_path / "mc" / "s1" / "summary.json").write_text(json.dumps(
        {"job_id": "j", "created": "2026-01-01", "designs": [{"design_id": "d1"}], "n_runs_total": 3,
         "variants": ["baseline"], "coas": ["c"]}))
    (tmp_path / "mc" / "broken").mkdir()
    (tmp_path / "mc" / "broken" / "summary.json").write_text("{not json")
    (tmp_path / "adaptive").mkdir()
    (tmp_path / "adaptive" / "d1.json").write_text(json.dumps(
        {"design": "d1", "standard_score": 70, "worst_score": 50, "worst_coa": {"id": "a"}, "history": []}))
    yield TestClient(create_app())


def test_list_and_switch_scenarios(client, monkeypatch):
    rows = client.get("/api/scenarios").json()
    ids = {r["id"] for r in rows}
    assert {"oland_notional", "oland_official"} <= ids
    assert not any(i.startswith("red_") for i in ids)
    assert [r["id"] for r in rows if r["active"]] == ["oland_notional"]
    r = client.post("/api/scenarios/active", json={"id": "oland_official"})
    assert r.status_code == 200
    assert "official" in client.get("/api/scenario").json()["name"].lower()
    assert [r["id"] for r in client.get("/api/scenarios").json() if r["active"]] == ["oland_official"]
    prov = client.get("/api/scenario/provenance").json()
    assert prov["items"] and all(i["kind"] in ("source", "assumption", "notional") for i in prov["items"])
    assert any(i["kind"] == "source" and (i["note"] or "").startswith("p.") for i in prov["items"])
    # path traversal / unknown ids are rejected and do not change the active scenario
    assert client.post("/api/scenarios/active", json={"id": "../etc/passwd"}).status_code == 404
    assert client.post("/api/scenarios/active", json={"id": "nope"}).status_code == 404
    assert [r["id"] for r in client.get("/api/scenarios").json() if r["active"]] == ["oland_official"]


def test_params_table_matches_model_params(client):
    rows = client.get("/api/params").json()
    assert len(rows) == len(ModelParams.assumption_table())
    for r in rows:
        lo, hi = r["bounds"]
        assert lo <= r["default"] <= hi, r["param"]  # invariant: defaults inside their bounds
        assert r["assumption"].startswith("A-")
        assert r["notional"] == (r["source"] is None)


def test_studies_and_adaptive(client):
    studies = client.get("/api/mc/studies").json()
    assert [s["study"] for s in studies] == ["s1"]  # broken summary skipped
    assert client.get("/api/mc/studies/s1").json()["study"] == "s1"
    assert client.get("/api/mc/studies/a..b%2Fc").status_code == 404
    assert client.get("/api/mc/studies/missing").status_code == 404
    ad = client.get("/api/adaptive").json()
    assert ad[0]["design"] == "d1" and ad[0]["worst_score"] == 50


def test_expert_run_rejects_bad_overrides(client):
    r = client.post("/api/runs/expert", json={"design_id": "baseline_balanced", "param_overrides": {"nope": 1}})
    assert r.status_code == 422
    r = client.post("/api/runs/expert", json={"param_overrides": {"pd_mult": 1.1}})
    assert r.status_code == 422  # no design
