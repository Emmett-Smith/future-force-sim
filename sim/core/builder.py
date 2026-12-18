"""Force builder: ForceDesign (Blue) + platform catalog + Red OOB -> entities.

* AGGREGATE: one entity per design element / OOB unit, ``count = quantity``, ``id = element id``.
* ENTITY: one entity per platform, ids ``<element>-<k:02d>`` (k = 1..N), dispersed uniformly in
  a disc of radius ``spread_m`` around the element's position (and start point) using
  ``rng.child("builder", element_id)``; land platforms are never placed on water (re-draw, then
  nearest land cell), sea/subsurface platforms always on water.
* Blue quantities are multiplied by ``RunSpec.force_scale`` (round half up; elements that round
  to 0 are skipped). C2 nodes are not scaled. Red UAS / strike-UAS unit sizes are multiplied by
  ``ModelParams.red_uas_mult`` (the "numbers" half of that parameter).
* Blue start: ``element.start`` or the default (``SP_CAMP`` for land/air, ``BERTH_PORT`` for
  sea/subsurface, ``CP_MAIN`` for space/cyber services). Non-reserve Blue land/sea entities get a
  path (``world.pathing.route``, one route per element) from start to position at t = 0.
* C2 nodes become static entities (``node.platform`` if it is in the catalog, otherwise the
  built-in minimal command post :data:`BUILTIN_C2`, all values notional).
* Health.personnel = count x (crew + dismounts). Autonomy level = element override or the
  catalog default; lost-link default per level: HUMAN_DIRECTED/HITL -> HOLD,
  HOTL -> CONTINUE_LAST_ORDER, AUTONOMOUS -> AUTONOMOUS_ENGAGE.
* Unknown platform id -> ``KeyError`` (``strict=True``) or skipped with a note (``strict=False``).

Per-entity ``state["core"]``: ``spread_m`` (unit footprint radius used by area fire),
``unit_initial`` (platforms initially in the unit), ``deploy_xy`` (assigned position),
``role`` (Red OOB role).
"""

from __future__ import annotations

import math
from typing import Any

from sim.core.catalog import platform_runtime
from sim.core.contracts import (
    Autonomy,
    AutonomyLevel,
    Category,
    CommandRelationship,
    Comms,
    Domain,
    Entity,
    EntityStatus,
    Fidelity,
    Health,
    Logistics,
    LostLinkBehavior,
    Mission,
    MissionKind,
    Mobility,
    MobilityClass,
    PlatformRuntime,
    Position,
    SensorState,
    Side,
    TargetClass,
    WeaponState,
)

#: Built-in minimal command post used when a C2 node has no catalog platform. NOTIONAL values
#: (rationale: generic company-size CP footprint; replaced by data/platforms/c2.yaml entries).
BUILTIN_C2 = PlatformRuntime(
    id="builtin_c2_node", name="Command post (built-in, notional)", domain=Domain.LAND,
    category=Category.C2, target_class=TargetClass.STRUCTURE, mobility_class=MobilityClass.STATIC,
    crewed=True, crew=6, dismounts=0, speed_road_mps=0.0, speed_xc_mps=0.0, cruise_alt_m=0.0,
    endurance_h=None, turnaround_h=0.0, signature=1.5, combat_value=0.1, unit_cost_usd=1_000_000.0,
    sensors=(), weapons=(), comms_range_m=30_000.0, satcom=True, mesh_relay=True, gnss_dependent=False,
    autonomy_levels=(AutonomyLevel.HUMAN_DIRECTED,), reliability_mtbf_h=None, tags=("builtin", "notional"),
)

LOST_LINK_DEFAULT = {
    AutonomyLevel.HUMAN_DIRECTED: LostLinkBehavior.HOLD,
    AutonomyLevel.HUMAN_IN_THE_LOOP: LostLinkBehavior.HOLD,
    AutonomyLevel.HUMAN_ON_THE_LOOP: LostLinkBehavior.CONTINUE_LAST_ORDER,
    AutonomyLevel.AUTONOMOUS: LostLinkBehavior.AUTONOMOUS_ENGAGE,
}

