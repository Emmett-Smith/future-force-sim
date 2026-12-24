"""Order delivery over the comms network (``c2.orders``, Phase.C2).

Plain-language model: an order (new mission) or control message (autonomy change, EMCON) is
issued at a CP and reaches each recipient entity after the recipient's current network latency:

    t_deliver = max(t_issued, time the recipient (re)connected) + recipient latency_s

A recipient that is disconnected keeps the order waiting until it reconnects; orders not
delivered within 2 h expire. Orders addressed to a unit id go to every entity of that unit.
Applying an order sets ``entity.mission`` and a route from ``world.pathing.route``; entity-mode
entities of the same unit get a small deterministic dispersion around the ordered point.
WITHDRAW orders carry ``params["c2_next_mission"]``: on arrival the unit adopts that mission.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from sim.c2._util import deterministic_offset, run_metrics
from sim.c2.runtime import C2_CONSTANTS, C2Runtime
from sim.core.contracts import (
    AutonomyLevel,
    EntityStatus,
    EventType,
    LostLinkBehavior,
    Mission,
    MissionKind,
    MobilityClass,
    Order,
    Phase,
    Side,
)

ARRIVE_M = 300.0


def resolve_recipients(world: Any, recipient: str) -> list[str]:
    if recipient in world.entities:
        return [recipient]
    return sorted(eid for eid, e in world.entities.items() if e.unit_id == recipient)


def record_dp_effect(world: Any, rec: dict[str, Any] | None, t_eff: float) -> None:
    """First effect of a decision point: decision latency = effect time - trigger time."""
    if rec is None or rec.get("t_effect") is not None:
        return
    rec["t_effect"] = t_eff
    rec["latency_s"] = t_eff - rec["t_trigger"]
    m = run_metrics(world)
    if m is not None:
        m.decision_latency_s.append(rec["latency_s"])


def apply_mission(world: Any, e: Any, mission: Mission, spread_m: float = 250.0) -> None:
    from sim.c2.autonomy import route

    tgt = mission.target_xy
    if tgt is not None and world.fidelity.value == "entity" and spread_m > 0:
        dx, dy = deterministic_offset(e.id, spread_m)
        tgt = (tgt[0] + dx, tgt[1] + dy)
    e.mission = Mission(kind=mission.kind, target_xy=tgt, area_id=mission.area_id, route_id=mission.route_id,
                        radius_m=mission.radius_m, params=dict(mission.params), issued_t=world.t)
    if e.status in (EntityStatus.RESERVE, EntityStatus.HALTED, EntityStatus.LOST_LINK):
        e.status = EntityStatus.ACTIVE
        e.tags.add("committed")
    e.tags.discard("reserve")
    mob = e.mobility
    if mission.params.get("keep_position") or tgt is None or mob is None or mob.mclass is MobilityClass.STATIC:
        return
    mob.path = route(world, (e.pos.x, e.pos.y), tgt, mob.mclass)
    mob.path_idx, mob.dest, mob.moving = 0, tgt, True
    e.status = EntityStatus.WITHDRAWING if mission.kind is MissionKind.WITHDRAW else EntityStatus.MOVING


def apply_control(world: Any, e: Any, kind: str, payload: dict[str, Any], autonomy_sys: Any = None) -> None:
    if kind == "set_autonomy" and e.autonomy is not None:
        want = AutonomyLevel(payload["level"])
        allowed = [lv for lv in e.platform.autonomy_levels if lv.ordinal <= want.ordinal] or [e.autonomy.level]
        e.autonomy.level = want if want in e.platform.autonomy_levels else max(allowed, key=lambda lv: lv.ordinal)
        if payload.get("lost_link"):
            e.autonomy.lost_link = LostLinkBehavior(payload["lost_link"])
        if autonomy_sys is not None:
            autonomy_sys.mark_dirty()
    elif kind == "emcon":
        if payload.get("enabled", True):
            e.tags.add("emcon")
        else:
            e.tags.discard("emcon")
        _invalidate_comms(world)


def _invalidate_comms(world: Any) -> None:
    rt = getattr(world, "c2", None)
    if rt is not None and hasattr(rt, "invalidate_comms"):
        rt.invalidate_comms()


@dataclass
class _Msg:
    id: str
    issuer: str
    kind: str  # "mission" | "set_autonomy" | "emcon"
    payload: dict[str, Any]
    t_issued: float
    reason: str
    pending: list[str]
    order: Order | None = None
    delivered: list[float] = field(default_factory=list)


class OrdersSystem:
    name = "c2.orders"
    phase = Phase.C2

    def __init__(self, runtime: C2Runtime, autonomy_sys: Any = None):
        self.rt = runtime
        self.autonomy_sys = autonomy_sys
        self._msgs: list[_Msg] = []
        self._known: set[str] = set()
        self._chain: dict[str, MissionKind] = {}
        self._displacing: dict[str, dict[str, Any]] = {}
        self._n = 0

    def setup(self, world: Any) -> None:
        pass

    # ---- issuing -------------------------------------------------------------------
    def _new_id(self, prefix: str) -> str:
        self._n += 1
        return f"{prefix}{self._n:04d}"

    def issue_order(self, world: Any, recipient: str, mission: Mission, *, issuer: str, reason: str = "",
                    dp_record: dict[str, Any] | None = None) -> Order:
        oid = self._new_id("ORD")
        order = Order(id=oid, issuer=issuer, recipient=recipient, mission=mission, t_issued=world.t, reason=reason)
        world.orders.append(order)
        self._known.add(oid)
        self._msgs.append(_Msg(oid, issuer, "mission", {}, world.t, reason, resolve_recipients(world, recipient), order))
        if dp_record is not None:
            self.rt.pending_effects[oid] = dp_record
        world.emit(EventType.ORDER_ISSUED, side=Side.BLUE, actor=issuer, target=recipient,
                   mission=mission.kind.value, order_id=oid, reason=reason)
        return order

    def issue_control(self, world: Any, recipient: str, kind: str, payload: dict[str, Any], *, issuer: str,
                      reason: str = "", dp_record: dict[str, Any] | None = None) -> str:
        mid = self._new_id("MSG")
        self._msgs.append(_Msg(mid, issuer, kind, dict(payload), world.t, reason, resolve_recipients(world, recipient)))
        if dp_record is not None:
            self.rt.pending_effects[mid] = dp_record
        world.emit(EventType.ORDER_ISSUED, side=Side.BLUE, actor=issuer, target=recipient, mission=kind, order_id=mid, reason=reason)
        return mid

    def watch_displacement(self, eid: str, target: tuple[float, float], jump_at: float | None = None) -> None:
        """Track a displacing CP; static CPs (no mobility) 'jump' to the target at ``jump_at``."""
        self._displacing[eid] = {"target": target, "t_arrive": None, "jump_at": jump_at}

    # ---- per tick ------------------------------------------------------------------
    def step(self, world: Any, dt: float) -> None:
        t = world.t
        for o in world.orders:  # orders appended by other systems
            if o.id not in self._known and o.t_deliver is None:
                self._known.add(o.id)
                self._msgs.append(_Msg(o.id, o.issuer, "mission", {}, o.t_issued, o.reason, resolve_recipients(world, o.recipient), o))
                world.emit(EventType.ORDER_ISSUED, side=Side.BLUE, actor=o.issuer, target=o.recipient,
                           mission=o.mission.kind.value, order_id=o.id, reason=o.reason)
        keep: list[_Msg] = []
        for msg in self._msgs:
            still: list[str] = []
            for eid in msg.pending:
                e = world.entities.get(eid)
                if e is None or not e.alive:
                    continue
                if t - msg.t_issued > C2_CONSTANTS.order_expiry_s:
                    world.emit(EventType.NOTE, side=Side.BLUE, actor=msg.issuer, target=eid, text=f"order {msg.id} expired undelivered",
                               kind="order_expired")
                    self.rt.bump("orders_expired")
                    continue
                if e.comms is None:
                    due = msg.t_issued + float(world.params.comms_hop_latency_s)
                elif not e.comms.connected or not math.isfinite(e.comms.latency_s):
                    still.append(eid)
                    continue
                else:
                    due = max(msg.t_issued, self.rt.connected_since.get(eid, msg.t_issued)) + float(e.comms.latency_s)
                due += float(world.blackboard.get("gaps.order_delay_s", 0.0))  # A-CY-05
                if t + 1e-9 < due:
                    still.append(eid)
                    continue
                self._deliver(world, msg, e, due)
            msg.pending = still
            if still:
                keep.append(msg)
            elif msg.order is not None:
                msg.order.t_deliver = max(msg.delivered) if msg.delivered else None
        self._msgs = keep
        self._monitor_arrivals(world)

    def _deliver(self, world: Any, msg: _Msg, e: Any, due: float) -> None:
        if msg.kind == "mission" and msg.order is not None:
            apply_mission(world, e, msg.order.mission)
            nxt = msg.order.mission.params.get("c2_next_mission")
            if nxt:
                self._chain[e.id] = MissionKind(nxt)
            label = msg.order.mission.kind.value
        else:
            apply_control(world, e, msg.kind, msg.payload, self.autonomy_sys)
            label = msg.kind
        msg.delivered.append(due)
        self.rt.bump("orders_delivered")
        world.emit(EventType.ORDER_RECEIVED, side=Side.BLUE, actor=e.id, target=msg.issuer, mission=label,
                   order_id=msg.id, latency_s=due - msg.t_issued, reason=msg.reason)
        record_dp_effect(world, self.rt.pending_effects.get(msg.id), due)

    def _monitor_arrivals(self, world: Any) -> None:
        for eid in sorted(self._chain):
            e = world.entities.get(eid)
            if e is None or not e.alive or e.mission is None or e.mission.kind is not MissionKind.WITHDRAW:
                self._chain.pop(eid, None)
                continue
            tg = e.mission.target_xy
            if tg is None or math.hypot(e.pos.x - tg[0], e.pos.y - tg[1]) <= ARRIVE_M:
                kind = self._chain.pop(eid)
                e.mission = Mission(kind, target_xy=tg, area_id=e.mission.area_id, params={"after_withdrawal": True}, issued_t=world.t)
                e.status = EntityStatus.DEFENDING if kind is MissionKind.DEFEND else EntityStatus.ACTIVE
        for eid in sorted(self._displacing):
            d = self._displacing[eid]
            e = world.entities.get(eid)
            if e is None or not e.alive:
                self._displacing.pop(eid)
                continue
            tg = d["target"]
            if d["t_arrive"] is None and d.get("jump_at") is not None and world.t >= d["jump_at"]:
                e.pos.x, e.pos.y = tg
            if d["t_arrive"] is None and math.hypot(e.pos.x - tg[0], e.pos.y - tg[1]) <= ARRIVE_M:
                d["t_arrive"] = world.t
            if d["t_arrive"] is not None and world.t - d["t_arrive"] >= C2_CONSTANTS.cp_setup_s:
                e.tags.discard("c2_displacing")
                self._displacing.pop(eid)
                _invalidate_comms(world)
                world.emit(EventType.NOTE, side=Side.BLUE, actor=eid, text="command post re-established", kind="c2_reestablished")
