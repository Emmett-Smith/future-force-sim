"""Ammunition / fuel consumption and resupply (``logistics.supply``, Phase.LOGISTICS).

Plain-language model (both sides, both fidelities; constants LOG-xx are notional)
================================================================================
* **Ammunition.** Weapons with a finite basic load (``WeaponSpec.ammo`` > 0 rounds per platform)
  are decremented when they fire (core engagement, land fires) and stop firing at zero. This
  system only *restores* them. Aircraft are skipped (they rearm through their sortie turnaround,
  air.sortie), as are single-use effectors (``consumable`` / one-way attack: they are the munition).
* **Fuel.** Ground vehicles (wheeled, tracked) and surface vessels burn fuel per km moved::

      fuel -= distance_km / range_km          (fuel = fraction of a full tank, 0..1)

  with a notional range per mobility class (``FUEL_RANGE_KM``, LOG-01). At ``fuel = 0`` the
  SPEED modifier ``logistics.fuel`` is 0, so the unit cannot move until it is refuelled. Foot
  infantry, aircraft (sortie model), submarines/UUVs (battery, not modelled) and resupply vehicles
  themselves (they carry their own fuel) are not fuel-limited.
* **Resupply sources** (per side):

  - *Resupply vehicles*: alive entities tagged ``resupply`` with ``resupply_rate_per_h:r`` and
    ``resupply_radius_m:R`` (data/platforms/logistics.yaml). A vehicle serves every friendly
    unit with a deficit within ``R``. Each alive vehicle delivers ``r`` platform basic loads per
    hour, so a vehicle unit's throughput ``r x count`` is **shared** among the units it serves in
    proportion to their platform counts (one truck group cannot feed unlimited units at full
    rate; AGGREGATE and ENTITY fidelity give the same total because it is counted per platform).
  - *Fixed supply points*: Blue's Camp and Port objectives (scenario objectives of kind
    ``camp`` / ``port``) while Blue holds them. Units within ``SUPPLY_POINT_RADIUS_M`` (LOG-02)
    draw ``SUPPLY_POINT_RATE_PER_H`` (LOG-03) basic loads per hour with organic transport; the
    depot stock is assumed sufficient for 36 h (not split). Red has no fixed supply points; Red
    gets resupply only if its OOB contains ``resupply``-tagged units (the current Red catalog's
    logistics truck is tagged ``logistics`` only, so Red is not resupplied and fights on its
    basic load -- a simplification to revisit with the red-ai catalog).

  A unit's restore rate is the sum over sources, times ``resupply_rate_mult`` [A-LOG-01]::

      d(load)/dt = resupply_rate_mult x (sum_vehicles r x count_v / sum_served count + SP rate)

  applied to every finite weapon (fraction of the per-platform basic load) and to fuel
  (fraction of a tank), capped at the full load. One rate covers both classes of supply
  (a simplification: a cargo truck is assumed to carry a mix of ammunition and fuel).
* **Events / metrics.** ``SupplyExhausted`` when a weapon's ammunition or a vehicle's fuel first
  reaches zero (re-armed once the item is back above half a load); ``Resupplied`` when a unit
  that received supply is back to a full load. ``metrics.extra``: ``logistics.<side>_rounds_
  resupplied``, ``logistics.<side>_units_out_of_ammo`` / ``_out_of_fuel`` (distinct units that
  ever hit zero), ``logistics.<side>_fuel_resupplied`` (tank-fractions x platforms).
* **Cadence.** Bookkeeping runs every ``LOG_INTERVAL_S`` (5 min) of simulated time; fuel can
  overshoot zero by at most one interval of movement (clamped).
"""

from __future__ import annotations

import math
from typing import Any

from sim.core.contracts import Domain, EventType, MobilityClass, ModChannel, Phase, Side
from sim.domains.logistics.reliability import LOG_INTERVAL_S

NS = "logistics"

# NOTIONAL (LOG-01): road-march range on one full tank per mobility class, km. Order of magnitude
# of openly published ranges for armoured (tracked ~400 km) and wheeled (~600 km) vehicles and
# small patrol craft (~800 km); not tied to any specific platform, no source cited.
FUEL_RANGE_KM: dict[MobilityClass, float] = {
    MobilityClass.TRACKED: 400.0,
    MobilityClass.WHEELED: 600.0,
    MobilityClass.SURFACE_VESSEL: 800.0,
}
# NOTIONAL (LOG-02): units within this distance of a friendly-held Camp/Port can draw supplies with
# their own transport (short haul, roughly a 1 h round trip under combat conditions).
SUPPLY_POINT_RADIUS_M = 5000.0
# NOTIONAL (LOG-03): basic loads per hour drawn at a fixed supply point without dedicated
# resupply vehicles (full reload in ~10 h; slower than a dedicated truck group, 0.15-0.25 /h).
SUPPLY_POINT_RATE_PER_H = 0.10
SUPPLY_POINT_KINDS = ("camp", "port")
_FULL_EPS = 1e-6


