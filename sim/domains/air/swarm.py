"""Geran-2 / Shahed-136 one-way attack swarms (``air.swarm``, Phase.ENGAGEMENT; D-052).

The Scenario Package (p.26) describes swarms of 20-30 drones, 1,000-2,500 km range, cruise 185 km/h,
from 60 m AGL. Before this module the 100 Geran-2s of Enabler 6 left one at a time (at most 12 per hour)
and only against Blue units Red was tracking.

Plain-language model:

* **Waves.** ``owa_swarm_size`` drones leave the launch area together ``owa_first_lead_h`` before H-hour and
  then every ``owa_interval_h`` until the stock (100) is gone. A wave waits while the weather grounds it or the drones are not released yet.
  The stock is reserved for waves: the one-at-a-time launches stop.
* **Targets.** Fixed coordinates, no Blue track needed: the port and the fuel, power and comms sites that keep
  it running, split by ``weight`` in ``scenario/owa_targets.yaml``.
* **Flight.** Straight line at cruise speed, ``owa_altitude_m`` above ground, stepped every 10 s.
* **Air defence.** Every live Blue SAM, gun and counter-drone weapon with a Pk against medium drones fires on
  the nearest *detected* group inside weapon range. Detection uses the same per-look equation as the rest of the
  model (``sim.fidelity.aggregate``: Pd, signature, range) for each air-search sensor, but only inside the radar
  horizon ``4.12 (sqrt(h_radar) + sqrt(h_drone))`` km times a terrain masking factor ``owa_terrain_mask``. Once
  found, a group stays tracked. Each platform fires ``ad_track_channels`` shots per
  ``owa_engage_cycle_s`` (guns and RF jammers four times as often, on one channel), until its magazine is
  empty. The sustained hourly rates used elsewhere in the model would let almost no shots off in the few
  minutes a wave is in range.
* **Firing order.** By default whatever reaches furthest fires first, which is the costliest missile. With
  ``owa_costly_hold_km`` > 0 rounds that cost more than the drone wait until the group is that close to its target.
* **Pk.** Catalog Pk against ``air_medium`` x ``pk_mult`` x the PK_SHOOTER modifiers. RF defeat works on the
  satellite-navigation and not on a control link, so it gets the same x 0.3 as in ``air.loitering`` (AIR-06).
* **Leakers.** A drone that arrives hits with probability ``owa_hit_prob``. Hits are counted per site; they
  change the Cycle 2 score only when ``owa_damage_per_hit`` > 0 (A-OWA-10; off by default). What does reach the score is the Blue
  ammunition spent on the drones, which is then missing against other air threats.
* **Cost exchange.** Interceptor cost (catalog cost per shot, misses included) against drones launched x
  ``owa_unit_cost_usd``. Gun and missile costs are in the platform catalog.
"""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from sim.core.contracts import EntityStatus, EventType, ModChannel, Phase, SensorKind, Side, WeaponKind
from sim.domains.air.loitering import AD_KINDS, RF_NO_LINK_MULT, _air_sensor
from sim.domains.air.sortie import NS
from sim.domains.gaps.common import set_infra_damage, set_port_damage

SUBSTEP_S = 10.0
_FILE = Path(__file__).resolve().parents[3] / "scenario" / "owa_targets.yaml"
RADAR_H_M = 8.0  # antenna height above ground for a vehicle-mounted radar
AIR_SEARCH = (SensorKind.AIR_RADAR, SensorKind.EO_IR, SensorKind.VISUAL)
FAST_KINDS = (WeaponKind.AD_GUN, WeaponKind.C_UAS_EW)
LAYER = {WeaponKind.SAM: "sam", WeaponKind.AD_GUN: "gun", WeaponKind.C_UAS_KINETIC: "interceptor", WeaponKind.C_UAS_EW: "rf"}


@lru_cache(maxsize=1)
def _raw() -> dict[str, Any]:
    return yaml.safe_load(_FILE.read_text())


def load_targets(scenario: Any) -> list[dict[str, Any]]:
    rows = []
    for s in (_raw().get(scenario.id) or {}).get("targets") or []:
        x, y = scenario.objective(s["objective"]).pos if s.get("objective") else s["pos"]
        rows.append({"id": s["id"], "name": s["name"], "x": float(x), "y": float(y), "weight": float(s["weight"])})
    return rows


