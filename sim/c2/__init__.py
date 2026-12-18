"""Command and control + autonomy package (owner: c2-autonomy).

``provide_systems(world)`` installs ``world.c2`` (:class:`sim.c2.runtime.C2Runtime`), publishes
blackboard hooks and modifiers, and returns the C2 systems in execution order:

* ``c2.comms``           (Phase.C2)     comms graph, succession, Red HQ state
* ``c2.autonomy``        (Phase.C2)     engagement authority, lost-link behaviour, operator load
* ``c2.decision_points`` (Phase.C2)     triggers -> Blue policy -> actions, excursions
* ``c2.orders``          (Phase.C2)     order / control-message delivery with network latency
* ``c2.fusion``          (Phase.FUSION) track sharing latency (kill chain)

Blackboard: ``c2.roe_check`` (callable), ``c2.fusion_installed`` (True), ``c2.links`` (replay links), ``c2.red_hq_alive``,
``c2.issue_order`` (callable for other domains: (world, recipient, Mission, issuer, reason)).
Modifiers (ModChannel.DECISION_LATENCY): ``c2.operator_load`` (Blue HITL), ``c2.red_hq`` (Red).
Exports: :func:`sim.c2.export.decision_matrix`, ``decision_matrix_csv``, ``decision_tree_mermaid``.
"""

from __future__ import annotations

from typing import Any

from sim.c2.autonomy import AutonomySystem, default_lost_link, operator_load_modifier, roe_check
from sim.c2.comms import CommsSystem, red_c2_modifier
from sim.c2.decision_points import DecisionPointSystem
from sim.c2.fusion import FusionSystem
from sim.c2.orders import OrdersSystem
from sim.c2.runtime import C2_CONSTANTS, C2Runtime, c2_assumption_rows
from sim.core.contracts import ModChannel

__all__ = ["provide_systems", "roe_check", "default_lost_link", "C2Runtime", "C2_CONSTANTS", "c2_assumption_rows"]


def provide_systems(world: Any) -> list[Any]:
    rt = C2Runtime()
    world.c2 = rt
    autonomy = AutonomySystem(rt)
    comms = CommsSystem(rt, after_update=[autonomy.refresh])
    orders = OrdersSystem(rt, autonomy)
    dps = DecisionPointSystem(rt, orders, autonomy)
    fusion = FusionSystem(rt)
    world.blackboard["c2.roe_check"] = roe_check
    world.blackboard["c2.fusion_installed"] = True  # disables the engine's default track sharing
    world.blackboard["c2.links"] = []
    world.blackboard["c2.red_hq_alive"] = True
    world.blackboard["c2.issue_order"] = lambda w, recipient, mission, issuer="policy", reason="": orders.issue_order(
        w, recipient, mission, issuer=issuer, reason=reason)
    try:
        world.modifiers.register(ModChannel.DECISION_LATENCY, "c2.operator_load", operator_load_modifier)
        world.modifiers.register(ModChannel.DECISION_LATENCY, "c2.red_hq", red_c2_modifier)
    except Exception:  # noqa: BLE001 - minimal worlds without a registry
        pass
    return [comms, autonomy, dps, orders, fusion]
