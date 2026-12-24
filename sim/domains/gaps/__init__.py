"""Optional features from the team's gap list of 24 December (D-055). Plain-language notes: docs/model_notes/gaps.md.

Nothing here is installed unless its parameter is switched on, so the default model and its event logs are unchanged.
"""

from __future__ import annotations

from typing import Any

from sim.core.contracts import ModChannel


def provide_systems(world: Any) -> list[Any]:
    from sim.domains.gaps import systems as g

    p, out = world.params, []
    if float(p.sof_teams) > 0:
        out.append(g.RaidSystem())
    if float(p.civ_present) > 0:
        out.append(g.CivilianSystem())
    if float(p.cyber_order_delay_min) > 0 or float(p.cyber_port_cut) > 0:
        out.append(g.CyberEffectSystem())
    if float(p.uuv_port_damage) > 0 or float(p.uuv_mine_intensity) > 0:
        out.append(g.UnderwaterSystem())
    if float(p.lr_jam_intensity) > 0:
        g.schedule_long_range_jamming(world)
    if float(p.blue_flight_denial) > 0:
        world.modifiers.register(ModChannel.DETECT_SENSOR, "gaps.air_denial", g.air_denial_factor)
    if any("laser" in e.platform.tags for e in world.entities.values()):
        world.modifiers.register(ModChannel.PK_SHOOTER, "gaps.laser_weather", g.laser_weather_factor)
    if bool(p.task_measures):
        from sim.domains.gaps.measures import MeasuresSystem

        out.append(MeasuresSystem())
    return out
