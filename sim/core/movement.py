"""Movement system (Phase.MOVEMENT, name ``core.movement``).

Entities with ``mobility.moving`` follow ``mobility.path`` (waypoints; ``path_idx`` = next one).
Speed this tick, sampled at the current position::

    v = v_base x F_speed x (1 - 0.5 x suppression)

* ground: ``v_base = terrain.effective_speed(...)`` -- road speed x land-cover factor on road
  cells, cross-country speed x land-cover factor elsewhere (if the current cell is impassable,
  25 % of cross-country speed so a unit can leave it along its planned path);
* air: cruise speed, terrain ignored; sea: cruise speed, and a step that would end on land is
  refused (the vessel stops);
* ``F_speed`` = product of SPEED modifiers (built-in ``core.red_speed``; domains add GNSS denial,
  obstacles, fuel state ...).

The entity advances ``v x dt`` metres along the path (possibly past several waypoints), updates
heading and odometer, and emits ``Arrived`` at the final waypoint (status MOVING -> ACTIVE).
"""

from __future__ import annotations

import math
from typing import Any

from sim.core.contracts import Domain, EntityStatus, EventType, ModChannel, Phase


class MovementSystem:
    name = "core.movement"
    phase = Phase.MOVEMENT

    def setup(self, world: Any) -> None:
        pass

    def step(self, world: Any, dt: float) -> None:
        terr = world.terrain
        mods = world.modifiers
        for e in world.alive():
            m = e.mobility
            if m is None or not m.moving:
                continue
            path = m.path
            i = m.path_idx
            if i >= len(path):
                m.moving = False
                continue
            dom = e.platform.domain
            pos = e.pos
            if dom is Domain.AIR:
                base = m.speed_road_mps or m.speed_xc_mps
            elif dom is Domain.SEA or dom is Domain.SUBSURFACE:
                base = m.speed_road_mps or m.speed_xc_mps
            else:
                base = terr.effective_speed(pos.x, pos.y, m.mclass, m.speed_road_mps, m.speed_xc_mps)
                if base <= 0.0:
                    base = 0.25 * (m.speed_xc_mps or m.speed_road_mps)
            v = base * mods.factor(ModChannel.SPEED, e) * (1.0 - 0.5 * e.health.suppression)
            d = v * dt
            if d <= 0.0:
                continue
            x, y = pos.x, pos.y
            x0, y0 = x, y
            n = len(path)
            while d > 1e-9 and i < n:
                tx, ty = path[i]
                seg = math.hypot(tx - x, ty - y)
                if seg <= d:
                    x, y = tx, ty
                    d -= seg
                    i += 1
                else:
                    f = d / seg
                    x += (tx - x) * f
                    y += (ty - y) * f
                    d = 0.0
            if (dom is Domain.SEA or dom is Domain.SUBSURFACE) and not terr.is_water(x, y):
                m.moving = False
                continue
            moved = math.hypot(x - x0, y - y0)
            if moved > 0.0:
                pos.heading = math.atan2(y - y0, x - x0)
                m.distance_m += moved
            pos.x, pos.y = x, y
            m.path_idx = i
            if i >= n:
                m.moving = False
                m.dest = (x, y)
                if e.status is EntityStatus.MOVING:
                    e.status = EntityStatus.ACTIVE
                world.emit(EventType.ARRIVED, side=e.side, actor=e.id, x=x, y=y)


def set_path(e: Any, path: list[tuple[float, float]]) -> bool:
    """Assign a path (first point = current position) and start moving. Returns False if empty."""
    m = e.mobility
    if m is None or not path:
        return False
    pts = [(e.pos.x, e.pos.y)] + [tuple(p) for p in path[1:]] if len(path) > 1 else [(e.pos.x, e.pos.y), tuple(path[0])]
    m.path, m.path_idx, m.dest, m.moving = pts, 1, pts[-1], True
    if e.status in (EntityStatus.ACTIVE, EntityStatus.DEFENDING, EntityStatus.HALTED):
        e.status = EntityStatus.MOVING
    e.posture_prepared = 0.0
    return True
