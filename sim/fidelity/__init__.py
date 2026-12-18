"""Fidelity resolvers and model-ensemble support.

``resolver_for(fidelity)`` returns the module (``aggregate`` or ``entity``) exposing
``detect_probability``, ``resolve_fire`` and ``resolve_area_fire``; the engine stores it as
``world.resolver``. ``provide_systems`` is the registry hook (no fidelity-specific systems yet).
"""

from __future__ import annotations

from types import ModuleType
from typing import Any

from sim.core.contracts import Fidelity


def resolver_for(fidelity: Fidelity) -> ModuleType:
    if Fidelity(fidelity) is Fidelity.ENTITY:
        from sim.fidelity import entity

        return entity
    from sim.fidelity import aggregate

    return aggregate


def provide_systems(world: Any) -> list:
    return []
