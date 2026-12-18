"""Base API (scenario / designs / runs + WS) with a fake engine (sim-core terrain/API agent)."""

import time

import pytest
from fastapi.testclient import TestClient

from sim.api import routes_runs
from sim.api.app import create_app
from sim.core.contracts import Event, EventType, RunMetrics, RunResult, Side

INLINE = {"id": "api_test", "name": "API test", "elements": []}


def _fake_run(spec, design=None, on_frame=None):
    frames = []
    for k in range(3):
        f = {"t": k * 600.0, "entities": [{"id": "b1", "unit_id": "U", "name": "Blue 1", "side": "blue",
                                           "platform": "p", "domain": "land", "category": "maneuver",
                                           "mobility_class": "tracked", "crewed": True, "x": 1.0 * k, "y": 2.0,
                                           "z": 0.0, "heading": 0.0, "count": 1, "initial": 1, "status": "active"}],
             "objectives": {"OBJ_CAMP": "blue"}}
        frames.append(f)
        if on_frame:
            on_frame(f)
    ev = [Event(t=0, type=EventType.SCENARIO_START, seq=0, data={"scenario": "s", "design": spec.design_id,
                "coa": spec.coa_id, "variant": spec.variant, "seed": spec.seed, "fidelity": spec.fidelity.value}),
          Event(t=700, type=EventType.PHASE_LINE_CROSSED, side=Side.RED, actor="r1", seq=1,
                data={"phase_line": "PL_ALPHA"}),
          Event(t=900, type=EventType.DESTROYED, side=Side.RED, actor="r1", target="b1", seq=2,
                data={"killed": 1, "personnel_lost": 3, "cause": "direct_fire"}),
          Event(t=1200, type=EventType.SCENARIO_END, seq=3, data={"reason": "time"})]
    return RunResult(spec=spec, metrics=RunMetrics(duration_s=1200.0, red_max_penetration_m=6000.0),
                     event_hash="abc", events=ev, frames=frames)


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(routes_runs, "_engine_run", _fake_run)
    monkeypatch.setattr(routes_runs, "RUNS_DIR", tmp_path / "runs")
    return TestClient(create_app())


def test_scenario_catalog_static(client):
    assert client.get("/api/health").json()["status"] == "ok"
    s = client.get("/api/scenario").json()
    (w, so), (e, n) = s["bounds_lonlat"]
    assert w == 20.0 and so == 56.9 and e > w and n > so
    assert s["terrain_image_corners"] == [[w, n], [e, n], [e, so], [w, so]]
    r = client.get("/api/scenario/terrain.png")
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG" and "ETag" in r.headers
    assert client.get("/api/scenario/terrain.png", headers={"If-None-Match": r.headers["ETag"]}).status_code == 304
    for p in client.get("/api/catalog").json():
        assert 0.0 <= p["notional_fraction"] <= 1.0
    assert client.get("/api/red/coas").json() and client.get("/api/variants").json()
    assert client.get("/api/red/oob").json()["units"]


def test_designs_validate_save(client, monkeypatch, tmp_path):
    from sim.api import routes_designs

    assert isinstance(client.get("/api/designs").json(), list)
    v = client.post("/api/designs/validate", json=INLINE).json()
    assert v["valid"] and v["summary"]["n_elements"] == 0
    bad = client.post("/api/designs/validate", json={"id": "x"}).json()
    assert not bad["valid"] and bad["errors"]
    assert client.get("/api/designs/does_not_exist").status_code == 404
    monkeypatch.setattr(routes_designs, "DESIGN_DIR", tmp_path)
    r = client.post("/api/designs", json=INLINE)
    assert r.status_code == 200 and r.json()["id"] == "user_api_test"
    assert (tmp_path / "user_api_test.yaml").exists()
    assert client.post("/api/designs", json={**INLINE, "id": "../evil"}).status_code == 422


def test_run_ws_and_aar(client):
    r = client.post("/api/runs", json={"design": INLINE, "coa_id": "frontal_central", "seed": 3})
    assert r.status_code == 200
    run_id = r.json()["run_id"]
    with client.websocket_connect(f"/ws/runs/{run_id}") as ws:
        msgs = []
        while True:
            m = ws.receive_json()
            msgs.append(m)
            if m["type"] in ("done", "error"):
                break
    types = [m["type"] for m in msgs]
    assert types[0] == "meta" and types.count("frame") == 3 and types[-1] == "done", types
    for _ in range(50):
        if client.get(f"/api/runs/{run_id}").json()["status"] == "done":
            break
        time.sleep(0.05)
    out = client.get(f"/api/runs/{run_id}").json()
    assert out["n_frames"] == 3 and out["n_events"] == 4 and out["metrics"]["duration_s"] == 1200.0
    assert len(client.get(f"/api/runs/{run_id}/frames").json()) == 3
    ev = client.get(f"/api/runs/{run_id}/events", params={"type": "Destroyed"}).json()
    assert len(ev) == 1 and ev[0]["target"] == "b1"
    assert len(client.get(f"/api/runs/{run_id}/events", params={"limit": 2, "offset": 1}).json()) == 2
    aar = client.get(f"/api/runs/{run_id}/aar").json()
    assert aar["losses"]["blue"]["platforms"] == 1 and "PL_ALPHA" in aar["markdown"]
    assert any("destroyed" in k["title"] for k in aar["key_moments"])
    # late joiner gets the replay; evicted runs are served from disk
    with client.websocket_connect(f"/ws/runs/{run_id}") as ws:
        got = [ws.receive_json()["type"] for _ in range(5)]
    assert got == ["meta", "frame", "frame", "frame", "done"]
    routes_runs._REG.pop(run_id)
    assert client.get(f"/api/runs/{run_id}").json()["n_frames"] == 3
    assert client.get(f"/api/runs/{run_id}/aar").status_code == 200


def test_run_errors(client, monkeypatch):
    assert client.post("/api/runs", json={"design": INLINE, "coa_id": "nope"}).status_code == 422
    assert client.post("/api/runs", json={"design_id": "missing_design"}).status_code == 404
    assert client.get("/api/runs/nonexistent").status_code == 404

    def boom(spec, design=None, on_frame=None):
        raise RuntimeError("engine exploded")

    monkeypatch.setattr(routes_runs, "_engine_run", boom)
    run_id = client.post("/api/runs", json={"design": INLINE}).json()["run_id"]
    with client.websocket_connect(f"/ws/runs/{run_id}") as ws:
        assert ws.receive_json()["type"] == "meta"
        m = ws.receive_json()
    assert m["type"] == "error" and "exploded" in m["data"]["message"]
