"""Maritime domain package: Blue sea behaviour, Red minelaying mechanics, sea mines / MCM, port throughput.

See ``sim/domains/maritime/systems.py`` for the equations and docs/model_notes/maritime.md.
"""

from __future__ import annotations

from typing import Any

from sim.domains.maritime.systems import MaritimeBehaviorSystem, MinesSystem, PortSystem


def provide_systems(world: Any) -> list[Any]:
    # Hand-off flag: core.default_behavior then ignores Blue SEA/SUBSURFACE entities.
    world.blackboard["maritime.behavior_installed"] = True
    return [MaritimeBehaviorSystem(), MinesSystem(), PortSystem()]
