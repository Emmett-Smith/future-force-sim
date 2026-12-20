"""Run metrics (``world.metrics`` = :class:`MetricsCollector`; sampler system ``core.metrics``).

The sampler (Phase.CLEANUP, every ``max(dt, 60 s)``, weight = that interval) accumulates the
time-averaged measures; :meth:`MetricsCollector.finalize` fills every :class:`RunMetrics` field:

* ``objective_control[o]`` = fraction of samples Blue held o; ``objective_final``; ``objective_lost_t``.
* ``red_max_penetration_m`` / ``red_penetration_frac`` and ``phase_lines_crossed`` (from core.objectives).
* ``red_culminated_t`` = first ``UnitCulminated`` event whose actor is ``"RED_FORCE"``.
* ``loc_open_frac`` = fraction of samples in which no alive Red land unit is within 1.5 km of the
  Camp <-> Port road AND both Camp and Port are Blue-held.
* ``port_throughput_frac`` = time-average of (Port Blue-held) x ``blackboard["maritime.port_throughput"]``
  (default 1.0; the maritime package sets the factor).
* personnel casualties / exposure (Blue personnel whose assigned position is east of the Port
  objective radius), crewed / uncrewed platform losses, combat-power fractions (count x combat_value,
  final / initial), force cost (initial Blue platforms incl. C2 nodes x unit cost), loss cost,
  munitions cost (``add_munitions``).
* ``sensor_to_shooter_s``: ``latency_s`` of Blue ``Engaged`` events (first engagement of a track).
* ``time_to_defense_s``: first sample at which >= 80 % of the combat power of alive, non-reserve Blue
  DEFEND-mission entities is within 300 m of its assigned position.
* ``comms_uptime_frac``: time-average connected fraction of alive Blue entities with comms.
* ``kill_chain_attempts`` = Red entities ever detected by Blue; ``completions`` = of those, engaged by Blue.
* ``blue_c2_nodes_lost`` = destroyed Blue entities tagged ``c2_node``.
Domain packages may append to ``world.metrics.decision_latency_s`` / ``decision_points_fired`` and
write ``world.metrics.extra[...]``; ``world.metrics.overrides[field] = value`` replaces a field at
finalisation.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from sim.core.contracts import Domain, EntityStatus, EventType, MissionKind, Phase, RunMetrics, Side

LOC_BUFFER_M = 1500.0
DEFENSE_FRAC = 0.8
DEFENSE_RADIUS_M = 300.0


def loc_polyline(scenario: Any) -> list[tuple[float, float]]:
    camp = scenario.objective(scenario.camp_objective).pos
    port = next((o.pos for o in scenario.objectives if o.kind == "port"), camp)
    best = None
    for r in scenario.roads:
        pts = r.points
        ic = min(range(len(pts)), key=lambda i: math.dist(pts[i], camp))
        ip = min(range(len(pts)), key=lambda i: math.dist(pts[i], port))
        cost = math.dist(pts[ic], camp) + math.dist(pts[ip], port)
        if best is None or cost < best[0]:
            lo, hi = sorted((ic, ip))
            best = (cost, [tuple(p) for p in pts[lo:hi + 1]])
    if best is None or best[0] > 5000.0 or len(best[1]) < 2:
        return [tuple(camp), tuple(port)]
    return best[1]


def _dist_to_polyline(x: np.ndarray, y: np.ndarray, pts: list[tuple[float, float]]) -> np.ndarray:
    d = np.full(len(x), np.inf)
    for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
        vx, vy = bx - ax, by - ay
        L2 = vx * vx + vy * vy or 1.0
        u = np.clip(((x - ax) * vx + (y - ay) * vy) / L2, 0.0, 1.0)
        d = np.minimum(d, np.hypot(x - (ax + u * vx), y - (ay + u * vy)))
    return d


class MetricsCollector:
    def __init__(self, world: Any):
        self.run = RunMetrics()
        self.munitions = {Side.BLUE: 0.0, Side.RED: 0.0}
        sc = world.scenario
        self.obj_ids = [o.id for o in sc.objectives]
        self.held = {o: 0.0 for o in self.obj_ids}
        self.objective_lost_t: dict[str, float | None] = {o: None for o in self.obj_ids}
        self.pl_crossed: dict[str, float | None] = {p.id: None for p in sc.phase_lines}
        self.max_pen = 0.0
        self.pen_frac = 0.0
        self.w_total = 0.0
        self.loc_open = 0.0
        self.port = 0.0
        self.comms = 0.0
        self.tracked: dict[str, None] = {}
        self.engaged: dict[str, None] = {}
        self.red_culm_t: float | None = None
        self.time_to_defense: float | None = None
        self.overrides: dict[str, Any] = {}
        self.camp_id = sc.camp_objective
        port = next((o for o in sc.objectives if o.kind == "port"), None)
        self.port_id = port.id if port else None
        self.port_east_x = (port.pos[0] + port.radius_m) if port else -math.inf
        # Generalised attack axis: "forward of the Port" = further toward Red along -advance.
        self._west = float(sc.red_advance_bearing_deg) % 360.0 == 270.0
        if not self._west:
            self._sc = sc
            self.port_fwd = (sc.forward_of(float(port.pos[0]), float(port.pos[1])) + port.radius_m) if port else -math.inf
        self.loc = loc_polyline(sc)
        bus = world.bus
        bus.subscribe(EventType.DETECTED, self._on_detected)
        bus.subscribe(EventType.ENGAGED, self._on_engaged)
        bus.subscribe(EventType.UNIT_CULMINATED, self._on_culminated)

    # pass-through so domain code can write world.metrics.extra[...] etc.
    @property
    def extra(self) -> dict[str, Any]:
        return self.run.extra

    @property
    def decision_latency_s(self) -> list[float]:
        return self.run.decision_latency_s

    @property
    def decision_points_fired(self) -> list[dict[str, Any]]:
        return self.run.decision_points_fired

    @property
    def sensor_to_shooter_s(self) -> list[float]:
        return self.run.sensor_to_shooter_s

    def add_munitions(self, side: Side, cost: float) -> None:
        self.munitions[side] = self.munitions.get(side, 0.0) + float(cost)

    def _on_detected(self, ev: Any) -> None:
        if ev.side is Side.BLUE and ev.target:
            self.tracked[ev.target] = None

    def _on_engaged(self, ev: Any) -> None:
        if ev.side is Side.BLUE and ev.target:
            self.engaged[ev.target] = None
            lat = ev.data.get("latency_s")
            if lat is not None:
                self.run.sensor_to_shooter_s.append(float(lat))

    def _on_culminated(self, ev: Any) -> None:
        if ev.actor == "RED_FORCE" and self.red_culm_t is None:
            self.red_culm_t = ev.t

    # ---- sampling -------------------------------------------------------------------------
    def sample(self, world: Any, w: float) -> None:
        self.w_total += w
        ctrl = world.objective_control
        for o in self.obj_ids:
            if ctrl.get(o, Side.BLUE) is Side.BLUE:
                self.held[o] += w
        port_blue = self.port_id is None or ctrl.get(self.port_id, Side.BLUE) is Side.BLUE
        if port_blue:
            self.port += w * float(world.blackboard.get("maritime.port_throughput", 1.0))
        if port_blue and ctrl.get(self.camp_id, Side.BLUE) is Side.BLUE:
            reds = [e for e in world.alive(Side.RED) if e.platform.domain is Domain.LAND]
            if reds:
                x = np.fromiter((e.pos.x for e in reds), float, len(reds))
                y = np.fromiter((e.pos.y for e in reds), float, len(reds))
                if _dist_to_polyline(x, y, self.loc).min() > LOC_BUFFER_M:
                    self.loc_open += w
            else:
                self.loc_open += w
        blue = world.alive(Side.BLUE)
        wc = [e for e in blue if e.comms is not None]
        self.comms += w * (sum(1 for e in wc if e.comms.connected) / len(wc) if wc else 1.0)
        if self.time_to_defense is None:
            tot = inpos = 0.0
            for e in blue:
                mis = e.mission
                if mis is None or mis.kind is not MissionKind.DEFEND or e.status is EntityStatus.RESERVE \
                        or mis.target_xy is None:
                    continue
                pw = e.health.count * e.platform.combat_value
                tot += pw
                if math.hypot(e.pos.x - mis.target_xy[0], e.pos.y - mis.target_xy[1]) <= DEFENSE_RADIUS_M:
                    inpos += pw
            if tot > 0 and inpos >= DEFENSE_FRAC * tot:
                self.time_to_defense = world.t

    # ---- finalisation ---------------------------------------------------------------------
    def finalize(self, world: Any) -> RunMetrics:
        m = self.run
        W = self.w_total or 1.0
        m.duration_s = world.t
        m.objective_control = {o: self.held[o] / W for o in self.obj_ids}
        m.objective_final = {o: world.objective_control.get(o, Side.BLUE).value for o in self.obj_ids}
        m.objective_lost_t = dict(self.objective_lost_t)
        m.red_max_penetration_m = self.max_pen
        m.red_penetration_frac = self.pen_frac
        m.phase_lines_crossed = dict(self.pl_crossed)
        m.red_culminated_t = self.red_culm_t
        m.loc_open_frac = self.loc_open / W if self.w_total else 1.0
        m.port_throughput_frac = self.port / W if self.w_total else 1.0
        m.comms_uptime_frac = self.comms / W if self.w_total else 1.0
        m.time_to_defense_s = self.time_to_defense
        cas = exposed = crewed_lost = unc_lost = plat0 = c2_lost = 0
        cp0 = cp1 = rcp0 = rcp1 = cost = loss = 0.0
        r_lost = r_cas = 0
        fails: dict[Side, int] = {}
        for e in world.entities.values():
            h, pf = e.health, e.platform
            lost = h.initial - h.count
            # Single-use effectors (loitering munitions, one-way attack craft) that were *expended*
            # are munitions, not combat losses: move them out of the loss count / loss cost and into
            # munitions cost (orchestrator fix; see DECISIONS D-016).
            spent = _expended_platforms(e)
            spent = min(spent, lost)
            # Reliability failures of uncrewed systems (logistics.reliability) are mission aborts,
            # not combat losses: excluded from losses / casualties / loss cost the same way, but
            # not charged as munitions (platform assumed recovered after the battle).
            failed = min(_failed_platforms(e), lost - spent)
            if failed:
                fails[e.side] = fails.get(e.side, 0) + failed
            lost -= spent + failed
            spent += failed  # counts as surviving combat power below
            if spent > failed and e.side is Side.BLUE:
                self.munitions[Side.BLUE] = self.munitions.get(Side.BLUE, 0.0) + (spent - failed) * pf.unit_cost_usd
            if e.side is Side.BLUE:
                cas += h.personnel_initial - h.personnel
                dep = e.state.get("core", {}).get("deploy_xy") or (e.pos.x, e.pos.y)
                if (max(dep[0], e.pos.x) > self.port_east_x) if self._west else \
                        (max(self._sc.forward_of(dep[0], dep[1]), self._sc.forward_of(e.pos.x, e.pos.y)) > self.port_fwd):
                    exposed += h.personnel_initial
                if pf.crewed:
                    crewed_lost += lost
                else:
                    unc_lost += lost
                plat0 += h.initial
                cp0 += h.initial * pf.combat_value
                cp1 += (h.count + spent) * pf.combat_value
                cost += h.initial * pf.unit_cost_usd
                loss += lost * pf.unit_cost_usd
                if "c2_node" in e.tags and not e.alive:
                    c2_lost += 1
            elif e.side is Side.RED:
                r_lost += lost
                r_cas += h.personnel_initial - h.personnel
                rcp0 += h.initial * pf.combat_value
                rcp1 += (h.count + spent) * pf.combat_value
        m.blue_personnel_cas = int(cas)
        m.blue_personnel_exposed = int(exposed)
        m.blue_crewed_platforms_lost = int(crewed_lost)
        m.blue_uncrewed_platforms_lost = int(unc_lost)
        m.blue_platforms_initial = int(plat0)
        m.blue_combat_power_final_frac = cp1 / cp0 if cp0 else 1.0
        m.red_platforms_lost = int(r_lost)
        m.red_personnel_cas = int(r_cas)
        m.red_combat_power_final_frac = rcp1 / rcp0 if rcp0 else 1.0
        m.blue_force_cost_usd = cost
        m.blue_loss_cost_usd = loss
        m.blue_munitions_cost_usd = self.munitions.get(Side.BLUE, 0.0)
        m.kill_chain_attempts = len(self.tracked)
        m.kill_chain_completions = sum(1 for t in self.tracked if t in self.engaged)
        m.blue_c2_nodes_lost = int(c2_lost)
        m.extra.setdefault("core.red_munitions_cost_usd", self.munitions.get(Side.RED, 0.0))
        m.extra.setdefault("logistics.blue_uxs_failures", float(fails.get(Side.BLUE, 0)))
        m.extra.setdefault("logistics.red_uxs_failures", float(fails.get(Side.RED, 0)))
        for k, v in self.overrides.items():
            setattr(m, k, v)
        return m


class MetricsSystem:
    name = "core.metrics"
    phase = Phase.CLEANUP

    def setup(self, world: Any) -> None:
        self.interval = max(world.dt, 60.0)
        self.next_t = 0.0

    def step(self, world: Any, dt: float) -> None:
        if world.t < self.next_t - 1e-9:
            return
        self.next_t = world.t + self.interval
        world.metrics.sample(world, self.interval)


def _failed_platforms(e: Any) -> int:
    """Platforms lost to reliability failures (``logistics.reliability``; not combat losses)."""
    return int(e.state.get("reliability", {}).get("failed", 0) or 0)


def _expended_platforms(e: Any) -> int:
    """Platforms of this entity consumed by being *used* (not killed): loitering munitions launched
    (air domain records ``state["air"]["expended"]``) and one-way attack craft that fired."""
    n = int(e.state.get("air", {}).get("expended", 0) or 0)
    if "one_way_attack" in e.tags:
        n += int(sum(w.expended for w in e.weapons if getattr(w.spec.kind, "value", "") == "anti_ship") + 1e-9)
    return n
