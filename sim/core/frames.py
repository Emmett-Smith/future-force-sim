"""Replay frames matching ``sim/api/schema.py`` Frame / EntityFrame.

``make_frame(world)`` snapshots every entity (destroyed ones included, with status), active
effect zones, C2 links (``blackboard["c2.links"]``: list of {a, b, quality}), objective control,
engagements since the previous frame (``world.engagement_log``), current tracks per side and
Blue sensor footprints (max sensor range per entity).
"""

from __future__ import annotations

from typing import Any

from sim.core.contracts import Side


def make_frame(world: Any) -> dict[str, Any]:
    t = world.t
    ents = []
    foot = []
    for e in world.entities.values():
        p = e.pos
        ents.append({
            "id": e.id, "unit_id": e.unit_id, "name": e.name, "side": e.side.value,
            "platform": e.platform.id, "domain": e.platform.domain.value, "category": e.platform.category.value,
            "mobility_class": e.platform.mobility_class.value, "crewed": e.platform.crewed,
            "x": round(p.x, 1), "y": round(p.y, 1), "z": round(p.z, 1), "heading": round(p.heading, 3),
            "count": e.health.count, "initial": e.health.initial, "status": e.status.value,
            "autonomy": e.autonomy.level.value if e.autonomy else None,
            "connected": e.comms.connected if e.comms else True,
        })
        if e.side is Side.BLUE and e.sensors and e.alive:
            best = max(e.sensors, key=lambda s: s.spec.range_m)
            foot.append({"id": e.id, "x": round(p.x, 1), "y": round(p.y, 1), "radius_m": best.spec.range_m,
                         "kind": best.spec.kind.value})
    effects = []
    for z in world.effects.zones(t=t):
        effects.append({"id": z.id, "kind": z.kind.value, "owner": z.owner.value, "affects": z.affects.value,
                        "x": z.center[0] if z.center else None, "y": z.center[1] if z.center else None,
                        "radius_m": z.radius_m, "intensity": z.intensity})
    eng = world.engagement_log
    world.engagement_log = []
    return {
        "t": t,
        "entities": ents,
        "effects": effects,
        "links": list(world.blackboard.get("c2.links", []) or []),
        "objectives": {k: v.value for k, v in world.objective_control.items()},
        "engagements": eng,
        "tracks": {s.value: list(world.tracks[s].keys()) for s in (Side.BLUE, Side.RED)},
        "sensor_footprints": foot,
    }
