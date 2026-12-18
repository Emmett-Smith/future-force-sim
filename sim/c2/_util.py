"""Small shared helpers for the C2 package (geometry, deterministic randomness, world access).

Everything here is deliberately dependency-light (NumPy only) so the C2 systems stay fast in
entity mode and easy to read.

Deterministic randomness
------------------------
Per-link, per-tick Bernoulli draws (is this radio link up this minute?) use a *counter-based*
generator: ``u = H(base_seed, link_key, tick)`` where ``H`` is the SplitMix64 finaliser and
``base_seed`` is drawn once from the world's RNG tree child stream (keyed by a stable name). This
is equivalent to giving every link its own random stream, but costs nothing per link and does
not depend on how many links exist or the order in which they are visited, so adding an entity
never perturbs another link's draws (PROMPT §5.1 determinism rule).
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from typing import Any

import numpy as np

from sim.core.contracts import RunMetrics

XY = tuple[float, float]

# --------------------------------------------------------------------------------------
# World access helpers (tolerant of small differences in the concrete World implementation)
# --------------------------------------------------------------------------------------


def scenario_spec(world: Any) -> Any:
    """Return the ScenarioSpec from ``world.scenario`` (ScenarioRuntime.spec or the spec itself)."""
    s = getattr(world, "scenario", None)
    return getattr(s, "spec", s)


def run_metrics(world: Any) -> RunMetrics | None:
    """Locate the RunMetrics object being accumulated by the engine (None if not exposed)."""
    m = getattr(world, "metrics", None)
    if isinstance(m, RunMetrics):
        return m
    for attr in ("metrics", "run_metrics", "run", "result", "rm"):
        v = getattr(m, attr, None)
        if isinstance(v, RunMetrics):
            return v
    return None


def stable_u64(name: str) -> int:
    """Stable 64-bit integer from a string (independent of PYTHONHASHSEED)."""
    return int.from_bytes(hashlib.blake2b(name.encode("utf-8"), digest_size=8).digest(), "little")


def child_generator(world: Any, name: str) -> np.random.Generator:
    """Child ``numpy.random.Generator`` keyed by ``name`` from ``world.rng`` (RngTree).

    Tries the common RngTree method names; falls back to deriving a keyed SeedSequence from a
    bare Generator's seed sequence (never draws from a shared stream)."""
    r = getattr(world, "rng", None)
    for meth in ("child", "stream", "get", "spawn", "generator", "for_name", "rng"):
        f = getattr(r, meth, None)
        if callable(f):
            try:
                g = f(name)
            except TypeError:
                continue
            if isinstance(g, np.random.Generator):
                return g
            if hasattr(g, "integers"):
                return g  # type: ignore[return-value]
    if isinstance(r, np.random.Generator):
        ss = getattr(r.bit_generator, "seed_seq", None)
        entropy = getattr(ss, "entropy", 0) if ss is not None else 0
        return np.random.default_rng(np.random.SeedSequence(entropy=entropy, spawn_key=(stable_u64(name) % (2**32),)))
    seed = getattr(r, "seed", 0) if r is not None else 0
    try:
        seed = int(seed)
    except (TypeError, ValueError):
        seed = 0
    return np.random.default_rng(np.random.SeedSequence(entropy=seed, spawn_key=(stable_u64(name) % (2**32),)))


def base_seed(world: Any, name: str) -> int:
    """One 63-bit integer drawn from the child stream ``name`` (used as a counter-RNG key)."""
    return int(child_generator(world, name).integers(0, 2**63 - 1))


_M1 = np.uint64(0xBF58476D1CE4E5B9)
_M2 = np.uint64(0x94D049BB133111EB)
_GOLD = np.uint64(0x9E3779B97F4A7C15)


def splitmix64(x: np.ndarray) -> np.ndarray:
    """Vectorised SplitMix64 finaliser on a uint64 array (wrapping arithmetic)."""
    with np.errstate(over="ignore"):
        z = np.asarray(x, dtype=np.uint64) + _GOLD
        z = (z ^ (z >> np.uint64(30))) * _M1
        z = (z ^ (z >> np.uint64(27))) * _M2
        return z ^ (z >> np.uint64(31))


