"""Air behaviour: sorties, weather grounding and orbits (``air.behavior``, Phase.DECISION).

Plain-language model (both sides, both fidelities; constants AIR-xx are notional)
================================================================================
* **Who.** Every AIR-domain entity. Loitering-munition *stocks* (entities carrying a LOITERING
  weapon) sit on the ground at their launch site (altitude 0); Blue stocks move to their
  assigned position once. Everything else is an aircraft flying sorties.
* **Weather.** An air platform is GROUNDED while ``wind > weather_limits.wind_mps`` or
  ``ceiling < weather_limits.ceiling_m`` or ``visibility < weather_limits.visibility_km``
  (``world.env``). Grounded: status GROUNDED, altitude 0, sensors and weapons off, not targetable
  (abstractly recovered to base). It relaunches when the weather is back inside the limits.
  A ``Note`` event records each change.
* **Sortie availability (relay of airframes).** A unit can keep only part of its airframes
  over the area. With endurance ``E``, turnaround ``T`` (× ``battery_turnaround_mult`` [A-LOG-02]
  for uncrewed systems), cruise speed ``v`` and base-to-orbit distance ``d``::

      airborne fraction    A = E / (E + T)
      on-station fraction  S = max(0, E - 2 d / v) / (E + T)

  The entity flies to its orbit and stays there; ``S`` multiplies its sensors' per-look
  detection probability (ModChannel.DETECT_SENSOR) and its weapons' Pk (PK_SHOOTER), i.e. on
  average only a fraction S of the airframes is looking / shooting. Same rule in AGGREGATE and
  ENTITY mode. Red ISR missions may ask for fewer airframes (``params.n_airborne``):
  S × min(1, n_airborne / count). Not endurance-limited (``endurance_h`` null): S = 1.
* **Where.** Orbit point = the element's assigned position if it lies inside the mission's
  sector, else the sector centroid; a named-position area is used directly; otherwise
  ``mission.target_xy`` (Red: screen/aim point, updated by red-ai). The aircraft circles the
  point on a 6-waypoint orbit of radius ``mission.radius_m`` clipped to [800, 3000] m
  (default 1500 m, AIR-01). Armed aircraft on STRIKE / COUNTERATTACK / ATTACK hold a battle
  position short of the point, ``0.6 ×`` their longest air-to-ground range back toward their
  base (AIR-03). RESERVE (mission or status) aircraft return to base and land (altitude 0,
  sensors/weapons off). Entities in LOST_LINK / RTB are left to c2-autonomy.
* **Base.** The entity's start position (launch site / airfield); small UAS tagged
  ``forward_launch`` (Blue) launch from the element's assigned position.
"""

from __future__ import annotations

import math
from typing import Any

from sim.core.contracts import (
    Domain,
    EntityStatus,
    EventType,
    MissionKind,
    ModChannel,
    Phase,
    Side,
    WeaponKind,
)
from sim.core.movement import set_path

NS = "air"
ORBIT_R_DEFAULT, ORBIT_R_MIN, ORBIT_R_MAX = 1500.0, 800.0, 3000.0  # AIR-01
REPATH_M = 500.0  # AIR-02: orbit point must move this far before a new transit is planned
HELO_STANDOFF_FRAC = 0.6  # AIR-03
ARRIVE_M = 150.0
N_ORBIT_WP = 6
_C2_CONTROLLED = (EntityStatus.LOST_LINK, EntityStatus.RTB)
_STRIKE_KINDS = (MissionKind.STRIKE, MissionKind.COUNTERATTACK, MissionKind.ATTACK)


# ---------------------------------------------------------------- pure helpers (unit-tested)
def is_lm_stock(e: Any) -> bool:
    return e.platform.domain is Domain.AIR and any(ws.spec.kind is WeaponKind.LOITERING for ws in e.weapons)


def turnaround_h(rt: Any, params: Any) -> float:
    T = float(rt.turnaround_h or 0.0)
    return T if rt.crewed else T * float(params.battery_turnaround_mult)


def airborne_fraction(rt: Any, params: Any) -> float:
    E = rt.endurance_h
    if not E:
        return 1.0
    return E / (E + turnaround_h(rt, params))


def on_station_fraction(rt: Any, params: Any, transit_m: float) -> float:
    E = rt.endurance_h
    if not E:
        return 1.0
    v = rt.speed_xc_mps
    tr_h = 2.0 * transit_m / v / 3600.0 if v > 0 else 0.0
    return max(0.0, E - tr_h) / (E + turnaround_h(rt, params))


def weather_violation(env: Any, limits: dict[str, float]) -> str | None:
    if not limits or env is None:
        return None
    w = limits.get("wind_mps")
    if w is not None and float(env.wind_mps) > w:
        return "wind"
    c = limits.get("ceiling_m")
    if c is not None and float(env.ceiling_m) < c:
        return "ceiling"
    v = limits.get("visibility_km")
    if v is not None and float(env.visibility_km) < v:
        return "visibility"
    return None


