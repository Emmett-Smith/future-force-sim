"""Map georeferencing overlays: upload a scenario map image + control points, store the fitted transform.

A team member clicks >= 3 control points on an image (pixel coords: origin top-left, y down) and the
matching scenario points (local metres: x east, y north, origin SW). We fit

    affine      x = a*px + b*py + c,  y = d*px + e*py + f        (exact for 3 points, least squares for more)
    projective  x = (h0*px + h1*py + h2) / (h6*px + h7*py + 1)   (and y likewise; needs >= 4 points)

and report the RMS residual in metres. The web map places the image with a MapLibre image source using
the four transformed image corners (an affine maps the image rectangle to a parallelogram).

Storage: ``data/overlays/<id>.<png|jpg>`` plus ``data/overlays/<id>.json`` (metadata + fit). No sim logic
depends on these files; they are planning aids only.

Multipart is parsed by hand (python-multipart is not a project dependency).
"""

from __future__ import annotations

import io
import json
import re
import time
import uuid
from typing import Any

import numpy as np
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from sim.core.schemas import DATA_DIR

router = APIRouter()

OVERLAY_DIR = DATA_DIR / "overlays"
MAX_BYTES = 40 * 1024 * 1024
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,80}$")
_MEDIA = {"png": "image/png", "jpg": "image/jpeg"}


# ----------------------------------------------------------------------------------------- fitting
def _collinear(pts: np.ndarray) -> bool:
    """True if points (n x 2) lie (nearly) on one line: smallest/largest singular value of the centred set."""
    c = pts - pts.mean(axis=0)
    s = np.linalg.svd(c, compute_uv=False)
    return bool(s[0] <= 1e-9 or s[-1] / s[0] < 1e-3)


def fit_transform(cps: list[dict[str, float]], method: str = "affine") -> dict[str, Any]:
    """Fit pixel -> local-metre transform. Raises ValueError with a plain-English message."""
    if method not in ("affine", "projective"):
        raise ValueError(f"unknown method {method!r} (use 'affine' or 'projective')")
    need = 4 if method == "projective" else 3
    if len(cps) < need:
        raise ValueError(f"{method} fit needs at least {need} control points; got {len(cps)}")
    try:
        P = np.array([[float(c["px"]), float(c["py"])] for c in cps])
        X = np.array([[float(c["x"]), float(c["y"])] for c in cps])
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError("each control point needs numeric px, py, x, y") from e
    if not (np.all(np.isfinite(P)) and np.all(np.isfinite(X))):
        raise ValueError("control points contain non-finite numbers")
    if _collinear(P):
        raise ValueError("image control points are (nearly) in a straight line; spread them out")
    if _collinear(X):
        raise ValueError("map control points are (nearly) in a straight line; spread them out")
    n = len(cps)
    if method == "affine":
        A = np.column_stack([P, np.ones(n)])
        cx, *_ = np.linalg.lstsq(A, X[:, 0], rcond=None)
        cy, *_ = np.linalg.lstsq(A, X[:, 1], rcond=None)
        coeffs = [float(v) for v in (*cx, *cy)]  # a b c d e f
    else:
        rows, rhs = [], []
        for (px, py), (x, y) in zip(P, X, strict=True):
            rows.append([px, py, 1, 0, 0, 0, -px * x, -py * x])
            rhs.append(x)
            rows.append([0, 0, 0, px, py, 1, -px * y, -py * y])
            rhs.append(y)
        h, *_ = np.linalg.lstsq(np.array(rows), np.array(rhs), rcond=None)
        coeffs = [float(v) for v in h]
    pred = np.array([apply_transform(method, coeffs, px, py) for px, py in P])
    res = np.hypot(*(pred - X).T)
    return {"method": method, "coeffs": coeffs, "residuals_m": [float(r) for r in res],
            "rms_m": float(np.sqrt(np.mean(res**2))), "max_residual_m": float(res.max())}


def apply_transform(method: str, c: list[float], px: float, py: float) -> tuple[float, float]:
    if method == "affine":
        return c[0] * px + c[1] * py + c[2], c[3] * px + c[4] * py + c[5]
    w = c[6] * px + c[7] * py + 1.0
    return (c[0] * px + c[1] * py + c[2]) / w, (c[3] * px + c[4] * py + c[5]) / w


def _warnings(fit: dict[str, Any], corners: list[list[float]]) -> list[str]:
    out = []
    diag = max(np.hypot(corners[0][0] - corners[2][0], corners[0][1] - corners[2][1]), 1.0)
    if len(fit["residuals_m"]) > (4 if fit["method"] == "projective" else 3):
        if fit["rms_m"] > max(50.0, 0.005 * diag):
            out.append(f"RMS residual {fit['rms_m']:.0f} m is large for a {diag / 1000:.1f} km image; "
                       "a control point is probably mis-clicked or paired with the wrong map point")
    else:
        out.append("exactly determined fit: residual is 0 by construction; add more points to check accuracy")
    if fit["method"] == "affine":
        a, b, _, d, e, _ = fit["coeffs"]
        if a * e - b * d > 0:  # pixel y points down, map y points north -> a correct fit has det < 0
            out.append("the fitted image is mirrored; check that each image point is paired with the right map point")
    return out


# ----------------------------------------------------------------------------------------- storage
def _image_info(data: bytes) -> tuple[str, int, int]:
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(data)) as im:
            fmt, (w, h) = (im.format or "").upper(), im.size
    except (UnidentifiedImageError, OSError) as e:
        raise HTTPException(422, "file is not a readable PNG or JPEG image") from e
    if fmt not in ("PNG", "JPEG"):
        raise HTTPException(422, f"image must be PNG or JPEG (got {fmt or 'unknown'})")
    return ("png" if fmt == "PNG" else "jpg"), w, h


