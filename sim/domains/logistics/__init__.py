"""Logistics domain (owner: sim-core). Plain-language model: docs/model_notes/core.md (Logistics).

``provide_systems`` installs, for both sides and both fidelities:

* ``logistics.reliability`` (Phase.LOGISTICS): random mission-aborting failures of uncrewed,
  non-expendable platforms from their MTBF (``reliability.py``; A-AUT-03 / A-AUT-06);
* ``logistics.supply`` (Phase.LOGISTICS): fuel burn per km for ground vehicles and surface
  vessels, ammunition / fuel resupply from resupply vehicles and Blue's Camp / Port supply points
  (``supply.py``; A-LOG-01), plus the ``logistics.fuel`` SPEED modifier (no fuel -> no movement).
"""

from __future__ import annotations

from typing import Any

from sim.domains.logistics.reliability import ReliabilitySystem
from sim.domains.logistics.supply import SupplySystem, register_modifiers


def provide_systems(world: Any) -> list[Any]:
    register_modifiers(world)
    return [ReliabilitySystem(), SupplySystem()]


__all__ = ["provide_systems", "ReliabilitySystem", "SupplySystem"]
