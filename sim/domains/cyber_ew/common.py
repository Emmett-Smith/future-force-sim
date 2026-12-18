"""Shared helpers for the cyber/EW domain.

Everything here is a *pure* function of (world state, entity) so that the modifier functions
built on top of it satisfy the ``ModChannel`` contract (cached per entity per tick by the engine).

Notional domain constants (not sensitivity parameters; listed for ASSUMPTIONS.md with ids CE-xx):

* CE-01 ``DEFAULT_JAM_RADIUS_GROUND_M`` = 10 km: radius of a ground jammer's comms-jamming zone
  when the platform has no ``jam_radius_m:<m>`` tag. Order of magnitude of a vehicle-mounted
  tactical VHF/UHF jammer against ground radios (terrain-limited); notional.
* CE-02 ``DEFAULT_JAM_RADIUS_AIR_M`` = 20 km: same for airborne emitters (better line of sight).
* CE-03 ``GNSS_RADIUS_FACTOR`` = 1.5: a GNSS-jamming zone is larger than the comms-jamming zone
  of the same emitter (satellite navigation signals arrive very weak), unless the platform has a
  ``gnss_jam_radius_m:<m>`` tag.
* CE-04 ``DEFAULT_BLUE_JAM_INTENSITY`` = 0.6: per-emitter intensity of a Blue jammer on an
  EW_SUPPORT mission when neither the mission (``params["ew_intensity"]``) nor the platform
  (``jam_intensity:<x>`` tag) specifies one.
* CE-05 ``AUTONOMOUS_LINK_DEPENDENCE`` = 0.5: a shooter at AUTONOMOUS level loses only half as
  much Pk from a degraded control link (onboard terminal autonomy).
"""

from __future__ import annotations

import math
import zlib
from typing import Any

import numpy as np

from sim.core.contracts import (
    AutonomyLevel,
    Category,
    EffectKind,
    EffectZone,
    Entity,
    EntityStatus,
    EventType,
    MissionKind,
    MobilityClass,
    SensorKind,
    Side,
)

PKG = "cyber_ew"

DEFAULT_JAM_RADIUS_GROUND_M = 10_000.0  # CE-01
DEFAULT_JAM_RADIUS_AIR_M = 20_000.0  # CE-02
GNSS_RADIUS_FACTOR = 1.5  # CE-03
DEFAULT_BLUE_JAM_INTENSITY = 0.6  # CE-04
AUTONOMOUS_LINK_DEPENDENCE = 0.5  # CE-05
DEFAULT_DECOY_RADIUS_M = 1_500.0  # CE-06 (optional decoys)
DECOY_INTENSITY_PER_PLATFORM = 0.5  # CE-07 (optional decoys)

RADAR_KINDS = frozenset({SensorKind.AIR_RADAR, SensorKind.GMTI_RADAR, SensorKind.SURFACE_RADAR})
AIR_MCLASSES = frozenset({MobilityClass.UAS, MobilityClass.ROTARY, MobilityClass.FIXED_WING})
# Statuses in which an emitter is switched off (not deployed / not airborne).
SILENT_STATUSES = frozenset(
    {EntityStatus.RESERVE, EntityStatus.RTB, EntityStatus.GROUNDED, EntityStatus.DESTROYED}
)


# --------------------------------------------------------------------------------------
# Parameters, tags, rng
# --------------------------------------------------------------------------------------


def param(world: Any, name: str, default: float) -> float:
    """Read a ModelParams field, falling back to ``default`` if absent (robust to old params)."""
    params = getattr(world, "params", None)
    if params is None:
        return default
    return float(getattr(params, name, default))


def clamp01(x: float) -> float:
    return 0.0 if x <= 0.0 else 1.0 if x >= 1.0 else float(x)


def has_tag(e: Entity, tag: str) -> bool:
    return tag in e.tags or tag in e.platform.tags


def tag_value(e: Entity, key: str, default: float | None = None) -> float | None:
    """Numeric ``key:value`` tag lookup (runtime entity tags first, then platform tags)."""
    prefix = key + ":"
    for source in (sorted(e.tags), e.platform.tags):
        for tag in source:
            if tag.startswith(prefix):
                try:
                    return float(tag[len(prefix):])
                except ValueError:
                    continue
    return default