def counter_uniform(seed: int, keys: np.ndarray, counter: int) -> np.ndarray:
    """Uniform [0,1) per key for a given integer counter (e.g. the tick's second)."""
    k = np.asarray(keys, dtype=np.uint64)
    salt = splitmix64(np.array([np.uint64(seed % (2**64)) ^ np.uint64(counter % (2**64))], dtype=np.uint64))[0]
    h = splitmix64(k ^ salt)
    return (h >> np.uint64(11)).astype(np.float64) * (1.0 / 9007199254740992.0)


def pair_keys(ka: np.ndarray, kb: np.ndarray) -> np.ndarray:
    """Order-independent key for an undirected link between nodes with keys ka, kb."""
    a = np.asarray(ka, dtype=np.uint64)
    b = np.asarray(kb, dtype=np.uint64)
    lo = np.minimum(a, b)
    hi = np.maximum(a, b)
    return splitmix64(lo ^ splitmix64(hi))


# --------------------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------------------


def point_in_polygon(x: float, y: float, poly: Sequence[XY]) -> bool:
    """Ray-casting point-in-polygon test (boundary counts as inside for practical purposes)."""
    inside = False
    n = len(poly)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y):
            xint = (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi
            if x <= xint:
                inside = not inside
        j = i
    return inside


def points_in_polygon(xs: np.ndarray, ys: np.ndarray, poly: Sequence[XY]) -> np.ndarray:
    """Vectorised ray-casting test for many points."""
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    inside = np.zeros(xs.shape, dtype=bool)
    n = len(poly)
    if n < 3:
        return inside
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        cond = (yi > ys) != (yj > ys)
        denom = (yj - yi) if (yj - yi) != 0 else 1e-12
        xint = (xj - xi) * (ys - yi) / denom + xi
        inside ^= cond & (xs <= xint)
        j = i
    return inside


def polygon_centroid(poly: Sequence[XY]) -> XY:
    """Area centroid of a simple polygon (falls back to vertex mean if degenerate)."""
    a = 0.0
    cx = 0.0
    cy = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        cr = x0 * y1 - x1 * y0
        a += cr
        cx += (x0 + x1) * cr
        cy += (y0 + y1) * cr
    if abs(a) < 1e-9:
        return (sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n)
    a *= 0.5
    return (cx / (6 * a), cy / (6 * a))


def dist_to_polyline(x: float, y: float, pts: Sequence[XY]) -> float:
    if len(pts) == 1:
        return math.hypot(x - pts[0][0], y - pts[0][1])
    best = math.inf
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        dx, dy = x1 - x0, y1 - y0
        L2 = dx * dx + dy * dy
        tpar = 0.0 if L2 == 0 else max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / L2))
        px, py = x0 + tpar * dx, y0 + tpar * dy
        best = min(best, math.hypot(x - px, y - py))
    return best


def dist_to_polyline_many(xs: np.ndarray, ys: np.ndarray, pts: Sequence[XY]) -> np.ndarray:
    """Distance from each point to a polyline (vectorised over points)."""
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    P = np.asarray(pts, dtype=float)
    if len(P) == 1:
        return np.hypot(xs - P[0, 0], ys - P[0, 1])
    best = np.full(xs.shape, np.inf)
    for k in range(len(P) - 1):
        x0, y0 = P[k]
        x1, y1 = P[k + 1]
        dx, dy = x1 - x0, y1 - y0
        L2 = dx * dx + dy * dy
        if L2 == 0:
            tpar = np.zeros_like(xs)
        else:
            tpar = np.clip(((xs - x0) * dx + (ys - y0) * dy) / L2, 0.0, 1.0)
        d = np.hypot(xs - (x0 + tpar * dx), ys - (y0 + tpar * dy))
        best = np.minimum(best, d)
    return best


