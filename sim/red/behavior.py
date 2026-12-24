"""Red COA execution system (Phase.DECISION) - behaviour tree per maneuver company.

Plain-language model
--------------------
Setup: the COA is turned into an allocation (``sim.red.coa``): each maneuver company (or part of
one) becomes an *element* assigned to the main axis, a supporting axis, the feint or the
reserve. Every tick each element runs this state machine::

    ASSEMBLY --(t >= H-hour; feint: H + offset)--> MARCH (road column)
    MARCH --(known Blue ground track within 6 km, or past PL BRAVO)--> APPROACH (deployed)
    APPROACH --(objective or Blue track within 2 km)--> ASSAULT
    ASSAULT/any --(inside objective radius)--> CONSOLIDATE (hold ~seize time) --> next objective
    RESERVE --(commit rule fires)--> MARCH on the committed axis

Holds (status HALTED, movement stopped) override movement, in priority order: obstacle block
flag from the land domain (``entity.state["land"]["blocked_until"]``), destroyed bridge on the
route (wait for engineers on the main axis / reroute otherwise), going to ground for
``ground_time_s`` after any loss, deliberate-attack synchronisation (wait while more than
``sync_lead_m`` ahead of the slowest other axis, at most ``sync_max_wait_s`` per phase line),
and a feint stopping at its limit phase line.

Break-points (losses AND suppression): with ``w = params.red_culm_suppression_weight`` [A-RED-07]
and ``s`` a platform's suppression (0..1, see ``sim.core.damage``), an element whose *effective*
strength ``(alive / initial platforms) x (1 - w x s_mean)`` falls below
``params.red_unit_breakpoint`` is CULMINATED (stops; one UNIT_CULMINATED event). When the
battalion's effective maneuver combat power (sum of ``count x combat_value x (1 - w x s)`` over all
maneuver elements, reserve included) falls below ``coa.breakpoint`` (or
``params.red_force_breakpoint``) x initial, one UNIT_CULMINATED event with ``actor="RED_FORCE"``
is emitted and every maneuver element withdraws ``withdraw_dist_m`` along its axis and then
stays CULMINATED. So a force that is pinned down AND bleeding breaks earlier than one that is
only bleeding; suppression alone (no losses) cannot break a company while ``w < 0.5``.

In-run adaptation (``coa.adapt_on_stall``, default on): Red re-plans ONCE after H-hour, while not
culminated, when either (a) the main-effort lead has advanced less than ``adapt_progress_m``
(RD-37, 500 m) in ``params.red_adapt_stall_min`` minutes [A-RED-08] (time spent consolidating on
an objective does not count as stalled), or (b) battalion effective strength is below the
force break-point + ``params.red_adapt_strength_margin`` [A-RED-09]. The re-plan:

1. reinforces success: candidate axes are the land routes on which Red still has live,
   attacking (not culminated) elements; among those within ``adapt_depth_tie_m`` (RD-39, 2 km)
   of the deepest penetration it picks the one with the *weakest observed Blue* (sum of
   count x combat_value of the Blue ground units Red currently tracks within
   ``adapt_corridor_m`` (RD-38) of the route ahead of Red's lead on it), then the deepest. This
   may be the current main axis (then the re-plan reinforces it rather than shifting);
2. if the axis changes, re-designates: old main-effort elements become supporting (they keep
   fixing on their axis), supporting elements on the new axis become the main effort, and
   followers, fires, EW and strike aim points shift to the new axis;
3. commits the reserve to the chosen axis at once (if still uncommitted; same behaviour as a
   normal commitment, only earlier);
4. raises EW and UAS intensity by ``params.red_adapt_intensity_boost`` [A-RED-10] (capped at 1);

and emits one NOTE (``kind="red_replan"``) recording the trigger, old and new axis.

Reserve commitment (``coa.commit_reserve_on``): ``main_axis_success`` = when any attacking
element crosses PL CHARLIE (phase line order 3); ``pl:<id>`` = when any crosses that line;
``time:<h>`` = at that hour. The reserve goes to the axis with the deepest penetration.

Supporting assets get missions only (domain systems execute them); see
``docs/model_notes/red.md`` for the exact mission kinds and ``params`` keys. Ground followers
(recon, engineers, HQ, air defense, EW, mortars, artillery displacement) are moved here along
the main axis relative to the lead company.

Speeds: the ``ModChannel.SPEED`` modifier ``red.formation`` returns the formation factor
(march / approach / assault, see ``sim.red.doctrine``); ``core.red_speed`` separately applies
``coa.speed_mult x params.red_speed_mult``. Detectability: ``ModChannel.DETECT_TARGET``
modifier ``red.formation`` (column 1.3, deployed 1.0, assault 0.9, halted in cover 0.8).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from sim.core.contracts import (
    Category,
    Domain,
    Entity,
    EntityStatus,
    EventType,
    Fidelity,
    Mission,
    MissionKind,
    Phase,
    Side,
    WeaponKind,
)
from sim.domains.cyber_ew.common import jam_radius
from sim.red.coa import (
    MANEUVER_ROLES,
    plan_allocation,
    realize_elements,
    red_pools,
    split_entity,
)
from sim.red.doctrine import DOCTRINE, RedDoctrine
from sim.red.geometry import Polyline, crossed_line, dist

NS = "red"  # entity.state namespace and blackboard prefix
INF = float("inf")
ACTIVE_STATES = ("march", "approach", "assault", "consolidate")
FORMATION_ORDER = {"assembly": 0, "march": 1, "approach": 2, "assault": 3}


def _west(spec: Any) -> bool:
    return float(getattr(spec, "red_advance_bearing_deg", 270.0)) % 360.0 == 270.0 and \
        getattr(spec, "red_start_line", None) is None


def spec_pen(spec: Any, x: float, y: float) -> float:
    """Red advance past its start line along the scenario's attack axis (start_x - x if westward)."""
    if _west(spec):
        return float(spec.red_start_line_x) - x
    return float(spec.penetration_of(x, y))


def spec_crossed(spec: Any, pts: Any, x: float, y: float) -> bool:
    """Phase-line crossing along the scenario's attack axis (west of the line if westward)."""
    if _west(spec):
        return crossed_line(pts, x, y)
    return bool(spec.crossed_phase_line(pts, x, y))



# --------------------------------------------------------------------------------------
# World access helpers (robust to the fake worlds used in unit tests)
# --------------------------------------------------------------------------------------


def scenario_spec(world: Any) -> Any:
    sc = world.scenario
    return getattr(sc, "spec", sc)


_ROLE_CACHE: dict[str, dict[str, str]] = {}


def unit_roles(world: Any) -> dict[str, str]:
    """OOB unit id -> role. Prefers an OOB object on the world, else loads the scenario OOB."""
    bb = world.blackboard
    if f"{NS}.roles" in bb:
        return bb[f"{NS}.roles"]
    oob = getattr(world, "red_oob", None) or getattr(world.scenario, "red_oob", None)
    roles: dict[str, str] = {}
    if oob is not None and hasattr(oob, "units"):
        roles = {u.id: u.role for u in oob.units}
    else:
        spec = scenario_spec(world)
        key = str(getattr(spec, "red_oob", ""))
        if key not in _ROLE_CACHE:
            try:
                from sim.core.schemas import load_red_oob

                _ROLE_CACHE[key] = {u.id: u.role for u in load_red_oob(spec).units}
            except Exception:  # pragma: no cover - no OOB file: infer below
                _ROLE_CACHE[key] = {}
        roles = dict(_ROLE_CACHE[key])
    # infer any unit missing from the OOB from its platform category
    cat_role = {Category.MANEUVER: "maneuver", Category.RECON: "recon", Category.FIRES: "fires",
                Category.AIR_DEFENSE: "air_defense", Category.EW: "ew", Category.ISR: "uas",
                Category.STRIKE: "strike_uas", Category.ENGINEER: "engineer", Category.C2: "hq",
                Category.LOGISTICS: "logistics", Category.MARITIME: "maritime", Category.CYBER: "cyber"}
    for e in world.entities.values():
        if e.side is Side.RED and e.unit_id not in roles:
            r = cat_role.get(e.platform.category, "maneuver")
            if r == "maneuver" and e.platform.target_class.value == "heavy_armor":
                r = "armor"
            if e.platform.domain is Domain.AIR and r == "strike_uas" and e.platform.crewed:
                r = "aviation"
            if e.platform.domain is Domain.SEA:
                r = "maritime"
            roles[e.unit_id] = r
    bb[f"{NS}.roles"] = roles
    return roles


