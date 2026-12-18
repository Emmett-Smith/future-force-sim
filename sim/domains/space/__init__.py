"""Space domain: periodic, explainable effect layers (see docs/model_notes/space.md).

* ``space.satcom`` (ENVIRONMENT): Blue SATCOM availability timeline -> blackboard
  ``space.satcom_available`` / ``space.satcom_latency_s``; SATCOM_OUTAGE zones.
* ``space.pnt`` (ENVIRONMENT): ``space.alt_pnt`` flag; optional Red wide-area PNT_DEGRADED zone.
* ``space.isr`` (SENSING): satellite passes -> delayed tracks of large/moving formations.
"""

from __future__ import annotations

from typing import Any

from .isr import SpaceISRSystem
from .pnt import PNTSystem
from .satcom import SatcomSystem

__all__ = ["SatcomSystem", "PNTSystem", "SpaceISRSystem", "provide_systems"]


def provide_systems(world: Any) -> list[Any]:
    return [SatcomSystem(), PNTSystem(), SpaceISRSystem()]