def radar_horizon_m(h_target_m: float, mask: float, h_radar_m: float = RADAR_H_M) -> float:
    return 4120.0 * (math.sqrt(h_radar_m) + math.sqrt(max(0.0, h_target_m))) * mask


def split_wave(n: int, weights: list[float]) -> list[int]:
    """Largest-remainder split of n drones over the targets."""
    tot = sum(weights)
    raw = [n * w / tot for w in weights]
    out = [int(r) for r in raw]
    for i in sorted(range(len(raw)), key=lambda i: (out[i] - raw[i], i))[: n - sum(out)]:
        out[i] += 1
    return out


class SwarmSystem:
    name = "air.swarm"
    phase = Phase.ENGAGEMENT

    def setup(self, world: Any) -> None:
        p = world.params
        self.size = int(round(float(p.owa_swarm_size)))
        self.stock = sorted((e for e in world.entities.values() if e.side is Side.RED and "swarm" in e.platform.tags
                             and "long_range" in e.platform.tags), key=lambda e: e.id)
        self.targets = load_targets(world.scenario)
        self.sensors = [e for e in world.entities.values() if e.side is Side.BLUE and e.sensors and _air_sensor(e.platform)]
        h = float(world.coa.h_hour_h) * 3600.0
        self.next_t = max(0.0, h - float(p.owa_first_lead_h) * 3600.0)
        self.interval = float(p.owa_interval_h) * 3600.0
        self.groups: list[dict[str, Any]] = []
        self.credit: dict[tuple[str, str], float] = {}
        self.wave = 0
        keys = ("waves", "launched", "intercepted", "leakers", "hits", "shots", "interceptor_cost_usd", "red_cost_usd")
        self.st: dict[str, float] = {k: 0.0 for k in keys}
        for name in LAYER.values():
            self.st[f"shots_{name}"] = self.st[f"kills_{name}"] = 0.0
        for s in self.targets:
            self.st[f"hits_{s['id']}"] = 0.0
        self.waves: list[dict[str, float]] = []
        world.blackboard["air.swarm_reserved"] = frozenset(e.id for e in self.stock)  # air.loitering leaves it alone
        self._publish(world)

    # ---- launch --------------------------------------------------------------------------
    def _launch(self, world: Any) -> None:
        if world.t + 1e-9 < self.next_t or not self.targets:
            return
        ready = [e for e in self.stock if e.alive and e.health.count > 0]
        if not ready:
            self.next_t = math.inf
            return
        if all(e.status in (EntityStatus.GROUNDED, EntityStatus.RESERVE) for e in ready):  # weather, or not approved yet
            return
        n = min(self.size, sum(e.health.count for e in ready))
        x0, y0 = ready[0].pos.x, ready[0].pos.y
        left = n
        for e in ready:
            k = min(left, e.health.count)
            e.health.count -= k
            sc = e.scratch(NS)
            sc["expended"] = sc.get("expended", 0) + k
            left -= k
            if left <= 0:
                break
        world.invalidate()
        self.wave += 1
        v = ready[0].platform.speed_xc_mps
        for s, k in zip(self.targets, split_wave(n, [s["weight"] for s in self.targets])):
            if k:
                d = math.hypot(s["x"] - x0, s["y"] - y0)
                self.groups.append({"id": f"W{self.wave}-{s['id']}", "wave": self.wave, "n": k, "site": s, "x": x0, "y": y0,
                                    "d": d, "v": v, "seen": False, "ux": (s["x"] - x0) / d, "uy": (s["y"] - y0) / d})
        self.src = ready[0]
        self.waves.append({"n": n, "intercepted": 0, "hits": 0})
        self.st["waves"] += 1
        self.st["launched"] += n
        self.st["red_cost_usd"] += n * float(world.params.owa_unit_cost_usd)
        world.emit(EventType.LAUNCHED, side=Side.RED, actor=ready[0].id, target=None, weapon="geran_warhead", n=n,
                   eta_s=min(g["d"] / v for g in self.groups if g["wave"] == self.wave), swarm_wave=self.wave)
        self.next_t = max(self.next_t + self.interval, world.t)

    # ---- detection -------------------------------------------------------------------------
    def _detect(self, world: Any, h: float) -> None:
        unseen = [g for g in self.groups if not g["seen"]]
        if not unseen:
            return
        p = world.params
        hor = radar_horizon_m(float(p.owa_altitude_m), float(p.owa_terrain_mask))
        sig = float(self.src.platform.signature)
        rng = world.rng.stream("air.swarm", "detect")
        for e in self.sensors:
            if not e.alive or e.status in (EntityStatus.GROUNDED, EntityStatus.DESTROYED):
                continue
            for s in e.sensors:
                if not s.active or s.spec.kind not in AIR_SEARCH or (s.spec.detects and "air" not in s.spec.detects):
                    continue
                radar = s.spec.kind is SensorKind.AIR_RADAR
                reach = min(hor, s.spec.range_m * float(p.moving_detect_mult) * sig ** (0.25 if radar else 0.5))
                pd = s.spec.pd * float(p.pd_mult) * world.modifiers.factor(ModChannel.DETECT_SENSOR, e, s.spec)
                for g in unseen:
                    u = math.hypot(g["x"] - e.pos.x, g["y"] - e.pos.y) / reach
                    if g["seen"] or u >= 1.0:
                        continue
                    pl = min(1.0, max(0.0, pd * (1.0 - u * u)))
                    looks = math.sqrt(max(1, e.health.count)) * h / s.spec.scan_interval_s * math.sqrt(g["n"])
                    if rng.random() < 1.0 - (1.0 - pl) ** looks:
                        g["seen"] = True

    # ---- air defence -----------------------------------------------------------------------
    def _shooters(self, world: Any) -> list[tuple[Any, Any, float, float]]:
        p, out = world.params, []
        hor = radar_horizon_m(float(p.owa_altitude_m), float(p.owa_terrain_mask))
        cls = self.src.platform.target_class.value
        for e in sorted(world.alive(Side.BLUE), key=lambda e: e.id):
            if e.status in (EntityStatus.GROUNDED, EntityStatus.DESTROYED) or not _air_sensor(e.platform) and not any(
                    ws.spec.kind is WeaponKind.C_UAS_EW for ws in e.weapons):
                continue
            if not e.platform.crewed and e.autonomy is not None and not e.autonomy.can_engage:
                continue
            see = max((s.range_m for s in e.platform.sensors), default=0.0)
            radar = any(s.kind is SensorKind.AIR_RADAR for s in e.platform.sensors)
            for ws in e.weapons:
                pk = float(ws.spec.pk.get(cls, 0.0))
                if ws.spec.kind in AD_KINDS and pk > 0:
                    out.append((e, ws, pk, min(ws.spec.range_m, see, hor if radar else see)))
        return out

    def _has_round(self, ws: Any) -> bool:
        return ws.spec.kind is WeaponKind.C_UAS_EW or ws.ammo > 0

    def _defend(self, world: Any, shooters: list, dt: float, log: dict) -> None:
        p = world.params
        cyc, ch = float(p.owa_engage_cycle_s), float(p.ad_track_channels)
        hold_m = float(p.owa_costly_hold_km) * 1000.0
        rng = world.rng.stream("air.swarm", "defence")
        for e, ws, pk0, reach in shooters:
            live = [(math.hypot(g["x"] - e.pos.x, g["y"] - e.pos.y), g) for g in self.groups if g["n"] > 0 and g["seen"]]
            live = [(r, g) for r, g in live if r <= reach]
            if hold_m > 0 and float(ws.spec.cost_per_shot_usd or 0.0) > float(p.owa_unit_cost_usd):
                live = [(r, g) for r, g in live if g["d"] <= hold_m]  # costly rounds wait for the last few km
            key = (e.id, ws.spec.id)
            if not live or not self._has_round(ws):
                self.credit.pop(key, None)
                continue
            fast = ws.spec.kind in FAST_KINDS
            cnt = max(1, e.health.count)
            c = self.credit.get(key, 0.0) + cnt * (4.0 if fast else ch) * dt / cyc
            live.sort(key=lambda q: (q[0], q[1]["id"]))
            pk = pk0 * float(p.pk_mult) * world.modifiers.factor(ModChannel.PK_SHOOTER, e, ws.spec)
            if ws.spec.kind is WeaponKind.C_UAS_EW:
                pk *= RF_NO_LINK_MULT
            layer = LAYER[ws.spec.kind]
            while c >= 1.0 and self._has_round(ws):
                g = next((g for _, g in live if g["n"] > 0), None)
                if g is None:
                    break
                c -= 1.0
                if ws.spec.kind is not WeaponKind.C_UAS_EW and math.isfinite(ws.ammo):
                    ws.ammo = max(0.0, ws.ammo - 1.0 / cnt)
                ws.expended += 1
                cost = float(ws.spec.cost_per_shot_usd or 0.0)
                self.st["shots"] += 1
                self.st[f"shots_{layer}"] += 1
                self.st["interceptor_cost_usd"] += cost
                if world.metrics is not None and cost:
                    world.metrics.add_munitions(Side.BLUE, cost)
                hit = rng.random() < pk
                rec = log.setdefault(key, {"e": e, "ws": ws, "shots": 0, "kills": 0, "g": g, "pk": pk})
                rec["shots"] += 1
                rec["x"], rec["y"] = g["x"], g["y"]
                if hit:
                    g["n"] -= 1
                    rec["kills"] += 1
                    self.st["intercepted"] += 1
                    self.st[f"kills_{layer}"] += 1
                    self.waves[g["wave"] - 1]["intercepted"] += 1
            self.credit[key] = min(c, cnt * 4.0)

    def _arrive(self, world: Any, g: dict) -> None:
        p = world.params
        n = g["n"]
        g["n"] = 0
        if n <= 0:
            return
        hits = int(world.rng.stream("air.swarm", "hits").binomial(n, min(1.0, float(p.owa_hit_prob))))
        self.st["leakers"] += n
        self.st["hits"] += hits
        self.waves[g["wave"] - 1]["hits"] += hits
        self.st[f"hits_{g['site']['id']}"] += hits
        self._damage(world)
        world.emit(EventType.NOTE, side=Side.RED, actor=self.src.id, kind="swarm_impact", site=g["site"]["id"],
                   text=f"Drone wave {g['wave']}: {n} got through to {g['site']['name']}, {hits} hit", leakers=n, hits=hits)

    def _damage(self, world: Any) -> None:
        """A-OWA-10/11: each hit destroys a share of what is left of its site; port throughput and the infrastructure
        damage share follow. Off (no effect on the score) when ``owa_damage_per_hit`` = 0."""
        d = float(world.params.owa_damage_per_hit)
        if d <= 0:
            return
        lost = {s["id"]: 1.0 - (1.0 - d) ** self.st[f"hits_{s['id']}"] for s in self.targets}
        dep = float(world.params.owa_port_dependence)
        left = (1.0 - lost.get("port", 0.0)) * (1.0 - dep * lost.get("fuel", 0.0)) * (1.0 - dep * lost.get("power", 0.0))
        set_port_damage(world, "drones", 1.0 - left)
        set_infra_damage(world, "drones", sum(s["weight"] * lost[s["id"]] for s in self.targets) / sum(s["weight"] for s in self.targets))
        for k, v in lost.items():
            self.st[f"damage_{k}"] = v

    def _publish(self, world: Any) -> None:
        world.blackboard["air.swarms"] = [{"id": g["id"], "x": round(g["x"], 1), "y": round(g["y"], 1), "n": g["n"]}
                                          for g in self.groups if g["n"] > 0]
        if world.metrics is not None:
            for k, v in self.st.items():
                world.metrics.extra[f"owa.{k}"] = float(v)

    def step(self, world: Any, dt: float) -> None:
        self._launch(world)
        if self.groups:
            shooters, log, t = self._shooters(world), {}, 0.0
            while t < dt - 1e-9 and self.groups:
                h = min(SUBSTEP_S, dt - t)
                t += h
                for g in self.groups:
                    step = min(g["d"], g["v"] * h)
                    g["x"] += g["ux"] * step
                    g["y"] += g["uy"] * step
                    g["d"] -= step
                self._detect(world, h)
                self._defend(world, shooters, h, log)
                for g in self.groups:
                    if g["d"] <= 1e-6:
                        self._arrive(world, g)
                self.groups = [g for g in self.groups if g["n"] > 0]
            for r in log.values():
                e, ws = r["e"], r["ws"]
                world.emit(EventType.ENGAGED, side=Side.BLUE, actor=e.id, target=self.src.id, weapon=ws.spec.id,
                           kind=ws.spec.kind.value, range_m=math.hypot(r["x"] - e.pos.x, r["y"] - e.pos.y), shots=r["shots"],
                           pk=r["pk"], kills=0, intercept=True, intercepted=r["kills"])
                if world.collect_engagements:
                    world.engagement_log.append({"t": world.t, "shooter": e.id, "target": self.src.id, "kind": ws.spec.kind.value,
                                                 "side": "blue", "x1": e.pos.x, "y1": e.pos.y, "x2": r["x"], "y2": r["y"]})
        self._publish(world)