def point_in_poly(x: float, y: float, poly: list[Any]) -> bool:
    inside, n = False, len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def sector_polygon(world: Any, area_id: str | None) -> list[Any] | None:
    if not area_id:
        return None
    for s in getattr(world.scenario, "sectors", ()) or ():
        if s.id == area_id:
            return [tuple(p) for p in s.polygon]
    return None


def orbit_point(world: Any, e: Any) -> tuple[float, float] | None:
    m = e.mission
    tgt = tuple(m.target_xy) if m.target_xy is not None else None
    poly = sector_polygon(world, m.area_id)
    if poly is not None:
        if tgt is not None and point_in_poly(tgt[0], tgt[1], poly):
            return tgt
        return (sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly))
    if m.area_id:
        try:
            return world.position_xy(m.area_id)
        except (KeyError, ValueError):
            pass
    return tgt


def _dist(a: Any, b: Any) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


# ---------------------------------------------------------------- modifiers
def _avail_sensor(world: Any, e: Any, spec: Any) -> float:
    if e.platform.domain is not Domain.AIR:
        return 1.0
    if is_lm_stock(e):
        return 0.0  # munition seekers are abstracted into Pk; a stock does not produce tracks
    sc = e.state.get(NS)
    return 1.0 if sc is None else float(sc.get("avail", 1.0))


def _avail_weapon(world: Any, e: Any, spec: Any) -> float:
    if e.platform.domain is not Domain.AIR or is_lm_stock(e):
        return 1.0
    sc = e.state.get(NS)
    return 1.0 if sc is None else float(sc.get("avail", 1.0))


def _grounded_target(world: Any, e: Any, spec: Any) -> float:
    if e.status is EntityStatus.GROUNDED and e.platform.domain is Domain.AIR and "pre_status" in e.state.get(NS, {}):
        return 0.0
    return 1.0


_AD_KINDS = ("sam", "ad_gun", "c_uas_kinetic", "c_uas_ew")


def _ad_saturation(world: Any, e: Any, spec: Any) -> float:
    """A-EW-13/14: AD/C-UAS Pk falls when more enemy air platforms are within weapon range than the
    shooter can track: Pk / (1 + k x max(0, n - channels) / channels). Off when k = 0 (default)."""
    k = float(getattr(world.params, "ad_saturation_k", 0.0))
    if k <= 0.0 or spec is None or getattr(getattr(spec, "kind", None), "value", None) not in _AD_KINDS:
        return 1.0
    cache = world.blackboard.setdefault("air.ad_sat_cache", {})
    key = (e.id, spec.id, world.t)
    v = cache.get(key)
    if v is not None:
        return v
    if cache and next(iter(cache))[2] != world.t:
        cache.clear()
    r2 = float(spec.range_m) ** 2
    x, y = e.pos.x, e.pos.y
    n = 0
    for o in world.entities.values():
        if o.side is e.side or not o.alive or o.platform.domain is not Domain.AIR:
            continue
        if is_lm_stock(o):  # munitions waiting at their launch site are not threats yet
            continue
        if (o.pos.x - x) ** 2 + (o.pos.y - y) ** 2 <= r2:
            n += int(o.health.count)
    for fx, fy, fside, nsub in world.blackboard.get("air.lm_inflight", ()):
        if fside is not e.side and (fx - x) ** 2 + (fy - y) ** 2 <= r2:
            n += int(nsub)
    ch = max(1.0, float(world.params.ad_track_channels) * max(1, int(e.health.count)))
    v = 1.0 / (1.0 + k * max(0.0, n - ch) / ch)
    cache[key] = v
    return v


def register_modifiers(world: Any) -> None:
    world.modifiers.register(ModChannel.PK_SHOOTER, "air.ad_saturation", _ad_saturation)
    world.modifiers.register(ModChannel.DETECT_SENSOR, "air.availability", _avail_sensor)
    world.modifiers.register(ModChannel.PK_SHOOTER, "air.availability", _avail_weapon)
    world.modifiers.register(ModChannel.PK_TARGET, "air.grounded", _grounded_target)


