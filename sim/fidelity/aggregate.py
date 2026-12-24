"""AGGREGATE fidelity resolvers (also the shared detection / Pk math used by ENTITY mode).

Plain-language model (every symbol is a YAML value or a ``ModelParams`` field)
=============================================================================

Detection (one sensor on an observer looking at one target)
-----------------------------------------------------------
Effective range ``R_eff`` -- how far this sensor can see *this* target *now*::

    R_eff = range_m                     nominal max range vs. a medium target in clear weather
          x signature^e                 e = 1/4 for radars (radar range equation: R ~ sigma^1/4),
                                        e = 1/2 for everything else (apparent size ~ R^-2)
          x F_env(kind)                 VISUAL: min(1, vis/visibility_ref_km), x night_visual_mult at night
                                        EO_IR:  sqrt(min(1, vis/visibility_ref_km)), x night_eoir_mult at night
                                        others: 1
          x C_eff                       land targets, for VISUAL/EO_IR/GMTI/ACOUSTIC/SPACE_* sensors:
                                        C_eff = clip(1 - (1 - concealment) x concealment_mult, 0.05, 1)
                                        with ``concealment`` from the land-cover class under the target
          x M                           moving target: moving_detect_mult; a GMTI radar cannot see a
                                        stationary land target (M = 0)

Per-look probability, with ``u = slant_range / R_eff``::

    p = pd x max(0, 1 - u^2) x F_sensor x F_target x pd_mult        (clipped to [0, 1])

``F_sensor`` / ``F_target`` are the products of the named modifiers on channels DETECT_SENSOR /
DETECT_TARGET (the built-in ``core.autonomy_pd`` makes F_sensor include ``autonomy_pd_mult`` for
Blue uncrewed observers and ``red_autonomy_pd_mult`` for Red ones; jamming, smoke, EMCON, ... are
registered by domain packages).
Domain filter: each sensor kind detects a default set of domains (``DEFAULT_DETECTS``) unless the
YAML ``detects`` whitelist says otherwise; air radars ignore air targets below
``min_alt_target_m``; space and cyber entities are never detectable.

Probability that the *unit* is detected during one tick (AGGREGATE, no line of sight)::

    P = 1 - (1 - p) ^ ( sqrt(n_obs) x looks x sqrt(n_tgt) )

``looks = max(1, dt / scan_interval_s)``; ``n_obs`` / ``n_tgt`` are the platform counts of the
observing and observed units. The square roots are a diminishing-returns assumption: platforms
in one unit look at overlapping sectors, and a bigger formation is easier -- but not
proportionally easier -- to spot. In ENTITY mode both counts are 1, so the same formula reduces
to ``1 - (1 - p)^looks`` and line of sight is additionally required (see ``entity.py``).

Effective single-shot kill probability (both fidelities)
--------------------------------------------------------
::

    Pk_eff = pk[target_class] x pk_mult x F_shooter x F_target x S

* ``F_shooter`` = product of PK_SHOOTER modifiers (built-ins: shooter suppression ``1 - 0.5 s``,
  ``autonomy_pk_mult`` (Blue) / ``red_autonomy_pk_mult`` (Red) for uncrewed HOTL/AUTONOMOUS
  shooters, ``red_fires_mult`` /
  ``red_ad_mult`` for Red indirect / air-defence weapons; domains add GNSS / link effects).
* ``F_target`` = product of PK_TARGET modifiers (built-ins: prepared defence
  ``1 - (1 - prepared_defense_mult) x posture_prepared`` and the land-cover ``cover_pk_mult``).
* ``S`` = ``unobserved_fire_mult`` if the shooter's side has no *current* track on the target
  (last detection older than ``track_current_s``), else 1.

AGGREGATE aimed fire (direct fire, ATGM, AD, C-UAS, ...): ``shots`` shots spread over the
``n_t`` platforms of the target unit kill::

    kills ~ Binomial(n_t, 1 - exp(-shots x Pk_eff / n_t))

(each target platform receives on average shots/n_t shots -- the expected kills grow with the
number of *shooters*, i.e. Lanchester square-law-like behaviour, and saturate at n_t.)

AGGREGATE area fire (indirect)::

    a_lethal = pi x lethal_radius_m^2 x Pk_eff x area_fire_mult     lethal area of one round
    A_unit   = pi x spread_m^2                                      footprint of the target unit
    kills ~ Binomial(n_t, 1 - exp(-rounds x a_lethal / A_unit))

``spread_m`` is the target unit's dispersion radius from the design / OOB position (default
400 m). Expected kills are proportional to the target *density* n_t / A_unit (Lanchester
linear-law-like): dispersed units suffer less from area fire.

Suppressive fire: every aimed or area engagement also reports the *expected* fraction of the
target unit it would kill (``1 - exp(-shots x Pk_eff / n_t)`` aimed, ``1 - exp(-rounds x a_lethal /
A_unit)`` area -- the binomial probabilities above) via ``world.queue_suppression``; ``core.damage``
turns it into suppression whether or not anything was killed (A-ATT-09).

Randomness: ``world.rng.stream("fire", shooter_id)`` (one persistent stream per shooter).
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from sim.core.contracts import Domain, Entity, ModChannel, SensorKind, SensorSpec, WeaponKind, WeaponSpec

# ---- sensor kind groupings ---------------------------------------------------------------
KINDS: list[SensorKind] = list(SensorKind)
KIND_INDEX: dict[SensorKind, int] = {k: i for i, k in enumerate(KINDS)}
RADAR_KINDS = frozenset({SensorKind.GMTI_RADAR, SensorKind.AIR_RADAR, SensorKind.SURFACE_RADAR,
                         SensorKind.SPACE_SAR})
CONCEAL_KINDS = frozenset({SensorKind.VISUAL, SensorKind.EO_IR, SensorKind.GMTI_RADAR,
                           SensorKind.ACOUSTIC, SensorKind.SPACE_EO, SensorKind.SPACE_SAR})
#: sensor kinds that need terrain line of sight in ENTITY mode
LOS_KINDS = frozenset({SensorKind.VISUAL, SensorKind.EO_IR, SensorKind.GMTI_RADAR,
                       SensorKind.AIR_RADAR, SensorKind.SURFACE_RADAR, SensorKind.ESM})
#: weapon kinds that need line of sight in ENTITY mode
LOS_WEAPON_KINDS = frozenset({WeaponKind.DIRECT_FIRE, WeaponKind.ATGM, WeaponKind.AD_GUN, WeaponKind.SAM,
                              WeaponKind.C_UAS_KINETIC, WeaponKind.C_UAS_EW, WeaponKind.NAVAL_GUN,
                              WeaponKind.AIR_TO_GROUND})

DOMAIN_BIT: dict[Domain, int] = {Domain.LAND: 1, Domain.AIR: 2, Domain.SEA: 4, Domain.SUBSURFACE: 8,
                                 Domain.SPACE: 0, Domain.CYBER: 0}
_NAME_BIT = {"land": 1, "air": 2, "sea": 4, "subsurface": 8}
DEFAULT_DETECTS: dict[SensorKind, tuple[str, ...]] = {
    SensorKind.VISUAL: ("land", "sea", "air"),
    SensorKind.EO_IR: ("land", "sea", "air"),
    SensorKind.GMTI_RADAR: ("land", "sea"),
    SensorKind.AIR_RADAR: ("air",),
    SensorKind.SURFACE_RADAR: ("sea",),
    SensorKind.ACOUSTIC: ("land",),
    SensorKind.ESM: ("land", "sea", "air"),
    SensorKind.SONAR: ("sea", "subsurface"),
    SensorKind.SPACE_EO: ("land", "sea"),
    SensorKind.SPACE_SAR: ("land", "sea"),
}
_IS_RADAR = np.array([k in RADAR_KINDS for k in KINDS])
_IS_CONCEAL = np.array([k in CONCEAL_KINDS for k in KINDS])
_IS_GMTI = np.array([k is SensorKind.GMTI_RADAR for k in KINDS])


def detect_mask(spec: SensorSpec) -> int:
    names = spec.detects or DEFAULT_DETECTS.get(spec.kind, ())
    m = 0
    for n in names:
        m |= _NAME_BIT.get(n, 0)
    return m


_SPEC_STATIC: dict[int, tuple[SensorSpec, tuple[float, ...]]] = {}


def _spec_static(s: SensorSpec) -> tuple[float, ...]:
    hit = _SPEC_STATIC.get(id(s))
    if hit is not None and hit[0] is s:
        return hit[1]
    v = (s.range_m, s.pd, float(KIND_INDEX[s.kind]), float(detect_mask(s)),
         s.min_alt_target_m if s.min_alt_target_m is not None else -np.inf)
    _SPEC_STATIC[id(s)] = (s, v)
    return v


def env_factors(world: Any) -> np.ndarray:
    """F_env per sensor kind (array indexed by KIND_INDEX) for the current environment."""
    env, p = world.env, world.params
    vis = min(1.0, max(0.0, float(getattr(env, "visibility_km", 10.0))) / float(p.visibility_ref_km))
    night = bool(getattr(env, "is_night", False))
    f = np.ones(len(KINDS))
    f[KIND_INDEX[SensorKind.VISUAL]] = vis * (p.night_visual_mult if night else 1.0)
    f[KIND_INDEX[SensorKind.EO_IR]] = math.sqrt(vis) * (p.night_eoir_mult if night else 1.0)
    return f


# ---- array builders (shared by the sensing system and the scalar API) ---------------------
class ObsRows:
    """Observer-sensor rows: one row per (observer entity, sensor) scan this tick."""

    __slots__ = ("ents", "specs", "x", "y", "z", "range_m", "pd", "kind", "looks", "n", "fs", "mask",
                 "min_alt", "keys")

    def __init__(self, world: Any, rows: list[tuple[Entity, SensorSpec, float]], sensor_idx: list[int] | None = None):
        mods = world.modifiers
        n = len(rows)
        self.ents = [r[0] for r in rows]
        self.specs = [r[1] for r in rows]
        self.x = np.fromiter((e.pos.x for e in self.ents), float, n)
        self.y = np.fromiter((e.pos.y for e in self.ents), float, n)
        self.z = np.fromiter((e.pos.z for e in self.ents), float, n)
        st = np.array([_spec_static(s) for s in self.specs], dtype=float).reshape(n, 5)
        self.range_m, self.pd, self.min_alt = st[:, 0], st[:, 1], st[:, 4]
        self.kind = st[:, 2].astype(np.int64)
        self.mask = st[:, 3].astype(np.int64)
        self.looks = np.fromiter((r[2] for r in rows), float, n)
        self.n = np.fromiter((e.health.count for e in self.ents), float, n)
        self.fs = np.fromiter((mods.factor(ModChannel.DETECT_SENSOR, e, s) for e, s, _ in rows), float, n)
        if sensor_idx is not None:
            base = world.rng.keys([e.id for e in self.ents])
            with np.errstate(over="ignore"):
                self.keys = base ^ (np.asarray(sensor_idx, dtype=np.uint64) * np.uint64(0xD1B54A32D192ED03))
        else:
            self.keys = None


class TgtCols:
    """Target columns: one column per candidate target entity."""

    __slots__ = ("ents", "x", "y", "z", "sig", "conceal", "moving", "dbit", "is_land", "ft", "n", "keys")

    def __init__(self, world: Any, ents: list[Entity], static: tuple | None = None):
        """``static`` = (sig, dbit, keys) from :meth:`static_cols` for the same entity list."""
        mods = world.modifiers
        n = len(ents)
        self.ents = ents
        self.x = np.fromiter((e.pos.x for e in ents), float, n)
        self.y = np.fromiter((e.pos.y for e in ents), float, n)
        self.z = np.fromiter((e.pos.z for e in ents), float, n)
        if static is None:
            static = TgtCols.static_cols(world, ents)
        self.sig, self.dbit, self.keys = static
        self.is_land = self.dbit == 1
        self.moving = np.fromiter((e.mobility is not None and e.mobility.moving for e in ents), bool, n)
        self.ft = np.fromiter((mods.factor(ModChannel.DETECT_TARGET, e) for e in ents), float, n)
        self.n = np.fromiter((e.health.count for e in ents), float, n)
        terr = world.terrain
        if n:
            r, c = terr.cells_of(self.x, self.y)
            self.conceal = np.asarray(terr.concealment_grid, dtype=float)[r, c]
        else:
            self.conceal = np.ones(0)

    @staticmethod
    def static_cols(world: Any, ents: list[Entity]) -> tuple:
        n = len(ents)
        return (np.fromiter((e.platform.signature for e in ents), float, n),
                np.fromiter((DOMAIN_BIT[e.platform.domain] for e in ents), np.int64, n),
                world.rng.keys([e.id for e in ents]))


def detect_matrix(world: Any, obs: ObsRows, tgt: TgtCols) -> tuple[np.ndarray, np.ndarray]:
    """Return (p, P): per-look probability and per-tick unit detection probability, shape (R, T)."""
    p_ = world.params
    dx = obs.x[:, None] - tgt.x[None, :]
    dy = obs.y[:, None] - tgt.y[None, :]
    dz = obs.z[:, None] - tgt.z[None, :]
    d = np.sqrt(dx * dx + dy * dy + dz * dz)
    is_radar = _IS_RADAR[obs.kind]
    sigf = np.where(is_radar[:, None], np.sqrt(np.sqrt(tgt.sig))[None, :], np.sqrt(tgt.sig)[None, :])
    envf = env_factors(world)[obs.kind]
    c_eff = np.clip(1.0 - (1.0 - tgt.conceal) * float(p_.concealment_mult), 0.05, 1.0)
    c_eff = np.where(tgt.is_land, c_eff, 1.0)
    cf = np.where(_IS_CONCEAL[obs.kind][:, None], c_eff[None, :], 1.0)
    movf = np.where(tgt.moving, float(p_.moving_detect_mult), 1.0)[None, :]
    gmti_blind = _IS_GMTI[obs.kind][:, None] & (tgt.is_land & ~tgt.moving)[None, :]
    r_eff = (obs.range_m * envf)[:, None] * sigf * cf * movf
    r_eff = np.where(gmti_blind, 0.0, r_eff)
    with np.errstate(divide="ignore", invalid="ignore"):
        u = np.where(r_eff > 0.0, d / np.where(r_eff > 0.0, r_eff, 1.0), np.inf)
    curve = np.clip(1.0 - u * u, 0.0, 1.0)
    allowed = (obs.mask[:, None] & tgt.dbit[None, :]) != 0
    allowed &= ~((tgt.dbit[None, :] == 2) & (tgt.z[None, :] < obs.min_alt[:, None]))
    p = (obs.pd * obs.fs * float(p_.pd_mult))[:, None] * curve * tgt.ft[None, :]
    p = np.where(allowed, np.clip(p, 0.0, 1.0), 0.0)
    esm = obs.kind == KIND_INDEX[SensorKind.ESM]
    if esm.any():
        q = _esm_silent(world, tgt)
        if q is not None:
            p = np.where(esm[:, None], p * q[None, :], p)
    expo = (np.sqrt(obs.n) * obs.looks)[:, None] * np.sqrt(tgt.n)[None, :]
    P = 1.0 - np.power(1.0 - p, expo)
    return p, P


def _esm_silent(world: Any, tgt: TgtCols) -> np.ndarray | None:
    """Passive RF sensors against targets that do not radiate (A-EW-20): x ``esm_silent_factor``, or x 0 for a Red unit
    keeping radio silence (A-EW-16). None = no change, which is the default and what every study before D-055 used."""
    f = float(world.params.esm_silent_factor)
    silence = bool(world.blackboard.get("red.radio_silence"))
    if f >= 1.0 and not silence:
        return None
    from sim.domains.cyber_ew.common import rf_emitting

    return np.fromiter((0.0 if silence and e.side.value == "red" and "emcon" in e.tags
                        else (1.0 if f >= 1.0 or rf_emitting(world, e) else f) for e in tgt.ents), float, len(tgt.ents))


def looks_per_tick(spec: SensorSpec, dt: float) -> float:
    return max(1.0, dt / spec.scan_interval_s)


def detect_probability(world: Any, observer: Entity, sensor_spec: SensorSpec, target: Entity, dt: float) -> float:
    """Probability that ``observer``'s sensor detects ``target`` during one tick of length dt
    (AGGREGATE: unit-level, no line of sight). See module docstring for the equations."""
    if not observer.alive or not target.alive:
        return 0.0
    obs = ObsRows(world, [(observer, sensor_spec, looks_per_tick(sensor_spec, dt))])
    tgt = TgtCols(world, [target])
    return float(detect_matrix(world, obs, tgt)[1][0, 0])


# ---- Pk ------------------------------------------------------------------------------------
def track_is_current(world: Any, side: Any, target_id: str) -> bool:
    trk = world.tracks.get(side, {}).get(target_id)
    return trk is not None and (world.t - trk.t_last) <= float(world.params.track_current_s)


def pk_eff(world: Any, shooter: Entity, weapon: WeaponSpec, target: Entity) -> float:
    """Pk_eff (see module docstring)."""
    base = weapon.pk.get(target.platform.target_class.value, 0.0)
    if base <= 0.0:
        return 0.0
    mods = world.modifiers
    pk = (base * float(world.params.pk_mult)
          * mods.factor(ModChannel.PK_SHOOTER, shooter, weapon)
          * mods.factor(ModChannel.PK_TARGET, target))
    if not track_is_current(world, shooter.side, target.id):
        pk *= float(world.params.unobserved_fire_mult)
    return min(1.0, max(0.0, pk))


def unit_footprint_m2(target: Entity) -> float:
    spread = float(target.state.get("core", {}).get("spread_m", 400.0) or 400.0)
    spread = max(spread, 50.0)
    return math.pi * spread * spread


def _fire_rng(world: Any, shooter: Entity) -> np.random.Generator:
    return world.rng.stream("fire", shooter.id)


def suppress(world: Any, shooter: Entity, target: Entity, frac: float) -> None:
    """Report suppressive fire on ``target`` (expected kill fraction ``frac``), if supported."""
    fn = getattr(world, "queue_suppression", None)
    if fn is not None and frac > 0.0:
        fn(target.id, frac, shooter.id)


def resolve_fire(world: Any, shooter: Entity, weapon_spec: WeaponSpec, target: Entity, shots: int) -> int:
    """AGGREGATE aimed fire: kills ~ Binomial(n_t, 1 - exp(-shots * Pk_eff / n_t))."""
    n_t = target.health.count
    if n_t <= 0 or shots <= 0:
        return 0
    pk = pk_eff(world, shooter, weapon_spec, target)
    if pk <= 0.0:
        return 0
    p = 1.0 - math.exp(-shots * pk / n_t)
    suppress(world, shooter, target, p)
    return int(_fire_rng(world, shooter).binomial(n_t, p))


def area_lethal_m2(world: Any, shooter: Entity, weapon_spec: WeaponSpec, target: Entity) -> float:
    r = float(weapon_spec.lethal_radius_m)
    if r <= 0.0:
        return 0.0
    return math.pi * r * r * pk_eff(world, shooter, weapon_spec, target) * float(world.params.area_fire_mult)


def resolve_area_fire(world: Any, shooter: Entity, weapon_spec: WeaponSpec, target: Entity, rounds: float) -> int:
    """AGGREGATE area fire: kills ~ Binomial(n_t, 1 - exp(-rounds * a_lethal / A_unit))."""
    n_t = target.health.count
    if n_t <= 0 or rounds <= 0:
        return 0
    a = area_lethal_m2(world, shooter, weapon_spec, target)
    if a <= 0.0:
        return 0
    p = 1.0 - math.exp(-rounds * a / unit_footprint_m2(target))
    suppress(world, shooter, target, p)
    return int(_fire_rng(world, shooter).binomial(n_t, p))