RED_ROLE_MISSION = {
    "hq": MissionKind.C2, "recon": MissionKind.ATTACK, "maneuver": MissionKind.ATTACK,
    "armor": MissionKind.ATTACK, "fires": MissionKind.STRIKE, "air_defense": MissionKind.AIR_DEFENSE,
    "ew": MissionKind.EW_SUPPORT, "uas": MissionKind.SCREEN, "strike_uas": MissionKind.STRIKE,
    "engineer": MissionKind.OBSTACLE, "logistics": MissionKind.SUSTAIN, "aviation": MissionKind.STRIKE,
    "maritime": MissionKind.PATROL, "cyber": MissionKind.EW_SUPPORT, "reserve": MissionKind.RESERVE,
}

_SEA = (Domain.SEA, Domain.SUBSURFACE)
_SERVICE = (Domain.SPACE, Domain.CYBER)


def round_half_up(x: float) -> int:
    return max(0, int(math.floor(x + 0.5)))


def _default_start(domain: Domain) -> str:
    if domain in _SEA:
        return "BERTH_PORT"
    if domain in _SERVICE:
        return "CP_MAIN"
    return "SP_CAMP"


def _ok(world: Any, xy: tuple[float, float], domain: Domain) -> bool:
    t = world.terrain
    if not t.in_bounds(xy[0], xy[1]):
        return False
    if domain is Domain.LAND:
        return not t.is_water(xy[0], xy[1])
    if domain in _SEA:
        return t.is_water(xy[0], xy[1])
    return True


def fix_position(world: Any, xy: tuple[float, float], domain: Domain) -> tuple[float, float]:
    """Nearest cell centre that is legal for the domain (land not on water, sea on water)."""
    if _ok(world, xy, domain) or domain not in (Domain.LAND, *_SEA):
        return xy
    t = world.terrain
    r0, c0 = t.cell_of(xy[0], xy[1])
    for rad in range(1, 60):
        best = None
        for dr in range(-rad, rad + 1):
            for dc in (-rad, rad) if abs(dr) != rad else range(-rad, rad + 1):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < t.ny and 0 <= c < t.nx:
                    p = t.center_of(r, c)
                    if _ok(world, p, domain):
                        d = (p[0] - xy[0]) ** 2 + (p[1] - xy[1]) ** 2
                        if best is None or d < best[0]:
                            best = (d, p)
        if best is not None:
            return best[1]
    return xy


def _disperse(world: Any, rng: Any, center: tuple[float, float], spread: float, domain: Domain) -> tuple[float, float]:
    for _ in range(20):
        r = spread * math.sqrt(rng.random())
        a = 2.0 * math.pi * rng.random()
        p = (center[0] + r * math.cos(a), center[1] + r * math.sin(a))
        if _ok(world, p, domain):
            return p
    return center


def make_entity(world: Any, *, eid: str, name: str, side: Side, rt: PlatformRuntime, unit_id: str,
                xy: tuple[float, float], count: int, level: AutonomyLevel, lost_link: LostLinkBehavior,
                mission: Mission | None, status: EntityStatus, parent: str | None = None,
                relationship: CommandRelationship = CommandRelationship.ORGANIC,
                tags: set[str] | None = None, core_state: dict[str, Any] | None = None) -> Entity:
    z = 0.0
    if rt.domain is Domain.AIR:
        z = rt.cruise_alt_m
    elif rt.domain is Domain.SUBSURFACE:
        z = -abs(rt.cruise_alt_m or 10.0)
    mob = None
    if rt.mobility_class is not MobilityClass.STATIC:
        mob = Mobility(mclass=rt.mobility_class, speed_road_mps=rt.speed_road_mps, speed_xc_mps=rt.speed_xc_mps)
    e = Entity(
        id=eid, name=name, side=side, platform=rt, unit_id=unit_id, pos=Position(xy[0], xy[1], z),
        health=Health(count=count, initial=count, personnel=count * (rt.crew + rt.dismounts),
                      personnel_initial=count * (rt.crew + rt.dismounts)),
        mobility=mob,
        sensors=[SensorState(spec=s) for s in rt.sensors],
        weapons=[WeaponState(spec=w, ammo=w.ammo if w.ammo > 0 else math.inf) for w in rt.weapons],
        logistics=Logistics() if mob is not None else None,
        comms=Comms(node_id=eid, range_m=rt.comms_range_m, satcom=rt.satcom, mesh_relay=rt.mesh_relay),
        autonomy=Autonomy(level=level, lost_link=lost_link),
        mission=mission, status=status, parent=parent, relationship=relationship,
        tags=set(tags or ()) | set(rt.tags),
    )
    e.state["core"] = dict(core_state or {})
    return e


