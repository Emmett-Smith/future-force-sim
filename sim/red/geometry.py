"""Small planar-geometry helpers used by the Red doctrine (pure Python, no world access).

* :class:`Polyline` - arc-length parameterised route polyline: project a point onto it
  (``s`` = distance along the route, ``d`` = lateral offset), get the point at ``s``, and cut
  sub-paths between two arc-length positions. Red units measure "progress along their axis"
  with ``s``.
* :func:`x_of_line_at` / :func:`crossed_line` - Red attacks east -> west; a phase line is a
  roughly north-south polyline and a point has "crossed" it when it lies west of the line at
  the point's northing. (Assumption documented in docs/model_notes/red.md.)
"""

from __future__ import annotations

import math
from collections.abc import Sequence

XY = tuple[float, float]


class Polyline:
    __slots__ = ("pts", "cum", "length")

    def __init__(self, pts: Sequence[Sequence[float]]):
        self.pts: list[XY] = [(float(p[0]), float(p[1])) for p in pts]
        if not self.pts:
            raise ValueError("empty polyline")
        cum = [0.0]
        for (x0, y0), (x1, y1) in zip(self.pts, self.pts[1:]):
            cum.append(cum[-1] + math.hypot(x1 - x0, y1 - y0))
        self.cum = cum
        self.length = cum[-1]

    @property
    def start(self) -> XY:
        return self.pts[0]

    @property
    def end(self) -> XY:
        return self.pts[-1]

    def project(self, x: float, y: float) -> tuple[float, float]:
        """Return (s, d): arc length of the closest point on the polyline and the distance to it."""
        if len(self.pts) == 1:
            return 0.0, math.hypot(x - self.pts[0][0], y - self.pts[0][1])
        best_s, best_d2 = 0.0, math.inf
        for i in range(len(self.pts) - 1):
            x0, y0 = self.pts[i]
            x1, y1 = self.pts[i + 1]
            dx, dy = x1 - x0, y1 - y0
            seg2 = dx * dx + dy * dy
            u = 0.0 if seg2 <= 0 else max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / seg2))
            px, py = x0 + u * dx, y0 + u * dy
            d2 = (x - px) ** 2 + (y - py) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best_s = self.cum[i] + u * math.sqrt(seg2)
        return best_s, math.sqrt(best_d2)

    def point_at(self, s: float) -> XY:
        if s <= 0.0:
            return self.pts[0]
        if s >= self.length:
            return self.pts[-1]
        # linear scan is fine: routes have ~10 vertices
        for i in range(len(self.pts) - 1):
            if self.cum[i + 1] >= s:
                seg = self.cum[i + 1] - self.cum[i]
                u = 0.0 if seg <= 0 else (s - self.cum[i]) / seg
                x0, y0 = self.pts[i]
                x1, y1 = self.pts[i + 1]
                return (x0 + u * (x1 - x0), y0 + u * (y1 - y0))
        return self.pts[-1]

    def sub_path(self, s0: float, s1: float) -> list[XY]:
        """Waypoints from arc length s0 to s1 (either direction), endpoints included."""
        s0 = max(0.0, min(self.length, s0))
        s1 = max(0.0, min(self.length, s1))
        out: list[XY] = [self.point_at(s0)]
        if s1 >= s0:
            out.extend(p for p, c in zip(self.pts, self.cum) if s0 < c < s1)
        else:
            out.extend(p for p, c in reversed(list(zip(self.pts, self.cum))) if s1 < c < s0)
        end = self.point_at(s1)
        if math.hypot(end[0] - out[-1][0], end[1] - out[-1][1]) > 1e-6:
            out.append(end)
        return out


def x_of_line_at(pts: Sequence[Sequence[float]], y: float) -> float:
    """x of a (roughly north-south) polyline at northing y (linear interpolation, clamped)."""
    p = sorted(((float(a), float(b)) for a, b in pts), key=lambda q: q[1])
    if y <= p[0][1]:
        return p[0][0]
    if y >= p[-1][1]:
        return p[-1][0]
    for (x0, y0), (x1, y1) in zip(p, p[1:]):
        if y0 <= y <= y1:
            if y1 == y0:
                return min(x0, x1)
            return x0 + (y - y0) / (y1 - y0) * (x1 - x0)
    return p[-1][0]


def crossed_line(pts: Sequence[Sequence[float]], x: float, y: float) -> bool:
    """True if (x, y) lies west of the phase line (Red attacks westward)."""
    return x < x_of_line_at(pts, y)


def dist(a: Sequence[float], b: Sequence[float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])
