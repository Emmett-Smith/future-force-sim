"""Terrain generator, LOS and A* pathing (sim-core terrain/API agent)."""

import io
import time

import numpy as np
import pytest

from sim.core.contracts import MobilityClass as M
from sim.core.los import LineOfSight, alt_band
from sim.core.pathing import Pathfinder, path_length
from sim.core.schemas import load_scenario
from sim.core.terrain import TerrainGrid, rasterize_polyline, terrain_cache_key


@pytest.fixture(scope="module")
def spec():
    return load_scenario()


@pytest.fixture(scope="module")
def T(spec):
    return TerrainGrid.from_scenario(spec)


# ---- terrain -----------------------------------------------------------------------
def test_terrain_deterministic_and_cached(spec, T, tmp_path):
    from sim.core import terrain as tm

    arrays = tm._generate(spec)
    assert np.array_equal(arrays["elevation"], T.elevation)
    assert np.array_equal(arrays["landcover"], T.landcover)
    assert T.landcover.shape == (180, 240) and T.elevation.dtype == np.float32
    assert len(terrain_cache_key(spec)) == 16
    with pytest.raises(ValueError):
        T.elevation[0, 0] = 1.0  # shared cached arrays are read-only


def test_terrain_geography(spec, T):
    assert T.is_water(1000, 18000) and T.elevation_at(1000, 18000) == 0.0  # sea in the west
    assert T.is_water(6500, 18000)  # harbour inlet
    assert not T.is_water(15000, 17000)  # Camp Oland
    assert T.landcover_at(9000, 18000) in ("urban", "road")  # Oland city
    assert T.elevation_at(19000, 27000) > T.elevation_at(15000, 27000) + 60  # Hogberg hill
    for b in spec.bridges:  # bridges are road, passable, not water
        assert not T.is_water(*b.pos) and T.is_road(*b.pos)
        assert T.speed_mult(*b.pos, M.TRACKED) > 0
    assert set(T.bridge_cells) == {b.id for b in spec.bridges}
    fr = T.stats()["landcover_frac"]
    assert 0.08 < fr["forest"] < 0.35 and fr["open"] > 0.4 and fr["urban"] > 0.01


def test_river_is_four_connected(spec, T):
    river = (T.landcover == T.id_to_code["river"]) | T.bridge_mask
    rows, cols = np.nonzero(river)
    cells = set(zip(rows.tolist(), cols.tolist()))
    # every river row-band between the map edges is crossed: no ground unit can slip past diagonally
    for r, c in cells:
        diag_only = [(r + dr, c + dc) for dr in (-1, 1) for dc in (-1, 1)
                     if (r + dr, c + dc) in cells and (r + dr, c) not in cells and (r, c + dc) not in cells]
        assert not diag_only, (r, c)
    pts = rasterize_polyline([(0, 0), (1000, 1000)], 100, 20, 20, four_connected=True)
    for (r1, c1), (r2, c2) in zip(pts[:-1], pts[1:]):
        assert abs(r1 - r2) + abs(c1 - c2) == 1


