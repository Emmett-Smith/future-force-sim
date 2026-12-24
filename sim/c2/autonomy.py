"""Engagement authority, ROE and lost-link behaviour (``c2.autonomy``, Phase.C2).

Authority rule (recomputed after every comms update and whenever an autonomy level changes)
--------------------------------------------------------------------------------------------
* Crewed platforms: the crew holds authority -> ``can_engage = True``.
* Uncrewed platforms operate at ``effective level = min(own level, roe.lethal_autonomy_max)``.
  - AUTONOMOUS inside an autonomous engagement zone (scenario ROE sectors, e.g. EA EAST):
    may engage without a link; if cut off it keeps engaging only when its lost-link behaviour
    is AUTONOMOUS_ENGAGE or CONTINUE_LAST_ORDER (HOLD / RTB mean weapons tight).
  - AUTONOMOUS outside the zones behaves as human-on-the-loop.
  - HUMAN_ON_THE_LOOP / HUMAN_IN_THE_LOOP / HUMAN_DIRECTED: need a live link to the operator.

ROE check (``world.blackboard["c2.roe_check"](world, shooter, weapon, target) -> bool``)
-------------------------------------------------------------------------------------------
Blue only (Red ROE is not modelled). Blocks: (1) Blue INDIRECT fire at targets on urban land
cover unless ``roe.urban_indirect_fire_allowed``; (2) area/strike weapons (indirect, loitering,
air-to-ground) inside the radius of any ``roe.no_strike_objectives``; (3) an uncrewed shooter
relying on autonomous authority (no link) firing at a target outside the autonomous zones;
(4) positive identification when ``require_pid_for_lethal``: the shooter (or its unit) holds
its own detection, or it is connected, the shared track has quality >= 0.5 and has had time to
reach the shooter (``t >= t_shared + shooter latency``). RF C-UAS (soft kill) is non-lethal.

Lost link: an uncrewed system cut off for 120 s executes its behaviour - HOLD (stop, weapons
tight), RETURN_TO_BASE (route to its start point, status RTB), CONTINUE_LAST_ORDER (keep the
mission, no new human-approved engagements), AUTONOMOUS_ENGAGE (legal only at AUTONOMOUS;
otherwise treated as HOLD). On reconnection the previous mission is restored.

Operator load (``ModChannel.DECISION_LATENCY`` "c2.operator_load") has two parts:

* Engagement-approval queue (A-C2-21): each CP can handle a limited number of concurrent HITL
  engagement approvals (8 at a main CP, 4 elsewhere). Demand = HITL/human-directed armed
  uncrewed platforms that are connected and have a Blue track within weapon range.
  ``approval_load = max(1, demand / capacity)``.
* Operator span of control (A-C2-31..33): the operator pool is
  ``operators = operator_crew_frac x surviving crew of every working CP`` (main/tac CP, fires
  cell, ship; crew from the platform catalog, so CP casualties shrink the pool). One operator
  supervises ``uxs_per_operator`` HITL / human-directed uncrewed systems; a HOTL system counts
  ``hotl_supervision_weight`` of one and an autonomous one 0 (that is what autonomy buys).
  Supervised = alive, connected Blue uncrewed platforms that are in operation (not in reserve,
  not grounded/recharging), excluding single-use munitions in the magazine (``consumable``: their
  human burden is the per-engagement approval above), space/reach-back services and ESM-style
  static sensor nodes. ``supervision_load = max(1, weighted supervised / (operators x
  uxs_per_operator))``.

Effect: decision latency of HITL / human-directed uncrewed systems x ``max(approval_load,
supervision_load)``; of HOTL uncrewed systems x ``supervision_load``; autonomous and crewed
systems are unaffected. Tracks reported by supervised uncrewed sensors also wait
``c2_processing_s x supervision_load`` before they are shared (``fusion.py``). The two loads are not multiplied because both describe the same
saturated operators. A large uncrewed force with thin C2 therefore decides (and engages) more
slowly. ``RunMetrics.extra`` records ``c2.supervision_load_max``, and one NOTE is emitted the first
time the operator pool is overloaded.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from sim.c2._util import XY, point_in_polygon, run_metrics, scenario_spec, sector_polygon
from sim.c2.runtime import C2_CONSTANTS, C2Runtime
from sim.core.contracts import (
    AutonomyLevel,
    Domain,
    EntityStatus,
    EventType,
    LostLinkBehavior,
    Mission,
    MissionKind,
    MobilityClass,
    Phase,
    Side,
    WeaponKind,
)

AREA_STRIKE_KINDS = (WeaponKind.INDIRECT, WeaponKind.LOITERING, WeaponKind.AIR_TO_GROUND)
NON_LETHAL_KINDS = (WeaponKind.C_UAS_EW,)


def default_lost_link(level: AutonomyLevel, crewed: bool = False) -> LostLinkBehavior:
    """Default lost-link behaviour per autonomy level (used when a design element leaves it unset)."""
    if crewed:
        return LostLinkBehavior.CONTINUE_LAST_ORDER
    return {
        AutonomyLevel.HUMAN_DIRECTED: LostLinkBehavior.HOLD,
        AutonomyLevel.HUMAN_IN_THE_LOOP: LostLinkBehavior.RETURN_TO_BASE,
        AutonomyLevel.HUMAN_ON_THE_LOOP: LostLinkBehavior.CONTINUE_LAST_ORDER,
        AutonomyLevel.AUTONOMOUS: LostLinkBehavior.AUTONOMOUS_ENGAGE,
    }[level]


def legal_lost_link(level: AutonomyLevel, behavior: LostLinkBehavior) -> LostLinkBehavior:
    if behavior is LostLinkBehavior.AUTONOMOUS_ENGAGE and level is not AutonomyLevel.AUTONOMOUS:
        return LostLinkBehavior.HOLD
    return behavior


class RoeContext:
    """Pre-computed ROE geometry (zones, no-strike circles)."""

    def __init__(self, spec: Any, town_buffer_m: float = -1.0):
        roe = getattr(spec, "roe", None)
        self.cap = roe.lethal_autonomy_max if roe else AutonomyLevel.AUTONOMOUS
        self.zones: list[list[XY]] = []
        for sid in (roe.autonomous_engagement_zones if roe else []):
            poly = sector_polygon(spec, sid)
            if poly:
                self.zones.append(poly)
        self.no_strike: list[tuple[float, float, float]] = []
        for oid in (roe.no_strike_objectives if roe else []):
            for o in spec.objectives:
                if o.id == oid:
                    self.no_strike.append((float(o.pos[0]), float(o.pos[1]), float(o.radius_m)))
        self.urban_ok = bool(roe.urban_indirect_fire_allowed) if roe else True
        self.pid = bool(roe.require_pid_for_lethal) if roe else False
        self.town_buffer_m = town_buffer_m
        self.towns: Any = None
        if town_buffer_m >= 0:  # A-ROE-01: cut the towns out of the autonomous area
            from sim.domains.gaps.common import BuiltUp

            self.towns = BuiltUp(spec, zones=self.zones)

    def in_town(self, x: float, y: float) -> bool:
        return self.towns is not None and self.towns.name_at(x, y, self.town_buffer_m) is not None

    def in_zone(self, x: float, y: float) -> bool:
        return any(point_in_polygon(x, y, z) for z in self.zones) and not self.in_town(x, y)


def effective_level(ctx: RoeContext, e: Any) -> AutonomyLevel:
    lvl = e.autonomy.level
    return lvl if lvl.ordinal <= ctx.cap.ordinal else ctx.cap


def _connected(e: Any) -> bool:
    return True if e.comms is None else bool(e.comms.connected)


def town_blocks(world: Any, shooter: Any, target: Any) -> bool:
    """A-ROE-01: True if an autonomous-mode shooter may not hit ``target`` because it stands in (or within the
    margin of) a town cut out of the autonomous area. Also asked by air.loitering when a munition arrives."""
    if float(world.params.autonomy_town_buffer_m) < 0 or shooter.side is not Side.BLUE or shooter.crewed or shooter.autonomy is None:
        return False
    ctx = getattr(getattr(world, "c2", None), "roe_ctx", None)
    return ctx is not None and target.platform.domain is Domain.LAND and \
        effective_level(ctx, shooter) is AutonomyLevel.AUTONOMOUS and ctx.in_town(target.pos.x, target.pos.y)


def roe_check(world: Any, shooter: Any, weapon: Any, target: Any) -> bool:
    """Blue ROE gate called by the engine (and domain resolvers) before an engagement."""
    if shooter.side is not Side.BLUE:
        return True
    rt = getattr(world, "c2", None)
    ctx: RoeContext | None = getattr(rt, "roe_ctx", None)
    if ctx is None:
        ctx = RoeContext(scenario_spec(world), float(getattr(world.params, "autonomy_town_buffer_m", -1.0)))
        if rt is not None:
            rt.roe_ctx = ctx
    kind = weapon.kind
    tx, ty = target.pos.x, target.pos.y
    if kind is WeaponKind.INDIRECT and not ctx.urban_ok:
        try:
            if world.terrain.landcover_at(tx, ty) == "urban":
                return False
        except Exception:  # noqa: BLE001
            pass
    if kind in AREA_STRIKE_KINDS:
        for ox, oy, r in ctx.no_strike:
            if (tx - ox) ** 2 + (ty - oy) ** 2 <= r * r:
                return False
    if not shooter.crewed and shooter.autonomy is not None:
        if effective_level(ctx, shooter) is AutonomyLevel.AUTONOMOUS and not _connected(shooter):
            if not ctx.in_zone(tx, ty):
                return False
        if town_blocks(world, shooter, target):
            return False
    if kind in NON_LETHAL_KINDS or not ctx.pid:
        return True
    return has_pid(world, shooter, target)


def has_pid(world: Any, shooter: Any, target: Any) -> bool:
    tracks = world.tracks.get(Side.BLUE, {}) if isinstance(world.tracks, dict) else {}
    tr = tracks.get(target.id)
    if tr is None:
        return False
    strict = float(getattr(world.params, "civ_pid_quality", 0.0))
    if strict > 0 and target.platform.domain is Domain.LAND and tr.quality < strict:  # A-CIV-03
        return False
    if tr.sensor_entity == shooter.id:
        return True
    sensor = world.entities.get(tr.sensor_entity)
    if sensor is not None and sensor.unit_id == shooter.unit_id:
        return True
    if tr.t_shared is None or tr.quality < C2_CONSTANTS.pid_min_quality or not _connected(shooter):
        return False
    lat = 0.0 if shooter.comms is None else float(shooter.comms.latency_s)
    return world.t >= tr.t_shared + (lat if math.isfinite(lat) else math.inf)


class AutonomySystem:
    name = "c2.autonomy"
    phase = Phase.C2

    def __init__(self, runtime: C2Runtime):
        self.rt = runtime
        self.dirty = True
        self.base: dict[str, XY] = {}
        self._saved: dict[str, dict[str, Any]] = {}

    def setup(self, world: Any) -> None:
        self.ctx = RoeContext(scenario_spec(world), float(getattr(world.params, "autonomy_town_buffer_m", -1.0)))
        self.rt.roe_ctx = self.ctx  # type: ignore[attr-defined]
        for eid in sorted(world.entities):
            e = world.entities[eid]
            if e.side is Side.BLUE:
                self.base[eid] = (e.pos.x, e.pos.y)
                if e.autonomy is not None:
                    e.autonomy.lost_link = legal_lost_link(e.autonomy.level, e.autonomy.lost_link)

    def mark_dirty(self) -> None:
        self.dirty = True

    def step(self, world: Any, dt: float) -> None:
        if self.dirty:
            self.refresh(world)

    # ------------------------------------------------------------------------------
    def refresh(self, world: Any) -> None:
        self.dirty = False
        ctx, rt, t = self.ctx, self.rt, world.t
        timeout = C2_CONSTANTS.lost_link_timeout_s
        for eid in sorted(world.entities):
            e = world.entities[eid]
            if e.side is not Side.BLUE or e.autonomy is None or not e.alive:
                continue
            if e.crewed:
                e.autonomy.can_engage = True
                continue
            beh = legal_lost_link(e.autonomy.level, e.autonomy.lost_link)
            conn = _connected(e)
            lvl = effective_level(ctx, e)
            if lvl is AutonomyLevel.AUTONOMOUS and ctx.in_zone(e.pos.x, e.pos.y):
                can = conn or beh in (LostLinkBehavior.AUTONOMOUS_ENGAGE, LostLinkBehavior.CONTINUE_LAST_ORDER)
            else:
                can = conn
            since = rt.disconnected_since.get(eid)
            mobile = e.mobility is not None and e.mobility.mclass is not MobilityClass.STATIC and eid not in rt.node_kind
            lost = mobile and (not conn) and since is not None and t - since >= timeout - 1e-6
            if lost and eid not in rt.lost_link:
                self._enter_lost_link(world, e, beh)
            elif conn and eid in rt.lost_link:
                self._exit_lost_link(world, e)
            if eid in rt.lost_link and rt.lost_link[eid] in (LostLinkBehavior.HOLD.value, LostLinkBehavior.RETURN_TO_BASE.value):
                can = False
            e.autonomy.can_engage = bool(can)
        self._operator_load(world)

    def _enter_lost_link(self, world: Any, e: Any, beh: LostLinkBehavior) -> None:
        self.rt.lost_link[e.id] = beh.value
        self.rt.bump("lost_link_events")
        e.tags.add("lost_link")
        self._saved[e.id] = {"mission": e.mission, "status": e.status}
        mob = e.mobility
        if beh is LostLinkBehavior.HOLD:
            e.mission = Mission(MissionKind.MOVE, target_xy=(e.pos.x, e.pos.y), params={"c2_lost_link": "hold"}, issued_t=world.t)
            if mob is not None:
                mob.path, mob.path_idx, mob.dest, mob.moving = [], 0, None, False
            e.status = EntityStatus.LOST_LINK
        elif beh is LostLinkBehavior.RETURN_TO_BASE:
            base = self.base.get(e.id, (e.pos.x, e.pos.y))
            e.mission = Mission(MissionKind.MOVE, target_xy=base, params={"c2_lost_link": "rtb"}, issued_t=world.t)
            if mob is not None and mob.mclass is not MobilityClass.STATIC:
                mob.path, mob.path_idx, mob.dest, mob.moving = route(world, (e.pos.x, e.pos.y), base, mob.mclass), 0, base, True
            e.status = EntityStatus.RTB
        world.emit(EventType.NOTE, side=Side.BLUE, actor=e.id, text=f"lost-link behaviour: {beh.value}",
                   kind="lost_link", behavior=beh.value)

    def _exit_lost_link(self, world: Any, e: Any) -> None:
        beh = self.rt.lost_link.pop(e.id, None)
        e.tags.discard("lost_link")
        saved = self._saved.pop(e.id, None)
        if saved and beh in (LostLinkBehavior.HOLD.value, LostLinkBehavior.RETURN_TO_BASE.value):
            m = saved["mission"]
            e.mission = m
            e.status = EntityStatus.ACTIVE
            if m is not None and m.target_xy is not None and e.mobility is not None and e.mobility.mclass is not MobilityClass.STATIC:
                e.mobility.path = route(world, (e.pos.x, e.pos.y), m.target_xy, e.mobility.mclass)
                e.mobility.path_idx, e.mobility.dest, e.mobility.moving = 0, m.target_xy, True
        world.emit(EventType.NOTE, side=Side.BLUE, actor=e.id, text="link restored: resuming mission", kind="lost_link_end")

    def _operator_load(self, world: Any) -> None:
        rt = self.rt
        cap = 0.0
        for st in rt.node_status.values():
            if st.get("alive") and not st.get("denied") and st.get("kind") in ("main_cp", "tac_cp", "ship", "fires_cell"):
                cap += C2_CONSTANTS.hitl_capacity_main if st["kind"] == "main_cp" else C2_CONSTANTS.hitl_capacity_other
        cand = [
            e for e in (world.entities[i] for i in sorted(world.entities))
            if e.side is Side.BLUE and e.alive and not e.crewed and e.autonomy is not None and e.weapons
            and e.autonomy.level in (AutonomyLevel.HUMAN_IN_THE_LOOP, AutonomyLevel.HUMAN_DIRECTED) and _connected(e)
        ]
        demand = 0.0
        tracks = world.tracks.get(Side.BLUE, {}) if isinstance(world.tracks, dict) else {}
        if cand and tracks:
            T = np.array([(tr.x, tr.y) for tr in tracks.values()], dtype=float)
            for e in cand:
                rmax = max(w.spec.range_m for w in e.weapons)
                d2 = (T[:, 0] - e.pos.x) ** 2 + (T[:, 1] - e.pos.y) ** 2
                if np.any(d2 <= rmax * rmax):
                    demand += e.health.count
        rt.operator_demand = demand
        rt.operator_capacity = cap
        rt.operator_load = max(1.0, demand / cap) if cap > 0 else (1.0 if demand == 0 else 3.0)
        self._supervision_load(world)

    def _supervision_load(self, world: Any) -> None:
        """Operator span of control (A-C2-31..33); see module docstring."""
        rt = self.rt
        p = world.params
        per_op = float(getattr(p, "uxs_per_operator", 0.0) or 0.0)
        if per_op <= 0.0 or not rt.node_status:  # disabled, or no comms picture yet (first tick)
            rt.supervision_load = 1.0
            return
        w_hotl = float(getattr(p, "hotl_supervision_weight", 0.5))
        frac = float(getattr(p, "operator_crew_frac", 0.25))
        operators = 0.0
        for nid in sorted(rt.node_status):
            st = rt.node_status[nid]
            if not st.get("alive") or st.get("denied") or st.get("kind") not in ("main_cp", "tac_cp", "ship", "fires_cell"):
                continue
            ne = world.entities.get(nid)
            if ne is not None and ne.alive:
                operators += frac * float(ne.health.personnel)
        weights = {AutonomyLevel.HUMAN_IN_THE_LOOP: 1.0, AutonomyLevel.HUMAN_DIRECTED: 1.0,
                   AutonomyLevel.HUMAN_ON_THE_LOOP: w_hotl}
        demand = 0.0
        for eid in sorted(world.entities):
            e = world.entities[eid]
            if e.side is not Side.BLUE or not e.alive or e.crewed or e.autonomy is None:
                continue
            wgt = weights.get(e.autonomy.level, 0.0)
            if wgt <= 0.0 or not _supervised(e) or not _connected(e):
                continue
            demand += wgt * e.health.count
        cap = operators * per_op
        load = max(1.0, demand / cap) if cap > 0 else (1.0 if demand == 0 else 3.0)
        rt.supervision_demand = demand
        rt.supervision_capacity = cap
        rt.supervision_load = load
        if load > rt.supervision_load_max:
            rt.supervision_load_max = load
            m = run_metrics(world)
            if m is not None:
                m.extra["c2.supervision_load_max"] = round(load, 4)
        if load > 1.0 and not rt.counters.get("supervision_overload_noted"):
            rt.bump("supervision_overload_noted")
            world.emit(EventType.NOTE, side=Side.BLUE, actor=rt.root_id, kind="operator_overload",
                       text=f"Operator span of control exceeded: {demand:.0f} supervised uncrewed systems "
                            f"(HITL-equivalent) for {operators:.1f} operators; uncrewed decision latency x{load:.2f}",
                       demand=round(demand, 3), operators=round(operators, 3), load=round(load, 4))


def route(world: Any, start: XY, goal: XY, mclass: Any) -> list[XY]:
    try:
        path = world.pathing.route(start, goal, mclass)
        if path:
            return [tuple(p) for p in path]  # type: ignore[misc]
    except Exception:  # noqa: BLE001 - unreachable goal / pathing not ready
        pass
    return [goal]


_NOT_SUPERVISED_STATUS = (EntityStatus.RESERVE, EntityStatus.GROUNDED, EntityStatus.DESTROYED)
_NOT_SUPERVISED_TAGS = ("consumable", "service", "sensor_node")


def _supervised(e: Any) -> bool:
    """Uncrewed platform that needs an operator's attention while it operates (see docstring)."""
    if e.status in _NOT_SUPERVISED_STATUS:
        return False
    if e.platform.domain is Domain.SPACE or e.platform.domain is Domain.CYBER:
        return False
    tags = e.platform.tags
    return not any(t in tags for t in _NOT_SUPERVISED_TAGS)


def operator_load_modifier(world: Any, entity: Any, spec: Any = None) -> float:
    """ModChannel.DECISION_LATENCY 'c2.operator_load': HITL / human-directed uncrewed systems x
    max(approval load, supervision load); HOTL uncrewed x supervision load (module docstring)."""
    if entity.side is not Side.BLUE or entity.crewed or entity.autonomy is None or getattr(world, "c2", None) is None:
        return 1.0
    sup = float(getattr(world.c2, "supervision_load", 1.0))
    if entity.autonomy.level in (AutonomyLevel.HUMAN_IN_THE_LOOP, AutonomyLevel.HUMAN_DIRECTED):
        return max(float(world.c2.operator_load), sup)
    if entity.autonomy.level is AutonomyLevel.HUMAN_ON_THE_LOOP:
        return sup
    return 1.0