def _lookup(world: Any, pid: str, owner: str, strict: bool, notes: list[str]) -> Any:
    ps = world.catalog.get(pid)
    if ps is None:
        msg = (f"platform id {pid!r} used by {owner} is not in data/platforms/*.yaml "
               f"({len(world.catalog)} platforms loaded)")
        if strict:
            raise KeyError(msg)
        notes.append("skipped: " + msg)
    return ps


def build_blue(world: Any, design: Any, *, strict: bool, notes: list[str]) -> None:
    ent_mode = world.fidelity is Fidelity.ENTITY
    scale = float(getattr(world.spec, "force_scale", 1.0) or 0.0)
    for el in design.elements:
        qty = round_half_up(el.quantity * scale)
        if qty <= 0:
            continue
        ps = _lookup(world, el.platform, f"design element {el.id!r}", strict, notes)
        if ps is None:
            continue
        rt = platform_runtime(ps)
        dom = rt.domain
        level = el.autonomy or ps.default_autonomy
        if level not in rt.autonomy_levels:
            notes.append(f"element {el.id}: autonomy {level.value} not offered by {rt.id}; used anyway")
        lost = el.lost_link or LOST_LINK_DEFAULT[level]
        pos_xy = fix_position(world, world.position_xy(el.position), dom)
        sref = el.start if el.start is not None else _default_start(dom)
        start_xy = fix_position(world, world.position_xy(sref), dom)
        moves = (not el.reserve and dom in (Domain.LAND, *_SEA) and rt.mobility_class is not MobilityClass.STATIC
                 and math.hypot(pos_xy[0] - start_xy[0], pos_xy[1] - start_xy[1]) > 50.0)
        route = world.pathing.route(start_xy, pos_xy, rt.mobility_class) if moves else []
        tags = {"blue", f"element:{el.id}", f"mission:{el.mission.value}"} | ({"reserve"} if el.reserve else set())
        n_ent = qty if ent_mode else 1
        rng = world.rng.child("builder", el.id) if ent_mode else None
        sspread = el.start.spread_m if el.start is not None else 200.0
        for k in range(n_ent):
            if ent_mode:
                eid, count = f"{el.id}-{k + 1:02d}", 1
                s_k = _disperse(world, rng, start_xy, sspread, dom)
                p_k = _disperse(world, rng, pos_xy, el.position.spread_m, dom)
            else:
                eid, count, s_k, p_k = el.id, qty, start_xy, pos_xy
            here = s_k if dom not in _SERVICE else start_xy
            mission = Mission(kind=el.mission, target_xy=p_k, area_id=el.area, params={"element": el.id})
            e = make_entity(
                world, eid=eid, name=el.name or el.id, side=Side.BLUE, rt=rt, unit_id=el.id, xy=here,
                count=count, level=level, lost_link=lost, mission=mission,
                status=EntityStatus.RESERVE if el.reserve else EntityStatus.ACTIVE,
                parent=el.parent, relationship=el.relationship, tags=tags,
                core_state={"spread_m": el.position.spread_m, "unit_initial": qty, "deploy_xy": p_k,
                            "element": el.id},
            )
            if route and e.mobility is not None:
                path = [tuple(here)] + [tuple(p) for p in route[1:-1]] + [tuple(p_k)]
                e.mobility.path, e.mobility.path_idx, e.mobility.dest = path, 1, tuple(p_k)
                e.mobility.moving = True
                e.status = EntityStatus.MOVING
            world.add_entity(e)


