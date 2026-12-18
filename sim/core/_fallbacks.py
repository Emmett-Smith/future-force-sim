"""Minimal stand-ins used only if a sim-core terrain/API module is missing (import error).

flat open terrain, straight-line paths, brute-force spatial query, constant daytime weather,
always-clear LOS. The engine imports the real modules first (see ``sim/core/world.py``).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import numpy as np

from sim.core.contracts import Entity, MobilityClass, Side

_AIR = (MobilityClass.UAS, MobilityClass.ROTARY, MobilityClass.FIXED_WING)


class FlatTerrain:
    """Everything is the scenario's ``open`` land-cover class at 0 m elevation."""

    def __init__(self, spec: Any):
        self.cell_m = float(spec.terrain.cell_m)
        self.width_m = float(spec.extent.width_m)
        self.height_m = float(spec.extent.height_m)
        self.nx = int(math.ceil(self.width_m / self.cell_m))
        self.ny = int(math.ceil(self.height_m / self.cell_m))
        cls = {c.id: c for c in spec.landcover_classes}
        self._open = cls.get("open") or spec.landcover_classes[0]
        self.elevation = np.zeros((self.ny, self.nx), dtype=np.float32)
        self.landcover = np.full((self.ny, self.nx), self._open.code, dtype=np.uint8)
        self.road_mask = np.zeros((self.ny, self.nx), dtype=bool)
        self.water_mask = np.zeros((self.ny, self.nx), dtype=bool)
        self.concealment_grid = np.full((self.ny, self.nx), self._open.concealment, dtype=np.float32)
        self.cover_grid = np.full((self.ny, self.nx), self._open.cover_pk_mult, dtype=np.float32)
        self.obstruction_grid = np.zeros((self.ny, self.nx), dtype=np.float32)
        self.version = 0

    def in_bounds(self, x: float, y: float) -> bool:
        return 0.0 <= x < self.width_m and 0.0 <= y < self.height_m

    def cell_of(self, x: float, y: float) -> tuple[int, int]:
        return (min(max(int(y // self.cell_m), 0), self.ny - 1), min(max(int(x // self.cell_m), 0), self.nx - 1))

    def cells_of(self, xs: np.ndarray, ys: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        r = np.clip(np.floor(np.asarray(ys) / self.cell_m).astype(int), 0, self.ny - 1)
        c = np.clip(np.floor(np.asarray(xs) / self.cell_m).astype(int), 0, self.nx - 1)
        return r, c

    def center_of(self, row: int, col: int) -> tuple[float, float]:
        return (col + 0.5) * self.cell_m, (row + 0.5) * self.cell_m

    def landcover_at(self, x: float, y: float) -> str:
        return self._open.id

    def elevation_at(self, x: float, y: float) -> float:
        return 0.0

    def is_water(self, x: float, y: float) -> bool:
        return False

    def is_road(self, x: float, y: float) -> bool:
        return False

    def speed_mult(self, x: float, y: float, mclass: MobilityClass) -> float:
        return float(self._open.speed_mult.get(MobilityClass(mclass), 1.0))

    def effective_speed(self, x: float, y: float, mclass: MobilityClass, speed_road: float, speed_xc: float) -> float:
        m = MobilityClass(mclass)
        if m in _AIR:
            return speed_road or speed_xc
        return self.speed_mult(x, y, m) * speed_xc

    def concealment_at(self, x: float, y: float) -> float:
        return float(self._open.concealment)

    def cover_pk_at(self, x: float, y: float) -> float:
        return float(self._open.cover_pk_mult)

    def obstruction_at(self, x: float, y: float) -> float:
        return 0.0


class ClearLOS:
    def __init__(self, terrain: Any = None):
        self.terrain = terrain

    def visible(self, ax: float, ay: float, az: float, bx: float, by: float, bz: float) -> bool:
        return True

    def visible_pos(self, a: Any, b: Any, min_agl_m: float = 2.0) -> bool:
        return True


class StraightPathfinder:
    def __init__(self, terrain: Any, spec: Any):
        self.spec = spec

    def route(self, start_xy, goal_xy, mclass) -> list[tuple[float, float]]:
        return [tuple(start_xy), tuple(goal_xy)]

    def follow_route(self, route_id: str, mclass, start_xy=None) -> list[tuple[float, float]]:
        pts = [tuple(p) for p in self.spec.route(route_id).points]
        if start_xy is None:
            return pts
        d = [math.hypot(p[0] - start_xy[0], p[1] - start_xy[1]) for p in pts]
        i = int(np.argmin(d))
        return [tuple(start_xy)] + pts[i + 1 :] if i + 1 < len(pts) else [tuple(start_xy), pts[-1]]


class BruteSpatialIndex:
    def __init__(self, *args: Any, **kwargs: Any):
        self._ents: list[Entity] = []

    def rebuild(self, entities: Iterable[Entity]) -> None:
        self._ents = [e for e in entities if e.alive]

    def near(self, x: float, y: float, r: float, side: Side | None = None) -> list[Entity]:
        r2 = r * r
        return [e for e in self._ents if (side is None or e.side is side)
                and (e.pos.x - x) ** 2 + (e.pos.y - y) ** 2 <= r2]


@dataclass
class ConstantEnv:
    t: float = 0.0
    is_night: bool = False
    sun_elev_deg: float = 30.0
    visibility_km: float = 10.0
    ceiling_m: float = 1000.0
    wind_mps: float = 5.0
    precip: str = "none"
    sea_state: int = 3
    temp_c: float = 3.0
