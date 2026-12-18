"""Damage system (Phase.DAMAGE, name ``core.damage``) -- the only place platform counts drop.

Each tick:

1. Suppression recovers: ``s <- max(0, s - suppression_recovery_per_h x dt / 3600)``.
2. Queued losses (``world.queue_damage``) are applied in queue order. For a hit killing ``k`` of
   ``n`` remaining platforms: ``count <- n - k`` (never below 0, never increases);
   personnel lost = the explicit value if given, else ``round(personnel x k / n)`` (proportional);
   suppression ``s <- min(1, s + suppression_per_loss x k / n)``.
3. Events: ``Damaged`` (still alive) or ``Destroyed`` (count reached 0; the entity stops moving
   and its status becomes DESTROYED); ``Suppressed`` when suppression rises through 0.5.
"""

from __future__ import annotations

from typing import Any

from sim.core.contracts import EntityStatus, EventType, Phase


class DamageSystem:
    name = "core.damage"
    phase = Phase.DAMAGE

    def __init__(self) -> None:
        self._suppressed: dict[str, None] = {}  # ordered set

    def setup(self, world: Any) -> None:
        pass

    def step(self, world: Any, dt: float) -> None:
        ents = world.entities
        if self._suppressed:
            rec = float(world.params.suppression_recovery_per_h) * dt / 3600.0
            for eid in list(self._suppressed):
                h = ents[eid].health
                h.suppression = max(0.0, h.suppression - rec)
                if h.suppression <= 0.0 or not ents[eid].alive:
                    del self._suppressed[eid]
        q = world.damage_queue
        if not q:
            return
        world.damage_queue = []
        spl = float(world.params.suppression_per_loss)
        destroyed = False
        for tid, killed, actor, cause, pers in q:
            e = ents.get(tid)
            if e is None or not e.alive:
                continue
            h = e.health
            n = h.count
            k = min(max(0, int(killed)), n)
            if pers is not None:
                pl = min(max(0, int(pers)), h.personnel)
            else:
                pl = int(round(h.personnel * k / n)) if n else 0
            if k == 0 and pl == 0:
                continue
            h.count = n - k
            h.personnel -= pl
            if k > 0 and h.count > 0:
                s0 = h.suppression
                h.suppression = min(1.0, s0 + spl * k / n)
                self._suppressed[e.id] = None
                if s0 < 0.5 <= h.suppression:
                    world.emit(EventType.SUPPRESSED, side=e.side, actor=actor, target=e.id, level=h.suppression)
            if h.count == 0:
                e.status = EntityStatus.DESTROYED
                if e.mobility is not None:
                    e.mobility.moving = False
                    e.mobility.path = []
                destroyed = True
                world.emit(EventType.DESTROYED, side=e.side, actor=actor, target=e.id, killed=k,
                           personnel_lost=pl, cause=cause, unit=e.unit_id)
            else:
                world.emit(EventType.DAMAGED, side=e.side, actor=actor, target=e.id, killed=k,
                           remaining=h.count, personnel_lost=pl, cause=cause, unit=e.unit_id)
        if destroyed:
            world.invalidate()
