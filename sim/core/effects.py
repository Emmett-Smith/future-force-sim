"""Effect-zone registry (implements ``EffectRegistryLike``).

Effect zones (jamming, GNSS denial, space ISR passes, cyber, obstacles, mines, smoke, decoys)
are added by domain packages with ``world.effects.add(EffectZone(...))``.

* ``intensity(kind, x, y, affected, t)`` combines every active zone of ``kind`` that covers
  (x, y) and affects ``affected`` as ``1 - prod(1 - i_k)`` (independent partial effects), clipped
  to [0, 1]. The registry does NOT apply ``ModelParams.ew_intensity_mult``; the package that
  creates jamming zones scales their intensity (single point of application).
* Lifecycle (``update`` runs at the start of every tick): a zone emits ``EffectStarted`` when it
  becomes active (immediately in ``add`` if already active), and ``EffectEnded`` when it expires
  (``t >= t_end``), is removed, or its ``source_entity`` is destroyed (then it is deleted).
"""

from __future__ import annotations

from typing import Any

from sim.core.contracts import EffectKind, EffectZone, EventType, Side


class EffectRegistry:
    def __init__(self, world: Any):
        self._world = world
        self._zones: dict[str, EffectZone] = {}
        self._started: dict[str, bool] = {}

    def __len__(self) -> int:
        return len(self._zones)

    # ---- EffectRegistryLike ------------------------------------------------------------
    def add(self, zone: EffectZone) -> None:
        if zone.id in self._zones:
            self.remove(zone.id)
        self._zones[zone.id] = zone
        self._started[zone.id] = False
        if zone.active(self._world.t):
            self._start(zone)

    def remove(self, zone_id: str) -> None:
        z = self._zones.pop(zone_id, None)
        if z is not None and self._started.pop(zone_id, False):
            self._emit(EventType.EFFECT_ENDED, z)
        else:
            self._started.pop(zone_id, None)

    def zones(self, kind: EffectKind | None = None, t: float | None = None) -> list[EffectZone]:
        out = []
        for z in self._zones.values():
            if kind is not None and z.kind is not kind:
                continue
            if t is not None and not z.active(t):
                continue
            out.append(z)
        return out

    def intensity(self, kind: EffectKind, x: float, y: float, affected: Side, t: float) -> float:
        keep = 1.0
        for z in self._zones.values():
            if z.kind is kind and z.affects is affected and z.t_start <= t < z.t_end and z.covers(x, y):
                i = z.intensity
                if i >= 1.0:
                    return 1.0
                if i > 0.0:
                    keep *= 1.0 - i
        return 1.0 - keep

    # ---- lifecycle ---------------------------------------------------------------------
    def update(self) -> None:
        if not self._zones:
            return
        w = self._world
        t = w.t
        ents = w.entities
        for zid in list(self._zones):
            z = self._zones[zid]
            src_dead = False
            if z.source_entity is not None:
                src = ents.get(z.source_entity)
                src_dead = src is None or not src.alive
            if src_dead or t >= z.t_end:
                self.remove(zid)
                continue
            if not self._started[zid] and z.active(t):
                self._start(z)

    def _start(self, z: EffectZone) -> None:
        self._started[z.id] = True
        self._emit(EventType.EFFECT_STARTED, z)

    def _emit(self, et: EventType, z: EffectZone) -> None:
        data: dict[str, Any] = {"effect": z.id, "kind": z.kind.value, "intensity": z.intensity,
                                "affects": z.affects.value}
        if z.center is not None:
            data.update(x=z.center[0], y=z.center[1], radius_m=z.radius_m)
        self._world.emit(et, side=z.owner, actor=z.source_entity, **data)