# ---------------------------------------------------------------- system
class AirBehaviorSystem:
    name = "air.behavior"
    phase = Phase.DECISION

    def setup(self, world: Any) -> None:
        for e in world.entities.values():
            if e.platform.domain is not Domain.AIR:
                continue
            sc = e.scratch(NS)
            base = (e.pos.x, e.pos.y)
            m = e.mission
            if e.side is Side.BLUE and "forward_launch" in e.tags and m is not None and m.target_xy is not None:
                base = tuple(m.target_xy)
            sc["base"] = base
            sc.setdefault("expended", 0)
            if is_lm_stock(e):
                e.pos.z = 0.0

    def step(self, world: Any, dt: float) -> None:
        env, params = world.env, world.params
        acc = {"air.blue_uas_on_station_h": 0.0, "air.blue_crewed_sortie_h": 0.0, "air.grounded_platform_h": 0.0}
        for e in world.alive():
            if e.platform.domain is not Domain.AIR:
                continue
            sc = e.scratch(NS)
            if "base" not in sc:
                sc["base"] = (e.pos.x, e.pos.y)
            if self._weather(world, e, sc, env):
                acc["air.grounded_platform_h"] += e.health.count * dt / 3600.0
                continue
            if e.status is EntityStatus.GROUNDED or e.status in _C2_CONTROLLED:
                continue
            if is_lm_stock(e):
                self._stock(e, sc)
                continue
            f = self._aircraft(world, e, sc, params)
            if e.side is Side.BLUE and f > 0:
                if e.platform.crewed:
                    acc["air.blue_crewed_sortie_h"] += e.health.count * airborne_fraction(e.platform, params) * dt / 3600.0
                else:
                    acc["air.blue_uas_on_station_h"] += e.health.count * f * dt / 3600.0
        if world.metrics is not None:
            ex = world.metrics.extra
            for k, v in acc.items():
                ex[k] = ex.get(k, 0.0) + v

    # ---- pieces ----------------------------------------------------------------------
    def _weather(self, world: Any, e: Any, sc: dict, env: Any) -> bool:
        why = weather_violation(env, e.platform.weather_limits)
        if why:
            if e.status is not EntityStatus.GROUNDED:
                sc["pre_status"] = e.status
                e.status = EntityStatus.GROUNDED
                if e.mobility is not None:
                    e.mobility.moving = False
                e.pos.z = 0.0
                sc["avail"] = 0.0
                sc["orbit"] = None
                world.emit(EventType.NOTE, side=e.side, actor=e.id, text=f"air: grounded ({why})", cause=why)
            return True
        if e.status is EntityStatus.GROUNDED and "pre_status" in sc:
            pre = sc.pop("pre_status")
            e.status = EntityStatus.ACTIVE if pre in (EntityStatus.MOVING, EntityStatus.GROUNDED) else pre
            world.emit(EventType.NOTE, side=e.side, actor=e.id, text="air: weather within limits, flying")
        return False

    def _stock(self, e: Any, sc: dict) -> None:
        e.pos.z = 0.0
        m = e.mission
        if e.side is Side.BLUE and not sc.get("deployed") and m is not None and m.target_xy is not None:
            sc["deployed"] = True
            if _dist((e.pos.x, e.pos.y), m.target_xy) > ARRIVE_M:
                set_path(e, [(e.pos.x, e.pos.y), tuple(m.target_xy)])

    def _go(self, e: Any, xy: tuple[float, float]) -> None:
        set_path(e, [(e.pos.x, e.pos.y), (float(xy[0]), float(xy[1]))])

    def _aircraft(self, world: Any, e: Any, sc: dict, params: Any) -> float:
        m, mob, base = e.mission, e.mobility, sc["base"]
        if m is None or m.kind is MissionKind.RESERVE or e.status is EntityStatus.RESERVE:
            sc["avail"], sc["orbit"] = 0.0, None
            if mob is not None and _dist((e.pos.x, e.pos.y), base) > ARRIVE_M:
                if not mob.moving or mob.dest is None or _dist(mob.dest, base) > 1.0:
                    self._go(e, base)
            elif mob is None or not mob.moving:
                e.pos.z = 0.0
            return 0.0
        P = orbit_point(world, e)
        if P is None or mob is None:
            sc["avail"] = 0.0
            return 0.0
        if m.kind in _STRIKE_KINDS:
            a2g = [ws.spec.range_m for ws in e.weapons if ws.spec.kind is WeaponKind.AIR_TO_GROUND]
            d_bp = _dist(P, base)
            if a2g and d_bp > 1.0:
                s = min(1.0, HELO_STANDOFF_FRAC * max(a2g) / d_bp)
                P = (P[0] + (base[0] - P[0]) * s, P[1] + (base[1] - P[1]) * s)
        e.pos.z = e.platform.cruise_alt_m
        if sc.get("orbit") is None or _dist(sc["orbit"], P) > REPATH_M:
            sc["orbit"], sc["transit"], sc["k"], sc["leg"] = P, _dist(base, P), 0, None
        f = on_station_fraction(e.platform, params, sc["transit"])
        nreq = m.params.get("n_airborne") if m.params else None
        if nreq is not None and e.health.count > 0:
            f *= min(1.0, float(nreq) / e.health.count)
        sc["avail"] = f
        r = min(ORBIT_R_MAX, max(ORBIT_R_MIN, float(m.radius_m or ORBIT_R_DEFAULT)))
        orbit_c = sc["orbit"]
        if _dist((e.pos.x, e.pos.y), orbit_c) > r + ARRIVE_M:
            if sc.get("leg") != "transit" or not mob.moving:
                self._go(e, orbit_c)
                sc["leg"] = "transit"
        elif not mob.moving or sc.get("leg") != "orbit":
            k = (sc.get("k", 0) + 1) % N_ORBIT_WP
            a = 2.0 * math.pi * k / N_ORBIT_WP
            self._go(e, (orbit_c[0] + r * math.cos(a), orbit_c[1] + r * math.sin(a)))
            sc["k"], sc["leg"] = k, "orbit"
        return f
