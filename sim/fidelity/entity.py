"""ENTITY fidelity resolvers: individual platforms, line of sight, per-shot Bernoulli.

Same Pd / Pk tables and the same ``Pk_eff`` as AGGREGATE (see ``aggregate.py``), so the two
resolutions agree directionally by construction. Differences:

* Detection: ``P = 1 - (1 - p)^looks`` (counts are 1) AND terrain line of sight
  (``world.los``) is required for line-of-sight sensor kinds (visual, EO/IR, radars, ESM).
* Aimed fire: line of sight required for direct-fire kinds; each shot kills independently with
  probability ``Pk_eff``: ``kills = min(n_t, Binomial(shots, Pk_eff))``.
* Area fire: a round aimed at a platform kills it with probability
  ``q = min(Pk_eff', a_lethal / A_cell)`` where ``a_lethal`` is the round's lethal area (as in
  aggregate) and ``A_cell = pi * spread_m^2 / n_unit`` is the platform's share of its unit's
  footprint -- the expected kills per round then match the aggregate model for the same unit.
* Suppressive fire: as in aggregate, each engagement reports its expected kill fraction
  (aimed ``1 - exp(-shots x Pk_eff / n_t)``, area ``1 - exp(-rounds x q / n_t)``) to
  ``world.queue_suppression``; shots blocked by terrain (no line of sight) do not suppress.
"""

from __future__ import annotations

import math
from typing import Any

from sim.core.contracts import Entity, SensorSpec, WeaponSpec
from sim.fidelity.aggregate import (
    LOS_KINDS,
    LOS_WEAPON_KINDS,
    ObsRows,
    TgtCols,
    _fire_rng,
    area_lethal_m2,
    detect_matrix,
    looks_per_tick,
    pk_eff,
    suppress,
    unit_footprint_m2,
)


def detect_probability(world: Any, observer: Entity, sensor_spec: SensorSpec, target: Entity, dt: float) -> float:
    """Per-tick detection probability incl. line of sight (0 if LOS is blocked)."""
    if not observer.alive or not target.alive:
        return 0.0
    if sensor_spec.kind in LOS_KINDS and not world.los(observer.pos, target.pos):
        return 0.0
    obs = ObsRows(world, [(observer, sensor_spec, looks_per_tick(sensor_spec, dt))])
    return float(detect_matrix(world, obs, TgtCols(world, [target]))[1][0, 0])


def resolve_fire(world: Any, shooter: Entity, weapon_spec: WeaponSpec, target: Entity, shots: int) -> int:
    n_t = target.health.count
    if n_t <= 0 or shots <= 0:
        return 0
    if weapon_spec.kind in LOS_WEAPON_KINDS and not world.los(shooter.pos, target.pos):
        return 0
    pk = pk_eff(world, shooter, weapon_spec, target)
    if pk <= 0.0:
        return 0
    suppress(world, shooter, target, 1.0 - math.exp(-shots * pk / n_t))
    return min(n_t, int(_fire_rng(world, shooter).binomial(int(shots), pk)))


def resolve_area_fire(world: Any, shooter: Entity, weapon_spec: WeaponSpec, target: Entity, rounds: float) -> int:
    n_t = target.health.count
    rounds = int(round(rounds))
    if n_t <= 0 or rounds <= 0:
        return 0
    a = area_lethal_m2(world, shooter, weapon_spec, target)
    if a <= 0.0:
        return 0
    n_unit = max(1, int(target.state.get("core", {}).get("unit_initial", 1) or 1))
    a_cell = unit_footprint_m2(target) / n_unit
    pk_cap = pk_eff(world, shooter, weapon_spec, target) * float(world.params.area_fire_mult)
    q = min(1.0, pk_cap, a / a_cell)
    if q <= 0.0:
        return 0
    suppress(world, shooter, target, 1.0 - math.exp(-rounds * q / n_t))
    return min(n_t, int(_fire_rng(world, shooter).binomial(rounds, q)))


__all__ = ["detect_probability", "resolve_fire", "resolve_area_fire", "math"]
