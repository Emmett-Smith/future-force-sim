"""Read-only UI helper routes: saved sensitivity results (sim/api/routes_ux.py)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    sd = tmp_path / "sensitivity"
    sd.mkdir()
    for name, method in (("d1_oat", "oat"), ("d1_sobol", "sobol"), ("latest", "oat")):
        (sd / f"{name}.json").write_text(json.dumps({"design_id": "d1", "method": method, "baseline_score": 70.0,
                                                    "params": [{"name": "pd_mult"}]}))
    (sd / "broken.json").write_text("{not json")
    (sd / "other.json").write_text(json.dumps({"no": "params"}))
    monkeypatch.setenv("FFS_RESULTS_DIR", str(tmp_path))
    from sim.api.app import create_app

    return TestClient(create_app())


def test_list_saved_sensitivity_skips_latest_and_invalid(client) -> None:
    rows = client.get("/api/sensitivity/saved").json()
    assert sorted(r["name"] for r in rows) == ["d1_oat", "d1_sobol"]
    assert {r["method"] for r in rows} == {"oat", "sobol"}
    assert all(r["n_params"] == 1 for r in rows)


def test_get_saved_sensitivity_and_path_safety(client) -> None:
    assert client.get("/api/sensitivity/saved/d1_sobol").json()["method"] == "sobol"
    for bad in ("latest", "missing", "..%2Fsecret", "broken"):
        assert client.get(f"/api/sensitivity/saved/{bad}").status_code == 404


def test_routes_are_read_only(client) -> None:
    """Invariant: no write verbs on the helper routes. 405, or 404 when the prebuilt frontend is served from the
    same app (D-047): its catch-all answers unknown method + path pairs."""
    assert client.post("/api/sensitivity/saved/d1_oat").status_code in (404, 405)
    assert client.delete("/api/sensitivity/saved/d1_oat").status_code in (404, 405)