def _parse_multipart(body: bytes, content_type: str) -> dict[str, tuple[bytes, str | None]]:
    """Minimal multipart/form-data parser -> {field: (bytes, filename)}."""
    m = re.search(r'boundary="?([^";]+)"?', content_type or "")
    if "multipart/form-data" not in (content_type or "") or not m:
        raise HTTPException(415, "expected multipart/form-data with fields 'file' and 'meta'")
    delim = b"--" + m.group(1).encode()
    out: dict[str, tuple[bytes, str | None]] = {}
    for part in body.split(delim)[1:]:
        if part.startswith(b"--"):
            break
        part = part[2:] if part.startswith(b"\r\n") else part
        head, sep, content = part.partition(b"\r\n\r\n")
        if not sep:
            continue
        if content.endswith(b"\r\n"):
            content = content[:-2]
        h = head.decode("utf-8", "replace")
        nm = re.search(r'name="([^"]*)"', h)
        fn = re.search(r'filename="([^"]*)"', h)
        if nm:
            out[nm.group(1)] = (content, fn.group(1) if fn else None)
    return out


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:40] or "overlay"


def _meta_path(oid: str):
    if not _ID_RE.match(oid):
        raise HTTPException(404, f"overlay {oid!r} not found")
    p = OVERLAY_DIR / f"{oid}.json"
    if not p.exists():
        raise HTTPException(404, f"overlay {oid!r} not found")
    return p


@router.get("/api/georef/overlays")
def list_overlays() -> list[dict[str, Any]]:
    if not OVERLAY_DIR.exists():
        return []
    out = []
    for p in sorted(OVERLAY_DIR.glob("*.json")):
        try:
            out.append(json.loads(p.read_text()))
        except (OSError, json.JSONDecodeError):
            continue
    return sorted(out, key=lambda o: o.get("created", 0))


@router.post("/api/georef/fit")
async def fit_only(request: Request) -> dict[str, Any]:
    """Dry-run fit (JSON body: {control_points, method, image_width, image_height}) for previews."""
    body = await request.json()
    try:
        fit = fit_transform(body.get("control_points", []), body.get("method", "affine"))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    w, h = float(body.get("image_width", 0)), float(body.get("image_height", 0))
    corners = [list(apply_transform(fit["method"], fit["coeffs"], px, py)) for px, py in
               ((0, 0), (w, 0), (w, h), (0, h))]
    return {**fit, "corners_xy": corners, "warnings": _warnings(fit, corners)}


@router.post("/api/georef/overlays")
async def create_overlay(request: Request) -> dict[str, Any]:
    body = await request.body()
    if len(body) > MAX_BYTES:
        raise HTTPException(413, f"upload too large (max {MAX_BYTES // 1024 // 1024} MB)")
    fields = _parse_multipart(body, request.headers.get("content-type", ""))
    if "file" not in fields or not fields["file"][0]:
        raise HTTPException(422, "missing image field 'file'")
    if "meta" not in fields:
        raise HTTPException(422, "missing JSON field 'meta'")
    try:
        meta = json.loads(fields["meta"][0].decode("utf-8"))
        assert isinstance(meta, dict)
    except (ValueError, AssertionError) as e:
        raise HTTPException(422, "field 'meta' must be a JSON object") from e
    data, filename = fields["file"]
    ext, w, h = _image_info(data)
    cps = meta.get("control_points", [])
    try:
        fit = fit_transform(cps, meta.get("method", "affine"))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    corners = [list(apply_transform(fit["method"], fit["coeffs"], px, py)) for px, py in
               ((0, 0), (w, 0), (w, h), (0, h))]
    name = str(meta.get("name") or filename or "overlay")[:120]
    oid = f"{_slug(name)}_{uuid.uuid4().hex[:8]}"
    rec = {
        "id": oid, "name": name, "filename": filename, "image_ext": ext, "image_width": w, "image_height": h,
        "image_url": f"/api/georef/overlays/{oid}/image", "created": time.time(),
        "control_points": [{k: float(c[k]) for k in ("px", "py", "x", "y")} | (
            {"label": str(c["label"])[:60]} if c.get("label") else {}) for c in cps],
        **fit, "corners_xy": corners, "warnings": _warnings(fit, corners),
        "opacity": float(min(1.0, max(0.0, float(meta.get("opacity", 0.6))))),
        "note": "pixel coords: origin top-left, y down; corners_xy: TL, TR, BR, BL in scenario local metres",
    }
    OVERLAY_DIR.mkdir(parents=True, exist_ok=True)
    (OVERLAY_DIR / f"{oid}.{ext}").write_bytes(data)
    (OVERLAY_DIR / f"{oid}.json").write_text(json.dumps(rec, indent=2))
    return rec


@router.get("/api/georef/overlays/{oid}/image")
def overlay_image(oid: str) -> FileResponse:
    rec = json.loads(_meta_path(oid).read_text())
    ext = rec.get("image_ext", "png")
    p = OVERLAY_DIR / f"{oid}.{ext}"
    if not p.exists():
        raise HTTPException(404, f"image for overlay {oid!r} is missing")
    return FileResponse(p, media_type=_MEDIA.get(ext, "application/octet-stream"),
                        headers={"Cache-Control": "public, max-age=86400"})


@router.delete("/api/georef/overlays/{oid}")
def delete_overlay(oid: str) -> dict[str, Any]:
    p = _meta_path(oid)
    for f in OVERLAY_DIR.glob(f"{oid}.*"):
        f.unlink(missing_ok=True)
    p.unlink(missing_ok=True)
    return {"deleted": oid}
