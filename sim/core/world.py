"""Concrete simulation world (implements :class:`sim.core.contracts.WorldView`).

Extras beyond the WorldView protocol that systems may rely on:

* ``world.spec`` (RunSpec), ``world.oob`` (RedOOB), ``world.catalog`` (id -> PlatformSpec),
  ``world.tick``, ``world.t_end``, ``world.systems``, ``world.resolver`` (fidelity module with
  ``detect_probability`` / ``resolve_fire`` / ``resolve_area_fire``).
* ``world.scenario`` is the validated :class:`ScenarioSpec`.
* ``world.queue_damage(target_id, killed, actor=, cause=, personnel_lost=None)`` -- applied in
  Phase.DAMAGE by ``core.damage`` (the only place platform counts decrease).
* ``world.queue_suppression(target_id, frac, actor=None)`` -- record suppressive fire: ``frac`` is the
  expected fraction of the target unit the engagement would kill (called by the fidelity
  resolvers for every aimed / area engagement, hit or miss); summed per target and turned into
  suppression by ``core.damage``.
* ``world.los(pos_a, pos_b)`` -- terrain LOS (ground endpoints at 2 m AGL eye/sensor height).
* ``world.terrain`` / ``world.pathing`` / ``world.spatial`` / ``world.env`` (PLAN section 9).
  ``world.spatial.near()`` lazily rebuilds the index once per tick.
* ``world.add_entity(e)``, ``world.units[unit_id] -> [Entity]``, ``world.unit_strength(unit_id)``.
* ``world.claim_weapon_kind(kind, owner)`` / ``world.claimed_kinds``.
* ``world.decision_latency(e)`` = latency_<autonomy level> x DECISION_LATENCY modifiers
  (crewed platforms or no Autonomy component -> human-directed latency).
* ``world.schedule(t, fn, *args)`` -- ``fn(world, *args)`` runs at the start of the tick
  containing ``t`` (deterministic order by (t, seq)).
* ``world.objective_control[obj_id] -> Side`` (maintained by ``core.objectives``).
* ``world.record_engagement(shooter, target_id, kind)`` -- feeds replay-frame engagement lines.
* ``world.position_xy(ref)`` -- resolve a PositionRef / named position / objective id / xy.
"""

from __future__ import annotations

from typing import Any

from sim.core.clock import Scheduler
from sim.core.contracts import (
    AutonomyLevel,
    Entity,
    EventType,
    Fidelity,
    ModChannel,
    Position,
    Side,
    WeaponKind,
)
from sim.core.effects import EffectRegistry
from sim.core.environment import env_at
from sim.core.events import EventBus
from sim.core.los import LineOfSight
from sim.core.modifiers import ModifierRegistry, register_core_modifiers
from sim.core.pathing import Pathfinder
from sim.core.rng import RngTree
from sim.core.spatial import SpatialIndex
from sim.core.terrain import TerrainGrid

_TERRAIN_CACHE: dict[str, tuple[Any, Any, Any]] = {}


def terrain_bundle(scenario: Any) -> tuple[Any, Any, Any]:
    """(terrain, los, pathfinder) for a scenario, shared across runs in a process (their caches
    are pure functions of the terrain). Rebuilt if a previous run mutated the terrain."""
    hit = _TERRAIN_CACHE.get(scenario.id)
    if hit is not None and getattr(hit[0], "version", 0) == 0:
        return hit
    terrain = TerrainGrid.from_scenario(scenario)
    bundle = (terrain, LineOfSight(terrain), Pathfinder(terrain, scenario))
    _TERRAIN_CACHE[scenario.id] = bundle
    return bundle


