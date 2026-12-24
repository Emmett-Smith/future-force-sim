"""Geometry and bookkeeping shared by the optional gap-list systems (D-055)."""

from __future__ import annotations

import math
from typing import Any

PORT_FACTORS = "port.damage_factors"  # blackboard: source -> share of port throughput left (read by maritime.port)
INFRA = "civil.infra_damage"  # blackboard: source -> share of infrastructure lost


def point_in_polygon(x: float, y: float, poly: list[Any]) -> bool:
    inside, n = False, len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _seg_dist(x: float, y: float, a: Any, b: Any) -> float:
    vx, vy = b[0] - a[0], b[1] - a[1]
    l2 = vx * vx + vy * vy or 1.0
    u = min(1.0, max(0.0, ((x - a[0]) * vx + (y - a[1]) * vy) / l2))
    return math.hypot(x - a[0] - u * vx, y - a[1] - u * vy)


class BuiltUp:
    """The scenario's urban features: circles (towns) and polygons (the city)."""

    def __init__(self, scenario: Any, *, zones: list[Any] | None = None):
        """``zones``: keep only features whose centre lies in one of these polygons."""
        self.areas: list[tuple[str, list[tuple[float, float]], float]] = []
        for f in getattr(getattr(scenario, "terrain", None), "features", None) or []:
            if f.kind != "urban":
                continue
            pts = [(float(p[0]), float(p[1])) for p in f.points]
            cx, cy = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
            if zones is None or any(point_in_polygon(cx, cy, z) for z in zones):
                self.areas.append((f.id, pts, float((f.params or {}).get("radius_m", 0.0))))

    def name_at(self, x: float, y: float, buffer_m: float = 0.0) -> str | None:
        for fid, pts, r in self.areas:
            if len(pts) < 3:
                if any(math.hypot(x - px, y - py) <= r + buffer_m for px, py in pts):
                    return fid
            elif point_in_polygon(x, y, pts) or (buffer_m > 0 and any(
                    _seg_dist(x, y, pts[i], pts[(i + 1) % len(pts)]) <= buffer_m for i in range(len(pts)))):
                return fid
        return None


def road_distance(scenario: Any, x: float, y: float) -> float:
    return min((_seg_dist(x, y, a, b) for r in scenario.roads for a, b in zip(r.points[:-1], r.points[1:])), default=math.inf)


def set_port_damage(world: Any, source: str, frac: float) -> None:
    """``source`` has destroyed ``frac`` of port throughput (replaces that source's earlier value)."""
    world.blackboard.setdefault(PORT_FACTORS, {})[source] = min(1.0, max(0.0, 1.0 - frac))


def set_infra_damage(world: Any, source: str, frac: float) -> None:
    """Share of the defended infrastructure ``source`` has destroyed; sources combine as 1 - prod(1 - x)."""
    d = world.blackboard.setdefault(INFRA, {})
    d[source] = min(1.0, max(0.0, frac))
    keep = 1.0
    for v in d.values():
        keep *= 1.0 - v
    if world.metrics is not None:
        world.metrics.extra["civil.infrastructure_damage_frac"] = 1.0 - keep
