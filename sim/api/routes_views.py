"""Read-only endpoints for the multi-view workspace (globe, side profile, Space & EW panel).

Nothing here changes simulation state; both routes are pure functions of files on disk.

``GET /api/views/constellations``
    Loads ``data/space/constellations.yaml`` (NOTIONAL orbit patterns) and expands each pattern into
    per-satellite SGP4 mean elements in CCSDS OMM field names, so the browser can propagate them with
    satellite.js. Expansion (plain language):

    * circular orbit of altitude h: semi-major axis a = R_e + h, mean motion n = sqrt(mu / a^3)
      (converted to revolutions per day); eccentricity 0, argument of perigee 0;
    * Walker pattern with P planes of S satellites and phasing F: plane p has
      RAAN = raan0 + p * span / P (span 360 deg for "walker_delta", 180 deg for "walker_star"),
      satellite s in plane p has mean anomaly M = s * 360 / S + p * F * 360 / (P * S);
    * a geostationary satellite ("geo") is placed at sub-satellite longitude L at epoch by setting
      RAAN + M = L + GMST(epoch) (Greenwich mean sidereal time, IAU 1982 formula).

    The epoch is the scenario start time unless the YAML gives an ISO timestamp. SGP4 drag terms are 0.

``GET /api/views/terrain_profile?x0=&y0=&x1=&y1=&n=``
    Samples the scenario terrain raster (``TerrainGrid.elevation_at`` bilinear elevation, land-cover
    class and its LOS blocking height) at n evenly spaced points along the segment, in local metres.
    The browser computes the 4/3-earth radar horizon and LOS masking from these samples using the same
    equations as ``sim/core/los.py`` (sight line vs ground + obstruction + earth bulge).
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from fastapi import APIRouter, HTTPException, Query

from sim.core.schemas import DATA_DIR

router = APIRouter()

CONSTELLATIONS_PATH: Path = DATA_DIR / "space" / "constellations.yaml"
MU_EARTH_KM3_S2 = 398_600.4418  # standard gravitational parameter of Earth (km^3/s^2)
R_EARTH_KM = 6_378.137  # WGS-84 equatorial radius (km)
_TERRAIN: dict[str, Any] = {}


def _val(v: Any, default: float = 0.0) -> float:
    """YAML numbers are either bare or {value, notional, rationale}."""
    if isinstance(v, dict):
        v = v.get("value", default)
    return float(default if v is None else v)


def gmst_deg(t: datetime) -> float:
    """Greenwich mean sidereal time in degrees (IAU 1982, adequate to ~0.1 s)."""
    jd = t.timestamp() / 86400.0 + 2440587.5
    tu = (jd - 2451545.0) / 36525.0
    sec = 67310.54841 + (876600.0 * 3600 + 8640184.812866) * tu + 0.093104 * tu**2 - 6.2e-6 * tu**3
    return (sec % 86400.0) / 240.0 % 360.0


def _epoch(raw: Any) -> datetime:
    if isinstance(raw, str) and raw != "scenario_start":
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    elif isinstance(raw, datetime):
        dt = raw
    else:
        from sim.core import catalog as cat

        dt = cat.get_scenario().start_time
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def expand_constellation(c: dict[str, Any], epoch: datetime, norad0: int) -> list[dict[str, Any]]:
    """Per-satellite OMM element sets for one constellation pattern (see module docstring)."""
    pattern = str(c.get("pattern", "walker_delta"))
    planes = max(1, int(_val(c.get("planes"), 1)))
    per = max(1, int(_val(c.get("sats_per_plane"), 1)))
    phasing = _val(c.get("phasing"), 0)
    alt = _val(c.get("altitude_km"), 550)
    inc = _val(c.get("inclination_deg"), 0)
    raan0 = _val(c.get("raan0_deg"), 0)
    a = R_EARTH_KM + alt
    n_rev_day = math.sqrt(MU_EARTH_KM3_S2 / a**3) * 86400.0 / (2 * math.pi)
    span = 180.0 if pattern == "walker_star" else 360.0
    epoch_s = epoch.strftime("%Y-%m-%dT%H:%M:%S.%f")
    out: list[dict[str, Any]] = []
    k = 0
    for p in range(planes):
        for s in range(per):
            if pattern == "geo":
                raan = 0.0
                m = (_val(c.get("geo_longitude_deg"), 0) + gmst_deg(epoch)) % 360.0
            else:
                raan = (raan0 + p * span / planes) % 360.0
                m = (s * 360.0 / per + p * phasing * 360.0 / (planes * per)) % 360.0
            out.append({
                "OBJECT_NAME": f"{c['id']}-{p + 1:02d}{s + 1:02d}",
                "OBJECT_ID": f"NOTIONAL-{c['id']}-{k:03d}",
                "EPOCH": epoch_s,
                "MEAN_MOTION": round(n_rev_day, 8),
                "ECCENTRICITY": 0.0,
                "INCLINATION": inc,
                "RA_OF_ASC_NODE": round(raan, 6),
                "ARG_OF_PERICENTER": 0.0,
                "MEAN_ANOMALY": round(m, 6),
                "EPHEMERIS_TYPE": 0,
                "CLASSIFICATION_TYPE": "U",
                "NORAD_CAT_ID": norad0 + k,
                "ELEMENT_SET_NO": 999,
                "REV_AT_EPOCH": 0,
                "BSTAR": 0.0,
                "MEAN_MOTION_DOT": 0.0,
                "MEAN_MOTION_DDOT": 0.0,
            })
            k += 1
    return out


def load_constellations(path: Path = CONSTELLATIONS_PATH) -> dict[str, Any]:
    if not path.exists():
        raise HTTPException(404, f"{path.name} not found")
    raw = yaml.safe_load(path.read_text()) or {}
    epoch = _epoch(raw.get("epoch", "scenario_start"))
    out = []
    norad = 90000  # synthetic catalogue numbers (outside any real range we care about)
    for c in raw.get("constellations", []) or []:
        sats = expand_constellation(c, epoch, norad)
        norad += len(sats)
        out.append({
            "id": c["id"], "name": c.get("name", c["id"]), "side": c.get("side", "neutral"),
            "role": c.get("role", "isr_eo"), "color": c.get("color", "#cccccc"),
            "altitude_km": _val(c.get("altitude_km"), 550),
            "sensor_half_angle_deg": _val(c.get("sensor_half_angle_deg"), 30),
            "min_elevation_deg": _val(c.get("min_elevation_deg"), 10),
            "notional": True, "satellites": sats,
        })
    return {
        "notional": bool(raw.get("notional", True)),
        "epoch": epoch.isoformat(),
        "pnt_uere_m": _val(raw.get("pnt_uere_m"), 4.0),
        "source": "data/space/constellations.yaml",
        "constellations": out,
    }


@router.get("/api/views/constellations")
def get_constellations() -> dict[str, Any]:
    return load_constellations()


def _terrain() -> Any:
    from sim.core import catalog as cat
    from sim.core.terrain import TerrainGrid, terrain_cache_key

    spec = cat.get_scenario()
    key = terrain_cache_key(spec)
    grid = _TERRAIN.get(key)
    if grid is None:
        _TERRAIN.clear()
        grid = TerrainGrid.from_scenario(spec)
        _TERRAIN[key] = grid
    return grid


def sample_profile(grid: Any, x0: float, y0: float, x1: float, y1: float, n: int) -> dict[str, Any]:
    n = max(2, min(int(n), 2000))
    length = math.hypot(x1 - x0, y1 - y0)
    xs, ys, ds, ground, obst, lc, water = [], [], [], [], [], [], []
    for i in range(n):
        f = i / (n - 1)
        x, y = x0 + (x1 - x0) * f, y0 + (y1 - y0) * f
        inb = grid.in_bounds(x, y)
        xs.append(round(x, 1))
        ys.append(round(y, 1))
        ds.append(round(length * f, 1))
        ground.append(round(grid.elevation_at(x, y), 2) if inb else None)
        obst.append(round(grid.obstruction_at(x, y), 2) if inb else 0.0)
        lc.append(grid.landcover_at(x, y) if inb else "out_of_area")
        water.append(bool(grid.is_water(x, y)) if inb else False)
    return {"length_m": round(length, 1), "cell_m": grid.cell_m, "x": xs, "y": ys, "distance_m": ds,
            "ground_m": ground, "obstruction_m": obst, "landcover": lc, "water": water,
            "k_factor": 4.0 / 3.0, "earth_radius_m": 6_371_000.0}


@router.get("/api/views/terrain_profile")
def get_terrain_profile(x0: float = Query(...), y0: float = Query(...), x1: float = Query(...),
                        y1: float = Query(...), n: int = Query(256, ge=2, le=2000)) -> dict[str, Any]:
    return sample_profile(_terrain(), x0, y0, x1, y1, n)