def emit(world: Any, etype: EventType, **kw: Any) -> None:
    fn = getattr(world, "emit", None)
    if callable(fn):
        fn(etype, **kw)
    else:
        world.bus.emit(etype, **kw)


def set_mission(e: Entity, kind: MissionKind, t: float, *, route_id: str | None = None,
                area_id: str | None = None, target_xy: tuple[float, float] | None = None,
                radius_m: float = 0.0, params: dict[str, Any] | None = None) -> None:
    """Replace the mission only if kind/route/area changed (keeps issued_t stable), else update."""
    m = e.mission
    if m is None or m.kind is not kind or m.route_id != route_id or m.area_id != area_id:
        e.mission = Mission(kind=kind, target_xy=target_xy, area_id=area_id, route_id=route_id,
                            radius_m=radius_m, params=dict(params or {}), issued_t=t)
    else:
        m.target_xy = target_xy
        m.radius_m = radius_m
        if params:
            m.params.update(params)


def halt(e: Entity) -> None:
    mob = e.mobility
    if mob is not None:
        mob.path = []
        mob.path_idx = 0
        mob.dest = None
        mob.moving = False


def give_path(e: Entity, path: list[tuple[float, float]]) -> None:
    mob = e.mobility
    if mob is None:
        return
    pts = [(float(x), float(y)) for x, y in path]
    if len(pts) >= 2 and math.hypot(pts[0][0] - e.pos.x, pts[0][1] - e.pos.y) < 1.0:
        pts = pts[1:]
    if not pts:
        halt(e)
        return
    mob.path = pts
    mob.path_idx = 0
    mob.dest = pts[-1]
    mob.moving = True


def path_done(e: Entity) -> bool:
    mob = e.mobility
    return mob is None or not mob.path or mob.path_idx >= len(mob.path)


# --------------------------------------------------------------------------------------
# Elements
# --------------------------------------------------------------------------------------


@dataclass
class Element:
    id: str
    unit_id: str
    role: str
    group: str
    kind: str  # main | support | feint | reserve
    route_id: str | None
    members: list[str]
    initial_count: int = 0
    initial_power: float = 0.0
    state: str = "assembly"
    depart_t: float = INF
    hold_until: float = 0.0
    hold: str = ""
    culminated: bool = False
    dead: bool = False
    last_count: int = 0
    objectives: list[tuple[str, float]] = field(default_factory=list)
    done: set[str] = field(default_factory=set)
    consolidate_until: float = 0.0
    sync_waited: float = 0.0
    pl_crossed: int = 0
    s: float = 0.0
    adv: float = 0.0
    xy: tuple[float, float] = (0.0, 0.0)
    bridge: str | None = None
    bridge_t0: float = 0.0
    path_key: tuple | None = None

    @property
    def attacking(self) -> bool:
        return self.kind in ("main", "support") or (self.kind == "reserve" and self.state != "reserve")


# --------------------------------------------------------------------------------------
# Allocation entry point (used by provide_systems and setup; idempotent)
# --------------------------------------------------------------------------------------


def ensure_allocation(world: Any) -> dict[str, Any] | None:
    """Allocate Red maneuver companies to COA groups once (splitting aggregate entities)."""
    bb = world.blackboard
    if f"{NS}.elements" in bb:
        return bb[f"{NS}.elements"]
    coa = getattr(world, "coa", None)
    if coa is None or not world.entities:
        return None
    spec = scenario_spec(world)
    roles = unit_roles(world)
    pools = red_pools(world, roles)
    if not pools:
        bb[f"{NS}.elements"] = {}
        return bb[f"{NS}.elements"]
    starts = {r.id: (float(r.points[0][0]), float(r.points[0][1])) for r in spec.routes}
    plan = plan_allocation(coa, pools, starts, existing_ids=set(world.entities))
    members = realize_elements(world, plan)
    out = {el.id: {"unit": el.unit_id, "role": el.role, "group": el.group, "kind": el.kind,
                   "route": el.route_id, "n": el.n, "members": members[el.id]} for el in plan.elements}
    bb[f"{NS}.elements"] = out
    bb[f"{NS}.allocation"] = plan.summary()
    return out


# --------------------------------------------------------------------------------------
# The system
# --------------------------------------------------------------------------------------