def side_of_polyline_many(xs: np.ndarray, ys: np.ndarray, pts: Sequence[XY]) -> np.ndarray:
    """Signed side (+1 left / -1 right of the polyline direction) of each point, taken from the
    nearest segment. Used for "has this point crossed the phase line?" tests."""
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    P = np.asarray(pts, dtype=float)
    best = np.full(xs.shape, np.inf)
    sign = np.ones(xs.shape)
    for k in range(len(P) - 1):
        x0, y0 = P[k]
        x1, y1 = P[k + 1]
        dx, dy = x1 - x0, y1 - y0
        L2 = dx * dx + dy * dy or 1e-12
        tpar = np.clip(((xs - x0) * dx + (ys - y0) * dy) / L2, 0.0, 1.0)
        d = np.hypot(xs - (x0 + tpar * dx), ys - (y0 + tpar * dy))
        cross = dx * (ys - y0) - dy * (xs - x0)
        s = np.where(cross >= 0, 1.0, -1.0)
        upd = d < best
        best = np.where(upd, d, best)
        sign = np.where(upd, s, sign)
    return sign


def sector_polygon(spec: Any, sector_id: str) -> list[XY] | None:
    for s in getattr(spec, "sectors", []) or []:
        if s.id == sector_id:
            return [tuple(p) for p in s.polygon]  # type: ignore[misc]
    return None


def resolve_xy(spec: Any, ref: Any) -> XY | None:
    """Resolve a position reference to a point.

    Accepts: a PositionRef-like object/dict (named | xy | sector), a named-position id, an
    objective id, a sector id (-> polygon centroid), an [x, y] pair, or None."""
    if ref is None:
        return None
    if isinstance(ref, (list, tuple)) and len(ref) == 2 and all(isinstance(v, (int, float)) for v in ref):
        return (float(ref[0]), float(ref[1]))
    if isinstance(ref, dict):
        if ref.get("xy") is not None:
            return resolve_xy(spec, ref["xy"])
        if ref.get("named"):
            return resolve_xy(spec, ref["named"])
        if ref.get("sector"):
            return resolve_xy(spec, ref["sector"])
        return None
    if hasattr(ref, "named") or hasattr(ref, "xy") or hasattr(ref, "sector"):
        if getattr(ref, "xy", None) is not None:
            return resolve_xy(spec, ref.xy)
        if getattr(ref, "named", None):
            return resolve_xy(spec, ref.named)
        if getattr(ref, "sector", None):
            return resolve_xy(spec, ref.sector)
        return None
    if isinstance(ref, str):
        if spec is None:
            return None
        for p in getattr(spec, "named_positions", []) or []:
            if p.id == ref:
                return (float(p.pos[0]), float(p.pos[1]))
        for o in getattr(spec, "objectives", []) or []:
            if o.id == ref:
                return (float(o.pos[0]), float(o.pos[1]))
        poly = sector_polygon(spec, ref)
        if poly:
            return polygon_centroid(poly)
        for r in getattr(spec, "routes", []) or []:
            if r.id == ref:
                pts = r.points
                return (float(pts[len(pts) // 2][0]), float(pts[len(pts) // 2][1]))
    return None


def name_of(spec: Any, ref: Any) -> str:
    """Human-readable name for a scenario id (named position, objective, sector, PL, route)."""
    if ref is None:
        return "-"
    if isinstance(ref, dict):
        if ref.get("named"):
            return name_of(spec, ref["named"])
        if ref.get("sector"):
            return name_of(spec, ref["sector"])
        if ref.get("xy") is not None:
            x, y = ref["xy"]
            return f"grid ({x / 1000:.1f} km E, {y / 1000:.1f} km N)"
        return str(ref)
    if isinstance(ref, (list, tuple)) and len(ref) == 2:
        return f"grid ({ref[0] / 1000:.1f} km E, {ref[1] / 1000:.1f} km N)"
    if spec is None or not isinstance(ref, str):
        return str(ref)
    for coll in ("named_positions", "objectives", "sectors", "phase_lines", "routes"):
        for item in getattr(spec, coll, []) or []:
            if item.id == ref:
                return item.name
    return ref


def deterministic_offset(entity_id: str, spread_m: float) -> XY:
    """Deterministic dispersion offset for an entity around a unit's ordered point (entity mode)."""
    if spread_m <= 0:
        return (0.0, 0.0)
    h = stable_u64(entity_id)
    ang = (h & 0xFFFF) / 65536.0 * 2 * math.pi
    rad = spread_m * math.sqrt(((h >> 16) & 0xFFFF) / 65536.0)
    return (rad * math.cos(ang), rad * math.sin(ang))
