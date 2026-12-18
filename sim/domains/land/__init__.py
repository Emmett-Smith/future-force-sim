"""Land domain package (owner: land-domain).

``provide_systems(world)`` installs:

* ``land.behavior`` (Phase.DECISION) -- Blue land-domain behaviour: DEFEND / dig-in / breakpoint
  withdrawal, RESERVE, COUNTERATTACK, UGV screen/defend, movement of all other Blue land entities
  (sets ``blackboard["land.behavior_installed"]`` so the core default skips Blue LAND entities).
* ``land.obstacles`` (Phase.MOVEMENT, after ``core.movement``) -- engineer obstacle belts
  (``EffectKind.OBSTACLE``), Red crossing delay/attrition, breach handshake with Red.
* ``land.fires`` (Phase.ENGAGEMENT) -- claims ``WeaponKind.INDIRECT`` and resolves area fire for
  both sides through the fidelity resolver.
* PK_TARGET modifier ``land.urban_defender`` (see :func:`urban_defender`).

See ``docs/model_notes/land.md`` for the plain-language equations.
"""

from __future__ import annotations

from typing import Any

from sim.core.contracts import Domain, EntityStatus, ModChannel, WeaponKind
from sim.domains.land.behavior import LandBehaviorSystem
from sim.domains.land.fires import IndirectFiresSystem
from sim.domains.land.obstacles import ObstacleSystem


def urban_defender(world: Any, e: Any, spec: Any = None) -> float:
    """PK_TARGET factor for a land unit DEFENDING in urban land cover.

    The core already multiplies Pk by the land-cover ``cover_pk_mult`` c of the target's cell
    (urban 0.6 in the Oland scenario) for every unit, attacker or defender. A defender in a
    town should get the urban-defender multiplier u = ``urban_defender_mult`` [A-ATT-05]
    *instead of* (not on top of) c, so the factor is ``min(1, u / c)``: the net urban effect
    is ``c x min(1, u / c) = min(c, u)``. With the defaults (u = c = 0.6) this adds nothing; it only
    bites when u is set stronger than the land-cover value (e.g. in sensitivity runs).
    Prepared-defence posture is a separate factor (dug in inside buildings stacks)."""
    if e.platform.domain is not Domain.LAND or e.status is not EntityStatus.DEFENDING:
        return 1.0
    if world.terrain.landcover_at(e.pos.x, e.pos.y) != "urban":
        return 1.0
    c = float(world.terrain.cover_pk_at(e.pos.x, e.pos.y))
    u = float(world.params.urban_defender_mult)
    return 1.0 if c <= 0.0 else min(1.0, u / c)


def provide_systems(world: Any) -> list[Any]:
    world.blackboard["land.behavior_installed"] = True
    world.claim_weapon_kind(WeaponKind.INDIRECT, "sim.domains.land")
    world.modifiers.register(ModChannel.PK_TARGET, "land.urban_defender", urban_defender)
    obstacles = ObstacleSystem()
    return [LandBehaviorSystem(obstacles), obstacles, IndirectFiresSystem()]


__all__ = ["provide_systems", "urban_defender", "LandBehaviorSystem", "IndirectFiresSystem", "ObstacleSystem"]
