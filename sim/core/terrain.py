"""Terrain raster: elevation (DEM), land cover, roads, rivers and bridges for the scenario AO.

Plain-language summary
----------------------
The area of operations is a regular grid of square cells (``terrain.cell_m``, 200 m for Oland).
Row 0 is the SOUTH edge, column 0 the WEST edge, so cell (row, col) covers
``x in [col*cell, (col+1)*cell)`` and ``y in [row*cell, (row+1)*cell)`` in local metres.

Two ways to build it:

* ``generator: procedural_coastal`` (default) -- a deterministic synthetic Baltic-littoral
  analogue built from the scenario's ``terrain.features`` and the scenario seed:
    1. **Sea** lies west of the coast polyline. The coast x-position is interpolated
       piecewise-linearly in y and perturbed by small smooth noise so the shore is not ruler-straight.
    2. **Elevation** rises from the shore eastwards to ~60 % of ``max_elevation_m`` (a gentle
       concave ramp), plus smooth multi-octave "value noise" of amplitude ``noise_amplitude_m``,
       plus Gaussian bumps for hills (sigma = radius/2) and Gaussian ridges along polylines
       (sigma = width/2). River valleys and lake basins are carved so water sits in low ground.
       The sea is at 0 m; rivers and lakes sit 1 m below the surrounding (carved) land.
    3. **Land cover** starts as open farmland; forest polygons are filled ~75 % with smooth-noise
       patches (edges are domain-warped so they look natural), ~8 % of remaining open land gets
       small scattered woods; wetlands, towns (polygon or centre+radius) and lakes are painted on
       top; sea and the river (rasterised 4-connected so it has no diagonal gaps) next.
    4. **Roads** are rasterised from ``scenario.roads`` (4-connected, one cell wide). Road cells
       get the ``road`` land-cover class and ``road_mask``. Where a road crosses the river the
       cell becomes road -- that is a **bridge** (``bridge_mask``). Roads are never drawn into the
       sea or lakes.
  The result is cached in-process and on disk (``results/cache/terrain_<id>_<sha>.npz``) keyed by
  a hash of everything that affects it, so Monte Carlo workers load it in milliseconds.
* ``generator: raster`` -- loads ``dem_path`` / ``landcover_path`` (``.npy``, row 0 = south;
  GeoTIFF only if ``rasterio`` is importable, row 0 = north and flipped) from the scenario dir.

Per-cell properties (concealment, LOS obstruction height, Pk cover multiplier, speed multiplier
per mobility class) come straight from ``scenario.landcover_classes``.

Speed convention (``speed_mult``): the returned factor multiplies the platform's ROAD speed on
road cells (``is_road``) and its CROSS-COUNTRY speed elsewhere; 0 means impassable.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import zlib
from pathlib import Path
from typing import Any

import numpy as np

from sim.core.contracts import MobilityClass
from sim.core.schemas import REPO_ROOT, SCENARIO_DIR, LandCoverClass, ScenarioSpec

GENERATOR_VERSION = "6"
CACHE_DIR = REPO_ROOT / "results" / "cache"

_MEM_CACHE: dict[str, dict[str, np.ndarray]] = {}

# Fallback class ids if a scenario omits one (generator needs these semantic roles).
_ROLE_DEFAULTS = {"water": 0, "open": 1, "forest": 2, "urban": 3, "wetland": 4, "road": 5, "river": 6}


# --------------------------------------------------------------------------------------
# Noise + raster helpers (pure NumPy, deterministic)
# --------------------------------------------------------------------------------------


def _rng(seed: int, tag: str) -> np.random.Generator:
    """Child generator keyed by a stable name (crc32), independent of call order."""
    return np.random.default_rng(np.random.SeedSequence([int(seed) & 0xFFFFFFFF, zlib.crc32(tag.encode())]))


def _fade(t: np.ndarray) -> np.ndarray:
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)  # quintic smoothstep


def value_noise(
    ny: int,
    nx: int,
    feature_cells: float,
    rng: np.random.Generator,
    octaves: int = 4,
    persistence: float = 0.5,
    lacunarity: float = 2.0,
) -> np.ndarray:
    """Summed-octave value noise on an (ny, nx) grid, normalised to zero mean / unit std.

    Each octave: random values on a coarse lattice (spacing ``feature_cells``), smoothly
    interpolated (quintic fade) to every cell; successive octaves halve the spacing and amplitude.
    """
    out = np.zeros((ny, nx), dtype=np.float64)
    amp, s = 1.0, float(max(feature_cells, 1.0))
    for _ in range(max(1, octaves)):
        gy, gx = int(math.ceil(ny / s)) + 2, int(math.ceil(nx / s)) + 2
        lat = rng.uniform(-1.0, 1.0, (gy, gx))
        oy, ox = rng.uniform(0.0, 1.0, 2)
        ys = np.arange(ny) / s + oy
        xs = np.arange(nx) / s + ox
        y0 = np.floor(ys).astype(int)
        x0 = np.floor(xs).astype(int)
        fy = _fade(ys - y0)[:, None]
        fx = _fade(xs - x0)[None, :]
        v00 = lat[y0[:, None], x0[None, :]]
        v01 = lat[y0[:, None], x0[None, :] + 1]
        v10 = lat[y0[:, None] + 1, x0[None, :]]
        v11 = lat[y0[:, None] + 1, x0[None, :] + 1]
        top = v00 * (1 - fx) + v01 * fx
        bot = v10 * (1 - fx) + v11 * fx
        out += amp * (top * (1 - fy) + bot * fy)
        amp *= persistence
        s = max(1.0, s / lacunarity)
    out -= out.mean()
    sd = out.std()
    return out / sd if sd > 0 else out


def points_in_polygon(X: np.ndarray, Y: np.ndarray, poly: list[tuple[float, float]]) -> np.ndarray:
    """Even-odd point-in-polygon test, vectorised over arrays X, Y."""
    inside = np.zeros(np.shape(X), dtype=bool)
    n = len(poly)
    if n < 3:
        return inside
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if y1 == y2:
            continue
        cond = (Y >= min(y1, y2)) & (Y < max(y1, y2))
        xint = x1 + (Y - y1) * (x2 - x1) / (y2 - y1)
        inside ^= cond & (X < xint)
    return inside


def distance_to_polyline(X: np.ndarray, Y: np.ndarray, pts: list[tuple[float, float]]) -> np.ndarray:
    """Euclidean distance from each (X, Y) to the nearest segment of a polyline."""
    d2 = np.full(np.shape(X), np.inf)
    if len(pts) == 1:
        return np.hypot(X - pts[0][0], Y - pts[0][1])
    for (x1, y1), (x2, y2) in zip(pts[:-1], pts[1:]):
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy
        if L2 == 0:
            t = np.zeros_like(X)
        else:
            t = np.clip(((X - x1) * dx + (Y - y1) * dy) / L2, 0.0, 1.0)
        px, py = x1 + t * dx, y1 + t * dy
        d2 = np.minimum(d2, (X - px) ** 2 + (Y - py) ** 2)
    return np.sqrt(d2)


def rasterize_polyline(
    pts: list[tuple[float, float]], cell: float, ny: int, nx: int, four_connected: bool = True
) -> list[tuple[int, int]]:
    """Ordered list of (row, col) cells touched by a polyline, without gaps.

    The polyline is sampled every cell/4; when two consecutive cells are diagonal neighbours and
    ``four_connected`` is set, the orthogonal cell closer to the line is inserted so the result
    is 4-connected (no diagonal leaks for rivers, no corner-cut gaps for roads at bridges).
    """
    cells: list[tuple[int, int]] = []

    def clamp(r: int, c: int) -> tuple[int, int]:
        return min(max(r, 0), ny - 1), min(max(c, 0), nx - 1)

    for (x1, y1), (x2, y2) in zip(pts[:-1], pts[1:]):
        L = math.hypot(x2 - x1, y2 - y1)
        n = max(1, int(math.ceil(L / (cell / 4.0))))
        for k in range(n + 1):
            t = k / n
            x, y = x1 + t * (x2 - x1), y1 + t * (y2 - y1)
            rc = clamp(int(math.floor(y / cell)), int(math.floor(x / cell)))
            if cells and rc == cells[-1]:
                continue
            if cells and four_connected:
                pr, pc = cells[-1]
                if rc[0] != pr and rc[1] != pc:
                    # pick the orthogonal neighbour whose centre is nearer the segment
                    cand = [(pr, rc[1]), (rc[0], pc)]
                    best, bd = cand[0], math.inf
                    for cr, cc in cand:
                        cx, cy = (cc + 0.5) * cell, (cr + 0.5) * cell
                        d = abs((x2 - x1) * (y1 - cy) - (x1 - cx) * (y2 - y1)) / max(L, 1e-9)
                        if d < bd:
                            best, bd = (cr, cc), d
                    cells.append(best)
            cells.append(rc)
    # de-duplicate while keeping order
    seen: set[tuple[int, int]] = set()
    out = []
    for c in cells:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def _dilate(mask: np.ndarray, radius_cells: int) -> np.ndarray:
    if radius_cells <= 0:
        return mask
    out = mask.copy()
    ny, nx = mask.shape
    for dr in range(-radius_cells, radius_cells + 1):
        for dc in range(-radius_cells, radius_cells + 1):
            if dr * dr + dc * dc > radius_cells * radius_cells:
                continue
            src = mask[max(0, -dr): ny - max(0, dr), max(0, -dc): nx - max(0, dc)]
            out[max(0, dr): ny - max(0, -dr), max(0, dc): nx - max(0, -dc)] |= src
    return out


def _box_blur(a: np.ndarray, r: int) -> np.ndarray:
    if r <= 0:
        return a
    p = np.pad(a, r, mode="edge")
    k = 2 * r + 1
    c = np.cumsum(np.cumsum(p, axis=0), axis=1)
    c = np.pad(c, ((1, 0), (1, 0)))
    s = c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]
    return s / (k * k)


def _hex_rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


# --------------------------------------------------------------------------------------
# TerrainGrid
# --------------------------------------------------------------------------------------


class TerrainGrid:
    """Raster terrain with per-cell lookups (see module docstring for conventions).

    Arrays shared through the cache are read-only; mutating operations (``destroy_bridge``) copy
    first, so one run can never affect another.
    """

    def __init__(
        self,
        cell_m: float,
        elevation: np.ndarray,
        landcover: np.ndarray,
        road_mask: np.ndarray,
        classes: list[LandCoverClass],
        width_m: float | None = None,
        height_m: float | None = None,
        base_landcover: np.ndarray | None = None,
        bridge_mask: np.ndarray | None = None,
        roads: list[Any] | None = None,
        bridge_cells: dict[str, list[tuple[int, int]]] | None = None,
        key: str = "",
        river_lines: list[list[tuple[float, float]]] | None = None,
    ) -> None:
        self.cell_m = float(cell_m)
        self.elevation = elevation
        self.landcover = landcover
        self.road_mask = road_mask
        self.ny, self.nx = landcover.shape
        self.width_m = float(width_m if width_m is not None else self.nx * self.cell_m)
        self.height_m = float(height_m if height_m is not None else self.ny * self.cell_m)
        self.base_landcover = base_landcover if base_landcover is not None else landcover
        self.bridge_mask = bridge_mask if bridge_mask is not None else np.zeros_like(road_mask)
        self.classes = list(classes)
        self.roads = list(roads or [])
        self.river_lines = list(river_lines or [])
        self.bridge_cells: dict[str, list[tuple[int, int]]] = dict(bridge_cells or {})
        self.destroyed_bridges: set[str] = set()
        self.key = key
        self.version = 0  # bumped on mutation (Pathfinder invalidates caches)
        self._png: bytes | None = None
        self._build_tables()

    # ---- tables ---------------------------------------------------------------------
    def _build_tables(self) -> None:
        ncode = max([c.code for c in self.classes] + [int(self.landcover.max(initial=0))]) + 1
        self.code_to_id: list[str] = ["unknown"] * ncode
        self.id_to_code: dict[str, int] = {}
        conceal = np.ones(ncode, dtype=np.float32)
        obst = np.zeros(ncode, dtype=np.float32)
        cover = np.ones(ncode, dtype=np.float32)
        speed = {m: np.zeros(ncode, dtype=np.float32) for m in MobilityClass}
        for c in self.classes:
            self.code_to_id[c.code] = c.id
            self.id_to_code[c.id] = c.code
            conceal[c.code] = c.concealment
            obst[c.code] = c.los_block_height_m
            cover[c.code] = c.cover_pk_mult
            for m in MobilityClass:
                speed[m][c.code] = float(c.speed_mult.get(m, 1.0))
        self._conceal_tab, self._obst_tab, self._cover_tab, self._speed_tab = conceal, obst, cover, speed
        self.water_codes = {self.id_to_code[k] for k in ("water", "river") if k in self.id_to_code}
        self.road_code = self.id_to_code.get("road", -1)
        wc = np.zeros(ncode, dtype=bool)
        for k in self.water_codes:
            wc[k] = True
        self.water_mask: np.ndarray = wc[self.landcover]
        self.obstruction_grid: np.ndarray = obst[self.landcover]
        self.concealment_grid: np.ndarray = conceal[self.landcover]
        self.cover_grid: np.ndarray = cover[self.landcover]
        # Python-list mirrors for fast scalar lookups inside per-entity loops
        self._lc_rows = self.landcover.tolist()
        self._el_rows = self.elevation.astype(float).tolist()
        self._road_rows = self.road_mask.tolist()
        self._code_ids = self.code_to_id
        self._conceal_l = conceal.astype(float).tolist()
        self._obst_l = obst.astype(float).tolist()
        self._cover_l = cover.astype(float).tolist()
        self._speed_l = {m: v.astype(float).tolist() for m, v in speed.items()}
        self._water_l = wc.tolist()

    def speed_grid(self, mclass: MobilityClass) -> np.ndarray:
        """(ny, nx) land-cover speed multiplier for a mobility class (0 = impassable)."""
        return self._speed_tab[MobilityClass(mclass)][self.landcover]

    # ---- geometry -------------------------------------------------------------------
    def in_bounds(self, x: float, y: float) -> bool:
        return 0.0 <= x < self.width_m and 0.0 <= y < self.height_m

    def cell_of(self, x: float, y: float) -> tuple[int, int]:
        """(row, col) of the cell containing (x, y), clamped to the grid."""
        r = int(y // self.cell_m)
        c = int(x // self.cell_m)
        if r < 0:
            r = 0
        elif r >= self.ny:
            r = self.ny - 1
        if c < 0:
            c = 0
        elif c >= self.nx:
            c = self.nx - 1
        return r, c

    def center_of(self, row: int, col: int) -> tuple[float, float]:
        return (col + 0.5) * self.cell_m, (row + 0.5) * self.cell_m

    # ---- scalar lookups -------------------------------------------------------------
    def code_at(self, x: float, y: float) -> int:
        r, c = self.cell_of(x, y)
        return self._lc_rows[r][c]

    def landcover_at(self, x: float, y: float) -> str:
        return self._code_ids[self.code_at(x, y)]

    def elevation_at(self, x: float, y: float) -> float:
        """Bilinear interpolation between cell centres (metres ASL)."""
        cm = self.cell_m
        fx = x / cm - 0.5
        fy = y / cm - 0.5
        c0 = int(math.floor(fx))
        r0 = int(math.floor(fy))
        tx, ty = fx - c0, fy - r0
        c0 = min(max(c0, 0), self.nx - 1)
        r0 = min(max(r0, 0), self.ny - 1)
        c1 = min(c0 + 1, self.nx - 1)
        r1 = min(r0 + 1, self.ny - 1)
        tx = min(max(tx, 0.0), 1.0)
        ty = min(max(ty, 0.0), 1.0)
        e = self._el_rows
        top = e[r0][c0] * (1 - tx) + e[r0][c1] * tx
        bot = e[r1][c0] * (1 - tx) + e[r1][c1] * tx
        return top * (1 - ty) + bot * ty

    def cell_elevation(self, row: int, col: int) -> float:
        return self._el_rows[row][col]

    def is_water(self, x: float, y: float) -> bool:
        """True for sea, lake or river cells (bridges are road, not water)."""
        return self._water_l[self.code_at(x, y)]

    def is_road(self, x: float, y: float) -> bool:
        r, c = self.cell_of(x, y)
        return self._road_rows[r][c]

    def speed_mult(self, x: float, y: float, mclass: MobilityClass) -> float:
        """Land-cover speed factor (0 = impassable). Multiplies the platform's road speed on road
        cells (``is_road``) and its cross-country speed elsewhere. Air classes ignore terrain."""
        return self._speed_l[MobilityClass(mclass)][self.code_at(x, y)]

    def effective_speed(self, x: float, y: float, mclass: MobilityClass, speed_road: float, speed_xc: float) -> float:
        """Convenience: m/s for a platform at (x, y) using the speed convention above."""
        m = MobilityClass(mclass)
        if m in (MobilityClass.UAS, MobilityClass.ROTARY, MobilityClass.FIXED_WING):
            return speed_road or speed_xc
        f = self.speed_mult(x, y, m)
        if f <= 0:
            return 0.0
        return f * (speed_road if self.is_road(x, y) else speed_xc)

    def concealment_at(self, x: float, y: float) -> float:
        return self._conceal_l[self.code_at(x, y)]

    def cover_pk_at(self, x: float, y: float) -> float:
        return self._cover_l[self.code_at(x, y)]

    def obstruction_at(self, x: float, y: float) -> float:
        return self._obst_l[self.code_at(x, y)]

    # ---- vector lookups -------------------------------------------------------------
    def cells_of(self, xs: np.ndarray, ys: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        r = np.clip(np.floor(np.asarray(ys) / self.cell_m).astype(int), 0, self.ny - 1)
        c = np.clip(np.floor(np.asarray(xs) / self.cell_m).astype(int), 0, self.nx - 1)
        return r, c

    def landcover_codes_at(self, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
        r, c = self.cells_of(xs, ys)
        return self.landcover[r, c]

    # ---- mutation (copy-on-write) ---------------------------------------------------
    def destroy_bridge(self, bridge_id: str) -> bool:
        """Turn a bridge's road cells back into river (engineer/strike effect). Returns False if
        unknown or already destroyed. Bumps ``version`` so path caches are invalidated."""
        cells = self.bridge_cells.get(bridge_id)
        if not cells or bridge_id in self.destroyed_bridges:
            return False
        river = self.id_to_code.get("river", self.id_to_code.get("water", 0))
        self.landcover = self.landcover.copy()
        self.road_mask = self.road_mask.copy()
        self.bridge_mask = self.bridge_mask.copy()
        for r, c in cells:
            self.landcover[r, c] = river
            self.road_mask[r, c] = False
            self.bridge_mask[r, c] = False
        self.destroyed_bridges.add(bridge_id)
        self.version += 1
        self._png = None
        self._build_tables()
        return True

    # ---- construction ---------------------------------------------------------------
    def copy(self) -> TerrainGrid:
        t = TerrainGrid(
            self.cell_m, self.elevation, self.landcover, self.road_mask, self.classes,
            self.width_m, self.height_m, self.base_landcover, self.bridge_mask, self.roads,
            {k: list(v) for k, v in self.bridge_cells.items()}, self.key, self.river_lines,
        )
        return t

    @classmethod
    def from_scenario(cls, spec: ScenarioSpec, *, use_disk_cache: bool = True,
                      cache_dir: Path | None = None) -> TerrainGrid:
        """Build (or load from cache) the terrain for a scenario. Deterministic in ``terrain.seed``."""
        key = terrain_cache_key(spec)
        arrays = _MEM_CACHE.get(key)
        if arrays is None:
            cdir = Path(cache_dir) if cache_dir else CACHE_DIR
            path = cdir / f"terrain_{_safe(spec.id)}_{key}.npz"
            if use_disk_cache and path.exists():
                try:
                    with np.load(path, allow_pickle=False) as z:
                        arrays = {k: z[k] for k in z.files}
                except Exception:  # corrupt cache -> regenerate
                    arrays = None
            if arrays is None:
                arrays = _generate(spec)
                if use_disk_cache:
                    try:
                        cdir.mkdir(parents=True, exist_ok=True)
                        tmp = path.with_suffix(f".tmp{os.getpid()}.npz")
                        np.savez_compressed(tmp, **arrays)
                        os.replace(tmp, path)
                    except OSError:
                        pass
            for a in arrays.values():
                a.flags.writeable = False
            _MEM_CACHE[key] = arrays
        bridge_cells = _bridge_cells_from_arrays(spec, arrays)
        return cls(
            spec.terrain.cell_m,
            arrays["elevation"],
            arrays["landcover"],
            arrays["road_mask"],
            spec.landcover_classes,
            spec.extent.width_m,
            spec.extent.height_m,
            arrays["base_landcover"],
            arrays["bridge_mask"],
            roads=list(spec.roads),
            bridge_cells=bridge_cells,
            key=key,
            river_lines=[[tuple(p) for p in f.points] for f in spec.terrain.features if f.kind == "river"],
        )

    @classmethod
    def from_arrays(cls, cell_m: float, elevation: np.ndarray, landcover: np.ndarray,
                    classes: list[LandCoverClass], road_mask: np.ndarray | None = None) -> TerrainGrid:
        """Build directly from arrays (tests, external DEMs)."""
        rm = road_mask if road_mask is not None else np.zeros(landcover.shape, dtype=bool)
        return cls(cell_m, np.asarray(elevation, dtype=np.float32), np.asarray(landcover, dtype=np.uint8), rm, classes)

    # ---- rendering ------------------------------------------------------------------
    def render_png(self, px_per_cell: int | None = None) -> bytes:
        """PNG of land cover x hillshade with roads and rivers; covers the extent exactly.

        Image row 0 is the NORTH edge (the grid is flipped vertically). Colours come from the
        scenario land-cover classes; road cells show their underlying land cover with the road
        drawn as a vector line on top; faint 20 m contours on land.
        """
        if self._png is not None and px_per_cell is None:
            return self._png
        from PIL import Image, ImageDraw, ImageFilter

        s = px_per_cell or max(1, int(round(1200 / max(self.nx, 1))))
        W, H = self.nx * s, self.ny * s
        ncode = len(self.code_to_id)
        lut = np.zeros((ncode, 3), dtype=np.float32)
        for c in self.classes:
            lut[c.code] = _hex_rgb(c.color)
        river_code = self.id_to_code.get("river", self.id_to_code.get("water", 0))
        base = np.where(self.road_mask & ~self.bridge_mask, self.base_landcover, self.landcover)
        base = np.where(self.bridge_mask, river_code, base)[::-1]  # flip: image row 0 = north
        # Soft class boundaries: upsample each class's one-hot mask smoothly, add a little
        # high-frequency jitter, take the arg-max. Boundaries stay within ~half a cell of the grid.
        from scipy.ndimage import gaussian_filter

        jitter = (value_noise(H, W, max(2.0, s * 0.8), _rng(0, "render_jitter"), octaves=2) * 0.05).astype(np.float32)
        best = np.full((H, W), -np.inf, dtype=np.float32)
        lab = np.zeros((H, W), dtype=np.int16)
        for code in np.unique(base).tolist():
            m = np.repeat(np.repeat((base == code).astype(np.float32), s, axis=0), s, axis=1)
            sig = (1.0 if code == self.id_to_code.get("water", -1) else 0.55) * s  # smoother shorelines
            v = gaussian_filter(m, sigma=sig, mode="nearest") + jitter
            upd = v > best
            best[upd] = v[upd]
            lab[upd] = code
        rgb = lut[lab]
        water_px = np.isin(lab, list(self.water_codes))
        # sea depth tint (lighter in the shallows) and urban block texture
        if water_px.any():
            from scipy.ndimage import distance_transform_edt

            dist = distance_transform_edt(water_px) / max(s, 1)
            tint = np.clip(1.0 + 0.35 * np.exp(-dist / 4.0) - 0.12 * np.clip(dist / 40.0, 0, 1), 0.8, 1.4)
            rgb[water_px] *= tint[water_px][:, None]
        yy, xx = np.mgrid[0:H, 0:W]
        urban_code = self.id_to_code.get("urban")
        if urban_code is not None:
            up = lab == urban_code
            if up.any():  # street grid texture
                streets = ((xx % 6) == 0) | ((yy % 6) == 0)
                rgb[up & streets] *= 1.12
                rgb[up & ~streets] *= 0.96
        wet_code = self.id_to_code.get("wetland")
        if wet_code is not None:
            wp = lab == wet_code
            if wp.any():  # marsh symbol: short horizontal dashes
                dash = ((yy % 5) == 0) & (((xx + 3 * (yy // 5)) % 8) < 4)
                rgb[wp & dash] = rgb[wp & dash] * 0.75 + np.array([20, 40, 60], dtype=np.float32) * 0.25
        img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB")
        img = img.filter(ImageFilter.GaussianBlur(radius=0.7))
        rgb = np.asarray(img).astype(np.float32)

        # Hillshade on the DEM (sun from the north-west, 45 deg; vertical exaggeration for a gentle AO)
        z = self.elevation.astype(np.float64) * 8.0
        dzdy, dzdx = np.gradient(z, self.cell_m)  # rows = north
        az, alt = math.radians(315.0), math.radians(45.0)
        lx, ly, lz = math.cos(alt) * math.sin(az), math.cos(alt) * math.cos(az), math.sin(alt)
        norm = np.sqrt(dzdx ** 2 + dzdy ** 2 + 1.0)
        shade = (-dzdx * lx - dzdy * ly + lz) / norm
        shade = np.clip(shade / lz, 0.0, 1.6)
        shade[self.water_mask & ~self.bridge_mask] = 1.0
        sh_img = Image.fromarray(shade[::-1].astype(np.float32), "F").resize((W, H), Image.BICUBIC)
        sh = np.asarray(sh_img, dtype=np.float32)
        mult = np.clip(0.62 + 0.38 * sh, 0.45, 1.25)
        rgb = rgb * mult[..., None]

        # Contours (20 m) on land, sea depth tint
        el_img = Image.fromarray(self.elevation[::-1].astype(np.float32), "F").resize((W, H), Image.BILINEAR)
        el = np.asarray(el_img, dtype=np.float32)
        band = np.floor(el / 20.0)
        edge = np.zeros((H, W), dtype=bool)
        edge[:, 1:] |= band[:, 1:] != band[:, :-1]
        edge[1:, :] |= band[1:, :] != band[:-1, :]
        edge &= ~water_px
        rgb[edge] *= 0.86
        # Clamp and convert
        img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB")
        draw = ImageDraw.Draw(img, "RGBA")
        sx, sy = W / self.width_m, H / self.height_m

        def to_px(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
            return [(x * sx, H - y * sy) for x, y in pts]

        cls_by_id = self.classes_by_id()
        rc_cls = cls_by_id.get("river") or cls_by_id.get("water")
        river_rgb = _hex_rgb(rc_cls.color) if rc_cls else (31, 74, 107)
        for line in self.river_lines:
            draw.line(to_px(line), fill=(*_lighten(river_rgb, 1.25), 235), width=max(2, s // 2), joint="curve")
        road_rgb = _hex_rgb(cls_by_id["road"].color) if "road" in cls_by_id else (185, 167, 127)
        order = {"track": 0, "secondary": 1, "highway": 2}
        for road in sorted(self.roads, key=lambda r: order.get(getattr(r, "road_class", "secondary"), 1)):
            pts = to_px([tuple(p) for p in road.points])
            rc = getattr(road, "road_class", "secondary")
            w = {"highway": max(3, s - 1), "secondary": max(2, s // 2 + 1), "track": max(1, s // 3)}[rc]
            if rc == "highway":
                draw.line(pts, fill=(40, 36, 30, 200), width=w + 2, joint="curve")
                draw.line(pts, fill=(*_lighten(road_rgb, 1.25), 255), width=w, joint="curve")
            elif rc == "secondary":
                draw.line(pts, fill=(40, 36, 30, 150), width=w + 2, joint="curve")
                draw.line(pts, fill=(*road_rgb, 255), width=w, joint="curve")
            else:
                draw.line(pts, fill=(*_lighten(road_rgb, 0.85), 220), width=w, joint="curve")
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        data = buf.getvalue()
        if px_per_cell is None:
            self._png = data
        return data

    def classes_by_id(self) -> dict[str, LandCoverClass]:
        return {c.id: c for c in self.classes}

    def stats(self) -> dict[str, Any]:
        """Land-cover fractions and elevation summary (for docs/tests)."""
        n = self.landcover.size
        frac = {self.code_to_id[k]: float((self.landcover == k).sum()) / n for k in range(len(self.code_to_id))
                if (self.landcover == k).any()}
        land = ~self.water_mask
        return {
            "shape": [self.ny, self.nx],
            "cell_m": self.cell_m,
            "landcover_frac": frac,
            "elev_land_min": float(self.elevation[land].min()) if land.any() else 0.0,
            "elev_land_max": float(self.elevation[land].max()) if land.any() else 0.0,
            "elev_land_mean": float(self.elevation[land].mean()) if land.any() else 0.0,
            "bridges": sorted(self.bridge_cells),
            "n_bridge_cells": int(self.bridge_mask.sum()),
        }


def _lighten(rgb: tuple[int, int, int], f: float) -> tuple[int, int, int]:
    return tuple(int(min(255, max(0, v * f))) for v in rgb)  # type: ignore[return-value]


def _safe(s: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in s)


def terrain_cache_key(spec: ScenarioSpec) -> str:
    """sha of everything that affects the raster (terrain cfg, extent, classes, roads, bridges)."""
    payload = {
        "v": GENERATOR_VERSION,
        "terrain": spec.terrain.model_dump(mode="json"),
        "extent": spec.extent.model_dump(mode="json"),
        "classes": [(c.id, c.code) for c in spec.landcover_classes],
        "roads": [r.model_dump(mode="json") for r in spec.roads],
        "bridges": [b.model_dump(mode="json") for b in spec.bridges],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]


def _codes(spec: ScenarioSpec) -> dict[str, int]:
    ids = {c.id: c.code for c in spec.landcover_classes}
    out = {}
    for role, dflt in _ROLE_DEFAULTS.items():
        if role in ids:
            out[role] = ids[role]
        elif role == "river":
            out[role] = ids.get("water", dflt)
        else:
            out[role] = dflt
    return out


def _bridge_cells_from_arrays(spec: ScenarioSpec, arrays: dict[str, np.ndarray]) -> dict[str, list[tuple[int, int]]]:
    """Associate bridge-mask cells with the nearest declared scenario bridge (within 3 cells)."""
    bm = arrays["bridge_mask"]
    cell = spec.terrain.cell_m
    rows, cols = np.nonzero(bm)
    out: dict[str, list[tuple[int, int]]] = {}
    if not len(rows) or not spec.bridges:
        return out
    for r, c in zip(rows.tolist(), cols.tolist()):
        cx, cy = (c + 0.5) * cell, (r + 0.5) * cell
        best, bd = None, 3.0 * cell
        for b in spec.bridges:
            d = math.hypot(cx - b.pos[0], cy - b.pos[1])
            if d <= bd:
                best, bd = b.id, d
        if best:
            out.setdefault(best, []).append((r, c))
    return {k: sorted(v) for k, v in sorted(out.items())}


# --------------------------------------------------------------------------------------
# Generators
# --------------------------------------------------------------------------------------


def _generate(spec: ScenarioSpec) -> dict[str, np.ndarray]:
    if spec.terrain.generator == "raster":
        elev, lc = _load_raster(spec)
    else:
        elev, lc = _procedural_coastal(spec)
    return _add_roads(spec, elev, lc)


def _grid(spec: ScenarioSpec) -> tuple[int, int, float, np.ndarray, np.ndarray]:
    cell = float(spec.terrain.cell_m)
    nx = int(math.ceil(spec.extent.width_m / cell))
    ny = int(math.ceil(spec.extent.height_m / cell))
    xs = (np.arange(nx) + 0.5) * cell
    ys = (np.arange(ny) + 0.5) * cell
    X, Y = np.meshgrid(xs, ys)
    return ny, nx, cell, X, Y


def _procedural_coastal(spec: ScenarioSpec) -> tuple[np.ndarray, np.ndarray]:
    tc = spec.terrain
    seed = tc.seed
    ny, nx, cell, X, Y = _grid(spec)
    codes = _codes(spec)
    feats = tc.features
    W = spec.extent.width_m

    def feats_of(kind: str) -> list[Any]:
        return [f for f in feats if f.kind == kind]

    # Domain-warp fields used for natural-looking polygon / circle edges
    wx = value_noise(ny, nx, 9, _rng(seed, "warp_x"), octaves=3)
    wy = value_noise(ny, nx, 9, _rng(seed, "warp_y"), octaves=3)

    # ---- sea ---------------------------------------------------------------------
    sea = np.zeros((ny, nx), dtype=bool)
    shore_noise = value_noise(ny, nx, 7, _rng(seed, "shore"), octaves=4) * 1.1 * cell
    xcoast = np.full((ny, nx), -np.inf)
    for f in feats_of("coast"):
        pts = [tuple(p) for p in f.points]
        if len(pts) < 2:
            continue
        py = np.array([p[1] for p in pts])
        px = np.array([p[0] for p in pts])
        if np.all(np.diff(py) >= 0):
            xc = np.interp(Y, py, px)  # piecewise-linear x_coast(y), clamped beyond ends
            xcoast = np.maximum(xcoast, xc)
            sea |= X < xc + shore_noise
        else:  # non-monotonic coast: polygon closed along the west edge
            poly = pts + [(0.0, pts[-1][1]), (0.0, pts[0][1])]
            sea |= points_in_polygon(X + shore_noise, Y, poly)
            xcoast = np.maximum(xcoast, np.where(points_in_polygon(X, Y, poly), X, -np.inf))
    has_coast = np.isfinite(xcoast).any()
    if not has_coast:
        xcoast = np.zeros((ny, nx))

    # ---- elevation ------------------------------------------------------------------
    dist_coast = np.clip(X - xcoast, 0.0, None) if has_coast else X.copy()
    span = max(W - float(np.mean(xcoast[:, 0])) if has_coast else W, cell)
    ramp = np.clip(dist_coast / span, 0.0, 1.0) ** 0.8
    top = 0.6 * tc.max_elevation_m
    elev = tc.base_elevation_m + (top - tc.base_elevation_m) * ramp
    coastal_flat = np.clip(dist_coast / 2500.0, 0.0, 1.0)
    coastal_flat = coastal_flat * coastal_flat * (3 - 2 * coastal_flat)
    n_big = value_noise(ny, nx, 30, _rng(seed, "elev_big"), octaves=5, persistence=0.5)
    elev = elev + tc.noise_amplitude_m * n_big * (0.35 + 0.65 * coastal_flat)
    hx, hy = X + 3.0 * cell * wx, Y + 3.0 * cell * wy  # warped coords: hills are not perfect cones
    for f in feats_of("hill"):
        cx, cy = f.points[0]
        h = float(f.params.get("height_m", 50.0))
        sig = float(f.params.get("radius_m", 2000.0)) / 2.0
        mod = 1.0 + 0.12 * value_noise(ny, nx, 6, _rng(seed, f"hill_{f.id}"), octaves=2)
        elev = elev + h * mod * np.exp(-((hx - cx) ** 2 + (hy - cy) ** 2) / (2 * sig * sig))
    for f in feats_of("ridge"):
        pts = [tuple(p) for p in f.points]
        h = float(f.params.get("height_m", 40.0))
        sig = float(f.params.get("width_m", 2000.0)) / 2.0
        d = distance_to_polyline(X, Y, pts)
        mod = 0.75 + 0.25 * np.tanh(value_noise(ny, nx, 20, _rng(seed, f"ridge_{f.id}"), octaves=2))
        elev = elev + h * mod * np.exp(-(d * d) / (2 * sig * sig))
    # river valleys + lake basins
    river_d = np.full((ny, nx), np.inf)
    for f in feats_of("river"):
        river_d = np.minimum(river_d, distance_to_polyline(X, Y, [tuple(p) for p in f.points]))
    if np.isfinite(river_d).any():
        valley = np.exp(-((river_d / 1600.0) ** 2))
        floor = tc.base_elevation_m + 0.25 * (elev - tc.base_elevation_m)
        elev = elev * (1 - 0.65 * valley) + floor * 0.65 * valley
    for f in feats_of("lake"):
        if len(f.points) == 1:
            cx, cy = f.points[0]
            r = float(f.params.get("radius_m", 800.0))
            basin = np.exp(-(((X - cx) ** 2 + (Y - cy) ** 2) / (2 * (1.3 * r) ** 2)))
            elev = elev - 0.35 * basin * np.clip(elev - tc.base_elevation_m, 0, None)
    cap = float(tc.max_elevation_m)  # soft cap: summits may exceed max_elevation_m only slightly
    elev = np.where(elev > cap, cap + (elev - cap) * 0.35, elev)
    land_min = max(1.0, 0.5 * tc.base_elevation_m)
    elev = np.maximum(elev, land_min)

    # ---- land cover -----------------------------------------------------------------
    lc = np.full((ny, nx), codes["open"], dtype=np.uint8)
    warp_m = 2.2 * cell
    Xw, Yw = X + warp_m * wx, Y + warp_m * wy

    def area_mask(f: Any, warp: float = 1.0) -> np.ndarray:
        if len(f.points) >= 3:
            return points_in_polygon(X + warp * (Xw - X), Y + warp * (Yw - Y), [tuple(p) for p in f.points])
        if len(f.points) >= 1:
            cx, cy = f.points[0]
            r = float(f.params.get("radius_m", 600.0))
            d = np.hypot(X + warp * (Xw - X) * 0.6 - cx, Y + warp * (Yw - Y) * 0.6 - cy)
            return d <= r
        return np.zeros((ny, nx), dtype=bool)

    in_forest_poly = np.zeros((ny, nx), dtype=bool)
    patch = value_noise(ny, nx, 5, _rng(seed, "forest_patch"), octaves=3)
    for f in feats_of("forest"):
        m = area_mask(f)
        in_forest_poly |= m
        if m.any():
            fill = float(f.params.get("fill", 0.75))
            thr = np.quantile(patch[m], 1.0 - fill)
            lc[m & (patch >= thr)] = codes["forest"]
    # scattered small woods on open land
    woods = value_noise(ny, nx, 4.0, _rng(seed, "woods"), octaves=2, persistence=0.35)
    woods = woods + 0.9 * value_noise(ny, nx, 28, _rng(seed, "woods_region"), octaves=2)  # regional clustering
    cand = (~in_forest_poly) & (~sea) & (lc == codes["open"])
    if cand.any():
        thr = np.quantile(woods[cand], 0.92)
        wm = cand & (woods >= thr)
        # drop isolated single cells (speckle): keep cells with >= 2 wooded 4-neighbours
        nb = np.zeros((ny, nx), dtype=np.int8)
        nb[1:, :] += wm[:-1, :]
        nb[:-1, :] += wm[1:, :]
        nb[:, 1:] += wm[:, :-1]
        nb[:, :-1] += wm[:, 1:]
        lc[wm & (nb >= 1)] = codes["forest"]
    for f in feats_of("wetland"):
        lc[area_mask(f)] = codes["wetland"]
    for f in feats_of("urban"):
        m = area_mask(f, warp=0.5)
        lc[m] = codes["urban"]
    lake = np.zeros((ny, nx), dtype=bool)
    for f in feats_of("lake"):
        lake |= area_mask(f, warp=0.8)
    lc[lake] = codes["water"]
    lc[sea] = codes["water"]
    # small woods never on the immediate shore line
    river = np.zeros((ny, nx), dtype=bool)
    for f in feats_of("river"):
        pts = [tuple(p) for p in f.points]
        cells = rasterize_polyline(pts, cell, ny, nx, four_connected=True)
        m = np.zeros((ny, nx), dtype=bool)
        if cells:
            rr, cc = zip(*cells)
            m[list(rr), list(cc)] = True
        width = float(f.params.get("width_m", 50.0))
        m = _dilate(m, int(round(max(0.0, width / 2.0 - cell / 2.0) / cell)))
        river |= m
    river &= ~sea
    lc[river] = codes["river"]

    # water surfaces: sea 0 m; rivers/lakes 1 m below the surrounding carved land
    inland = (lc == codes["river"]) | lake
    if inland.any():
        smooth = _box_blur(np.where(inland | sea, np.nan_to_num(elev), elev), 2)
        elev = np.where(inland, np.maximum(smooth - 1.0, 0.0), elev)
    elev = np.where(sea, 0.0, elev)
    return elev.astype(np.float32), lc


def _load_array(path: Path) -> np.ndarray:
    if path.suffix.lower() == ".npy":
        return np.load(path, allow_pickle=False)
    if path.suffix.lower() in (".tif", ".tiff"):
        try:
            import rasterio  # type: ignore[import-not-found]
        except ImportError as e:  # pragma: no cover - optional dependency
            raise RuntimeError(f"GeoTIFF terrain needs rasterio (not installed): {path}") from e
        with rasterio.open(path) as ds:  # pragma: no cover
            return ds.read(1)[::-1].copy()  # GeoTIFF row 0 = north -> flip to row 0 = south
    raise ValueError(f"unsupported raster format: {path}")


def _resample_nearest(a: np.ndarray, ny: int, nx: int) -> np.ndarray:
    if a.shape == (ny, nx):
        return a
    ri = np.minimum((np.arange(ny) * a.shape[0] / ny).astype(int), a.shape[0] - 1)
    ci = np.minimum((np.arange(nx) * a.shape[1] / nx).astype(int), a.shape[1] - 1)
    return a[ri[:, None], ci[None, :]]


def _load_raster(spec: ScenarioSpec) -> tuple[np.ndarray, np.ndarray]:
    tc = spec.terrain
    ny, nx, _, _, _ = _grid(spec)
    codes = _codes(spec)
    if not tc.dem_path:
        raise ValueError("terrain.generator=raster requires terrain.dem_path")
    dem = _resample_nearest(np.asarray(_load_array(SCENARIO_DIR / tc.dem_path), dtype=np.float32), ny, nx)
    if tc.landcover_path:
        lc = _resample_nearest(np.asarray(_load_array(SCENARIO_DIR / tc.landcover_path)), ny, nx).astype(np.uint8)
    else:
        lc = np.where(dem <= 0.0, codes["water"], codes["open"]).astype(np.uint8)
    dem = np.where(lc == codes["water"], np.minimum(dem, 0.0), dem)
    return dem.astype(np.float32), lc


def _add_roads(spec: ScenarioSpec, elev: np.ndarray, lc: np.ndarray) -> dict[str, np.ndarray]:
    ny, nx = lc.shape
    cell = float(spec.terrain.cell_m)
    codes = _codes(spec)
    base = lc.copy()
    road = np.zeros((ny, nx), dtype=bool)
    for r in spec.roads:
        cells = rasterize_polyline([tuple(p) for p in r.points], cell, ny, nx, four_connected=True)
        if cells:
            rr, cc = zip(*cells)
            road[list(rr), list(cc)] = True
    river = lc == codes["river"]
    if codes["river"] == codes["water"]:
        river = np.zeros_like(road)  # cannot tell river from sea: no bridges
    still_water = (lc == codes["water"]) & ~river
    road &= ~still_water  # roads never run into the sea or lakes
    bridge = road & river
    lc = lc.copy()
    lc[road] = codes["road"]
    # bridge deck at the level of the adjacent banks (no 'canyon' at bridges)
    if bridge.any():
        bank = _box_blur(elev.astype(np.float64), 1)
        elev = np.where(bridge, np.maximum(elev, bank), elev)
    return {
        "elevation": elev.astype(np.float32),
        "landcover": lc.astype(np.uint8),
        "base_landcover": base.astype(np.uint8),
        "road_mask": road,
        "bridge_mask": bridge,
    }