class RedBehaviorSystem:
    """Executes the Red COA: maneuver behaviour trees + tasking of supporting assets."""

    name = NS
    phase = Phase.DECISION

    def __init__(self, doctrine: RedDoctrine | None = None):
        self.doc = doctrine or DOCTRINE
        self.ready = False

    # ------------------------------------------------------------------ setup
    def setup(self, world: Any) -> None:
        if self.ready:
            return
        self.ready = True
        self.coa = getattr(world, "coa", None)
        if self.coa is None:
            self.active = False
            return
        self.active = True
        doc = self.doc
        spec = scenario_spec(world)
        self.spec = spec
        self.routes = {r.id: Polyline(r.points) for r in spec.routes}
        self.route_axis = {r.id: r.axis for r in spec.routes}
        self.pls = sorted(((pl.order, pl.id, pl.points) for pl in spec.phase_lines), key=lambda x: x[0])
        self.objs = {o.id: o for o in spec.objectives}
        self.start_x = float(spec.red_start_line_x)
        self.h_t = float(self.coa.h_hour_h) * 3600.0
        self.prep_t = max(0.0, self.h_t - float(self.coa.prep_fires_h) * 3600.0)
        self.main = self.coa.main_axis
        if self.main not in self.routes:
            raise ValueError(f"COA {self.coa.id}: unknown main axis {self.main}")
        bp = self.coa.breakpoint if self.coa.breakpoint is not None else world.params.red_force_breakpoint
        self.force_bp = float(bp)
        # A-RED-11: per-run spread of break-points (0 = deterministic, the default)
        self.bp_sd = float(getattr(world.params, "red_breakpoint_sd", 0.0))
        self._unit_bp: dict[str, float] = {}
        if self.bp_sd > 0:
            g = world.rng.stream("red.breakpoint", "battalion")
            self.force_bp = float(min(0.9, max(0.5, g.normal(self.force_bp, self.bp_sd))))
        self.consolidate_s = max(doc.consolidate_min_s,
                                 doc.consolidate_seize_mult * float(getattr(world.params, "seize_time_s", 1800.0)))
        # bridges on each route: (bridge id, s, pos)
        self.route_bridges: dict[str, list[tuple[str, float]]] = {}
        for rid, poly in self.routes.items():
            lst = []
            for b in getattr(spec, "bridges", []) or []:
                s, d = poly.project(*b.pos)
                if d <= doc.bridge_corridor_m:
                    lst.append((b.id, s))
            self.route_bridges[rid] = sorted(lst, key=lambda x: x[1])
        self.roles = unit_roles(world)
        alloc = ensure_allocation(world) or {}
        self.elements: list[Element] = []
        for eid in sorted(alloc):
            a = alloc[eid]
            el = Element(id=eid, unit_id=a["unit"], role=a["role"], group=a["group"], kind=a["kind"],
                         route_id=a["route"], members=list(a["members"]))
            ents = [world.entities[m] for m in el.members if m in world.entities]
            el.initial_count = sum(e.health.count for e in ents)
            el.initial_power = sum(e.health.count * e.platform.combat_value for e in ents)
            el.last_count = el.initial_count
            if el.kind == "reserve":
                el.state = "reserve"
            elif el.kind == "feint":
                el.depart_t = max(0.0, self.h_t + float(self.coa.feint.t_offset_h) * 3600.0)
            else:
                el.depart_t = self.h_t
            if el.route_id:
                el.objectives = self._objectives_for(el.route_id)
            self.elements.append(el)
        self.initial_power = sum(el.initial_power for el in self.elements)
        self.force_culminated = False
        self.reserve_committed: str | None = None
        self.lead_s = 0.0
        self.lead_xy = self.routes[self.main].start
        self.gap_ready: dict[str, float] = {}
        self.bridged: set[str] = set()
        self.next_task_t = -INF
        self.notes_done: set[str] = set()
        prm = world.params
        self.supp_w = float(getattr(prm, "red_culm_suppression_weight", 0.0))
        self.adapt_on = bool(getattr(self.coa, "adapt_on_stall", False))
        self.adapted = False
        self.intensity_boost = 0.0
        self.ew_hold = float(getattr(prm, "red_ew_hold", 0.0)) > 0.0
        self.adapt_stall_s = float(getattr(prm, "red_adapt_stall_min", 60.0)) * 60.0
        self.adapt_margin = float(getattr(prm, "red_adapt_strength_margin", 0.0))
        self._prog_s = -INF
        self._prog_t = self.h_t
        self._setup_support(world)
        self.hq_delay_s = 60.0 * float(getattr(prm, "red_hq_loss_delay_min", 0.0))  # A-RED-14
        self.hq_lost_t: float | None = None
        self._start_silence(world)
        for el in self.elements:
            self._mark(world, el, el.state)
            for e in self._members(world, el):
                if el.state == "reserve":
                    set_mission(e, MissionKind.RESERVE, world.t, params=self._el_params(el))
                    e.status = EntityStatus.RESERVE
                else:
                    set_mission(e, MissionKind.ATTACK, world.t, route_id=el.route_id,
                                area_id=self._cur_obj(el), target_xy=self._target_xy(el),
                                params=self._el_params(el))
        world.blackboard[f"{NS}.behavior_installed"] = True

    def _setup_support(self, world: Any) -> None:
        """Classify non-maneuver Red units; commit a fraction of maritime craft (splitting)."""
        coa = self.coa
        by_unit: dict[str, list[Entity]] = {}
        for e in world.entities.values():
            if e.side is Side.RED and e.alive:
                by_unit.setdefault(e.unit_id, []).append(e)
        self.support: dict[str, list[str]] = {}  # task key -> entity ids
        mi = float(coa.maritime_intensity)
        for uid in sorted(by_unit):
            role = self.roles.get(uid, "maneuver")
            if role in MANEUVER_ROLES:
                continue
            ents = sorted(by_unit[uid], key=lambda x: x.id)
            p = ents[0].platform
            if role == "air_defense":
                key = "manpads" if "vehicle_borne_team" in p.tags or "manpads" in p.id else "air_defense"
            elif role == "fires":
                rng = max((w.range_m for w in p.weapons if w.kind is WeaponKind.INDIRECT), default=0.0)
                key = "mortar" if rng < 10_000 else "artillery"
            elif role == "maritime" and "minelayer" in p.tags:
                key = "minelayer"
            elif role == "maritime":
                n = sum(e.health.count for e in ents)
                k = 0 if mi <= 0 else min(n, max(1, int(math.floor(n * mi + 0.5))))
                commit, held = self._take(world, uid, ents, k)
                self.support.setdefault("maritime_commit", []).extend(commit)
                self.support.setdefault("maritime_held", []).extend(held)
                continue
            else:
                key = role
            self.support.setdefault(key, []).extend(e.id for e in ents)
            if key == "sof":  # moved by gaps.raids
                continue
            if key == "ew" and self.ew_hold:  # A-EW-15: silent from the first tick, see _release_jammer
                for e in ents:
                    e.tags.add("emcon")
        self._hold_enablers(world)

    def _take(self, world: Any, uid: str, ents: list[Entity], k: int) -> tuple[list[str], list[str]]:
        n = sum(e.health.count for e in ents)
        if k <= 0:
            return [], [e.id for e in ents]
        if k >= n:
            return [e.id for e in ents], []
        commit, held, need = [], [], k
        for e in ents:
            c = e.health.count
            if need >= c:
                commit.append(e.id)
                need -= c
            elif need > 0:
                a, b = split_entity(world, e, [need, c - need], [f"{uid}-a", f"{uid}-b"])
                commit.append(a.id)
                held.append(b.id)
                need = 0
            else:
                held.append(e.id)
        return commit, held

    # ------------------------------------------------------------------ helpers
    def _members(self, world: Any, el: Element) -> list[Entity]:
        ents = world.entities
        return [e for m in el.members if (e := ents.get(m)) is not None and e.alive]

    def _objectives_for(self, rid: str) -> list[tuple[str, float]]:
        poly = self.routes[rid]
        tol = self.doc.objective_route_tol_m
        out = []
        for oid in self.coa.objective_priority:
            o = self.objs.get(oid)
            if o is None:
                continue
            s, d = poly.project(*o.pos)
            if d <= tol:
                out.append((oid, s))
        if not out:
            cands = []
            for o in self.objs.values():
                s, d = poly.project(*o.pos)
                if d <= tol:
                    cands.append((s, o.id))
            out = [(oid, s) for s, oid in sorted(cands)]
        return out

    def _cur_obj(self, el: Element) -> str | None:
        for oid, s_obj in el.objectives:
            if oid in el.done:
                continue
            if s_obj < el.s - self.objs[oid].radius_m:
                continue
            return oid
        return None

    def _target_xy(self, el: Element) -> tuple[float, float] | None:
        oid = self._cur_obj(el)
        if oid:
            return tuple(self.objs[oid].pos)  # type: ignore[return-value]
        return self.routes[el.route_id].end if el.route_id else None

    def _company_bp(self, world: Any, el_id: str) -> float:
        base = float(world.params.red_unit_breakpoint)
        if self.bp_sd <= 0:
            return base
        bp = self._unit_bp.get(el_id)
        if bp is None:
            g = world.rng.stream("red.breakpoint", el_id)
            bp = self._unit_bp[el_id] = float(min(0.9, max(0.5, g.normal(base, self.bp_sd))))
        return bp

    def _el_params(self, el: Element) -> dict[str, Any]:
        return {"element": el.id, "group": el.group, "role": el.kind, "formation": el.state,
                "objective": self._cur_obj(el), "depart_t": el.depart_t if el.depart_t < INF else None}

    def _mark(self, world: Any, el: Element, formation: str, held: bool = False) -> None:
        doc = self.doc
        deliberate = self.coa.attack_type == "deliberate"
        sp = {"march": doc.march_speed_factor, "withdrawing": doc.march_speed_factor,
              "approach": doc.approach_speed_factor_deliberate if deliberate else doc.approach_speed_factor_hasty,
              "assault": doc.assault_speed_factor}.get(formation, 1.0)
        if held or formation in ("assembly", "reserve", "consolidate", "culminated"):
            det = doc.detect_halted_cover if self._in_cover(world, el.xy) else 1.0
        else:
            det = {"march": doc.detect_march, "approach": doc.detect_approach,
                   "assault": doc.detect_assault}.get(formation, 1.0)
        for e in self._members(world, el):
            st = e.scratch(NS)
            st.update(element=el.id, group=el.group, role=el.kind, formation=formation,
                      speed_factor=sp, detect_factor=det, held=held, hold=el.hold if held else "")
            if e.mission is not None:
                e.mission.params["formation"] = formation

    def _in_cover(self, world: Any, xy: tuple[float, float]) -> bool:
        terr = getattr(world, "terrain", None)
        if terr is None:
            return False
        try:
            return terr.landcover_at(xy[0], xy[1]) in ("forest", "urban")
        except Exception:
            return False

    def _path_along(self, world: Any, e: Entity, rid: str, s_target: float,
                    final_xy: tuple[float, float] | None = None) -> list[tuple[float, float]]:
        """Path from e to arc length s_target on route rid (joins via pathing if off-route)."""
        poly = self.routes[rid]
        s_e, d_e = poly.project(e.pos.x, e.pos.y)
        mclass = e.mobility.mclass if e.mobility else None
        if d_e > self.doc.route_join_tol_m:
            join = poly.point_at(s_e)
            lead = self._route(world, (e.pos.x, e.pos.y), join, mclass)
            path = lead + poly.sub_path(s_e, s_target)[1:]
        else:
            path = [(e.pos.x, e.pos.y)] + poly.sub_path(s_e, s_target)
        if final_xy is not None and dist(path[-1], final_xy) > 200.0:
            path += self._route(world, path[-1], final_xy, mclass)[1:]
        return path

    def _route(self, world: Any, a: tuple[float, float], b: tuple[float, float], mclass: Any) -> list:
        pf = getattr(world, "pathing", None)
        if pf is not None and mclass is not None:
            try:
                p = pf.route(a, b, mclass)
                if p:
                    return [tuple(q) for q in p]
            except Exception:
                pass
        return [tuple(a), tuple(b)]

    def _blue_ground_tracks(self, world: Any) -> list[tuple[str, float, float]]:
        tracks = getattr(world, "tracks", {}) or {}
        out = []
        for tid, tr in sorted((tracks.get(Side.RED) or {}).items()):
            tgt = world.entities.get(tid)
            if tgt is not None and (not tgt.alive or tgt.platform.domain is not Domain.LAND):
                continue
            out.append((tid, tr.x, tr.y))
        return out

    def _note(self, world: Any, key: str, text: str, **data: Any) -> None:
        if key in self.notes_done:
            return
        self.notes_done.add(key)
        emit(world, EventType.NOTE, side=Side.RED, actor="RED_FORCE", text=text, **data)

    # ------------------------------------------------------------------ step
    def step(self, world: Any, dt: float) -> None:
        if not self.ready:
            self.setup(world)
        if not self.active:
            return
        t = world.t
        if t >= self.prep_t and self.coa.prep_fires_h > 0:
            self._note(world, "prep", f"Red preparatory fires begin ({self.coa.id})", coa=self.coa.id)
        if t >= self.h_t:
            self._note(world, "h", f"Red H-hour: attack begins on {self.main}", coa=self.coa.id)
        tracks = self._blue_ground_tracks(world)
        self._update_elements(world, t)
        if self.hq_delay_s > 0 and self.hq_lost_t is None:
            self._check_hq(world, t)
        if self.silent and t >= self.h_t:
            self._end_silence(world)
        frac = self._check_force_culmination(world, t)
        self._check_adapt(world, t, frac)
        self._check_reserve(world, t)
        for el in self.elements:
            self._tick_element(world, el, t, dt, tracks)
        self._update_lead()
        if self.not_arrived:
            self._enabler_arrivals(world, t)
        if t >= self.next_task_t:
            self.next_task_t = t + self.doc.tasking_interval_s
            self._task_support(world, t, tracks)
        world.blackboard[f"{NS}.state"] = {
            "force_culminated": self.force_culminated, "reserve_committed": self.reserve_committed,
            "lead_s": self.lead_s, "lead_xy": self.lead_xy, "main_axis": self.main, "adapted": self.adapted,
            "elements": {el.id: el.state for el in self.elements},
        }

    def _update_elements(self, world: Any, t: float) -> None:
        for el in self.elements:
            ms = self._members(world, el)
            n = sum(e.health.count for e in ms)
            if n <= 0:
                el.dead = True
                continue
            el.xy = (sum(e.pos.x * e.health.count for e in ms) / n, sum(e.pos.y * e.health.count for e in ms) / n)
            if el.route_id:
                el.s, _ = self.routes[el.route_id].project(*el.xy)
            el.adv = spec_pen(self.spec, el.xy[0], el.xy[1])
            crossed = 0
            for order, _pid, pts in self.pls:
                if spec_crossed(self.spec, pts, el.xy[0], el.xy[1]):
                    crossed = order
            if crossed > el.pl_crossed:
                el.pl_crossed = crossed
                el.sync_waited = 0.0
            if n < el.last_count:
                el.hold_until = max(el.hold_until, t + self.doc.ground_time_s)
            el.last_count = n
            if el.culminated or el.initial_count <= 0:
                continue
            strength = n / el.initial_count
            supp = sum(e.health.suppression * e.health.count for e in ms) / n
            eff = strength * (1.0 - self.supp_w * supp)
            if eff < self._company_bp(world, el.id):
                el.culminated = True
                emit(world, EventType.UNIT_CULMINATED, side=Side.RED, actor=el.id,
                     strength=strength, effective=round(eff, 4), suppression=round(supp, 4),
                     unit=el.unit_id, level="company", element=el.id)
                if el.state not in ("withdrawing",):
                    el.state = "culminated"
                    for e in ms:
                        halt(e)
                        e.status = EntityStatus.CULMINATED
                    self._mark(world, el, "culminated")

    def _check_force_culmination(self, world: Any, t: float) -> float:
        """Battalion effective strength fraction (losses x suppression); culminates below the
        break-point. Returns the fraction (1.0 if already culminated / nothing to measure)."""
        if self.force_culminated or self.initial_power <= 0:
            return 1.0
        power = 0.0
        eff_power = 0.0
        w = self.supp_w
        for el in self.elements:
            for e in self._members(world, el):
                p = e.health.count * e.platform.combat_value
                power += p
                eff_power += p * (1.0 - w * e.health.suppression)
        frac = eff_power / self.initial_power
        if frac >= self.force_bp:
            return frac
        self.force_culminated = True
        world.blackboard[f"{NS}.culminated_t"] = t
        emit(world, EventType.UNIT_CULMINATED, side=Side.RED, actor="RED_FORCE", strength=frac,
             losses_only=round(power / self.initial_power, 4),
             level="force", breakpoint=self.force_bp, coa=self.coa.id)
        for el in self.elements:
            if el.dead:
                continue
            ms = self._members(world, el)
            if el.state in ("assembly", "reserve") or not el.route_id:
                el.state = "culminated"
                for e in ms:
                    halt(e)
                    e.status = EntityStatus.CULMINATED
                self._mark(world, el, "culminated")
                continue
            el.state = "withdrawing"
            s_back = max(0.0, el.s - self.doc.withdraw_dist_m)
            for e in ms:
                give_path(e, self._path_along(world, e, el.route_id, s_back))
                e.status = EntityStatus.WITHDRAWING
                set_mission(e, MissionKind.WITHDRAW, t, route_id=el.route_id,
                            target_xy=self.routes[el.route_id].point_at(s_back), params=self._el_params(el))
            self._mark(world, el, "withdrawing")
        return frac

    # ------------------------------------------------------------------ in-run adaptation
    def _check_adapt(self, world: Any, t: float, frac: float) -> None:
        """One-time re-plan when the main effort stalls or the battalion nears its break-point
        (see module docstring)."""
        if not self.adapt_on or self.adapted or self.force_culminated or t < self.h_t or self._leaderless(t):
            return
        mains = [el for el in self.elements if el.kind == "main" and not el.dead]
        if any(el.state == "consolidate" for el in mains) or self._prog_s == -INF:
            self._prog_s, self._prog_t = self.lead_s, t  # consolidation is progress, not a stall
        elif self.lead_s >= self._prog_s + self.doc.adapt_progress_m:
            self._prog_s, self._prog_t = self.lead_s, t
        trigger = ""
        if t - self._prog_t >= self.adapt_stall_s - 1e-6:
            trigger = "stall"
        elif self.adapt_margin > 0.0 and frac < self.force_bp + self.adapt_margin:
            trigger = "strength"
        if trigger:
            self._replan(world, t, trigger, frac)

    def _observed_blue(self, world: Any, rid: str, s_from: float) -> float:
        """Combat power of Blue ground units Red tracks near route ``rid`` ahead of ``s_from``."""
        poly = self.routes[rid]
        tot = 0.0
        for tid, x, y in self._blue_ground_tracks(world):
            s_tr, d = poly.project(x, y)
            if d > self.doc.adapt_corridor_m or s_tr < s_from - 1000.0:
                continue
            tg = world.entities.get(tid)
            tot += (tg.health.count * tg.platform.combat_value) if tg is not None else 1.0
        return tot

    def _replan(self, world: Any, t: float, trigger: str, frac: float) -> None:
        self.adapted = True
        old = self.main
        leads = self._axis_leads()
        depth: dict[str, float] = {}
        for el in self.elements:
            if el.route_id and el.attacking and not el.dead and not el.culminated and el.state != "withdrawing":
                depth[el.route_id] = max(depth.get(el.route_id, -INF), el.adv)
        depth = {rid: a for rid, a in depth.items() if self.route_axis.get(rid) != "littoral"}
        new, blue_new = old, 0.0
        if depth:
            deepest = max(depth.values())
            cands = []
            for rid in sorted(depth):
                if depth[rid] < deepest - self.doc.adapt_depth_tie_m:
                    continue
                blue = self._observed_blue(world, rid, leads.get(rid, 0.0))
                cands.append((round(blue, 6), -depth[rid], rid, blue))
            _, _, new, blue_new = min(cands)
        if new != old:
            for el in self.elements:
                if el.kind == "main":
                    el.kind = "support"
                elif el.kind == "support" and el.route_id == new:
                    el.kind = "main"
            self.main = new
            poly = self.routes[new]
            best = [poly.project(*el.xy)[0] for el in self.elements
                    if el.kind == "main" and not el.dead and not el.culminated]
            self.lead_s = max(best) if best else 0.0
            self.lead_xy = poly.point_at(self.lead_s)
            self._prog_s, self._prog_t = self.lead_s, t
        committed = False
        if not self.reserve_committed:
            self._commit_reserve(world, t, new, "adapt")  # same behaviour as a normal commitment
            committed = True
        self.intensity_boost = float(getattr(world.params, "red_adapt_intensity_boost", 0.0))
        self.next_task_t = t  # re-task supporting assets now
        for el in self.elements:
            if el.dead:
                continue
            for e in self._members(world, el):
                e.scratch(NS)["path_key"] = None
                if e.mission is not None:
                    e.mission.params["role"] = el.kind
                    e.mission.params["group"] = el.group
            if el.state not in ("culminated", "withdrawing", "reserve", "assembly"):
                self._mark(world, el, el.state)
        world.blackboard[f"{NS}.replan"] = {"t": t, "trigger": trigger, "from": old, "to": new,
                                             "reserve_committed": committed, "boost": self.intensity_boost}
        emit(world, EventType.NOTE, side=Side.RED, actor="RED_FORCE", kind="red_replan",
             text=f"Red re-plans ({trigger}): "
                  + (f"main effort {old} -> {new}" if new != old else f"reinforces main effort on {old}")
                  + (", reserve committed" if committed else "")
                  + f", EW/UAS intensity +{self.intensity_boost:g}",
             trigger=trigger, from_axis=old, to_axis=new, strength=round(frac, 4),
             observed_blue=round(blue_new, 3), reserve_committed=committed, coa=self.coa.id)

    def _check_reserve(self, world: Any, t: float) -> None:
        if self.reserve_committed or self.force_culminated or t < self.h_t or self._leaderless(t):
            return
        rule = (self.coa.commit_reserve_on or "main_axis_success").strip()
        attackers = [el for el in self.elements if not el.dead and el.kind in ("main", "support")]
        fire = False
        if rule == "follow_and_assume":
            # Official SE2 task: follow the main effort and assume its task should it be unable
            # to continue (any main-effort element culminated/destroyed), or exploit its success
            # (main effort crosses PL order 3, as main_axis_success).
            mains = [el for el in self.elements if el.kind == "main"]
            order = self.pls[min(2, len(self.pls) - 1)][0] if self.pls else 99
            fire = any(el.dead or el.culminated for el in mains) or \
                any(el.pl_crossed >= order for el in mains if not el.dead)
            if fire:
                self._commit_reserve(world, t, self.main, rule)
            return
        if rule.startswith("time:"):
            fire = t >= float(rule[5:]) * 3600.0
        elif rule.startswith("pl:"):
            pid = rule[3:]
            order = next((o for o, i, _ in self.pls if i == pid), None)
            fire = order is not None and any(el.pl_crossed >= order for el in attackers)
        else:
            order = self.pls[min(2, len(self.pls) - 1)][0] if self.pls else 99
            fire = any(el.pl_crossed >= order for el in attackers)
        if not fire:
            return
        live = [el for el in attackers if not el.culminated and el.route_id]
        if live:
            best = max(live, key=lambda el: (el.adv, el.kind == "main", el.id))
            target = best.route_id
        else:
            target = self.main
        self._commit_reserve(world, t, target, rule)

    def _commit_reserve(self, world: Any, t: float, target: str, rule: str) -> None:
        if self.coa.reserve_route and rule != "adapt":  # planned on another route (D-053)
            target = self.coa.reserve_route
        self.reserve_committed = target
        n = 0
        for el in self.elements:
            if el.kind == "reserve" and el.state == "reserve" and not el.dead:
                el.route_id = target
                el.state = "march"
                el.depart_t = t
                el.objectives = self._objectives_for(target)
                el.path_key = None
                n += 1
        emit(world, EventType.NOTE, side=Side.RED, actor="RED_FORCE",
             text=f"Red reserve committed to {target}", route=target, rule=rule, elements=n)

    def _update_lead(self) -> None:
        poly = self.routes[self.main]
        best = None
        for el in self.elements:
            if el.dead or el.culminated or el.kind != "main" or el.state in ("withdrawing", "culminated"):
                continue
            s, _ = poly.project(*el.xy)
            if best is None or s > best:
                best = s
        if best is not None:
            self.lead_s = max(self.lead_s, best)
            self.lead_xy = poly.point_at(self.lead_s)

    # ------------------------------------------------------------------ maneuver BT
    def _tick_element(self, world: Any, el: Element, t: float, dt: float, tracks: list) -> None:
        if el.dead or el.state in ("culminated",):
            return
        ms = self._members(world, el)
        if el.state == "withdrawing":
            if all(path_done(e) for e in ms):
                el.state = "culminated"
                for e in ms:
                    halt(e)
                    e.status = EntityStatus.CULMINATED
                self._mark(world, el, "culminated")
            return
        if el.state == "reserve":
            for e in ms:
                e.status = EntityStatus.RESERVE
            return
        if el.state == "assembly":
            if t < el.depart_t:
                for e in ms:
                    e.status = EntityStatus.ACTIVE
                return
            el.state = "march"
            if el.kind == "feint":
                self._note(world, "feint", f"Red feint launched on {el.route_id}", route=el.route_id)
        rid = el.route_id
        doc = self.doc
        # ---- consolidation on objective
        if el.state == "consolidate":
            if t < el.consolidate_until:
                self._hold(world, el, ms, "consolidate", status=EntityStatus.HALTED)
                return
            el.state = "march"
            el.path_key = None
        oid = self._cur_obj(el)
        if oid is not None and el.kind != "feint":
            o = self.objs[oid]
            if dist(el.xy, o.pos) <= o.radius_m:
                el.done.add(oid)
                el.state = "consolidate"
                nxt = self._cur_obj(el)
                el.consolidate_until = t + self.consolidate_s if nxt is not None else INF
                self._hold(world, el, ms, "consolidate", status=EntityStatus.HALTED)
                return
        # ---- formation
        d_enemy = min((math.hypot(x - el.xy[0], y - el.xy[1]) for _, x, y in tracks), default=INF)
        d_obj = dist(el.xy, self.objs[oid].pos) if oid else INF
        want = "march"
        if d_obj <= doc.assault_trigger_m or d_enemy <= doc.assault_trigger_m:
            want = "assault"
        elif d_enemy <= doc.approach_trigger_m or el.pl_crossed >= doc.approach_pl_order:
            want = "approach"
        if el.state in FORMATION_ORDER and FORMATION_ORDER[want] < FORMATION_ORDER[el.state]:
            if el.state == "assault" and d_enemy > 1.5 * doc.assault_trigger_m and d_obj > 1.5 * doc.assault_trigger_m:
                want = "approach"
            else:
                want = el.state
        el.state = want
        # ---- holds
        hold = ""
        if any((e.state.get("land") or {}).get("blocked_until", 0.0) > t for e in ms):
            hold = "blocked"
            self._breach_request(world, el, t)
        elif self._bridge_blocked(world, el, t):
            hold = "bridge"
        elif t < el.hold_until:
            hold = "ground"
        elif el.kind == "feint" and el.pl_crossed >= doc.feint_limit_pl_order:
            hold = "feint_fix"
        elif self._sync_hold(el, dt):
            hold = "sync"
        else:
            world.blackboard.get(f"{NS}.breach_requests", {}).pop(el.id, None)
        if hold:
            self._hold(world, el, ms, hold, status=EntityStatus.HALTED)
            return
        # ---- move toward current objective (or route end)
        rid = el.route_id
        oid = self._cur_obj(el)
        poly = self.routes[rid]
        if oid:
            s_t, d_o = poly.project(*self.objs[oid].pos)
            final = tuple(self.objs[oid].pos) if d_o > 200.0 else None
        else:
            s_t, final = poly.length, None
        key = (rid, oid)
        for e in ms:
            st = e.scratch(NS)
            if st.get("path_key") != key or path_done(e):
                if path_done(e) and st.get("path_key") == key and oid is None:
                    continue  # at route end: stay
                give_path(e, self._path_along(world, e, rid, s_t, final))
                st["path_key"] = key
            e.status = EntityStatus.MOVING
            set_mission(e, MissionKind.ATTACK, t, route_id=rid, area_id=oid, target_xy=self._target_xy(el),
                        params=self._el_params(el))
        if oid is None and all(path_done(e) for e in ms):
            el.state = "consolidate"
            el.consolidate_until = INF
        self._mark(world, el, el.state, held=False)
        el.hold = ""

    def _hold(self, world: Any, el: Element, ms: list[Entity], reason: str, status: EntityStatus) -> None:
        el.hold = reason
        for e in ms:
            if e.mobility is not None and e.mobility.path:
                halt(e)
            e.scratch(NS)["path_key"] = None
            e.status = status
        self._mark(world, el, el.state, held=True)

    def _sync_hold(self, el: Element, dt: float) -> bool:
        if self.coa.attack_type != "deliberate" or el.kind not in ("main", "support") or el.state != "approach":
            return False
        if el.sync_waited >= self.doc.sync_max_wait_s:
            return False
        leads: dict[str, float] = {}
        for o in self.elements:
            if o.group == el.group or o.kind not in ("main", "support") or o.dead or o.culminated:
                continue
            if o.state not in ACTIVE_STATES and o.state != "assembly":
                continue
            leads[o.group] = max(leads.get(o.group, -INF), o.adv)
        if not leads:
            return False
        if el.adv > min(leads.values()) + self.doc.sync_lead_m:
            el.sync_waited += dt
            return True
        return False

    def _breach_request(self, world: Any, el: Element, t: float) -> None:
        eng = [world.entities[i] for i in self.support.get("engineer", []) if i in world.entities]
        near = any(e.alive and math.hypot(e.pos.x - el.xy[0], e.pos.y - el.xy[1]) <= self.doc.engineer_reach_m
                   for e in eng)
        world.blackboard.setdefault(f"{NS}.breach_requests", {})[el.id] = {
            "x": el.xy[0], "y": el.xy[1], "t": t, "engineers_near": near}

    def _bridge_blocked(self, world: Any, el: Element, t: float) -> bool:
        """Destroyed bridge ahead on the route: main axis waits for engineers (gap crossing),
        others (or no engineers / waited too long) reroute to an axis with an intact bridge."""
        down = world.blackboard.get("land.bridges_down")
        if not down:
            el.bridge = None
            return False
        down = set(down) - self.bridged
        ahead = [(b, s) for b, s in self.route_bridges.get(el.route_id, []) if b in down and s > el.s - 100.0]
        if not ahead:
            el.bridge = None
            return False
        bid, s_b = ahead[0]
        if el.s < s_b - 2500.0:
            return False  # not there yet: keep moving
        if el.bridge != bid:
            el.bridge, el.bridge_t0 = bid, t
        eng = [world.entities[i] for i in self.support.get("engineer", []) if i in world.entities]
        eng = [e for e in eng if e.alive]
        if el.route_id == self.main and eng:
            if bid not in self.gap_ready:
                bxy = self.routes[el.route_id].point_at(s_b)
                if any(math.hypot(e.pos.x - bxy[0], e.pos.y - bxy[1]) <= self.doc.engineer_reach_m for e in eng):
                    self.gap_ready[bid] = t + self.doc.gap_crossing_s
                    world.blackboard[f"{NS}.gap_crossing"] = dict(self.gap_ready)
            if bid in self.gap_ready and t >= self.gap_ready[bid]:
                self.bridged.add(bid)
                el.bridge = None
                return False
            if t - el.bridge_t0 < 3 * self.doc.bridge_wait_max_s:
                return True
        elif t - el.bridge_t0 < (self.doc.bridge_wait_max_s if el.route_id == self.main else 0.0):
            return True
        alt = self._alt_route(el, down)
        if alt is None:
            return True
        el.route_id = alt
        el.objectives = self._objectives_for(alt)
        el.bridge = None
        for e in self._members(world, el):
            e.scratch(NS)["path_key"] = None
        emit(world, EventType.NOTE, side=Side.RED, actor=el.id, text=f"{el.id} reroutes to {alt} (bridge {bid} down)",
             route=alt, bridge=bid)
        return False

    def _alt_route(self, el: Element, down: set[str]) -> str | None:
        cands = []
        for rid, poly in self.routes.items():
            if rid == el.route_id or self.route_axis.get(rid) == "littoral":
                continue
            if any(b in down for b, _ in self.route_bridges.get(rid, [])):
                continue
            _, d = poly.project(*el.xy)
            cands.append((rid != self.main, d, rid))
        return min(cands)[2] if cands else None

    # ------------------------------------------------------------------ supporting assets
    def _task_support(self, world: Any, t: float, tracks: list) -> None:
        coa, doc, main = self.coa, self.doc, self.main
        poly = self.routes[main]
        ents = world.entities
        culm = self.force_culminated
        aim = poly.point_at(self.lead_s + doc.strike_ahead_m)
        prio = [tid for _, tid in sorted((math.hypot(x - aim[0], y - aim[1]), tid) for tid, x, y in tracks)][:8]
        prep_on = t >= self.prep_t
        phase = "idle" if not prep_on else ("prep" if t < self.h_t else ("cover" if culm else "support"))
        axes = self._axis_leads()

        def each(key: str):
            return [e for i in self.support.get(key, []) if (e := ents.get(i)) is not None and e.alive
                    and i not in self.not_arrived]

        own = float(getattr(world.params, "red_support_own_company", 0.0)) > 0  # A-RED-15
        if own:
            self._follow_own_company(world, t, tracks, each, hold=culm)
        # ---- ground followers along the main axis
        for key in ("engineer", "manpads", "air_defense", "mortar", "ew", "hq"):
            gap = doc.follow_gap_m.get(key, 2000.0)
            for e in each(key):
                if own and self._own_company(e) is not None:
                    continue
                if key == "ew" and self.ew_hold and not self._release_jammer(e, prep_on):
                    continue
                self._follow(world, e, main, self.lead_s - gap, hold=culm)
        for e in each("recon"):
            if own and self._own_company(e) is not None:
                continue
            if t < self.h_t - doc.recon_lead_h * 3600.0:
                continue
            near = min((math.hypot(x - e.pos.x, y - e.pos.y) for _, x, y in tracks), default=INF)
            s_e, _ = poly.project(e.pos.x, e.pos.y)
            s_des = self.lead_s + doc.recon_max_lead_m
            if near <= doc.recon_standoff_m:
                s_des = min(s_des, s_e)
            self._follow(world, e, main, s_des, hold=culm)
            set_mission(e, MissionKind.SCREEN, t, route_id=main, target_xy=poly.point_at(s_des),
                        params={"role": "recon", "axis": main})
        for e in each("artillery"):
            if own and (t < self.h_t or self._own_company(e) is not None):
                continue
            rng = max((w.spec.range_m for w in e.weapons if w.spec.kind is WeaponKind.INDIRECT), default=20_000.0)
            st = e.scratch(NS)
            if not culm and math.hypot(e.pos.x - self.lead_xy[0], e.pos.y - self.lead_xy[1]) > doc.fires_displace_frac * rng:
                st["displace_s"] = max(0.0, self.lead_s - doc.fires_standoff_frac * rng)
            if "displace_s" in st:
                self._follow(world, e, main, st["displace_s"])
                if path_done(e):
                    st.pop("displace_s", None)
        for e in each("artillery") + each("mortar"):
            params = {"phase": phase, "axis": main, "aim_xy": list(aim), "priority_targets": prio,
                      "axes": axes, "target_policy": "blue_tracks", "displacing": not path_done(e)}
            if prep_on:
                set_mission(e, MissionKind.STRIKE, t, area_id=main, target_xy=aim, params=params)
            else:
                set_mission(e, MissionKind.RESERVE, t, params=params)
        for e in each("hq"):
            set_mission(e, MissionKind.C2, t, route_id=main, params={"role": "hq", "axis": main})
        for e in each("engineer"):
            set_mission(e, MissionKind.MOVE, t, route_id=main,
                        params={"role": "engineer", "axis": main, "breach": True,
                                "gap_crossing": dict(self.gap_ready)})
        for e in each("air_defense") + each("manpads"):
            set_mission(e, MissionKind.AIR_DEFENSE, t, route_id=main, area_id=main,
                        params={"role": "air_defense", "axis": main, "protect": "main_effort"})
        # ---- EW and cyber (cyber_ew applies the time profile a(t) itself)
        ew_aim = poly.point_at(self.lead_s + doc.strike_ahead_m)
        boost = self.intensity_boost
        for e in each("ew"):
            set_mission(e, MissionKind.EW_SUPPORT, t, route_id=main, area_id=main, target_xy=ew_aim,
                        params={"ew_intensity": min(1.0, float(coa.ew_intensity) + boost), "jam_comms": True, "jam_gnss": True,
                                "phase": phase, "axis": main})
        for e in each("cyber"):
            set_mission(e, MissionKind.EW_SUPPORT, t, area_id="blue_c2",
                        params={"cyber_intensity": float(coa.cyber_intensity), "target": "blue_c2",
                                "phase": phase})
        # ---- ISR UAS: screen ahead of each axis' lead
        uas_level = min(1.0, float(coa.uas_intensity) + boost) if boost > 0 else float(coa.uas_intensity)
        uas_i = min(1.0, uas_level * float(world.params.red_uas_mult))
        isr_on = t >= max(0.0, self.prep_t - doc.isr_lead_h * 3600.0) and not self.silent
        screens = []
        for rid, s_lead in axes.items():
            screens.append({"route": rid, "xy": list(self.routes[rid].point_at(s_lead + doc.isr_ahead_m))})
        isr = each("uas")
        n_isr = sum(e.health.count for e in isr)
        n_air = min(n_isr, int(math.floor(n_isr * uas_i + 0.5))) if isr_on else 0
        if world.fidelity is Fidelity.ENTITY or len(isr) > 1:
            for i, e in enumerate(isr):
                if i < n_air and screens:
                    sc = screens[i % len(screens)]
                    set_mission(e, MissionKind.SCREEN, t, area_id=sc["route"], target_xy=tuple(sc["xy"]),
                                radius_m=3000.0, params={"intensity": uas_i, "n_airborne": 1, "screen_points": [sc]})
                else:
                    set_mission(e, MissionKind.RESERVE, t, params={"intensity": uas_i})
        else:
            for e in isr:
                if n_air > 0 and screens:
                    set_mission(e, MissionKind.SCREEN, t, area_id=screens[0]["route"],
                                target_xy=tuple(screens[0]["xy"]), radius_m=3000.0,
                                params={"intensity": uas_i, "n_airborne": n_air, "screen_points": screens})
                else:
                    set_mission(e, MissionKind.RESERVE, t, params={"intensity": uas_i, "n_airborne": 0})
        # ---- loitering munitions
        rate = doc.lm_max_launch_rate_per_h * uas_level * float(world.params.red_uas_mult)
        for e in each("strike_uas"):
            if prep_on and uas_i > 0 and not ("emcon" in e.tags and self.silent):
                set_mission(e, MissionKind.STRIKE, t, area_id=main, target_xy=aim, radius_m=5000.0,
                            params={"intensity": uas_i, "launch_rate_per_h": rate, "priority_targets": prio,
                                    "target_policy": "blue_tracks", "phase": phase, "axes": axes})
            else:
                set_mission(e, MissionKind.RESERVE, t, params={"intensity": uas_i, "launch_rate_per_h": 0.0})
        # ---- attack helicopters
        delay = doc.helo_delay_h if coa.helo_delay_h is None else float(coa.helo_delay_h)
        helo_on = t >= self.h_t + delay * 3600.0 and not culm
        h_axis, h_aim, h_prio = main, aim, prio
        if coa.helo_axis and coa.helo_axis != main:  # supports another route (D-053)
            h_axis = coa.helo_axis
            h_aim = self.routes[h_axis].point_at(axes.get(h_axis, 0.0) + doc.strike_ahead_m)
            h_prio = [tid for _, tid in sorted((math.hypot(x - h_aim[0], y - h_aim[1]), tid) for tid, x, y in tracks)][:8]
        for e in each("aviation"):
            if helo_on:
                set_mission(e, MissionKind.STRIKE, t, area_id=h_axis, target_xy=h_aim, radius_m=5000.0,
                            params={"intensity": 1.0, "priority_targets": h_prio, "phase": phase, "axis": h_axis})
            else:
                set_mission(e, MissionKind.RESERVE, t, params={"phase": phase})
        # ---- maritime group
        lit = next((r for r, a in self.route_axis.items() if a == "littoral"), None)
        port = next((o for o in self.objs.values() if o.kind == "port"), None)
        mi = float(coa.maritime_intensity)
        for e in each("maritime_commit"):
            if lit and port and t >= self.h_t and mi > 0:
                set_mission(e, MissionKind.ATTACK, t, route_id=lit, area_id=port.id, target_xy=tuple(port.pos),
                            params={"commit_fraction": mi, "objective": port.id})
                st = e.scratch(NS)
                if not st.get("sailing"):
                    st["sailing"] = True
                    give_path(e, self._path_along(world, e, lit, self.routes[lit].length))
                    e.status = EntityStatus.MOVING
            else:
                set_mission(e, MissionKind.RESERVE, t, params={"commit_fraction": mi})
        for e in each("maritime_held"):
            set_mission(e, MissionKind.RESERVE, t, params={"commit_fraction": mi})
            e.status = EntityStatus.RESERVE
        box = self._mine_box()
        for e in each("minelayer"):
            if lit and box is not None and mi > 0 and t >= self.h_t - doc.mine_lead_h * 3600.0:
                set_mission(e, MissionKind.OBSTACLE, t, area_id=box.id, target_xy=tuple(box.pos),
                            radius_m=box.radius_m, params={"effect": "sea_mines", "intensity": mi})
                st = e.scratch(NS)
                if not st.get("sailing"):
                    st["sailing"] = True
                    s_box, _ = self.routes[lit].project(*box.pos)
                    give_path(e, self._path_along(world, e, lit, s_box, tuple(box.pos)))
                    e.status = EntityStatus.MOVING
            else:
                set_mission(e, MissionKind.RESERVE, t, params={"effect": "sea_mines", "intensity": mi})
        for e in each("logistics"):
            set_mission(e, MissionKind.SUSTAIN, t, area_id=main, params={"axis": main})

    def _mine_box(self) -> Any:
        try:
            return self.spec.position("PB_HARBOR")
        except Exception:
            port = next((o for o in self.objs.values() if o.kind == "port"), None)
            boxes = [p for p in self.spec.named_positions if p.kind == "patrol_box"]
            if not boxes or port is None:
                return None
            return min(boxes, key=lambda p: (dist(p.pos, port.pos), p.id))

    def _axis_leads(self) -> dict[str, float]:
        """Route id -> arc length of the deepest live attacking element on it (main axis first)."""
        out: dict[str, float] = {self.main: self.lead_s}
        for el in self.elements:
            if el.dead or not el.route_id or el.state in ("reserve", "culminated", "withdrawing"):
                continue
            out[el.route_id] = max(out.get(el.route_id, 0.0), el.s)
        return dict(sorted(out.items(), key=lambda kv: (kv[0] != self.main, kv[0])))

    def _hold_enablers(self, world: Any) -> None:
        """Late enablers (``coa.enabler_arrivals_h``, D-053) stay out of the fight until their hour: in
        reserve, no mission, sensors off. Refused ones were already removed (sim/core/engine.py)."""
        self.not_arrived: dict[str, float] = {}
        arr = dict(self.coa.enabler_arrivals_h or {})
        for e in world.entities.values() if arr else ():
            if e.side is not Side.RED or "enabler" not in e.tags:
                continue
            h = arr.get(e.unit_id, arr.get("all"))
            if h is not None and h > 0:
                self.not_arrived[e.id] = float(h) * 3600.0
                set_mission(e, MissionKind.RESERVE, world.t, params={"waiting_for_approval": True, "cyber_intensity": 0.0})
                e.status = EntityStatus.RESERVE
                for s in e.sensors:
                    s.active = False

    def _enabler_arrivals(self, world: Any, t: float) -> None:
        due = sorted(i for i, at in self.not_arrived.items() if t >= at)
        for i in due:
            del self.not_arrived[i]
            e = world.entities.get(i)
            if e is None or not e.alive:
                continue
            e.status = EntityStatus.ACTIVE
            for s in e.sensors:
                s.active = True
            self.next_task_t = t  # task it now
            emit(world, EventType.NOTE, side=Side.RED, actor=i, text=f"Red enabler available: {e.name}", kind="enabler_arrival")

    # ------------------------------------------------------------------ support stays with its company (A-RED-15)
    def _own_company(self, e: Entity) -> str | None:
        """Company prefix of a support unit (``R_SE1_ENG`` -> ``R_SE1``), "" for the HQ, None if it belongs to neither."""
        if "role:hq" in e.tags:
            return ""
        pre = e.unit_id.rsplit("_", 1)[0]
        return pre if any(el.unit_id.rsplit("_", 1)[0] == pre for el in self.elements) else None

    def _follow_own_company(self, world: Any, t: float, tracks: list, each: Any, hold: bool) -> None:
        """HQ stays; engineers, observers and guns wait until their company moves, then keep their usual distance."""
        for key in ("engineer", "manpads", "air_defense", "mortar", "recon", "artillery"):
            for e in each(key):
                pre = self._own_company(e)
                if not pre:
                    continue
                els = [el for el in self.elements if el.unit_id.rsplit("_", 1)[0] == pre and not el.dead]
                lead = max((el for el in els if el.route_id and el.state not in ("assembly", "reserve", "culminated", "withdrawing")),
                           key=lambda el: el.s, default=None)
                if lead is None:
                    continue
                gap = self.doc.follow_gap_m.get(key, 2000.0)
                if key == "artillery":
                    gap = self.doc.fires_standoff_frac * max((w.spec.range_m for w in e.weapons), default=20_000.0)
                self._follow(world, e, lead.route_id, max(0.0, lead.s - gap), hold=hold)

    # ------------------------------------------------------------------ HQ loss and radio silence (D-055)
    def _leaderless(self, t: float) -> bool:
        return self.hq_lost_t is not None and t < self.hq_lost_t + self.hq_delay_s

    def _check_hq(self, world: Any, t: float) -> None:
        hq = [e for e in world.entities.values() if e.side is Side.RED and "role:hq" in e.tags and e.platform.category is Category.C2]
        if not hq or any(e.alive for e in hq):
            return
        self.hq_lost_t = t
        for el in self.elements:
            if el.state == "assembly" and t <= el.depart_t < INF:
                el.depart_t = max(el.depart_t, t + self.hq_delay_s)
            elif not el.dead:
                el.hold_until = max(el.hold_until, t + self.hq_delay_s)
        emit(world, EventType.NOTE, side=Side.RED, actor="RED_FORCE", kind="red_hq_lost",
             text=f"Red battalion HQ destroyed: companies halt for {self.hq_delay_s / 60:.0f} min until a deputy takes over")

    def _start_silence(self, world: Any) -> None:
        """A-EW-16: emitters off the air and drones on the ground until H-hour. Geran-2s need no link and still fly."""
        self.silent: list[str] = []
        if float(getattr(world.params, "red_radio_silence", 0.0)) <= 0 or self.h_t <= 0:
            return
        for e in world.entities.values():
            if e.side is Side.RED and "emcon" not in e.tags and "swarm" not in e.platform.tags:
                e.tags.add("emcon")
                self.silent.append(e.id)
                if e.platform.crewed:  # radars off
                    for s in e.sensors:
                        if "radar" in s.spec.kind.value:
                            s.active = False
        world.blackboard["red.radio_silence"] = True

    def _end_silence(self, world: Any) -> None:
        for i in self.silent:
            e = world.entities[i]
            e.tags.discard("emcon")
            if i not in self.not_arrived:
                for s in e.sensors:
                    s.active = True
        self.silent = []
        self.next_task_t = world.t
        world.blackboard["red.radio_silence"] = False
        emit(world, EventType.NOTE, side=Side.RED, actor="RED_FORCE", kind="radio_silence_ends", text="Red breaks radio silence at H-hour")

    def _release_jammer(self, e: Entity, prep_on: bool) -> bool:
        """A-EW-15: jammers stay put and silent (EMCON) until the preparatory fires, then move up;
        they start radiating once the lead company is within their jamming radius and stay on."""
        if not prep_on:
            return False
        if math.hypot(e.pos.x - self.lead_xy[0], e.pos.y - self.lead_xy[1]) <= jam_radius(e):
            e.tags.discard("emcon")
        return True

    def _follow(self, world: Any, e: Entity, rid: str, s_des: float, hold: bool = False) -> None:
        """Move a follower toward arc length s_des on route rid; halt when there (hysteresis)."""
        if e.mobility is None:
            return
        poly = self.routes[rid]
        s_e, d_e = poly.project(e.pos.x, e.pos.y)
        st = e.scratch(NS)
        st.update(formation="march", speed_factor=self.doc.march_speed_factor, detect_factor=1.0)
        if hold or (s_e >= s_des - 50.0 and d_e <= self.doc.route_join_tol_m):
            if not path_done(e):
                halt(e)
            if e.status is EntityStatus.MOVING:
                e.status = EntityStatus.ACTIVE
            st["follow_key"] = None
            return
        moving = not path_done(e)
        key = (rid, int(s_des // 500))
        if moving and (st.get("follow_key") == key or d_e > self.doc.route_join_tol_m):
            return
        if not moving and s_e >= s_des - 300.0 and d_e <= self.doc.route_join_tol_m:
            return
        give_path(e, self._path_along(world, e, rid, max(0.0, s_des)))
        st["follow_key"] = key
        e.status = EntityStatus.MOVING