def child_rng(world: Any, key: str) -> np.random.Generator:
    """Child random stream keyed by a stable name, from the world's RNG tree.

    Supports the sim-core ``RngTree`` API (``child(name)`` / ``stream(name)`` / ``get(name)``)
    and, for unit tests, a bare integer seed or ``numpy.random.SeedSequence``. Callers cache the
    returned generator (one stream per key per run).
    """
    rng = getattr(world, "rng", None)
    for meth in ("child", "stream", "get", "generator", "spawn_named"):
        fn = getattr(rng, meth, None)
        if callable(fn):
            g = fn(key)
            if isinstance(g, np.random.Generator):
                return g
            if hasattr(g, "random"):
                return g  # duck-typed generator
    if isinstance(rng, np.random.SeedSequence):
        entropy = rng.entropy
    elif isinstance(rng, (int, np.integer)):
        entropy = int(rng)
    else:  # pragma: no cover - defensive; sim-core always provides a tree
        raise TypeError(f"world.rng {type(rng)!r} does not provide keyed child streams")
    return np.random.default_rng(np.random.SeedSequence([int(entropy), zlib.crc32(key.encode())]))


# --------------------------------------------------------------------------------------
# Who is emitting?
# --------------------------------------------------------------------------------------


def is_jammer_platform(e: Entity) -> bool:
    """EW-category platforms and anything tagged ``jammer`` can project jamming zones."""
    return e.platform.category is Category.EW or has_tag(e, "jammer")


def jammer_active(world: Any, e: Entity) -> bool:
    """True if ``e`` is radiating jamming this tick.

    Rules: alive; EW-capable; not under EMCON (runtime tag ``emcon``); not in reserve / RTB /
    grounded; mission is EW_SUPPORT. A Red EW platform with no mission yet (before Red tasking
    runs) is treated as on EW_SUPPORT so Red's pre-H-hour jamming exists from the first tick.
    """
    if not e.alive or not is_jammer_platform(e) or e.status in SILENT_STATUSES:
        return False
    if "emcon" in e.tags:
        return False
    m = e.mission
    if m is None:
        return e.side is Side.RED
    return m.kind is MissionKind.EW_SUPPORT


def rf_emitting(world: Any, e: Entity) -> bool:
    """True if ``e`` radiates detectable RF this tick (what passive ESM can detect).

    Emitters: active jammers; platforms tagged ``emitter`` or ``rf_emitter`` (e.g. HQs, SHORAD
    radars); command posts (category C2: continuous radio/data traffic); platforms with an active
    radar sensor; uncrewed aircraft (control/video datalinks). Anything under EMCON (runtime tag
    ``emcon``) or tagged ``passive`` is silent unless it is actively jamming.
    """
    if not e.alive:
        return False
    if jammer_active(world, e):
        return True
    if "emcon" in e.tags or has_tag(e, "passive"):
        return False
    if has_tag(e, "emitter") or has_tag(e, "rf_emitter"):
        return True
    if e.platform.category is Category.C2:
        return True
    if not e.platform.crewed and e.platform.mobility_class is MobilityClass.UAS:
        return True
    return any(s.active and s.spec.kind in RADAR_KINDS for s in e.sensors)


# --------------------------------------------------------------------------------------
# Intensity / radius / time profile
# --------------------------------------------------------------------------------------


def jam_radius(e: Entity) -> float:
    r = tag_value(e, "jam_radius_m")
    if r is not None and r > 0:
        return r
    return DEFAULT_JAM_RADIUS_AIR_M if e.platform.mobility_class in AIR_MCLASSES else DEFAULT_JAM_RADIUS_GROUND_M


def gnss_jam_radius(e: Entity) -> float:
    r = tag_value(e, "gnss_jam_radius_m")
    if r is not None and r > 0:
        return r
    return GNSS_RADIUS_FACTOR * jam_radius(e)


def projects_gnss_jamming(e: Entity) -> bool:
    """Red jammers deny GNSS by default; Blue only with an explicit ``jam_gnss`` tag (Blue
    relies on GNSS itself, so it does not barrage-jam it). ``no_gnss_jam`` disables it."""
    if has_tag(e, "no_gnss_jam"):
        return False
    return e.side is Side.RED or has_tag(e, "jam_gnss")


