"""Line of sight (LOS) over the terrain raster.

Plain-language summary
----------------------
Two points can see each other when the straight sight line between them clears the ground and
everything standing on it. We "ray-march" along the line in steps of at most half a cell and,
at every sample, compare:

    sight-line height  h(s) = h_A + (h_B - h_A) * s / D
    obstacle height    g(s) = DEM(s) + obstruction(s) + bulge(s)
    bulge(s)           = s * (D - s) / (2 * k * R_earth),   k = 4/3, R_earth = 6 371 km

``h_A`` / ``h_B`` are the endpoint ground elevations plus their heights above ground (AGL).
``obstruction`` is the land-cover blocking height from the scenario (forest 18 m, urban 12 m,
...). The endpoints' own cells contribute bare ground only (an observer at a wood's edge or in a
town can look out; a vehicle parked in a wood can be seen from directly outside it -- detection
probability then applies the land-cover *concealment* factor separately). The bulge term is the
Earth's curvature relative to the chord between the endpoints, with the standard 4/3 effective
radius for atmospheric refraction. LOS is blocked if g(s) >= h(s) anywhere along the line.

Caching: positions are quantised to the terrain cell and heights to a fixed ladder of altitude
bands (floored, so heights are never overstated). The result is computed from the quantised
values -- cell centres and band heights -- so it is a pure function of the cache key and runs
stay deterministic no matter what an earlier run left in the cache. LOS is symmetric, so (A, B)
and (B, A) share a cache entry.
"""

from __future__ import annotations

import bisect
import math
from typing import Any

import numpy as np

EARTH_RADIUS_M = 6_371_000.0
K_FACTOR = 4.0 / 3.0

#: Altitude-band ladder (metres AGL); a height is floored to the highest band <= height.
ALT_BANDS: tuple[float, ...] = (
    0.0, 1.0, 2.0, 3.0, 5.0, 8.0, 12.0, 20.0, 30.0, 50.0, 75.0, 100.0, 150.0, 200.0, 300.0,
    500.0, 750.0, 1000.0, 1500.0, 2000.0, 3000.0, 5000.0, 10000.0,
)


def alt_band(z_agl: float) -> int:
    if z_agl <= 0.0:
        return 0
    return max(0, bisect.bisect_right(ALT_BANDS, z_agl) - 1)


