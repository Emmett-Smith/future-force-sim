"""Cyber/EW modifier functions (registered on ``world.modifiers`` by :func:`install`).

Each function returns a multiplicative factor (1.0 = no effect) and is a pure function of the
world state at tick start and the entity (plus the sensor/weapon spec where the channel passes
one), as required by ``contracts.ModChannel``.

| Channel        | Name                   | Factor                                                         |
|----------------|------------------------|----------------------------------------------------------------|
| COMMS          | cyber_ew.jamming       | q = 1 - jam_comms_effect x I_comms(pos, own side)               |
| PK_SHOOTER     | cyber_ew.gnss          | requires_gnss weapons: 1 - (1 - gnss_denial_pk_mult) x g        |
| PK_SHOOTER     | cyber_ew.link          | requires_link weapons: q (AUTONOMOUS: 1 - 0.5 x (1 - q))        |
| SPEED          | cyber_ew.gnss_nav      | gnss_dependent platforms: 1 - (1 - gnss_denial_speed_mult) x g  |
| DETECT_SENSOR  | cyber_ew.radar_jam     | radar sensors: 1 - radar_jam_effect x I_comms(observer)         |
| DETECT_TARGET  | cyber_ew.emitting      | active jammer: x emitter_detect_mult; ESM vs non-emitter: 0     |
| PK_TARGET      | cyber_ew.decoy         | inside own-side decoy field: 1 - (1 - decoy_pk_mult) x I_decoy  |

g = effective GNSS denial (JAMMING_GNSS combined with PNT_DEGRADED, reduced by assured alt-PNT).
"""

from __future__ import annotations

from typing import Any

from sim.core.contracts import AutonomyLevel, EffectKind, Entity, ModChannel, SensorKind

from .common import (
    AUTONOMOUS_LINK_DEPENDENCE,
    RADAR_KINDS,
    autonomy_level,
    clamp01,
    comms_jam_intensity,
    gnss_denial,
    jammer_active,
    link_quality,
    param,
    rf_emitting,
)


def comms_factor(world: Any, e: Entity, spec: Any = None) -> float:
    """COMMS link-quality factor from enemy comms jamming at the entity's position."""
    return link_quality(world, e)


def gnss_pk_factor(world: Any, e: Entity, spec: Any = None) -> float:
    """PK_SHOOTER: GNSS-guided weapons lose effectiveness under GNSS denial at the shooter."""
    if spec is None or not getattr(spec, "requires_gnss", False):
        return 1.0
    g = gnss_denial(world, e)
    if g <= 0.0:
        return 1.0
    return clamp01(1.0 - (1.0 - param(world, "gnss_denial_pk_mult", 0.5)) * g)


def link_pk_factor(world: Any, e: Entity, spec: Any = None) -> float:
    """PK_SHOOTER: weapons needing an operator datalink are degraded by comms jamming at the
    shooter. AUTONOMOUS shooters only depend on the link half as much (CE-05)."""
    if spec is None or not getattr(spec, "requires_link", False):
        return 1.0
    q = link_quality(world, e)
    if q >= 1.0:
        return 1.0
    if autonomy_level(e) is AutonomyLevel.AUTONOMOUS:
        return clamp01(1.0 - AUTONOMOUS_LINK_DEPENDENCE * (1.0 - q))
    return q


def gnss_speed_factor(world: Any, e: Entity, spec: Any = None) -> float:
    """SPEED: GNSS-dependent navigation slows under GNSS denial."""
    if not e.platform.gnss_dependent:
        return 1.0
    g = gnss_denial(world, e)
    if g <= 0.0:
        return 1.0
    return clamp01(1.0 - (1.0 - param(world, "gnss_denial_speed_mult", 0.85)) * g)


def radar_jam_factor(world: Any, e: Entity, spec: Any = None) -> float:
    """DETECT_SENSOR: radars inside enemy jamming detect less well (comms-jamming zones are used
    as the proxy for the enemy's electronic attack footprint)."""
    if spec is None or getattr(spec, "kind", None) not in RADAR_KINDS:
        return 1.0
    i = comms_jam_intensity(world, e)
    if i <= 0.0:
        return 1.0
    return clamp01(1.0 - param(world, "radar_jam_effect", 0.3) * i)


def emitting_factor(world: Any, e: Entity, spec: Any = None) -> float:
    """DETECT_TARGET: active jammers are easier to find (RF direction-finding cue, any sensor);
    a passive ESM sensor can only detect targets that are radiating RF.

    The ESM rule needs the observing sensor's spec; it is applied when the engine passes the
    SensorSpec to DETECT_TARGET modifiers (see docs/model_notes/cyber_ew.md). The same rule is
    also exposed as :func:`esm_can_detect` for sensing code that filters candidates directly.
    """
    if getattr(spec, "kind", None) is SensorKind.ESM and not rf_emitting(world, e):
        return 0.0
    if jammer_active(world, e):
        return max(1.0, param(world, "emitter_detect_mult", 1.75))
    return 1.0


def esm_can_detect(world: Any, target: Entity) -> bool:
    """Public helper (``blackboard["cyber_ew.esm_can_detect"]``): may a passive ESM sensor
    detect ``target`` this tick?"""
    return rf_emitting(world, target)


def decoy_factor(world: Any, e: Entity, spec: Any = None) -> float:
    """PK_TARGET: enemy fire against an entity inside its own side's decoy field is diluted."""
    i = world.effects.intensity(EffectKind.DECOY, e.pos.x, e.pos.y, e.side.enemy, world.t)
    if i <= 0.0:
        return 1.0
    return clamp01(1.0 - (1.0 - param(world, "decoy_pk_mult", 0.8)) * clamp01(i))


#: (channel, name, fn) - registration table used by :func:`sim.domains.cyber_ew.install`.
MODIFIERS: tuple[tuple[ModChannel, str, Any], ...] = (
    (ModChannel.COMMS, "cyber_ew.jamming", comms_factor),
    (ModChannel.PK_SHOOTER, "cyber_ew.gnss", gnss_pk_factor),
    (ModChannel.PK_SHOOTER, "cyber_ew.link", link_pk_factor),
    (ModChannel.SPEED, "cyber_ew.gnss_nav", gnss_speed_factor),
    (ModChannel.DETECT_SENSOR, "cyber_ew.radar_jam", radar_jam_factor),
    (ModChannel.DETECT_TARGET, "cyber_ew.emitting", emitting_factor),
    (ModChannel.PK_TARGET, "cyber_ew.decoy", decoy_factor),
)