def test_render_png(T):
    from PIL import Image

    png = T.render_png()
    im = Image.open(io.BytesIO(png))
    assert im.format == "PNG" and im.size[0] / im.size[1] == pytest.approx(48 / 36, rel=0.01)
    px = im.convert("RGB").getpixel((5, im.size[1] // 2))  # west edge = sea (bluish)
    assert px[2] > px[1] > px[0] - 30


def test_destroy_bridge_copy_on_write(spec, T):
    t2 = TerrainGrid.from_scenario(spec)
    assert t2.destroy_bridge("BR_C")
    assert t2.is_water(24000, 18000) and t2.version == 1
    assert not T.is_water(24000, 18000)  # shared instance untouched


# ---- LOS ---------------------------------------------------------------------------
def test_los_known_cases(T):
    L = LineOfSight(T)
    assert L.visible(1000, 10000, 5, 4000, 10000, 5)  # over the sea
    assert not L.visible(1000, 4000, 2, 1000, 34000, 2)  # 30 km over flat sea: earth bulge blocks
    assert L.visible(1000, 4000, 300, 1000, 34000, 300)
    assert not L.visible(23000, 27000, 2, 15500, 27000, 2)  # behind Hogberg hill
    assert L.visible(19000, 27000, 30, 19200, 27200, 2)  # from the summit, nearby


def test_los_forest_blocks_ground_not_uas(spec):
    classes = spec.landcover_classes
    lc = np.ones((20, 60), dtype=np.uint8)  # open
    lc[:, 28:32] = 2  # forest band (18 m)
    T = TerrainGrid.from_arrays(100, np.zeros((20, 60)), lc, classes)
    L = LineOfSight(T)
    assert not L.visible(500, 1000, 2, 5500, 1000, 2)
    assert L.visible(1500, 1000, 300, 5500, 1000, 2)  # 300 m UAS looking at open ground
    assert L.visible(2850, 1000, 2, 500, 1000, 2)  # observer inside the wood's edge cell can look out


def test_los_symmetric_and_batch_matches(T):
    rng = np.random.default_rng(3)
    P = rng.uniform([0, 0, 0, 0], [48000, 36000, 48000, 36000], (300, 4))
    Z = rng.choice([0.0, 2.0, 10.0, 100.0, 300.0], (300, 2))
    a, b = LineOfSight(T), LineOfSight(T)
    for p, z in zip(P, Z):
        assert a.visible(p[0], p[1], z[0], p[2], p[3], z[1]) == b.visible(p[2], p[3], z[1], p[0], p[1], z[0])
    c = LineOfSight(T)
    batch = c.visible_many(20000, 20000, 10, P[:, 2], P[:, 3], Z[:, 1])
    scal = [LineOfSight(T).visible(20000, 20000, 10, x, y, z) for x, y, z in zip(P[:, 2], P[:, 3], Z[:, 1])]
    assert batch.tolist() == scal
    assert alt_band(2.5) == alt_band(2.0) and alt_band(-5) == 0


# ---- pathing ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def PF(T, spec):
    return Pathfinder(T, spec)


def _dense(path, step=50.0):
    out = []
    for (x1, y1), (x2, y2) in zip(path[:-1], path[1:]):
        n = max(1, int(np.hypot(x2 - x1, y2 - y1) / step))
        out += [(x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n) for k in range(n + 1)]
    return out


@pytest.mark.parametrize("mclass", [M.TRACKED, M.WHEELED, M.FOOT])
def test_land_path_crosses_river_on_bridge_and_stays_dry(T, PF, spec, mclass):
    for start, goal in [((40000, 30000), (15000, 12000)), ((44000, 5000), (12000, 25000))]:
        path = PF.route(start, goal, mclass)
        cells = {T.cell_of(x, y) for x, y in _dense(path, 20.0)}
        assert not any(T.water_mask[r, c] for r, c in cells), "land path touched water"
        assert any(T.bridge_mask[r, c] for r, c in cells), "river crossed without a bridge"
        assert path[0] == start and path[-1] == goal


def test_path_performance_and_cache(PF):
    PF._grid(M.TRACKED)
    t0 = time.perf_counter()
    p = PF.route((46000, 18500), (16000, 17000), M.TRACKED)
    dt = time.perf_counter() - t0
    assert path_length(p) > 30000 and dt < 0.15
    n = PF.n_searches
    assert PF.route((46000, 18500), (16000, 17000), M.TRACKED) == p and PF.n_searches == n


def test_vessel_air_static_and_follow_route(T, PF):
    v = PF.route((1500, 1500), (5900, 18100), M.SURFACE_VESSEL)
    assert all(T.water_mask[T.cell_of(x, y)] for x, y in _dense(v[:-1], 20.0))
    assert PF.route((0, 0), (100, 100), M.UAS) == [(0.0, 0.0), (100.0, 100.0)]
    assert PF.route((5, 5), (100, 100), M.STATIC) == [(5.0, 5.0)]
    r = PF.follow_route("AA_CENTRAL", M.TRACKED)
    assert len(r) >= 10 and not any(T.water_mask[T.cell_of(x, y)] for x, y in _dense(r, 20.0))
    r2 = PF.follow_route("AA_CENTRAL", M.TRACKED, start_xy=(33000, 18600))
    assert r2[0] == (33000, 18600) and r2[-1] == r[-1]
    assert PF.follow_route("AA_NORTH", M.UAS)[0] == (46800.0, 29000.0)
