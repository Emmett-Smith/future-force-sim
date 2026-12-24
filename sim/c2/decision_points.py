"""Decision points as first-class runtime objects (``c2.decision_points``, Phase.C2).

Life cycle of a decision point (DP) from ``world.design.decision_points``
-----------------------------------------------------------------------
1. **Armed** - its trigger is evaluated every 30 s (or every tick if ticks are longer) from the
   Blue picture (see ``policy.Perception``). A trigger may require its condition to hold for
   ``hold_s`` seconds (default 120 s for comms/ISR triggers, else 0).
2. **Deciding** - the decision takes ``decision_time_s`` scaled by who decides:
   * pre-delegated / autonomous authority (authority text contains "autonom" or
     "pre-delegated"): ``x latency_autonomous_s / latency_hitl_s`` (machine speed); the action
     executes directly on the platforms, no orders need to travel.
   * a commander/staff at a CP: x1, or x1.5 if a successor CP has command; plus any cyber
     *delay* at that CP. The authority's CP must be up and connected; resulting orders travel
     over the network (``orders.py``).
   * **contingency** - if the authority's CP is lost or cut off when the DP triggers or when
     the decision is due, subordinates execute the default option on their own after
     ``2 x decision_time_s`` (mission command).
3. **Decided** - the Blue policy picks an option (first matching ``when`` rule, else default),
   actions execute, a DECISION_POINT event is emitted and the DP is appended to
   ``RunMetrics.decision_points_fired``. ``RunMetrics.decision_latency_s`` gets
   (first effect time - trigger time): the first order received, or the decision time for
   directly executed actions. ``once: true`` DPs are then done; others re-arm after the
   condition clears (minimum 30 min).

Excursions (main-CP loss, ISR loss) are implemented by the engine (sim/core); C2 only reacts
to them (succession, ``c2_node_lost`` triggers, retasking).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from sim.c2._util import resolve_xy, run_metrics, scenario_spec
from sim.c2.orders import apply_control, apply_mission, record_dp_effect, resolve_recipients
from sim.c2.policy import Perception, choose_option
from sim.c2.runtime import C2_CONSTANTS, C2Runtime
from sim.core.contracts import EventType, Mission, MissionKind, MobilityClass, Phase, Side

DEFAULT_HOLD_S = {"comms_degraded": 120.0, "isr_coverage_below": 120.0}
KEEP_ROLE = (MissionKind.DEFEND, MissionKind.SCREEN, MissionKind.STRIKE, MissionKind.AIR_DEFENSE, MissionKind.PATROL)


def authority_mode(authority: str) -> str:
    a = authority.lower()
    return "pre_delegated" if ("autonom" in a or "pre-delegated" in a or "predelegated" in a) else "commander"


@dataclass
class DPState:
    dp: Any
    state: str = "armed"  # armed | deciding | done | cooldown
    cond_since: float | None = None
    t_trigger: float = 0.0
    t_decide: float = 0.0
    t_cooldown: float = 0.0
    mode: str = "commander"
    node: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)
    fired: int = 0


class DecisionPointSystem:
    name = "c2.decision_points"
    phase = Phase.C2

    def __init__(self, runtime: C2Runtime, orders_sys: Any, autonomy_sys: Any):
        self.rt = runtime
        self.orders = orders_sys
        self.autonomy = autonomy_sys
        self.dps: list[DPState] = []
        self.next_eval = -math.inf
        self.obj_ctrl: dict[str, str] = {}
        self._scheduled: list[tuple[float, int, Any]] = []
        self._seq = 0

    def setup(self, world: Any) -> None:
        design = getattr(world, "design", None)
        self.dps = [DPState(dp) for dp in (getattr(design, "decision_points", []) or [])]
        self.perc = Perception(world)
        self.spec = scenario_spec(world)
        try:
            world.bus.subscribe(EventType.OBJECTIVE_STATUS, self._on_objective)
        except Exception:  # noqa: BLE001
            pass

    def _on_objective(self, ev: Any) -> None:
        self.obj_ctrl[str(ev.data.get("objective"))] = str(ev.data.get("controller"))

    # ------------------------------------------------------------------------------
    def step(self, world: Any, dt: float) -> None:
        t = world.t
        while self._scheduled and self._scheduled[0][0] <= t + 1e-9:
            _, _, fn = self._scheduled.pop(0)
            fn(world)
        evaluate = t >= self.next_eval - 1e-6
        if evaluate:
            self.next_eval = t + max(C2_CONSTANTS.dp_eval_interval_s, dt)
        for s in self.dps:
            if s.state in ("armed", "cooldown") and evaluate:
                self._evaluate(world, s)
            if s.state == "deciding" and t >= s.t_decide - 1e-9:
                self._decide(world, s)

    def _schedule(self, t: float, fn: Any) -> None:
        self._seq += 1
        self._scheduled.append((t, self._seq, fn))
        self._scheduled.sort(key=lambda x: (x[0], x[1]))

    # ---- triggers -------------------------------------------------------------------
    def trigger_condition(self, world: Any, trig: Any) -> tuple[bool, dict[str, Any]]:
        k, pr, perc, rt = trig.kind, trig.params, self.perc, self.rt
        if k == "phase_line_crossed":
            frac, axis = perc.crossed(world, pr["phase_line"])
            thr = float(pr.get("min_strength_frac", 0.0))
            ok = frac > 0 and frac >= thr and (pr.get("axis") in (None, axis))
            return ok, {"value": frac, "axis": axis, "text": f"Red maneuver power {frac:.0%} of initial beyond {pr['phase_line']}"}
        if k == "enemy_in_sector":
            power, axis = perc.power_in_sector(world, pr["sector"], pr.get("west_of_x"))
            if "min_strength_frac" in pr:
                val, thr = power / perc.red_initial_power, float(pr["min_strength_frac"])
            else:
                val, thr = power, float(pr.get("min_combat_power", 0.0))
            return (power > 0 and val >= thr), {"value": val, "axis": axis, "text": f"Red maneuver forces detected in {pr['sector']}"}
        if k == "objective_threatened":
            obj = self.spec.objective(pr["objective"])
            r = float(pr.get("radius_m", obj.radius_m * 3))
            pic = perc.picture(world)
            m = pic["man"] & ((pic["x"] - obj.pos[0]) ** 2 + (pic["y"] - obj.pos[1]) ** 2 <= r * r)
            axis = perc.axis_of(pic["x"][m], pic["y"][m], pic["p"][m])
            return bool(m.any()), {"value": float(pic["p"][m].sum()), "axis": axis, "text": f"Red maneuver within {r / 1000:.1f} km of {obj.name}"}
        if k == "objective_lost":
            ctrl = self.obj_ctrl.get(pr["objective"])
            return ctrl == Side.RED.value, {"value": ctrl, "text": f"{pr['objective']} controlled by Red"}
        if k == "isr_coverage_below":
            cov = perc.coverage(world, pr.get("sector"))
            return cov < float(pr["threshold"]), {"value": cov, "text": f"ISR coverage of {pr.get('sector') or 'AO'} {cov:.0%}"}
        if k == "blue_strength_below":
            units = pr.get("units") or ([pr["unit"]] if pr.get("unit") else None)
            st = perc.blue_strength(world, units)
            return st < float(pr["threshold"]), {"value": st, "text": f"Blue strength {st:.0%} ({', '.join(units) if units else 'maneuver'})"}
        if k == "red_strength_below":
            st = perc.red_strength(world)
            return st < float(pr["threshold"]), {"value": st, "text": f"Red maneuver strength {st:.0%}"}
        if k == "comms_degraded":
            cf = rt.connected_frac
            return cf < float(pr["threshold"]), {"value": cf, "text": f"{cf:.0%} of Blue nodes connected"}
        if k == "c2_node_lost":
            node = pr["node"]
            st = rt.node_status.get(node, {})
            lost = (not st.get("alive", True)) or (bool(pr.get("include_cyber", True)) and st.get("denied", False))
            return bool(lost), {"value": node, "text": f"{node} {'destroyed' if not st.get('alive', True) else 'denied'}"}
        if k == "time_elapsed":
            return world.t >= float(pr["t_h"]) * 3600, {"value": world.t / 3600, "text": f"H+{world.t / 3600:.1f}"}
        return False, {"text": f"unknown trigger {k}"}

    def _evaluate(self, world: Any, s: DPState) -> None:
        trig = s.dp.trigger
        ok, detail = self.trigger_condition(world, trig)
        t = world.t
        if s.state == "cooldown":
            if not ok and t >= s.t_cooldown:
                s.state, s.cond_since = "armed", None
            return
        if not ok:
            s.cond_since = None
            return
        if s.cond_since is None:
            s.cond_since = t
        hold = float(trig.params.get("hold_s", DEFAULT_HOLD_S.get(trig.kind, 0.0)))
        if t - s.cond_since < hold - 1e-6:
            return
        s.state, s.t_trigger, s.detail = "deciding", t, detail
        s.mode = authority_mode(s.dp.authority)
        dtime = float(s.dp.decision_time_s)
        if s.mode == "pre_delegated":
            s.node = None
            s.t_decide = t + dtime * float(world.params.latency_autonomous_s) / max(float(world.params.latency_hitl_s), 1e-6)
        else:
            s.node = self.authority_node(s.dp.authority)
            if s.node is None or not self.rt.is_connected(s.node):
                s.mode = "contingency"
                s.t_decide = t + dtime * C2_CONSTANTS.contingency_delay_mult
            else:
                s.t_decide = t + self._staff_time(dtime, s.node) + float(world.blackboard.get("gaps.order_delay_s", 0.0))

    def _staff_time(self, dtime: float, node: str) -> float:
        mult = C2_CONSTANTS.alt_cp_decision_mult if (self.rt.root_id != self.rt.primary_root) else 1.0
        return dtime * mult + float(self.rt.node_status.get(node, {}).get("delay_s", 0.0))

    def authority_node(self, authority: str) -> str | None:
        """CP hosting the authority: keyword match on node kind/name, falling back to the root."""
        a = authority.lower()
        rt = self.rt
        prefs: list[str] = []
        if "tac" in a or "tactical" in a or "tf commander" in a:
            prefs = ["tac_cp"]
        elif "fires" in a:
            prefs = ["fires_cell"]
        elif "alternate" in a or "deputy" in a:
            prefs = ["main_cp"]
        for kind in prefs:
            for nid in rt.succession:
                if rt.node_kind.get(nid) == kind and rt.node_available(nid) and (kind != "main_cp" or nid != rt.primary_root):
                    return nid
        return rt.root_id

    # ---- decision + actions ---------------------------------------------------------
    def _decide(self, world: Any, s: DPState) -> None:
        t = world.t
        if s.mode == "commander" and (s.node is None or not self.rt.is_connected(s.node) or not self.rt.node_available(s.node)):
            s.mode = "contingency"  # authority lost while deciding
            s.t_decide = max(t, s.t_trigger + float(s.dp.decision_time_s) * C2_CONSTANTS.contingency_delay_mult)
            if t < s.t_decide - 1e-9:
                return
        if s.mode == "contingency":
            opt, why = next(o for o in s.dp.options if o.id == s.dp.default_option), "contingency"
        else:
            opt, why = choose_option(s.dp, world, self.perc, s.detail)
        rec = {
            "decision_point": s.dp.id, "name": s.dp.name, "option": opt.id, "option_name": opt.name,
            "authority": s.dp.authority, "mode": s.mode, "selection": why, "trigger_kind": s.dp.trigger.kind,
            "trigger": s.detail.get("text", ""), "axis": s.detail.get("axis"), "t_trigger": s.t_trigger,
            "t_decision": t, "latency_decision_s": t - s.t_trigger, "t_effect": None, "latency_s": None,
        }
        direct = s.mode in ("pre_delegated", "contingency")
        issuer = s.node or "policy"
        immediate = False
        for act in opt.actions:
            immediate |= self._execute(world, act.kind, dict(act.params), direct, issuer, s.dp.id, rec)
        if immediate or not opt.actions or all(a.kind == "none" for a in opt.actions):
            record_dp_effect(world, rec, t)
        world.emit(EventType.DECISION_POINT, side=Side.BLUE, actor=s.node, decision_point=s.dp.id, option=opt.id,
                   option_name=opt.name, authority=s.dp.authority, mode=s.mode, selection=why,
                   trigger_kind=s.dp.trigger.kind, trigger=rec["trigger"], latency_s=rec["latency_decision_s"],
                   contingency=s.mode == "contingency")
        m = run_metrics(world)
        if m is not None:
            m.decision_points_fired.append(rec)
        self.rt.bump("decision_points_fired")
        s.fired += 1
        if s.dp.once:
            s.state = "done"
        else:
            s.state, s.t_cooldown = "cooldown", t + C2_CONSTANTS.dp_rearm_s

    def _send(self, world: Any, unit: str, mission: Mission, direct: bool, issuer: str, reason: str, rec: dict) -> bool:
        if direct:
            for eid in resolve_recipients(world, unit):
                e = world.entities[eid]
                if e.alive:
                    apply_mission(world, e, mission)
                    if mission.params.get("c2_next_mission"):
                        self.orders._chain[eid] = MissionKind(mission.params["c2_next_mission"])
            world.emit(EventType.ORDER_RECEIVED, side=Side.BLUE, actor=unit, target=issuer, mission=mission.kind.value,
                       order_id=f"{reason}:{unit}", latency_s=0.0, reason=reason, direct=True)
            return True
        self.orders.issue_order(world, unit, mission, issuer=issuer, reason=reason, dp_record=rec)
        return False

    def _control(self, world: Any, unit: str, kind: str, payload: dict, direct: bool, issuer: str, reason: str, rec: dict) -> bool:
        if direct or unit in self.rt.node_kind:
            for eid in resolve_recipients(world, unit):
                apply_control(world, world.entities[eid], kind, payload, self.autonomy)
            return True
        self.orders.issue_control(world, unit, kind, payload, issuer=issuer, reason=reason, dp_record=rec)
        return False

    def _current_kind(self, world: Any, unit: str) -> MissionKind | None:
        for eid in resolve_recipients(world, unit):
            m = world.entities[eid].mission
            if m is not None:
                return m.kind
        return None

    def _execute(self, world: Any, kind: str, pr: dict[str, Any], direct: bool, issuer: str, reason: str, rec: dict) -> bool:
        """Execute one action; returns True if it took effect immediately (no order in transit)."""
        spec, imm = self.spec, False
        els = list(pr.get("elements", []) or [])
        if kind == "commit_reserve":
            to = pr.get("to")
            mk = MissionKind(pr.get("mission", "defend"))
            for u in els:
                m = Mission(mk, target_xy=resolve_xy(spec, to), area_id=to if isinstance(to, str) else None, params={"committed_by": reason})
                imm |= self._send(world, u, m, direct, issuer, reason, rec)
        elif kind in ("retask_isr", "shift_fires"):
            area = pr.get("area")
            for u in els:
                if kind == "retask_isr":
                    m = Mission(MissionKind.SCREEN, target_xy=resolve_xy(spec, area), area_id=area, params={"retasked_by": reason})
                else:
                    m = Mission(MissionKind.STRIKE, target_xy=resolve_xy(spec, area), area_id=area,
                                params={"keep_position": True, "priority_area": area, "shifted_by": reason})
                imm |= self._send(world, u, m, direct, issuer, reason, rec)
        elif kind in ("reposition", "withdraw"):
            to = pr.get("to")
            for u in els:
                cur = self._current_kind(world, u) or MissionKind.DEFEND
                if kind == "withdraw":
                    nxt = cur if cur in KEEP_ROLE else MissionKind.DEFEND
                    m = Mission(MissionKind.WITHDRAW, target_xy=resolve_xy(spec, to), area_id=to if isinstance(to, str) else None,
                                params={"c2_next_mission": nxt.value, "ordered_by": reason})
                else:
                    m = Mission(cur, target_xy=resolve_xy(spec, to), area_id=to if isinstance(to, str) else None, params={"ordered_by": reason})
                imm |= self._send(world, u, m, direct, issuer, reason, rec)
        elif kind == "set_autonomy":
            payload = {"level": pr["level"], "lost_link": pr.get("lost_link")}
            for u in els:
                imm |= self._control(world, u, "set_autonomy", payload, direct, issuer, reason, rec)
        elif kind == "emcon":
            on = pr.get("enabled", pr.get("on", pr.get(True, True)))
            for u in els:
                imm |= self._control(world, u, "emcon", {"enabled": bool(on)}, direct, issuer, reason, rec)
        elif kind == "activate_obstacle":
            site = pr.get("site")
            pos = resolve_xy(spec, site)
            radius = next((p.radius_m for p in spec.named_positions if p.id == site), 700.0) if spec else 700.0
            world.blackboard.setdefault("land.obstacle_requests", []).append(
                {"site": site, "pos": pos, "radius_m": radius, "t": world.t, "decision_point": reason, "elements": els})
            imm = True
            for u in els:
                self._send(world, u, Mission(MissionKind.OBSTACLE, target_xy=pos, area_id=site, params={"ordered_by": reason}),
                           direct, issuer, reason, rec)
        elif kind == "relocate_c2":
            imm |= self._relocate(world, pr.get("node"), pr.get("to"), reason, rec)
        return imm

    def _relocate(self, world: Any, node: str | None, to: Any, reason: str, rec: dict) -> bool:
        rt = self.rt
        if isinstance(to, str) and to in rt.node_kind:  # transfer of command to another CP
            def handover(w: Any, to=to) -> None:
                rt.root_override = to
                rt.invalidate_comms()
                w.emit(EventType.NOTE, side=Side.BLUE, actor=to, target=node, text=f"{to} assumes command", kind="c2_handover")
                record_dp_effect(w, rec, w.t)
            self._schedule(world.t + C2_CONSTANTS.command_handover_s, handover)
            return False
        e = world.entities.get(node) if node else None
        tgt = resolve_xy(self.spec, to)
        if e is None or not e.alive or tgt is None:
            return True
        e.tags.add("c2_displacing")
        rt.invalidate_comms()
        if e.mobility is not None and e.mobility.mclass is not MobilityClass.STATIC:
            apply_mission(world, e, Mission(MissionKind.MOVE, target_xy=tgt, params={"c2_relocation": reason}), spread_m=0.0)
            self.orders.watch_displacement(e.id, tgt)
        else:
            travel = math.hypot(tgt[0] - e.pos.x, tgt[1] - e.pos.y) / 10.0  # ~36 km/h road move
            self.orders.watch_displacement(e.id, tgt, jump_at=world.t + travel)
        return True
