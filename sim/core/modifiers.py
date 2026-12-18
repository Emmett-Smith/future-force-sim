"""Named multiplicative modifiers per :class:`ModChannel` (implements ``ModifierRegistryLike``).

A modifier is ``fn(world, entity, spec) -> factor`` (1.0 = no effect) registered under a unique
name such as ``"cyber_ew.jamming_pk"``. The combined factor for a channel is the product of all
registered factors (negative results are clipped to 0). ``breakdown()`` returns every named
contribution so each number in the model is explainable.

Caching: ``factor()`` results are cached per tick keyed by (channel, entity id, spec identity);
the engine calls :meth:`new_tick` at the start of every tick, so modifier functions must be pure
functions of the world state at tick start and the entity.

Built-in core modifiers (registered by :func:`register_core_modifiers`, names ``core.*``):

* ``DETECT_SENSOR core.autonomy_pd``  uncrewed observer -> ``autonomy_pd_mult`` (Blue) /
  ``red_autonomy_pd_mult`` (Red). Split by side so "better Blue autonomy" does not also help
  Red drones find Blue.
* ``PK_SHOOTER core.autonomy_pk``     uncrewed shooter at HOTL/AUTONOMOUS -> ``autonomy_pk_mult``
  (Blue) / ``red_autonomy_pk_mult`` (Red).
* ``PK_SHOOTER core.suppression``     shooter -> ``1 - 0.5 * suppression``.
* ``PK_SHOOTER core.red_fires``       Red INDIRECT weapons -> ``red_fires_mult``.
* ``PK_SHOOTER core.red_ad``          Red SAM / AD gun / C-UAS weapons -> ``red_ad_mult``.
* ``PK_TARGET core.prepared_defense`` target -> ``1 - (1 - prepared_defense_mult) * posture_prepared``.
* ``PK_TARGET core.cover``            land target -> land-cover ``cover_pk_mult`` at its location.
* ``SPEED core.red_speed``            Red entity -> ``red_speed_mult * coa.speed_mult``.
"""

from __future__ import annotations

from typing import Any

from sim.core.contracts import (
    AutonomyLevel,
    Domain,
    Entity,
    ModChannel,
    ModifierFn,
    Side,
    WeaponKind,
)


class ModifierRegistry:
    def __init__(self, world: Any):
        self._world = world
        self._fns: dict[ModChannel, list[tuple[str, ModifierFn]]] = {ch: [] for ch in ModChannel}
        self._cache: dict[tuple[ModChannel, str, int], float] = {}

    def register(self, channel: ModChannel, name: str, fn: ModifierFn) -> None:
        lst = self._fns[ModChannel(channel)]
        if any(n == name for n, _ in lst):
            raise ValueError(f"modifier {name!r} already registered on channel {channel}")
        lst.append((name, fn))
        self._cache.clear()

    def unregister(self, channel: ModChannel, name: str) -> None:
        self._fns[channel] = [(n, f) for n, f in self._fns[channel] if n != name]
        self._cache.clear()

    def names(self, channel: ModChannel) -> list[str]:
        return [n for n, _ in self._fns[channel]]

    def new_tick(self) -> None:
        self._cache.clear()

    def factor(self, channel: ModChannel, entity: Entity, spec: Any = None) -> float:
        key = (channel, entity.id, id(spec) if spec is not None else 0)
        v = self._cache.get(key)
        if v is not None:
            return v
        v = 1.0
        w = self._world
        for _n, fn in self._fns[channel]:
            f = fn(w, entity, spec)
            if f != 1.0:
                v *= f if f > 0.0 else 0.0
        self._cache[key] = v
        return v

    def breakdown(self, channel: ModChannel, entity: Entity, spec: Any = None) -> dict[str, float]:
        w = self._world
        return {n: max(0.0, float(fn(w, entity, spec))) for n, fn in self._fns[channel]}


# --------------------------------------------------------------------------------------
# Core built-in modifiers
# --------------------------------------------------------------------------------------

_AUTONOMOUS_ENGAGE = (AutonomyLevel.HUMAN_ON_THE_LOOP, AutonomyLevel.AUTONOMOUS)
_AD_KINDS = (WeaponKind.SAM, WeaponKind.AD_GUN, WeaponKind.C_UAS_KINETIC, WeaponKind.C_UAS_EW)


def _autonomy_pd(world: Any, e: Entity, spec: Any) -> float:
    if e.platform.crewed:
        return 1.0
    p = world.params
    return float(p.red_autonomy_pd_mult if e.side is Side.RED else p.autonomy_pd_mult)


def _autonomy_pk(world: Any, e: Entity, spec: Any) -> float:
    if e.platform.crewed or e.autonomy is None or e.autonomy.level not in _AUTONOMOUS_ENGAGE:
        return 1.0
    p = world.params
    return float(p.red_autonomy_pk_mult if e.side is Side.RED else p.autonomy_pk_mult)


def _suppression_shooter(world: Any, e: Entity, spec: Any) -> float:
    return 1.0 - 0.5 * e.health.suppression


def _red_fires(world: Any, e: Entity, spec: Any) -> float:
    if e.side is Side.RED and spec is not None and getattr(spec, "kind", None) is WeaponKind.INDIRECT:
        return float(world.params.red_fires_mult)
    return 1.0


def _red_ad(world: Any, e: Entity, spec: Any) -> float:
    if e.side is Side.RED and spec is not None and getattr(spec, "kind", None) in _AD_KINDS:
        return float(world.params.red_ad_mult)
    return 1.0


def _prepared(world: Any, e: Entity, spec: Any) -> float:
    p = e.posture_prepared
    if p <= 0.0:
        return 1.0
    return 1.0 - (1.0 - float(world.params.prepared_defense_mult)) * min(1.0, p)


def _cover(world: Any, e: Entity, spec: Any) -> float:
    if e.platform.domain is not Domain.LAND:
        return 1.0
    return float(world.terrain.cover_pk_at(e.pos.x, e.pos.y))


def _red_speed(world: Any, e: Entity, spec: Any) -> float:
    if e.side is not Side.RED:
        return 1.0
    coa_mult = float(getattr(world.coa, "speed_mult", 1.0) or 1.0) if world.coa is not None else 1.0
    return float(world.params.red_speed_mult) * coa_mult


def register_core_modifiers(reg: ModifierRegistry) -> None:
    reg.register(ModChannel.DETECT_SENSOR, "core.autonomy_pd", _autonomy_pd)
    reg.register(ModChannel.PK_SHOOTER, "core.autonomy_pk", _autonomy_pk)
    reg.register(ModChannel.PK_SHOOTER, "core.suppression", _suppression_shooter)
    reg.register(ModChannel.PK_SHOOTER, "core.red_fires", _red_fires)
    reg.register(ModChannel.PK_SHOOTER, "core.red_ad", _red_ad)
    reg.register(ModChannel.PK_TARGET, "core.prepared_defense", _prepared)
    reg.register(ModChannel.PK_TARGET, "core.cover", _cover)
    reg.register(ModChannel.SPEED, "core.red_speed", _red_speed)
