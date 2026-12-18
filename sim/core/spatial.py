"""Uniform-grid spatial index for neighbour queries.

Plain-language summary: the AO is divided into square buckets (default 2 km). ``rebuild`` drops
every living entity into the bucket containing it (once per tick); ``near(x, y, r)`` checks only
the buckets overlapping the query circle and returns entities within distance ``r``, optionally
of one side. Results are sorted by entity id so callers iterate in a deterministic order.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any

from sim.core.contracts import Entity, Side


class SpatialIndex:
    def __init__(self, cell_m: float = 2000.0) -> None:
        self.cell_m = float(cell_m)
        self._buckets: dict[tuple[int, int], list[Entity]] = {}
        self._n = 0

    def __len__(self) -> int:
        return self._n

    def rebuild(self, entities: Iterable[Entity] | dict[str, Entity]) -> None:
        if isinstance(entities, dict):
            entities = entities.values()
        b: dict[tuple[int, int], list[Entity]] = {}
        cm = self.cell_m
        n = 0
        for e in entities:
            if not e.alive:
                continue
            k = (int(math.floor(e.pos.x / cm)), int(math.floor(e.pos.y / cm)))
            b.setdefault(k, []).append(e)
            n += 1
        self._buckets = b
        self._n = n

    def near(self, x: float, y: float, r: float, side: Side | None = None) -> list[Entity]:
        """Living entities within distance ``r`` of (x, y) [optionally of ``side``], sorted by id."""
        cm = self.cell_m
        r2 = r * r
        c0, c1 = int(math.floor((x - r) / cm)), int(math.floor((x + r) / cm))
        r0, r1 = int(math.floor((y - r) / cm)), int(math.floor((y + r) / cm))
        out: list[Entity] = []
        b = self._buckets
        if (c1 - c0 + 1) * (r1 - r0 + 1) > len(b):  # huge radius: scan buckets instead
            keys: Any = [k for k in b if c0 <= k[0] <= c1 and r0 <= k[1] <= r1]
        else:
            keys = [(i, j) for i in range(c0, c1 + 1) for j in range(r0, r1 + 1)]
        for k in keys:
            lst = b.get(k)
            if not lst:
                continue
            for e in lst:
                if side is not None and e.side is not side:
                    continue
                dx, dy = e.pos.x - x, e.pos.y - y
                if dx * dx + dy * dy <= r2 and e.alive:
                    out.append(e)
        out.sort(key=lambda e: e.id)
        return out
