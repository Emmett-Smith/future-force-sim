"""Air domain (owner: air-domain). Plain-language model: docs/model_notes/air.md.

``provide_systems`` installs Blue AND Red air behaviour:
* ``air.behavior`` (DECISION): sorties / weather grounding / ISR and strike orbits
  (``sortie.py``), plus the ``air.availability`` DETECT_SENSOR / PK_SHOOTER modifiers and the
  ``air.grounded`` PK_TARGET modifier;
* ``air.loitering`` (ENGAGEMENT): claims ``WeaponKind.LOITERING`` -- single-use munition stocks,
  launch-rate limits, flight time, link and terminal air-defence intercepts (``loitering.py``).
Air defence / C-UAS / air-to-ground fire against tracks uses the generic engagement.
"""

from __future__ import annotations

from typing import Any

from sim.core.contracts import WeaponKind
from sim.domains.air.loitering import LoiteringSystem
from sim.domains.air.sortie import AirBehaviorSystem, register_modifiers
from sim.domains.air.swarm import SwarmSystem


def provide_systems(world: Any) -> list[Any]:
    world.blackboard["air.behavior_installed"] = True
    world.claim_weapon_kind(WeaponKind.LOITERING, "air.loitering")
    register_modifiers(world)
    systems: list[Any] = [AirBehaviorSystem(), LoiteringSystem()]
    if float(getattr(world.params, "owa_swarm_size", 0.0)) > 0:  # excursion geran_swarm (D-052)
        systems.append(SwarmSystem())
    return systems