def red_activity(world: Any, t: float) -> float:
    """Red EW/cyber effort profile a(t) in [0,1] from the COA timing.

    a(t) = ew_pre_h_level                                 before preparatory fires
         = linear ramp from ew_pre_h_level to 1.0         during prep fires (H - prep_fires_h .. H)
         = 1.0                                            from H-hour on
    An EW-heavy COA (tag ``ew`` or ew_intensity >= 0.9) goes to full effort at the start of
    the preparatory-fires window instead of ramping.
    """
    coa = getattr(world, "coa", None)
    if coa is None:
        return 1.0
    h = float(coa.h_hour_h) * 3600.0
    prep = max(float(coa.prep_fires_h), 0.0) * 3600.0
    if t >= h:
        return 1.0
    pre = clamp01(param(world, "ew_pre_h_level", 0.25))
    t_prep = h - prep
    if t < t_prep:
        return pre
    if "ew" in getattr(coa, "tags", ()) or float(coa.ew_intensity) >= 0.9:
        return 1.0
    frac = (t - t_prep) / prep if prep > 0 else 1.0
    return pre + (1.0 - pre) * clamp01(frac)


def emitter_intensity(world: Any, e: Entity, t: float) -> float:
    """Per-platform jamming intensity i_e (before combining the entity's ``count`` platforms).

    Red:  i_e = mission.params["ew_intensity"] (default COA.ew_intensity) x a(t) x ew_intensity_mult
    Blue: i_e = mission.params["ew_intensity"] (default tag jam_intensity, else CE-04) x ew_intensity_mult
    Clamped to [0, 1]. A mission may override the time profile with ``params["activity"]``.
    """
    m = e.mission
    mp = m.params if m is not None else {}
    if e.side is Side.RED:
        coa = getattr(world, "coa", None)
        base = float(mp.get("ew_intensity", coa.ew_intensity if coa is not None else 0.5))
        act = float(mp["activity"]) if "activity" in mp else red_activity(world, t)
    else:
        base = float(mp.get("ew_intensity", tag_value(e, "jam_intensity", DEFAULT_BLUE_JAM_INTENSITY)))
        act = float(mp.get("activity", 1.0))
    return clamp01(base * act * param(world, "ew_intensity_mult", 1.0))


def combine_count(i: float, n: int) -> float:
    """Intensity of n co-located identical emitters: 1 - (1 - i)^n (same rule the effect
    registry uses for overlapping zones, so AGGREGATE (one entity, count=n) and ENTITY
    (n entities, one zone each) agree when the platforms are co-located)."""
    if n <= 0 or i <= 0.0:
        return 0.0
    return clamp01(1.0 - (1.0 - clamp01(i)) ** n)


# --------------------------------------------------------------------------------------
# Effect queries (used by modifiers and published helpers)
# --------------------------------------------------------------------------------------


def comms_jam_intensity(world: Any, e: Entity) -> float:
    return clamp01(world.effects.intensity(EffectKind.JAMMING_COMMS, e.pos.x, e.pos.y, e.side, world.t))


def link_quality(world: Any, e: Entity) -> float:
    """Local radio/control-link quality from jamming: q = 1 - jam_comms_effect x I_comms."""
    return clamp01(1.0 - param(world, "jam_comms_effect", 0.6) * comms_jam_intensity(world, e))


def link_loss(world: Any, e: Entity) -> bool:
    """True if jamming alone drives the entity's link quality below jam_link_loss_threshold.
    Published at ``world.blackboard["cyber_ew.link_loss"]`` for c2 / air (UAS lost link)."""
    return link_quality(world, e) < param(world, "jam_link_loss_threshold", 0.35)


def assured_pnt(world: Any, e: Entity) -> bool:
    """Blue with an assured alternative-PNT service (space domain publishes
    ``blackboard["space.alt_pnt"]``), or any platform tagged ``alt_pnt``."""
    if has_tag(e, "alt_pnt"):
        return True
    return e.side is Side.BLUE and bool(world.blackboard.get("space.alt_pnt", False))


#: Whether this domain's GNSS modifiers also count the space domain's PNT_DEGRADED layer.
#: (Single place for GNSS-denial effects; space should not register separate PK/SPEED
#: modifiers for PNT_DEGRADED, otherwise the effect would be counted twice.)
INCLUDE_PNT_DEGRADED = True


