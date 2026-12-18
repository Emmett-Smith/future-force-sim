"""Route planning on the terrain raster (A* per mobility class).

Plain-language summary
----------------------
Each mobility class (foot, wheeled, tracked, boats, ...) gets a *cost grid*: the time it takes to
cross one metre of each cell, relative to the class's best road speed:

    cost(cell) = 1 / ( speed_mult[landcover, class] * (1 if road else xc_ratio[class]) )

``speed_mult`` is the scenario land-cover table (0 = impassable, e.g. water for ground vehicles,
land for boats). ``xc_ratio`` is a planning proxy for how much slower a class is off-road than on
a road (wheeled 0.5, tracked 0.7, foot 0.9 -- notional, see PATH_SPEED_PROXY). The movement
system applies the real platform speeds; the planner only needs relative costs.

A* searches the 8-connected grid: an orthogonal step costs ``cell * (c_a + c_b) / 2``, a diagonal
step ``sqrt(2)`` times that, and diagonal steps may not cut the corner of an impassable cell (so
a unit can never slip diagonally through a river). The heuristic is the octile distance times the
cheapest cost on the grid, which never over-estimates, so A* returns a least-cost path. Paths are
simplified by dropping cells where the direction does not change. Results are cached by
(start cell, goal cell, class); the computation depends only on the key, so caching cannot change
outcomes between runs.

Air classes (UAS, rotary, fixed wing) fly straight lines. Boats (surface vessel, subsurface) may
only use water cells. If a start/goal cell is impassable it is snapped to the nearest passable cell
that is reachable (same connected component), so the planner always returns a usable path.
"""

from __future__ import annotations

import heapq
import math
from typing import Any

import numpy as np

from sim.core.contracts import MobilityClass

XY = tuple[float, float]

AIR_CLASSES = frozenset({MobilityClass.UAS, MobilityClass.ROTARY, MobilityClass.FIXED_WING})
WATER_CLASSES = frozenset({MobilityClass.SURFACE_VESSEL, MobilityClass.SUBSURFACE})

#: Off-road / on-road speed ratio used only for path costs (NOTIONAL planning proxy; assumption
#: A-PATH-01 in the sim-core report). Real speeds come from the platform catalog.
PATH_SPEED_PROXY: dict[MobilityClass, float] = {
    MobilityClass.FOOT: 0.9,
    MobilityClass.WHEELED: 0.5,
    MobilityClass.TRACKED: 0.7,
    MobilityClass.STATIC: 1.0,
    MobilityClass.SURFACE_VESSEL: 1.0,
    MobilityClass.SUBSURFACE: 1.0,
}

_SQRT2 = math.sqrt(2.0)


class _Grid:
    """Padded flat cost list + connected-component labels for one mobility class."""

    __slots__ = ("cost", "W", "labels", "cmin", "passable", "pr", "pc")

    def __init__(self, cost2d: np.ndarray) -> None:
        from scipy.ndimage import label

        ny, nx = cost2d.shape
        pad = np.full((ny + 2, nx + 2), np.inf)
        pad[1:-1, 1:-1] = cost2d
        self.W = nx + 2
        self.cost: list[float] = pad.ravel().tolist()
        passable = np.isfinite(cost2d)
        self.passable = passable
        self.labels, _ = label(passable)  # 4-connectivity == reachability (no corner cutting)
        finite = cost2d[passable]
        self.cmin = float(finite.min()) if finite.size else 1.0
        self.pr, self.pc = np.nonzero(passable)


