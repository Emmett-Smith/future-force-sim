"""Electronic-warfare system: projects jamming (and decoy) zones from emitter entities.

Plain-language model
--------------------
Every tick (Phase.ENVIRONMENT, before C2 and sensing), for each alive jammer that is switched on
(see :func:`common.jammer_active`: EW-capable, mission EW_SUPPORT, not in EMCON / reserve / RTB):

* a JAMMING_COMMS zone (degrades the *enemy's* radios and UAS control links) and, for Red by
  default, a JAMMING_GNSS zone (denies the enemy's satellite navigation) are kept centred on the
  emitter, so they move with it;
* zone radius comes from the platform tag ``jam_radius_m:<m>`` (``gnss_jam_radius_m:<m>`` for GNSS)
  or a notional default (10 km ground, 20 km airborne; GNSS radius = 1.5 x comms radius);
* per-platform intensity  i_e = mission intensity x activity(t) x ew_intensity_mult  (clamped
  0..1), where Red's mission intensity defaults to the COA's ``ew_intensity`` and activity(t)
  follows the COA timing (low before preparatory fires, ramping to full at H-hour; an EW-heavy
  COA is at full effort for the whole preparatory window);
* an entity holding n platforms gets zone intensity 1 - (1 - i_e)^n (same as n overlapping
  zones), so losses reduce jamming and AGGREGATE/ENTITY modes agree;
* zones carry ``source_entity`` = the emitter, so the effect registry removes them when the
  emitter dies; this system also removes them when the emitter switches off, and logs exactly
  one EFFECT_STARTED / EFFECT_ENDED per zone.

Optional decoys: alive entities tagged ``decoy`` project a DECOY zone (radius tag
``decoy_radius_m:<m>`` or 1.5 km; intensity 1 - 0.5^n) that dilutes enemy targeting of
friendly entities inside it (see ``modifiers.decoy_factor``).

Bookkeeping: ``world.blackboard["cyber_ew.active_jammers"]`` = sorted list of emitting entity ids
this tick; ``blackboard["cyber_ew.stats"]`` accumulates jammer-hours per side.
"""

from __future__ import annotations

from typing import Any

from sim.core.contracts import EffectKind, EffectZone, Entity, Phase

from .common import (
    DECOY_INTENSITY_PER_PLATFORM,
    DEFAULT_DECOY_RADIUS_M,
    add_zone,
    combine_count,
    emitter_intensity,
    gnss_jam_radius,
    has_tag,
    is_jammer_platform,
    jam_radius,
    jammer_active,
    projects_gnss_jamming,
    remove_zone,
    tag_value,
)

#: Intensity changes smaller than this are not worth an event; zones are updated in place.
_EPS = 1e-9


def stats(world: Any) -> dict[str, Any]:
    return world.blackboard.setdefault(
        "cyber_ew.stats",
        {
            "jammer_hours": {"blue": 0.0, "red": 0.0},
            "cyber_attempts": {"blue": 0, "red": 0},
            "cyber_successes": {"blue": 0, "red": 0},
            "cyber_effects_by_mode": {"delay": 0, "degrade": 0, "deny": 0},
        },
    )


class EWSystem:
    """Jamming / decoy zone lifecycle. Name ``cyber_ew.ew``, Phase.ENVIRONMENT."""

    name = "cyber_ew.ew"
    phase = Phase.ENVIRONMENT

    def __init__(self) -> None:
        self._zones: dict[str, EffectZone] = {}
        self._cand: list[str] = []
        self._cand_n = -1

    def setup(self, world: Any) -> None:
        self._zones = {}
        self._cand, self._cand_n = [], -1
        stats(world)
        world.blackboard.setdefault("cyber_ew.active_jammers", [])

    # ------------------------------------------------------------------ helpers
    def _upsert(self, world: Any, zid: str, kind: EffectKind, e: Entity, radius: float, intensity: float) -> None:
        z = self._zones.get(zid)
        center = (float(e.pos.x), float(e.pos.y))
        if z is not None and not any(r.id == zid for r in world.effects.zones(kind)):
            # registry dropped it (e.g. emitter briefly reported dead); forget and re-add below
            del self._zones[zid]
            z = None
        if z is None:
            z = EffectZone(
                id=zid,
                kind=kind,
                owner=e.side,
                affects=e.side.enemy,
                intensity=intensity,
                t_start=float(world.t),
                center=center,
                radius_m=float(radius),
                source_entity=e.id,
                data={"platform": e.platform.id, "unit": e.unit_id, "count": int(e.health.count)},
            )
            self._zones[zid] = z
            add_zone(world, z, platform=e.platform.id)
            return
        # moving zone: update in place (registry holds the same object)
        z.center = center
        z.radius_m = float(radius)
        if abs(z.intensity - intensity) > _EPS:
            z.intensity = intensity
        z.data["count"] = int(e.health.count)

    def _drop(self, world: Any, zid: str, reason: str) -> None:
        z = self._zones.pop(zid, None)
        if z is not None:
            remove_zone(world, z, reason)

    def _candidates(self, world: Any) -> list[str]:
        """Sorted ids of entities that can ever emit (jammers, decoys); refreshed when the
        entity set changes size (entities are only ever added during a run)."""
        n = len(world.entities)
        if n != self._cand_n:
            self._cand = sorted(
                eid for eid, e in world.entities.items() if is_jammer_platform(e) or has_tag(e, "decoy")
            )
            self._cand_n = n
        return self._cand

    # ------------------------------------------------------------------ step
    def step(self, world: Any, dt: float) -> None:
        t = float(world.t)
        wanted: set[str] = set()
        active: list[str] = []
        st = stats(world)
        for eid in self._candidates(world):
            e = world.entities.get(eid)
            if e is None or not e.alive:
                continue
            if is_jammer_platform(e) and jammer_active(world, e):
                i_e = emitter_intensity(world, e, t)
                i = combine_count(i_e, e.health.count)
                if i > 0.0:
                    active.append(e.id)
                    st["jammer_hours"][e.side.value] = st["jammer_hours"].get(e.side.value, 0.0) + (
                        e.health.count * dt / 3600.0
                    )
                    zid = f"ew:{e.id}:comms"
                    self._upsert(world, zid, EffectKind.JAMMING_COMMS, e, jam_radius(e), i)
                    wanted.add(zid)
                    if projects_gnss_jamming(e):
                        zid = f"ew:{e.id}:gnss"
                        self._upsert(world, zid, EffectKind.JAMMING_GNSS, e, gnss_jam_radius(e), i)
                        wanted.add(zid)
            if has_tag(e, "decoy") and "emcon" not in e.tags:
                zid = f"decoy:{e.id}"
                i = combine_count(DECOY_INTENSITY_PER_PLATFORM, e.health.count)
                radius = tag_value(e, "decoy_radius_m", DEFAULT_DECOY_RADIUS_M) or DEFAULT_DECOY_RADIUS_M
                self._upsert(world, zid, EffectKind.DECOY, e, radius, i)
                wanted.add(zid)
        for zid in sorted(set(self._zones) - wanted):
            src = world.entities.get(self._zones[zid].source_entity or "")
            reason = "emitter_destroyed" if src is None or not src.alive else "emitter_off"
            self._drop(world, zid, reason)
        world.blackboard["cyber_ew.active_jammers"] = active