def build_c2_nodes(world: Any, design: Any, *, notes: list[str]) -> None:
    for node in design.c2_nodes:
        ps = world.catalog.get(node.platform) if node.platform else None
        rt = platform_runtime(ps) if ps is not None else BUILTIN_C2
        if node.platform and ps is None:
            notes.append(f"C2 node {node.id}: platform {node.platform!r} not in catalog; built-in CP used")
        xy = fix_position(world, world.position_xy(node.position), Domain.LAND if rt.domain is Domain.LAND else rt.domain)
        e = make_entity(
            world, eid=node.id, name=node.name, side=Side.BLUE, rt=rt, unit_id=node.id, xy=xy, count=1,
            level=AutonomyLevel.HUMAN_DIRECTED, lost_link=LostLinkBehavior.HOLD,
            mission=Mission(kind=MissionKind.C2, target_xy=xy, params={"c2_kind": node.kind}),
            status=EntityStatus.ACTIVE, parent=node.parent,
            tags={"blue", "c2_node", f"c2:{node.kind}"},
            core_state={"spread_m": max(node.position.spread_m, 100.0), "unit_initial": 1, "deploy_xy": xy,
                        "redundancy": node.redundancy},
        )
        if e.mobility is not None:
            e.mobility = None  # C2 nodes are static unless the c2 package relocates them
        world.add_entity(e)


def build_red(world: Any, oob: Any, *, strict: bool, notes: list[str]) -> None:
    ent_mode = world.fidelity is Fidelity.ENTITY
    uas_mult = float(world.params.red_uas_mult)
    for u in oob.units:
        qty = u.quantity
        if u.role in ("uas", "strike_uas"):
            qty = round_half_up(qty * uas_mult)
        if qty <= 0:
            continue
        ps = _lookup(world, u.platform, f"Red OOB unit {u.id!r}", strict, notes)
        if ps is None:
            continue
        rt = platform_runtime(ps)
        level = ps.default_autonomy
        xy = fix_position(world, world.position_xy(u.start), rt.domain)
        mk = RED_ROLE_MISSION.get(u.role, MissionKind.MOVE)
        tags = {"red", f"role:{u.role}", f"echelon:{u.echelon}"} | ({"enabler"} if u.enabler else set())
        status = EntityStatus.RESERVE if u.role == "reserve" else EntityStatus.ACTIVE
        n_ent = qty if ent_mode else 1
        rng = world.rng.child("builder", u.id) if ent_mode else None
        for k in range(n_ent):
            if ent_mode:
                eid, count = f"{u.id}-{k + 1:02d}", 1
                p_k = _disperse(world, rng, xy, u.start.spread_m, rt.domain)
            else:
                eid, count, p_k = u.id, qty, xy
            e = make_entity(
                world, eid=eid, name=u.name, side=Side.RED, rt=rt, unit_id=u.id, xy=p_k, count=count,
                level=level, lost_link=LOST_LINK_DEFAULT[level],
                mission=Mission(kind=mk, target_xy=None, params={"role": u.role}),
                status=status, parent=u.parent, tags=tags,
                core_state={"spread_m": u.start.spread_m, "unit_initial": qty, "deploy_xy": p_k, "role": u.role},
            )
            world.add_entity(e)


def build_entities(world: Any, design: Any, oob: Any, *, strict: bool = True) -> list[str]:
    """Populate ``world`` with Blue (design + C2 nodes) and Red (OOB) entities; returns notes."""
    notes: list[str] = []
    if design is not None:
        build_c2_nodes(world, design, notes=notes)
        build_blue(world, design, strict=strict, notes=notes)
    if oob is not None:
        build_red(world, oob, strict=strict, notes=notes)
    return notes
