"""Damage system (Phase.DAMAGE, name ``core.damage``) -- the only place platform counts drop,
and the place suppression (temporary loss of effectiveness under fire) is updated.

Suppression ``s`` (0 = fresh, 1 = fully pinned) in plain words: a unit that is being shot at
ducks, stops moving and fires less accurately, whether or not the fire kills anyone; once the
fire lifts it recovers within minutes. Each tick:

1. **Recovery.** ``s <- max(0, min(s x 2^(-dt / half_life), s - suppression_recovery_per_h x dt/3600))``
   -- exponential decay with half-life ``suppression_half_life_min`` [A-ATT-10] plus a slow
   linear floor [A-ATT-08] so that small residues reach zero (whichever removes more).
2. **Losses.** Queued losses (``world.queue_damage``) are applied in queue order. For a hit killing
   ``k`` of ``n`` remaining platforms: ``count <- n - k`` (never below 0, never increases);
   personnel lost = the explicit value if given, else ``round(personnel x k / n)`` (proportional).
3. **Shock.** Every surviving unit that was shot at or lost platforms this tick gets
   ``x = suppression_per_fire x F + suppression_per_loss x k / n`` and
   ``s <- 1 - (1 - s) x exp(-x)`` (rises quickly, saturates at 1). ``F`` is the summed *expected*
   fraction of the unit the incoming fire would kill (recorded by the fidelity resolvers via
   ``world.queue_suppression``), so misses suppress too [A-ATT-09]; realised losses add a
   morale shock on top [A-ATT-07]. Self-inflicted "losses" (expended one-way munitions,
   ``cause`` starting with ``expended``) do not suppress.
4. **Events.** ``Damaged`` (still alive) or ``Destroyed`` (count reached 0; the entity stops moving
   and its status becomes DESTROYED); ``Suppressed`` when suppression rises through 0.5.

Effects of suppression (elsewhere): Pk of the unit's own fire x ``(1 - 0.5 s)`` (modifier
``core.suppression``), speed x ``(1 - 0.5 s)`` (``core.movement``), objective-control combat power
x ``(1 - 0.5 s)``, and Red break-points use ``strength x (1 - red_culm_suppression_weight x s)``
(``sim.red.behavior``).
"""

from __future__ import annotations

import math
from typing import Any

from sim.core.contracts import EntityStatus, EventType, Phase


class DamageSystem:
    name = "core.damage"
    phase = Phase.DAMAGE

    def __init__(self) -> None:
        self._suppressed: dict[str, None] = {}  # ordered set
        self._last_actor: dict[str, str] = {}  # per tick: who last hit each shocked unit (event actor)

    def setup(self, world: Any) -> None:
        pass

    def step(self, world: Any, dt: float) -> None:
        ents = world.entities
        p = world.params
        if self._suppressed:
            rec = float(p.suppression_recovery_per_h) * dt / 3600.0
            hl = max(1e-6, float(getattr(p, "suppression_half_life_min", 10.0)) * 60.0)
            decay = 0.5 ** (dt / hl)
            for eid in list(self._suppressed):
                h = ents[eid].health
                h.suppression = max(0.0, min(h.suppression * decay, h.suppression - rec))
                if h.suppression <= 0.0 or not ents[eid].alive:
                    del self._suppressed[eid]
        q = world.damage_queue
        fire = getattr(world, "suppression_queue", None)
        if not q and not fire:
            return
        world.damage_queue = []
        if fire:
            world.suppression_queue = {}
        spl = float(p.suppression_per_loss)
        spf = float(getattr(p, "suppression_per_fire", 0.0))
        shock: dict[str, float] = {}  # ordered: first-hit order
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
            if k > 0 and h.count > 0 and not str(cause).startswith("expended"):
                shock[e.id] = shock.get(e.id, 0.0) + spl * k / n
                if actor is not None:
                    self._last_actor[e.id] = actor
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
        if fire and spf > 0.0:
            for tid, (frac, actor) in fire.items():
                shock[tid] = shock.get(tid, 0.0) + spf * frac
                if actor is not None:
                    self._last_actor.setdefault(tid, actor)
        for tid, x in shock.items():
            e = ents.get(tid)
            if e is None or not e.alive or x <= 0.0:
                continue
            h = e.health
            s0 = h.suppression
            h.suppression = min(1.0, 1.0 - (1.0 - s0) * math.exp(-x))
            self._suppressed[e.id] = None
            if s0 < 0.5 <= h.suppression:
                world.emit(EventType.SUPPRESSED, side=e.side, actor=self._last_actor.get(e.id), target=e.id,
                           level=round(h.suppression, 4))
        self._last_actor.clear()
        if destroyed:
            world.invalidate()
