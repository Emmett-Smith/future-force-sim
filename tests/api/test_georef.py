"""Georeference overlay API: affine / least-squares fit, upload, list, image, delete."""

import io
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from sim.api import routes_georef
from sim.api.app import create_app

W, H = 200, 100
# ground truth: 50 m/pixel, image top-left at (1000, 9000), north-up
TRUE = lambda px, py: (1000 + 50 * px, 9000 - 50 * py)  # noqa: E731


def _cp(px, py, dx=0.0, dy=0.0):
    x, y = TRUE(px, py)
    return {"px": px, "py": py, "x": x + dx, "y": y + dy}


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (W, H), (40, 80, 120)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(routes_georef, "OVERLAY_DIR", tmp_path / "overlays")
    app = create_app()
    assert "sim.api.routes_georef" in app.state.optional_routers
    return TestClient(app)


def test_affine_exact_three_points():
    fit = routes_georef.fit_transform([_cp(0, 0), _cp(200, 0), _cp(0, 100)])
    assert np.allclose(fit["coeffs"], [50, 0, 1000, 0, -50, 9000], atol=1e-6)
    assert fit["rms_m"] < 1e-6


def test_least_squares_rms_matches_noise():
    noise = [(10, 0), (-10, 0), (0, 10), (0, -10), (0, 0)]
    pts = [(0, 0), (200, 0), (200, 100), (0, 100), (100, 50)]
    fit = routes_georef.fit_transform([_cp(px, py, dx, dy) for (px, py), (dx, dy) in zip(pts, noise)])
    assert 0 < fit["rms_m"] < 10
    assert len(fit["residuals_m"]) == 5


def test_projective_recovers_affine_truth():
    pts = [(0, 0), (200, 0), (200, 100), (0, 100), (60, 30)]
    fit = routes_georef.fit_transform([_cp(*p) for p in pts], "projective")
    assert fit["rms_m"] < 1e-4
    assert routes_georef.apply_transform("projective", fit["coeffs"], 100, 50) == pytest.approx(TRUE(100, 50))


@pytest.mark.parametrize("cps,msg", [
    ([_cp(0, 0), _cp(10, 10)], "at least 3"),
    ([_cp(0, 0), _cp(10, 10), _cp(20, 20)], "straight line"),
])
def test_validation_errors(cps, msg):
    with pytest.raises(ValueError, match=msg):
        routes_georef.fit_transform(cps)


def test_invariant_fit_is_equivariant_to_map_translation():
    pts = [(0, 0), (200, 0), (200, 100), (0, 100), (30, 70)]
    rng = np.random.default_rng(1)
    cps = [_cp(px, py, *rng.normal(0, 20, 2)) for px, py in pts]
    a = routes_georef.fit_transform(cps)
    b = routes_georef.fit_transform([{**c, "x": c["x"] + 500, "y": c["y"] - 300} for c in cps])
    assert b["rms_m"] == pytest.approx(a["rms_m"], abs=1e-6)
    assert b["coeffs"][2] == pytest.approx(a["coeffs"][2] + 500)
    assert b["coeffs"][5] == pytest.approx(a["coeffs"][5] - 300)


def test_upload_list_image_delete(client):
    assert client.get("/api/georef/overlays").json() == []
    meta = {"name": "Package map p-10", "method": "affine",
            "control_points": [_cp(0, 0), _cp(200, 0), _cp(200, 100), _cp(0, 100)]}
    r = client.post("/api/georef/overlays", files={"file": ("p.png", _png(), "image/png")},
                    data={"meta": json.dumps(meta)})
    assert r.status_code == 200, r.text
    rec = r.json()
    assert rec["image_width"] == W and rec["image_height"] == H and rec["rms_m"] < 1e-6
    assert np.allclose(rec["corners_xy"], [[1000, 9000], [11000, 9000], [11000, 4000], [1000, 4000]])
    assert not any("mirrored" in w for w in rec["warnings"])
    assert [o["id"] for o in client.get("/api/georef/overlays").json()] == [rec["id"]]
    img = client.get(rec["image_url"])
    assert img.status_code == 200 and img.content == _png()
    assert client.delete(f"/api/georef/overlays/{rec['id']}").status_code == 200
    assert client.get("/api/georef/overlays").json() == []
    assert client.get(rec["image_url"]).status_code == 404


def test_upload_rejects_bad_input(client):
    two = {"control_points": [_cp(0, 0), _cp(10, 10)]}
    r = client.post("/api/georef/overlays", files={"file": ("p.png", _png(), "image/png")},
                    data={"meta": json.dumps(two)})
    assert r.status_code == 422 and "at least 3" in r.json()["detail"]
    ok = {"control_points": [_cp(0, 0), _cp(200, 0), _cp(0, 100)]}
    r = client.post("/api/georef/overlays", files={"file": ("p.png", b"not an image", "image/png")},
                    data={"meta": json.dumps(ok)})
    assert r.status_code == 422 and "PNG or JPEG" in r.json()["detail"]
    assert client.delete("/api/georef/overlays/../../etc").status_code == 404
    assert client.get("/api/georef/overlays/nope/image").status_code == 404
