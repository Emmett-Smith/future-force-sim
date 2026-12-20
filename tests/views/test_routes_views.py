"""Read-only views API: constellation expansion and terrain profile sampling."""

from __future__ import annotations

import math
from datetime import datetime, timezone

import pytest
import yaml

from sim.api import routes_views as rv
from sim.core.schemas import DATA_DIR


def test_constellations_yaml_every_number_is_notional() -> None:
    raw = yaml.safe_load((DATA_DIR / "space" / "constellations.yaml").read_text())
    assert raw["notional"] is True
    for c in raw["constellations"]:
        for k, v in c.items():
            if isinstance(v, dict):
                assert v.get("notional") is True and v.get("rationale"), (c["id"], k)
            else:
                assert not isinstance(v, (int, float)) or isinstance(v, bool), (c["id"], k)


def test_load_constellations_counts_and_elements() -> None:
    d = rv.load_constellations()
    by = {c["id"]: c for c in d["constellations"]}
    assert len(by["BLUE_PLEO_SATCOM"]["satellites"]) == 120
    assert len(by["GNSS_MEO"]["satellites"]) == 24
    ids = [s["NORAD_CAT_ID"] for c in d["constellations"] for s in c["satellites"]]
    assert len(ids) == len(set(ids))
    gnss = by["GNSS_MEO"]["satellites"][0]
    # 20,200 km circular orbit -> ~2 revolutions per day (12 h period)
    assert gnss["MEAN_MOTION"] == pytest.approx(2.006, abs=0.01)


def test_walker_phasing_invariant() -> None:
    """Property: RAAN spacing = span/P, in-plane spacing = 360/S, all angles in [0, 360)."""
    c = {"id": "T", "pattern": "walker_delta", "planes": 6, "sats_per_plane": 4, "phasing": 1,
         "altitude_km": 550, "inclination_deg": 53, "raan0_deg": 10}
    sats = rv.expand_constellation(c, datetime(2026, 11, 18, tzinfo=timezone.utc), 1)
    assert len(sats) == 24
    raans = sorted({s["RA_OF_ASC_NODE"] for s in sats})
    assert [round(b - a, 6) for a, b in zip(raans, raans[1:])] == [60.0] * 5
    for s in sats:
        assert 0 <= s["MEAN_ANOMALY"] < 360 and 0 <= s["RA_OF_ASC_NODE"] < 360


def test_geo_longitude_placement() -> None:
    ep = datetime(2026, 11, 17, 23, tzinfo=timezone.utc)
    c = {"id": "G", "pattern": "geo", "altitude_km": 35786, "inclination_deg": 0, "geo_longitude_deg": 13}
    s = rv.expand_constellation(c, ep, 1)[0]
    lon = (s["RA_OF_ASC_NODE"] + s["MEAN_ANOMALY"] - rv.gmst_deg(ep)) % 360
    assert lon == pytest.approx(13, abs=1e-6)
    assert s["MEAN_MOTION"] == pytest.approx(1.0027, abs=1e-3)


def test_gmst_known_value() -> None:
    # J2000.0 epoch (2000-01-01 12:00 UT): GMST = 280.46 deg
    assert rv.gmst_deg(datetime(2000, 1, 1, 12, tzinfo=timezone.utc)) == pytest.approx(280.46, abs=0.01)


class _Grid:
    cell_m = 100.0

    def in_bounds(self, x: float, y: float) -> bool:
        return 0 <= x < 1000 and 0 <= y < 1000

    def elevation_at(self, x: float, y: float) -> float:
        return x / 10

    def obstruction_at(self, x: float, y: float) -> float:
        return 18.0 if x > 500 else 0.0

    def landcover_at(self, x: float, y: float) -> str:
        return "forest" if x > 500 else "open"

    def is_water(self, x: float, y: float) -> bool:
        return False


def test_sample_profile_shape_and_bounds() -> None:
    p = rv.sample_profile(_Grid(), 0, 0, 1200, 0, 13)
    assert len(p["distance_m"]) == 13 and p["length_m"] == pytest.approx(1200)
    assert p["distance_m"][0] == 0 and p["distance_m"][-1] == pytest.approx(1200)
    assert p["ground_m"][0] == 0 and p["ground_m"][-1] is None  # out of area
    assert p["landcover"][-1] == "out_of_area"
    assert all(b >= a for a, b in zip(p["distance_m"], p["distance_m"][1:]))
    assert p["k_factor"] == pytest.approx(4 / 3) and math.isfinite(p["earth_radius_m"])


def test_terrain_profile_real_scenario() -> None:
    grid = rv._terrain()
    p = rv.sample_profile(grid, 1000, 1000, 20000, 20000, 50)
    assert len(p["ground_m"]) == 50 and all(g is not None for g in p["ground_m"])