def _tag_value(tags: Any, key: str, default: float) -> float:
    pre = key + ":"
    for t in tags:
        if t.startswith(pre):
            try:
                return float(t[len(pre):])
            except ValueError:
                return default
    return default


def fuel_limited(e: Any) -> bool:
    """Ground vehicle / surface vessel that burns fuel per km (resupply vehicles excluded)."""
    m, lg = e.mobility, e.logistics
    return (m is not None and lg is not None and lg.fuel_use_per_km > 0.0 and "resupply" not in e.tags)


def resuppliable(e: Any) -> bool:
    """Units this system restores: not aircraft (sortie turnaround), not single-use effectors."""
    if e.platform.domain in (Domain.AIR, Domain.SPACE, Domain.CYBER):
        return False
    return "consumable" not in e.tags and "one_way_attack" not in e.tags


def _fuel_speed(world: Any, e: Any, spec: Any) -> float:
    lg = e.logistics
    if lg is None or lg.fuel > 0.0 or lg.fuel_use_per_km <= 0.0:
        return 1.0
    return 0.0


def register_modifiers(world: Any) -> None:
    world.modifiers.register(ModChannel.SPEED, "logistics.fuel", _fuel_speed)


class SupplySystem:
    name = "logistics.supply"
    phase = Phase.LOGISTICS

    def setup(self, world: Any) -> None:
        self.last_t = float(world.t)
        self.next_t = self.last_t + LOG_INTERVAL_S
        self.odo: dict[str, float] = {}
        self.exhausted: set[tuple[str, int]] = set()  # (entity id, weapon index or -1 = fuel)
        self.out_ammo: dict[Side, set[str]] = {Side.BLUE: set(), Side.RED: set()}
        self.out_fuel: dict[Side, set[str]] = {Side.BLUE: set(), Side.RED: set()}
        self.rounds: dict[Side, float] = {Side.BLUE: 0.0, Side.RED: 0.0}
        self.fuel_in: dict[Side, float] = {Side.BLUE: 0.0, Side.RED: 0.0}
        self.sps = [o for o in world.scenario.objectives if o.kind in SUPPLY_POINT_KINDS]
        for e in sorted(world.entities.values(), key=lambda x: x.id):
            self._init_entity(e)
        self._n_seen = len(world.entities)

    def _init_entity(self, e: Any) -> None:
        lg, m = e.logistics, e.mobility
        if lg is not None and m is not None and lg.fuel_use_per_km <= 0.0 and "resupply" not in e.tags \
                and e.platform.domain in (Domain.LAND, Domain.SEA):
            rng = FUEL_RANGE_KM.get(m.mclass)
            if rng:
                lg.fuel_use_per_km = 1.0 / rng
        if m is not None:
            self.odo[e.id] = m.distance_m

    # ------------------------------------------------------------------------------------
    def step(self, world: Any, dt: float) -> None:
        t = world.t
        if t < self.next_t - 1e-9:
            return
        if len(world.entities) != self._n_seen:
            for e in sorted(world.entities.values(), key=lambda x: x.id):
                if e.id not in self.odo:
                    self._init_entity(e)
            self._n_seen = len(world.entities)
        span_h = (t - self.last_t) / 3600.0
        self.last_t = t
        self.next_t = t + max(LOG_INTERVAL_S, dt)
        alive = sorted(world.alive(), key=lambda x: x.id)
        needy: list[Any] = []
        for e in alive:
            if not resuppliable(e):
                continue
            self._consume(world, e)
            if self._deficit(e):
                needy.append(e)
        if needy:
            self._resupply(world, needy, alive, span_h)
        write_metrics(self, world)

    def _consume(self, world: Any, e: Any) -> None:
        """Fuel burn since the last interval + exhaustion bookkeeping."""
        m = e.mobility
        if m is not None:
            last = self.odo.get(e.id, m.distance_m)
            self.odo[e.id] = m.distance_m
            if fuel_limited(e):
                lg = e.logistics
                d_km = (m.distance_m - last) / 1000.0
                if d_km > 0.0 and lg.fuel > 0.0:
                    lg.fuel = max(0.0, lg.fuel - d_km * lg.fuel_use_per_km)
                    if lg.fuel <= 0.0 and (e.id, -1) not in self.exhausted:
                        self.exhausted.add((e.id, -1))
                        self.out_fuel[e.side].add(e.id)
                        world.emit(EventType.SUPPLY_EXHAUSTED, side=e.side, actor=e.id, what="fuel",
                                   unit=e.unit_id)
        for i, ws in enumerate(e.weapons):
            if ws.spec.ammo > 0 and ws.ammo <= 0.0 and (e.id, i) not in self.exhausted:
                self.exhausted.add((e.id, i))
                self.out_ammo[e.side].add(e.id)
                world.emit(EventType.SUPPLY_EXHAUSTED, side=e.side, actor=e.id, what=f"ammo:{ws.spec.id}",
                           unit=e.unit_id)

    @staticmethod
    def _deficit(e: Any) -> bool:
        for ws in e.weapons:
            full = ws.spec.ammo
            if full > 0 and math.isfinite(ws.ammo) and ws.ammo < full - _FULL_EPS:
                return True
        return fuel_limited(e) and e.logistics.fuel < 1.0 - _FULL_EPS

    def _resupply(self, world: Any, needy: list[Any], alive: list[Any], span_h: float) -> None:
        mult = float(world.params.resupply_rate_mult)
        rate: dict[str, float] = {}
        # fixed supply points (Blue only, while Blue holds them)
        ctrl = getattr(world, "objective_control", {}) or {}
        sp_xy = [o.pos for o in self.sps if ctrl.get(o.id, Side.BLUE) is Side.BLUE]
        r2 = SUPPLY_POINT_RADIUS_M ** 2
        for e in needy:
            if e.side is Side.BLUE and any((e.pos.x - x) ** 2 + (e.pos.y - y) ** 2 <= r2 for x, y in sp_xy):
                rate[e.id] = SUPPLY_POINT_RATE_PER_H
        # resupply vehicles: r platform-loads/h per vehicle, shared per served platform
        for v in alive:
            if "resupply" not in v.tags:
                continue
            r = _tag_value(v.tags, "resupply_rate_per_h", 0.0) * v.health.count
            rad2 = _tag_value(v.tags, "resupply_radius_m", 0.0) ** 2
            if r <= 0.0 or rad2 <= 0.0:
                continue
            served = [e for e in needy if e.side is v.side and e.id != v.id
                      and (e.pos.x - v.pos.x) ** 2 + (e.pos.y - v.pos.y) ** 2 <= rad2]
            n_plat = sum(e.health.count for e in served)
            for e in served:
                rate[e.id] = rate.get(e.id, 0.0) + r / n_plat
        for e in needy:
            k = rate.get(e.id, 0.0) * mult * span_h
            if k > 0.0:
                self._restore(world, e, k)

    def _restore(self, world: Any, e: Any, k: float) -> None:
        n = e.health.count
        got_rounds = got_fuel = 0.0
        for i, ws in enumerate(e.weapons):
            full = ws.spec.ammo
            if full <= 0 or not math.isfinite(ws.ammo) or ws.ammo >= full:
                continue
            new = min(full, ws.ammo + k * full)
            got_rounds += (new - ws.ammo) * n
            ws.ammo = new
            if new >= 0.5 * full:
                self.exhausted.discard((e.id, i))
        if fuel_limited(e) and e.logistics.fuel < 1.0:
            lg = e.logistics
            new = min(1.0, lg.fuel + k)
            got_fuel = (new - lg.fuel) * n
            lg.fuel = new
            if new >= 0.5:
                self.exhausted.discard((e.id, -1))
        self.rounds[e.side] += got_rounds
        self.fuel_in[e.side] += got_fuel
        if self._deficit(e):
            return
        what = "+".join(w for w, g in (("ammo", got_rounds), ("fuel", got_fuel)) if g > 0) or "ammo"
        world.emit(EventType.RESUPPLIED, side=e.side, actor=e.id, what=what, unit=e.unit_id)

def write_metrics(sys: SupplySystem, world: Any) -> None:
    ex = world.metrics.extra
    for side in (Side.BLUE, Side.RED):
        s = side.value
        ex[f"logistics.{s}_rounds_resupplied"] = float(sys.rounds[side])
        ex[f"logistics.{s}_fuel_resupplied"] = float(sys.fuel_in[side])
        ex[f"logistics.{s}_units_out_of_ammo"] = float(len(sys.out_ammo[side]))
        ex[f"logistics.{s}_units_out_of_fuel"] = float(len(sys.out_fuel[side]))