class _LazySpatial:
    """Wraps the spatial index; rebuilds from alive entities at most once per tick on demand."""

    def __init__(self, world: World, impl: Any):
        self._w = world
        self._impl = impl
        self._stamp: tuple[int, int] | None = None

    def rebuild(self, entities: Any) -> None:
        self._impl.rebuild(entities)
        self._stamp = (self._w.tick, self._w._epoch)

    def near(self, x: float, y: float, r: float, side: Side | None = None) -> list[Entity]:
        st = (self._w.tick, self._w._epoch)
        if self._stamp != st:
            self._impl.rebuild(self._w.alive())
            self._stamp = st
        return self._impl.near(x, y, r, side)


_LATENCY_FIELD = {
    AutonomyLevel.HUMAN_DIRECTED: "latency_human_directed_s",
    AutonomyLevel.HUMAN_IN_THE_LOOP: "latency_hitl_s",
    AutonomyLevel.HUMAN_ON_THE_LOOP: "latency_hotl_s",
    AutonomyLevel.AUTONOMOUS: "latency_autonomous_s",
}


class World:
    def __init__(self, *, spec: Any, params: Any, scenario: Any, design: Any, coa: Any, oob: Any,
                 catalog: dict[str, Any], dt: float, t_end: float):
        self.spec = spec
        self.params = params
        self.scenario = scenario
        self.design = design
        self.coa = coa
        self.oob = oob
        self.catalog = catalog
        self.fidelity: Fidelity = Fidelity(spec.fidelity)
        self.dt = float(dt)
        self.t_end = float(t_end)
        self.tick = 0
        self.entities: dict[str, Entity] = {}
        self.units: dict[str, list[Entity]] = {}
        self.tracks: dict[Side, dict[str, Any]] = {Side.BLUE: {}, Side.RED: {}, Side.NEUTRAL: {}}
        self.orders: list[Any] = []
        self.rng = RngTree(spec.seed)
        self.bus = EventBus(clock=lambda: self.tick * self.dt, keep_events=spec.keep_events)
        self.effects = EffectRegistry(self)
        self.modifiers = ModifierRegistry(self)
        register_core_modifiers(self.modifiers)
        self.metrics: Any = None
        self.c2: Any = None
        self.blackboard: dict[str, Any] = {}
        self.terrain, self._los, self.pathing = terrain_bundle(scenario)
        self.spatial = _LazySpatial(self, SpatialIndex())
        self.env: Any = env_at(scenario, 0.0)
        from sim.fidelity import resolver_for

        self.resolver = resolver_for(self.fidelity)
        self.scheduler = Scheduler()
        self.claimed_kinds: dict[WeaponKind, str] = {}
        self.damage_queue: list[tuple[str, int, str | None, str, int | None]] = []
        self.suppression_queue: dict[str, tuple[float, str | None]] = {}
        self.systems: list[Any] = []
        self.objective_control: dict[str, Side] = {}
        self.engagement_log: list[dict[str, Any]] = []
        self.collect_engagements = False
        self.engine: Any = None
        self._epoch = 0
        self._alive_cache: tuple[tuple[int, int], list[Entity]] | None = None

    # ---- time ----------------------------------------------------------------------------
    @property
    def t(self) -> float:
        return self.tick * self.dt

    def invalidate(self) -> None:
        """Mark cached views (alive list, spatial index) stale."""
        self._epoch += 1

    # ---- WorldView -----------------------------------------------------------------------
    def alive(self, side: Side | None = None) -> list[Entity]:
        st = (self.tick, self._epoch)
        c = self._alive_cache
        if c is None or c[0] != st:
            c = (st, [e for e in self.entities.values() if e.alive])
            self._alive_cache = c
        if side is None:
            return c[1]
        return [e for e in c[1] if e.side is side]

    def queue_damage(self, target_id: str, killed: int, *, actor: str | None, cause: str,
                     personnel_lost: int | None = None) -> None:
        if killed > 0 or (personnel_lost or 0) > 0:
            self.damage_queue.append((target_id, int(killed), actor, cause, personnel_lost))

    def queue_suppression(self, target_id: str, frac: float, actor: str | None = None) -> None:
        if frac > 0.0:
            prev = self.suppression_queue.get(target_id)
            self.suppression_queue[target_id] = (frac + prev[0], prev[1]) if prev else (float(frac), actor)

    def los(self, a: Position, b: Position) -> bool:
        return self._los.visible_pos(a, b, 2.0)

    def add_entity(self, entity: Entity) -> None:
        if entity.id in self.entities:
            raise ValueError(f"duplicate entity id {entity.id}")
        self.entities[entity.id] = entity
        self.units.setdefault(entity.unit_id, []).append(entity)
        self.invalidate()

    def claim_weapon_kind(self, kind: WeaponKind, owner: str) -> None:
        kind = WeaponKind(kind)
        prev = self.claimed_kinds.get(kind)
        if prev is not None and prev != owner:
            raise ValueError(f"weapon kind {kind.value} already claimed by {prev}")
        self.claimed_kinds[kind] = owner

    def decision_latency(self, entity: Entity) -> float:
        level = AutonomyLevel.HUMAN_DIRECTED
        if entity.autonomy is not None and not entity.platform.crewed:
            level = entity.autonomy.level
        base = float(getattr(self.params, _LATENCY_FIELD[level]))
        extra = 0.0
        if entity.side is Side.BLUE and level.ordinal <= 1:  # a human approves each shot (A-CY-05)
            extra = float(self.blackboard.get("gaps.order_delay_s", 0.0))
        return base * self.modifiers.factor(ModChannel.DECISION_LATENCY, entity) + extra

    def emit(self, type: EventType, *, side: Side | None = None, actor: str | None = None,
             target: str | None = None, **data: Any):
        return self.bus.emit(type, side=side, actor=actor, target=target, **data)

    # ---- extras --------------------------------------------------------------------------
    def schedule(self, t: float, fn: Any, *args: Any) -> int:
        return self.scheduler.schedule(t, fn, *args)

    def unit_strength(self, unit_id: str) -> float:
        ents = self.units.get(unit_id, ())
        ini = sum(e.health.initial for e in ents)
        return sum(e.health.count for e in ents) / ini if ini else 0.0

    def record_engagement(self, shooter: Entity, target_id: str, kind: Any) -> None:
        if self.collect_engagements:
            tgt = self.entities.get(target_id)
            self.engagement_log.append({
                "t": self.t, "shooter": shooter.id, "target": target_id,
                "kind": getattr(kind, "value", kind), "side": shooter.side.value,
                "x1": shooter.pos.x, "y1": shooter.pos.y,
                "x2": tgt.pos.x if tgt else None, "y2": tgt.pos.y if tgt else None,
            })

    def position_xy(self, ref: Any) -> tuple[float, float]:
        """Resolve PositionRef | named position id | objective id | (x, y)."""
        if isinstance(ref, (tuple, list)):
            return float(ref[0]), float(ref[1])
        if isinstance(ref, str):
            return self._named(ref)
        if getattr(ref, "xy", None) is not None:
            return float(ref.xy[0]), float(ref.xy[1])
        if getattr(ref, "named", None):
            return self._named(ref.named)
        if getattr(ref, "sector", None):
            for s in self.scenario.sectors:
                if s.id == ref.sector:
                    xs = [p[0] for p in s.polygon]
                    ys = [p[1] for p in s.polygon]
                    return sum(xs) / len(xs), sum(ys) / len(ys)
            raise KeyError(f"unknown sector {ref.sector!r}")
        raise ValueError(f"cannot resolve position {ref!r}")

    def _named(self, name: str) -> tuple[float, float]:
        sc = self.scenario
        for p in sc.named_positions:
            if p.id == name:
                return float(p.pos[0]), float(p.pos[1])
        for o in sc.objectives:
            if o.id == name:
                return float(o.pos[0]), float(o.pos[1])
        raise KeyError(f"unknown named position {name!r}")