class Pathfinder:
    """A* route planner (see module docstring). ``route`` and ``follow_route`` per PLAN §9."""

    def __init__(self, terrain: Any, spec: Any = None, cache_size: int = 8192) -> None:
        self.terrain = terrain
        self.spec = spec
        self.cache_size = int(cache_size)
        self._reset()

    def _reset(self) -> None:
        self._ver = getattr(self.terrain, "version", 0)
        self._grids: dict[MobilityClass, _Grid] = {}
        self._cache: dict[tuple, tuple[int, ...]] = {}
        self._route_cache: dict[tuple, list[XY]] = {}
        self.n_searches = 0

    def _check_version(self) -> None:
        if getattr(self.terrain, "version", 0) != self._ver:
            self._reset()

    # ---- cost grids -----------------------------------------------------------------
    def cost_grid(self, mclass: MobilityClass) -> np.ndarray:
        """(ny, nx) relative seconds per metre (inf = impassable) for a ground/water class."""
        m = MobilityClass(mclass)
        t = self.terrain
        sm = t.speed_grid(m).astype(np.float64)
        if m in WATER_CLASSES:
            sm = np.where(t.water_mask, sm, 0.0)
        elif m not in AIR_CLASSES:
            ratio = PATH_SPEED_PROXY.get(m, 1.0)
            sm = sm * np.where(t.road_mask, 1.0, ratio)
        with np.errstate(divide="ignore"):
            cost = np.where(sm > 0, 1.0 / np.maximum(sm, 1e-12), np.inf)
        return cost

    def _grid(self, m: MobilityClass) -> _Grid:
        g = self._grids.get(m)
        if g is None:
            g = _Grid(self.cost_grid(m))
            self._grids[m] = g
        return g

    def passable(self, x: float, y: float, mclass: MobilityClass) -> bool:
        m = MobilityClass(mclass)
        if m in AIR_CLASSES:
            return True
        r, c = self.terrain.cell_of(x, y)
        return bool(self._grid(m).passable[r, c])

    def _snap(self, g: _Grid, r: int, c: int, label: int | None = None) -> tuple[int, int] | None:
        """Nearest passable cell (optionally restricted to a connected component)."""
        if g.passable[r, c] and (label is None or g.labels[r, c] == label):
            return r, c
        pr, pc = g.pr, g.pc
        if label is not None:
            sel = g.labels[pr, pc] == label
            pr, pc = pr[sel], pc[sel]
        if pr.size == 0:
            return None
        d2 = (pr - r) ** 2 + (pc - c) ** 2
        k = int(np.argmin(d2))  # argmin returns the first minimum -> deterministic
        return int(pr[k]), int(pc[k])

    # ---- public API -----------------------------------------------------------------
    def route(self, start_xy: XY, goal_xy: XY, mclass: MobilityClass) -> list[XY]:
        """Least-cost path from start to goal as a list of (x, y) waypoints (first = start).

        Air: straight line. Static: [start]. Ground/water: A* on the class cost grid; if the goal
        is impassable/unreachable the path ends at the nearest reachable cell centre.
        """
        self._check_version()
        m = MobilityClass(mclass)
        sx, sy = float(start_xy[0]), float(start_xy[1])
        gx, gy = float(goal_xy[0]), float(goal_xy[1])
        if m in AIR_CLASSES:
            return [(sx, sy), (gx, gy)]
        if m is MobilityClass.STATIC:
            return [(sx, sy)]
        t = self.terrain
        g = self._grid(m)
        rs, cs = t.cell_of(sx, sy)
        rg, cg = t.cell_of(gx, gy)
        s_cell = self._snap(g, rs, cs)
        if s_cell is None:
            return [(sx, sy)]
        lab = int(g.labels[s_cell])
        g_cell = self._snap(g, rg, cg, lab)
        if g_cell is None:
            return [(sx, sy)]
        key = (s_cell, g_cell, m)
        cells = self._cache.pop(key, None)
        if cells is None:
            cells = self._astar(g, s_cell, g_cell)
        self._cache[key] = cells
        if len(self._cache) > self.cache_size:
            del self._cache[next(iter(self._cache))]
        W = g.W
        pts: list[XY] = [(sx, sy)]
        start_exact = (rs, cs) == s_cell
        goal_exact = (rg, cg) == g_cell
        inner = cells[1:-1] if len(cells) > 1 else ()
        if not start_exact:
            inner = cells[:-1] if len(cells) > 1 else cells
        for idx in inner:
            r, c = divmod(idx, W)
            pts.append(t.center_of(r - 1, c - 1))
        if goal_exact:
            pts.append((gx, gy))
        else:
            r, c = divmod(cells[-1], W)
            pts.append(t.center_of(r - 1, c - 1))
        # drop consecutive duplicates
        out = [pts[0]]
        for p in pts[1:]:
            if p != out[-1]:
                out.append(p)
        return out

    def follow_route(self, route_id: str, mclass: MobilityClass, start_xy: XY | None = None) -> list[XY]:
        """Scenario route polyline, densified so ground units stay on passable cells.

        If ``start_xy`` is given the unit joins the route at the segment nearest to it and follows
        it from there to the end. Each leg between consecutive waypoints is an A* path (cached).
        """
        self._check_version()
        if self.spec is None:
            raise ValueError("Pathfinder.follow_route needs the scenario spec")
        m = MobilityClass(mclass)
        route = self.spec.route(route_id)
        pts: list[XY] = [(float(p[0]), float(p[1])) for p in route.points]
        start_key = None
        if start_xy is not None:
            start_key = self.terrain.cell_of(float(start_xy[0]), float(start_xy[1]))
            i = _nearest_segment(pts, (float(start_xy[0]), float(start_xy[1])))
            pts = [(float(start_xy[0]), float(start_xy[1]))] + pts[i + 1:]
        key = (route_id, m, start_key)
        hit = self._route_cache.get(key)
        if hit is not None:
            out = list(hit)
            if start_xy is not None:
                out[0] = (float(start_xy[0]), float(start_xy[1]))
            return out
        if m in AIR_CLASSES or m is MobilityClass.STATIC or len(pts) < 2:
            out = pts if m is not MobilityClass.STATIC else pts[:1]
        else:
            out = []
            for a, b in zip(pts[:-1], pts[1:]):
                leg = self.route(a if not out else out[-1], b, m)
                if out:
                    leg = leg[1:]
                out.extend(leg)
        if len(self._route_cache) > 1024:
            self._route_cache.clear()
        self._route_cache[key] = list(out)
        return out

    # ---- A* ---------------------------------------------------------------------------
    def _astar(self, g: _Grid, s_cell: tuple[int, int], g_cell: tuple[int, int]) -> tuple[int, ...]:
        self.n_searches += 1
        W = g.W
        cost = g.cost
        cell = float(self.terrain.cell_m)
        half = 0.5 * cell
        s = (s_cell[0] + 1) * W + (s_cell[1] + 1)
        goal = (g_cell[0] + 1) * W + (g_cell[1] + 1)
        if s == goal:
            return (s,)
        gr, gc = divmod(goal, W)
        hk = g.cmin * cell
        k2 = (_SQRT2 - 1.0) * hk
        INF = math.inf
        n = len(cost)
        gscore = [INF] * n
        came = [-1] * n
        closed = bytearray(n)
        gscore[s] = 0.0
        # (offset, step factor, corner offset 1, corner offset 2)
        moves = (
            (1, 1.0, 0, 0), (-1, 1.0, 0, 0), (W, 1.0, 0, 0), (-W, 1.0, 0, 0),
            (W + 1, _SQRT2, W, 1), (W - 1, _SQRT2, W, -1), (-W + 1, _SQRT2, -W, 1), (-W - 1, _SQRT2, -W, -1),
        )
        sr, sc = divmod(s, W)
        dr, dc = abs(sr - gr), abs(sc - gc)
        h0 = hk * max(dr, dc) + k2 * min(dr, dc) - hk * 0  # octile
        h0 = hk * (dr + dc) + (k2 - hk) * min(dr, dc)
        heap = [(h0, s)]
        push, pop = heapq.heappush, heapq.heappop
        while heap:
            _, u = pop(heap)
            if u == goal:
                break
            if closed[u]:
                continue
            closed[u] = 1
            gu = gscore[u]
            cu = cost[u]
            for off, step, c1, c2 in moves:
                v = u + off
                cv = cost[v]
                if cv == INF or closed[v]:
                    continue
                if c1 and (cost[u + c1] == INF or cost[u + c2] == INF):
                    continue
                ng = gu + step * half * (cu + cv)
                if ng < gscore[v]:
                    gscore[v] = ng
                    came[v] = u
                    vr, vc = divmod(v, W)
                    a, b = abs(vr - gr), abs(vc - gc)
                    push(heap, (ng + hk * (a + b) + (k2 - hk) * (a if a < b else b), v))
        if came[goal] == -1:
            return (s,)  # unreachable (should not happen: goal snapped into start component)
        path = [goal]
        u = goal
        while u != s:
            u = came[u]
            path.append(u)
        path.reverse()
        return _simplify(path, W)


def _simplify(path: list[int], W: int) -> tuple[int, ...]:
    """Drop cells where the step direction does not change (collinear runs)."""
    if len(path) <= 2:
        return tuple(path)
    out = [path[0]]
    prev = path[1] - path[0]
    for i in range(1, len(path) - 1):
        d = path[i + 1] - path[i]
        if d != prev:
            out.append(path[i])
        prev = d
    out.append(path[-1])
    return tuple(out)


def _nearest_segment(pts: list[XY], p: XY) -> int:
    """Index i of the polyline segment (pts[i], pts[i+1]) closest to p (first on ties)."""
    best, bd = 0, math.inf
    for i, ((x1, y1), (x2, y2)) in enumerate(zip(pts[:-1], pts[1:])):
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy
        tt = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - x1) * dx + (p[1] - y1) * dy) / L2))
        d = math.hypot(p[0] - (x1 + tt * dx), p[1] - (y1 + tt * dy))
        if d < bd - 1e-9:
            best, bd = i, d
    return best


def path_length(path: list[XY]) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(path[:-1], path[1:]))
