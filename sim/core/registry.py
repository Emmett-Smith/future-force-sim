"""System registry: core systems + ``provide_systems(world)`` from every provider package.

Packages without ``provide_systems`` are skipped; import errors propagate (a broken domain
package must fail loudly). Systems run sorted by ``(phase, name)`` -- deterministic, and names
must be unique.
"""

from __future__ import annotations

import importlib
from typing import Any

from sim.core.contracts import Phase
from sim.core.damage import DamageSystem
from sim.core.default_behavior import DefaultBehaviorSystem
from sim.core.engagement import EngagementSystem
from sim.core.environment import EnvironmentSystem
from sim.core.metrics import MetricsSystem
from sim.core.movement import MovementSystem
from sim.core.objectives import ObjectivesSystem
from sim.core.sensing import SensingSystem

PROVIDERS = [
    "sim.fidelity",
    "sim.domains.land",
    "sim.domains.air",
    "sim.domains.maritime",
    "sim.domains.space",
    "sim.domains.cyber_ew",
    "sim.domains.logistics",
    "sim.c2",
    "sim.red",
    "sim.domains.gaps",
]


class EffectsLifecycleSystem:
    """Starts / ends effect zones (expiry, dead emitters) at the start of each tick."""

    name = "core.effects"
    phase = Phase.ENVIRONMENT

    def setup(self, world: Any) -> None:
        pass

    def step(self, world: Any, dt: float) -> None:
        world.effects.update()


def core_systems(world: Any) -> list[Any]:
    return [EffectsLifecycleSystem(), EnvironmentSystem(), SensingSystem(), DefaultBehaviorSystem(),
            MovementSystem(), EngagementSystem(), DamageSystem(), ObjectivesSystem(), MetricsSystem()]


def collect_systems(world: Any, providers: list[str] | None = None) -> list[Any]:
    systems = core_systems(world)
    for name in PROVIDERS if providers is None else providers:
        mod = importlib.import_module(name)
        fn = getattr(mod, "provide_systems", None)
        if fn is None:
            continue
        systems.extend(fn(world) or [])
    names = [s.name for s in systems]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise ValueError(f"duplicate system names: {dup}")
    systems.sort(key=lambda s: (int(s.phase), s.name))
    return systems