class LineOfSight:
    """Cached raster ray-march LOS (see module docstring)."""

    def __init__(self, terrain: Any, cache_size: int = 262_144, k_factor: float = K_FACTOR) -> None:
        self.terrain = terrain
        self.k_factor = float(k_factor)
        self.cache_size = int(cache_size)
        self.hits = 0
        self.misses = 0
        self._reset()

    def _reset(self) -> None:
        t = self.terrain
        self._ver = getattr(t, "version", 0)
        self._elev = np.asarray(t.elevation, dtype=np.float64)
        self._surf = self._elev + np.asarray(t.obstruction_grid, dtype=np.float64)
        self._cell = float(t.cell_m)
        self._two_kr = 2.0 * self.k_factor * EARTH_RADIUS_M
        self._cache: dict[tuple, bool] = {}

    def _key(self, x: float, y: float, z: float) -> tuple[int, int, int]:
        r, c = self.terrain.cell_of(x, y)
        return (r, c, alt_band(z))

    def _store(self, key: tuple, v: bool) -> None:
        c = self._cache
        c[key] = v
        if len(c) > self.cache_size:
            del c[next(iter(c))]  # evict least-recently used (dict keeps insertion order)

    # ---- public API -----------------------------------------------------------------
    def visible(self, ax: float, ay: float, az_agl: float, bx: float, by: float, bz_agl: float) -> bool:
        """True if a point at (ax, ay, az_agl) and one at (bx, by, bz_agl) can see each other."""
        if getattr(self.terrain, "version", 0) != self._ver:
            self._reset()
        ka = self._key(ax, ay, az_agl)
        kb = self._key(bx, by, bz_agl)
        key = (ka, kb) if ka <= kb else (kb, ka)
        c = self._cache
        v = c.pop(key, None)
        if v is None:
            self.misses += 1
            v = self._compute(key[0], key[1])
        else:
            self.hits += 1
        self._store(key, v)
        return v

    def visible_pos(self, a: Any, b: Any, min_agl_m: float = 2.0) -> bool:
        """LOS between two ``contracts.Position`` objects; ground units (z < min_agl_m) are
        treated as ``min_agl_m`` above ground (eye / sensor height)."""
        return self.visible(a.x, a.y, max(a.z, min_agl_m), b.x, b.y, max(b.z, min_agl_m))

    def visible_many(self, ax: float, ay: float, az_agl: float, bxs: Any, bys: Any, bzs: Any) -> np.ndarray:
        """Vectorised: one observer to many targets. Identical results to ``visible``; cache
        misses are ray-marched together in one NumPy pass."""
        if getattr(self.terrain, "version", 0) != self._ver:
            self._reset()
        n = len(bxs)
        out = np.zeros(n, dtype=bool)
        ka = self._key(ax, ay, az_agl)
        todo: list[tuple[int, tuple]] = []
        c = self._cache
        for i in range(n):
            kb = self._key(float(bxs[i]), float(bys[i]), float(bzs[i]))
            key = (ka, kb) if ka <= kb else (kb, ka)
            v = c.pop(key, None)
            if v is None:
                todo.append((i, key))
            else:
                self.hits += 1
                out[i] = v
                c[key] = v
        if todo:
            self.misses += len(todo)
            vals = self._compute_batch([k for _, k in todo])
            for (i, key), v in zip(todo, vals.tolist()):
                out[i] = v
                self._store(key, bool(v))
        return out

    def cache_info(self) -> dict[str, int]:
        return {"hits": self.hits, "misses": self.misses, "size": len(self._cache), "maxsize": self.cache_size}

    # ---- core -----------------------------------------------------------------------
    def _compute(self, ka: tuple[int, int, int], kb: tuple[int, int, int]) -> bool:
        ra, ca, ba = ka
        rb, cb, bb = kb
        if ra == rb and ca == cb:
            return True
        cell = self._cell
        xa, ya = (ca + 0.5) * cell, (ra + 0.5) * cell
        xb, yb = (cb + 0.5) * cell, (rb + 0.5) * cell
        dx, dy = xb - xa, yb - ya
        D = math.hypot(dx, dy)
        ha = self._elev[ra, ca] + ALT_BANDS[ba]
        hb = self._elev[rb, cb] + ALT_BANDS[bb]
        n = int(math.ceil(D / (0.5 * cell)))
        if n < 2:
            return True
        t = np.arange(1, n, dtype=np.float64) / n
        rows = np.floor((ya + t * dy) / cell).astype(np.intp)
        cols = np.floor((xa + t * dx) / cell).astype(np.intp)
        np.clip(rows, 0, self._elev.shape[0] - 1, out=rows)
        np.clip(cols, 0, self._elev.shape[1] - 1, out=cols)
        g = self._surf[rows, cols]
        own = ((rows == ra) & (cols == ca)) | ((rows == rb) & (cols == cb))
        if own.any():
            g = np.where(own, self._elev[rows, cols], g)
        s = t * D
        g = g + s * (D - s) / self._two_kr
        line = ha + (hb - ha) * t
        return bool(np.all(g < line))

    def _compute_batch(self, keys: list[tuple]) -> np.ndarray:
        """Vectorised version of ``_compute`` over many (ka, kb) keys (padded sample matrix)."""
        k = np.array([(*a, *b) for a, b in keys], dtype=np.intp)
        ra, ca, ba, rb, cb, bb = (k[:, i] for i in range(6))
        cell = self._cell
        bands = np.asarray(ALT_BANDS)
        xa, ya = (ca + 0.5) * cell, (ra + 0.5) * cell
        dx, dy = (cb - ca) * cell, (rb - ra) * cell
        D = np.hypot(dx, dy)
        ha = self._elev[ra, ca] + bands[ba]
        hb = self._elev[rb, cb] + bands[bb]
        n = np.ceil(D / (0.5 * cell)).astype(np.intp)
        N = int(n.max()) if len(n) else 0
        vis = np.ones(len(keys), dtype=bool)
        if N < 2:
            return vis
        j = np.arange(1, N, dtype=np.float64)[None, :]
        nn = np.maximum(n, 1)[:, None].astype(np.float64)
        t = j / nn
        valid = j < nn
        t = np.where(valid, t, 0.5)
        rows = np.floor((ya[:, None] + t * dy[:, None]) / cell).astype(np.intp)
        cols = np.floor((xa[:, None] + t * dx[:, None]) / cell).astype(np.intp)
        np.clip(rows, 0, self._elev.shape[0] - 1, out=rows)
        np.clip(cols, 0, self._elev.shape[1] - 1, out=cols)
        g = self._surf[rows, cols]
        own = ((rows == ra[:, None]) & (cols == ca[:, None])) | ((rows == rb[:, None]) & (cols == cb[:, None]))
        g = np.where(own, self._elev[rows, cols], g)
        s = t * D[:, None]
        g = g + s * (D[:, None] - s) / self._two_kr
        line = ha[:, None] + (hb - ha)[:, None] * t
        blocked = (g >= line) & valid
        vis = ~blocked.any(axis=1)
        vis |= n < 2
        return vis
