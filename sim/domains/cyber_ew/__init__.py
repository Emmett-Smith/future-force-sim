"""Cyber / electronic-warfare domain.

``provide_systems(world)`` registers this domain's modifiers and blackboard helpers and returns
its systems:

* :class:`~sim.domains.cyber_ew.ew.EWSystem` (``cyber_ew.ew``, Phase.ENVIRONMENT) - jamming zones
  (JAMMING_COMMS, JAMMING_GNSS) centred on active jammers, optional DECOY zones.
* :class:`~sim.domains.cyber_ew.cyber.CyberSystem` (``cyber_ew.cyber``, Phase.C2) - Poisson cyber
  attacks on enemy C2 nodes producing CYBER_C2 zones (mode delay | degrade | deny).

Modifiers (see :mod:`sim.domains.cyber_ew.modifiers`): ``cyber_ew.jamming`` (COMMS),
``cyber_ew.gnss`` and ``cyber_ew.link`` (PK_SHOOTER), ``cyber_ew.gnss_nav`` (SPEED),
``cyber_ew.radar_jam`` (DETECT_SENSOR), ``cyber_ew.emitting`` (DETECT_TARGET; also enforces
"ESM only sees emitters" when the sensor spec is passed), ``cyber_ew.decoy`` (PK_TARGET).

Blackboard (namespaced ``cyber_ew.*``):

* ``cyber_ew.link_loss``      callable(world, entity) -> bool   (jamming drives link below threshold)
* ``cyber_ew.link_quality``   callable(world, entity) -> float  (1 - jam_comms_effect x I_comms)
* ``cyber_ew.gnss_denial``    callable(world, entity) -> float  (effective GNSS denial 0..1)
* ``cyber_ew.esm_can_detect`` callable(world, target) -> bool   (target is radiating RF)
* ``cyber_ew.is_emitting``    callable(world, entity) -> bool   (actively jamming)
* ``cyber_ew.red_c2_degraded`` float in (0, 1]  (Red coordination factor from Blue offensive cyber)
* ``cyber_ew.c2_effects``     dict node/entity id -> active cyber mode
* ``cyber_ew.active_jammers`` list of emitting entity ids (this tick)
* ``cyber_ew.stats``          counters (jammer-hours, cyber attempts/successes per side, modes)
"""

from __future__ import annotations

from typing import Any

from .common import gnss_denial, jammer_active, link_loss, link_quality
from .cyber import CyberSystem
from .ew import EWSystem, stats
from .modifiers import MODIFIERS, esm_can_detect

__all__ = ["CyberSystem", "EWSystem", "install", "provide_systems", "link_loss", "link_quality", "gnss_denial"]

_INSTALLED_KEY = "cyber_ew.installed"


def install(world: Any) -> None:
    """Register modifiers and publish blackboard helpers (idempotent per world)."""
    if world.blackboard.get(_INSTALLED_KEY):
        return
    for channel, name, fn in MODIFIERS:
        world.modifiers.register(channel, name, fn)
    bb = world.blackboard
    bb["cyber_ew.link_loss"] = link_loss
    bb["cyber_ew.link_quality"] = link_quality
    bb["cyber_ew.gnss_denial"] = gnss_denial
    bb["cyber_ew.esm_can_detect"] = esm_can_detect
    bb["cyber_ew.is_emitting"] = jammer_active
    bb.setdefault("cyber_ew.red_c2_degraded", 1.0)
    bb.setdefault("cyber_ew.c2_effects", {})
    bb.setdefault("cyber_ew.active_jammers", [])
    stats(world)
    bb[_INSTALLED_KEY] = True


def provide_systems(world: Any) -> list[Any]:
    install(world)
    return [EWSystem(), CyberSystem()]