def gnss_denial(world: Any, e: Entity) -> float:
    """Effective GNSS denial g in [0,1] at the entity's position for its side.

    g_raw = 1 - (1 - I_jam_gnss)(1 - I_pnt_degraded);  g = g_raw x (1 - gnss_alt_pnt_mitigation)
    if the entity has assured alternative PNT, else g = g_raw.
    """
    eff = world.effects
    a = eff.intensity(EffectKind.JAMMING_GNSS, e.pos.x, e.pos.y, e.side, world.t)
    b = eff.intensity(EffectKind.PNT_DEGRADED, e.pos.x, e.pos.y, e.side, world.t) if INCLUDE_PNT_DEGRADED else 0.0
    g = 1.0 - (1.0 - clamp01(a)) * (1.0 - clamp01(b))
    if g > 0.0 and assured_pnt(world, e):
        g *= 1.0 - clamp01(param(world, "gnss_alt_pnt_mitigation", 0.7))
    return clamp01(g)


def autonomy_level(e: Entity) -> AutonomyLevel | None:
    return e.autonomy.level if e.autonomy is not None else None


# --------------------------------------------------------------------------------------
# Zone bookkeeping (avoid duplicate EFFECT_STARTED / EFFECT_ENDED events)
# --------------------------------------------------------------------------------------


def _bus_count(world: Any, etype: EventType) -> int:
    """Number of ``etype`` events emitted so far (sim-core's bus keeps per-type counts even when
    ``keep_events=False``; fall back to scanning the kept list)."""
    bus = world.bus
    counts = getattr(bus, "counts", None)
    if isinstance(counts, dict):
        return int(counts.get(etype, 0))
    try:
        return sum(1 for ev in bus.events if ev.type is etype)
    except Exception:  # pragma: no cover
        return 0


def add_zone(world: Any, zone: EffectZone, **extra: Any) -> None:
    """Add a zone and make sure exactly one EFFECT_STARTED is logged for it.

    If the registry already emits EFFECT_STARTED on ``add`` we do not emit again; otherwise we
    emit it here (with the zone's id/kind/owner/affects/intensity and ``extra`` fields).
    """
    n0 = _bus_count(world, EventType.EFFECT_STARTED)
    world.effects.add(zone)
    if _bus_count(world, EventType.EFFECT_STARTED) == n0:
        world.emit(
            EventType.EFFECT_STARTED,
            side=zone.owner,
            actor=zone.source_entity,
            effect=zone.id,
            kind=zone.kind.value,
            affects=zone.affects.value,
            intensity=round(float(zone.intensity), 3),
            radius_m=float(zone.radius_m),
            **extra,
        )


def remove_zone(world: Any, zone: EffectZone, reason: str) -> None:
    """Remove a zone (if still registered) with exactly one EFFECT_ENDED event."""
    present = any(z.id == zone.id for z in world.effects.zones(zone.kind))
    if not present:
        return  # registry already removed it (e.g. emitter died) and logged the end
    n0 = _bus_count(world, EventType.EFFECT_ENDED)
    world.effects.remove(zone.id)
    if _bus_count(world, EventType.EFFECT_ENDED) == n0:
        world.emit(
            EventType.EFFECT_ENDED,
            side=zone.owner,
            actor=zone.source_entity,
            effect=zone.id,
            kind=zone.kind.value,
            reason=reason,
        )


def poisson_inv(u: float, lam: float) -> int:
    """Inverse-CDF Poisson draw from one uniform (fixed rng consumption per tick)."""
    if lam <= 0.0:
        return 0
    k = 0
    p = math.exp(-lam)
    c = p
    while u > c and k < 1000:
        k += 1
        p *= lam / k
        c += p
    return k


def binom_inv(u: float, n: int, p: float) -> int:
    """Inverse-CDF binomial draw from one uniform."""
    if n <= 0 or p <= 0.0:
        return 0
    if p >= 1.0:
        return n
    q = 1.0 - p
    prob = q**n
    c = prob
    k = 0
    while u > c and k < n:
        prob *= (n - k) / (k + 1) * p / q
        k += 1
        c += prob
    return k
