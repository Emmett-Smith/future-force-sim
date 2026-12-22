"""Red force: COA execution (doctrine behaviour trees), adaptive worst-case search, optional
LLM planner. ``provide_systems(world)`` is the engine hook (see docs/PLAN.md §2.3)."""

from __future__ import annotations

from typing import Any

from sim.core.contracts import ModChannel, Side


def _speed(world: Any, e: Any, spec: Any) -> float:
    """Formation speed factor (march / approach / assault) set by the Red behaviour system.
    coa.speed_mult x params.red_speed_mult is applied separately by ``core.red_speed``."""
    if e.side is not Side.RED:
        return 1.0
    st = e.state.get("red")
    if not st:
        return 1.0
    f = float(st.get("speed_factor", 1.0))
    if world is not None and st.get("formation") in ("approach", "assault"):
        night = float(getattr(world.params, "night_opposed_speed_mult", 1.0))
        if night != 1.0 and bool(getattr(getattr(world, "env", None), "is_night", False)):
            f *= night  # A-RED-12: opposed rates halved at night (ATP 5-0.2-1 Table D-5)
    return f


def _detect(world: Any, e: Any, spec: Any) -> float:
    """Formation detectability factor (column 1.3, deployed 1.0, assault 0.9, halted in cover 0.8)."""
    if e.side is not Side.RED:
        return 1.0
    st = e.state.get("red")
    return float(st.get("detect_factor", 1.0)) if st else 1.0


def provide_systems(world: Any) -> list:
    from sim.red.behavior import RedBehaviorSystem, ensure_allocation

    world.modifiers.register(ModChannel.SPEED, "red.formation", _speed)
    world.modifiers.register(ModChannel.DETECT_TARGET, "red.formation", _detect)
    world.blackboard["red.behavior_installed"] = True
    if getattr(world, "coa", None) is not None and getattr(world, "entities", None):
        ensure_allocation(world)  # split aggregate companies before other systems' setup
    return [RedBehaviorSystem()]
