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

Operator load (``ModChannel.DECISION_LATENCY`` "c2.operator_load"): each CP can supervise a
limited number of concurrent HITL engagement approvals (8 at a main CP, 4 elsewhere). Demand =
HITL/human-directed armed uncrewed platforms that are connected and have a Blue track within
weapon range. HITL latency is multiplied by max(1, demand / capacity) - a saturated queue.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from sim.c2._util import XY, point_in_polygon, scenario_spec, sector_polygon
from sim.c2.runtime import C2_CONSTANTS, C2Runtime
from sim.core.contracts import (
    AutonomyLevel,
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

    def __init__(self, spec: Any):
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

    def in_zone(self, x: float, y: float) -> bool:
        return any(point_in_polygon(x, y, z) for z in self.zones)


def effective_level(ctx: RoeContext, e: Any) -> AutonomyLevel:
    lvl = e.autonomy.level
    return lvl if lvl.ordinal <= ctx.cap.ordinal else ctx.cap


def _connected(e: Any) -> bool:
    return True if e.comms is None else bool(e.comms.connected)


def roe_check(world: Any, shooter: Any, weapon: Any, target: Any) -> bool:
    """Blue ROE gate called by the engine (and domain resolvers) before an engagement."""
    if shooter.side is not Side.BLUE:
        return True
    rt = getattr(world, "c2", None)
    ctx: RoeContext | None = getattr(rt, "roe_ctx", None)
    if ctx is None:
        ctx = RoeContext(scenario_spec(world))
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
    if kind in NON_LETHAL_KINDS or not ctx.pid:
        return True
    return has_pid(world, shooter, target)


def has_pid(world: Any, shooter: Any, target: Any) -> bool:
    tracks = world.tracks.get(Side.BLUE, {}) if isinstance(world.tracks, dict) else {}
    tr = tracks.get(target.id)
    if tr is None:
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
        self.ctx = RoeContext(scenario_spec(world))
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
        for nid, st in rt.node_status.items():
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


def route(world: Any, start: XY, goal: XY, mclass: Any) -> list[XY]:
    try:
        path = world.pathing.route(start, goal, mclass)
        if path:
            return [tuple(p) for p in path]  # type: ignore[misc]
    except Exception:  # noqa: BLE001 - unreachable goal / pathing not ready
        pass
    return [goal]


def operator_load_modifier(world: Any, entity: Any, spec: Any = None) -> float:
    """ModChannel.DECISION_LATENCY 'c2.operator_load' (HITL / human-directed uncrewed only)."""
    if entity.side is not Side.BLUE or entity.crewed or entity.autonomy is None or getattr(world, "c2", None) is None:
        return 1.0
    if entity.autonomy.level in (AutonomyLevel.HUMAN_IN_THE_LOOP, AutonomyLevel.HUMAN_DIRECTED):
        return float(world.c2.operator_load)
    return 1.0
