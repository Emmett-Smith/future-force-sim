"""Force-design utilities: cost/personnel summary, scaling, and validation.

Plain-language rules
--------------------
* **Cost** = sum over elements of quantity x platform unit cost, plus every C2 node that names a
  platform (counted ``redundancy`` times: each hot-standby alternate is a full node).
* **Personnel** = crew + dismounts of every CREWED platform (x quantity) plus C2-node platform
  crews (x redundancy). Uncrewed platforms contribute no personnel.
* **Personnel forward** = personnel whose operating position lies east of x = 8 000 m (i.e. east of
  the Port of Oland) -- the exposure measure used for human risk.
* **Within budget** = cost <= ``blue_constraints.budget_cap_usd`` and personnel <=
  ``blue_constraints.personnel_cap`` (when present).
* **Scaling** multiplies every element quantity by a factor (round half up); an element that had
  at least one platform keeps at least one, so the concept of employment is unchanged.
"""

from __future__ import annotations

import math
import re
from typing import Any

from sim.core.contracts import AutonomyLevel
from sim.core.schemas import ForceDesign, PositionRef, ScenarioSpec

FORWARD_X_M = 8000.0
_ID_RE = re.compile(r"^[A-Za-z0-9_\-]+$")


def resolve_xy(ref: PositionRef | None, scenario: ScenarioSpec) -> tuple[float, float] | None:
    """Point for a PositionRef: named position, explicit xy, or sector polygon centroid."""
    if ref is None:
        return None
    if ref.xy is not None:
        return float(ref.xy[0]), float(ref.xy[1])
    if ref.named is not None:
        for p in scenario.named_positions:
            if p.id == ref.named:
                return float(p.pos[0]), float(p.pos[1])
        for o in scenario.objectives:
            if o.id == ref.named:
                return float(o.pos[0]), float(o.pos[1])
        return None
    if ref.sector is not None:
        for s in scenario.sectors:
            if s.id == ref.sector and s.polygon:
                xs = [p[0] for p in s.polygon]
                ys = [p[1] for p in s.polygon]
                return sum(xs) / len(xs), sum(ys) / len(ys)
    return None


def _personnel(p: Any) -> int:
    return int(p.crew + p.dismounts) if p.crewed else 0


def summarize_design(design: ForceDesign, catalog: dict[str, Any], scenario: ScenarioSpec) -> Any:
    from sim.api.schema import DesignSummary

    cost = 0.0
    personnel = forward = crewed = uncrewed = n_plat = 0
    for el in design.elements:
        p = catalog.get(el.platform)
        if p is None:
            continue
        q = int(el.quantity)
        n_plat += q
        cost += q * float(p.unit_cost_usd)
        pers = q * _personnel(p)
        personnel += pers
        if p.crewed:
            crewed += q
        else:
            uncrewed += q
        xy = resolve_xy(el.position, scenario)
        if xy is not None and xy[0] > FORWARD_X_M:
            forward += pers
    for node in design.c2_nodes:
        if not node.platform:
            continue
        p = catalog.get(node.platform)
        if p is None:
            continue
        q = int(node.redundancy)
        n_plat += q
        cost += q * float(p.unit_cost_usd)
        pers = q * _personnel(p)
        personnel += pers
        if p.crewed:
            crewed += q
        else:
            uncrewed += q
        xy = resolve_xy(node.position, scenario)
        if xy is not None and xy[0] > FORWARD_X_M:
            forward += pers
    bc = scenario.blue_constraints or {}
    within = True
    if "budget_cap_usd" in bc and cost > bc["budget_cap_usd"]:
        within = False
    if "personnel_cap" in bc and personnel > bc["personnel_cap"]:
        within = False
    tot = crewed + uncrewed
    return DesignSummary(
        id=design.id,
        name=design.name,
        description=design.description,
        n_elements=len(design.elements),
        n_platforms=n_plat,
        cost_usd=round(cost, 2),
        personnel=personnel,
        personnel_forward=forward,
        crewed_platforms=crewed,
        uncrewed_platforms=uncrewed,
        uncrewed_fraction=round(uncrewed / tot, 4) if tot else 0.0,
        within_budget=within,
        tags=list(design.tags),
    )


def scale_design(design: ForceDesign, factor: float) -> ForceDesign:
    """Copy of the design with element quantities x factor (round half up, min 1 if was > 0)."""
    d = design.model_copy(deep=True)
    for el in d.elements:
        if el.quantity > 0:
            el.quantity = max(1, int(math.floor(el.quantity * float(factor) + 0.5)))
    return d


def validate_design(design: ForceDesign, catalog: dict[str, Any], scenario: ScenarioSpec) -> tuple[list[str], list[str]]:
    """Return (errors, warnings). Errors make the design unrunnable / non-compliant."""
    errors: list[str] = []
    warnings: list[str] = []
    named = {p.id for p in scenario.named_positions} | {o.id for o in scenario.objectives}
    sectors = {s.id for s in scenario.sectors}
    pls = {p.id for p in scenario.phase_lines}
    objs = {o.id for o in scenario.objectives}
    el_ids = {e.id for e in design.elements}
    node_ids = {n.id for n in design.c2_nodes}
    W, H = scenario.extent.width_m, scenario.extent.height_m
    lethal_max = scenario.roe.lethal_autonomy_max

    if not _ID_RE.match(design.id or ""):
        errors.append(f"design id {design.id!r} must be letters, digits, '_' or '-'")

    def check_ref(ref: PositionRef | None, where: str) -> None:
        if ref is None:
            return
        if ref.named is not None and ref.named not in named:
            errors.append(f"{where}: unknown named position {ref.named!r}")
        if ref.sector is not None and ref.sector not in sectors:
            errors.append(f"{where}: unknown sector {ref.sector!r}")
        if ref.xy is not None and not (0 <= ref.xy[0] <= W and 0 <= ref.xy[1] <= H):
            errors.append(f"{where}: xy {tuple(ref.xy)} outside the scenario extent")

    for el in design.elements:
        w = f"element {el.id}"
        p = catalog.get(el.platform)
        if el.quantity < 0:
            errors.append(f"{w}: negative quantity")
        elif el.quantity == 0:
            warnings.append(f"{w}: quantity 0 (element has no effect)")
        check_ref(el.position, f"{w}.position")
        check_ref(el.start, f"{w}.start")
        if el.area is not None and el.area not in named and el.area not in sectors:
            errors.append(f"{w}: unknown area {el.area!r} (not a sector or named position)")
        if el.parent is not None and el.parent not in node_ids and el.parent not in el_ids:
            errors.append(f"{w}: parent {el.parent!r} is not a C2 node of this design")
        if p is None:
            errors.append(f"{w}: unknown platform {el.platform!r}")
            continue
        if p.side == "red":
            errors.append(f"{w}: platform {p.id} is a Red platform")
        level = el.autonomy or p.default_autonomy
        if el.autonomy is not None and el.autonomy not in p.autonomy_levels:
            errors.append(f"{w}: autonomy {el.autonomy.value} not supported by {p.id} "
                          f"(allowed: {', '.join(a.value for a in p.autonomy_levels)})")
        if p.weapons and AutonomyLevel(level).ordinal > AutonomyLevel(lethal_max).ordinal:
            errors.append(f"{w}: armed at autonomy {AutonomyLevel(level).value} exceeds ROE lethal_autonomy_max "
                          f"{AutonomyLevel(lethal_max).value}")
        if el.lost_link is not None and el.lost_link.value == "autonomous_engage_within_roe" \
                and AutonomyLevel(level) is not AutonomyLevel.AUTONOMOUS:
            errors.append(f"{w}: lost-link autonomous engagement requires autonomy level autonomous_within_constraints")
    for n in design.c2_nodes:
        w = f"c2 node {n.id}"
        check_ref(n.position, f"{w}.position")
        if n.platform is not None and n.platform not in catalog:
            errors.append(f"{w}: unknown platform {n.platform!r}")
        if n.platform is None:
            warnings.append(f"{w}: no platform -> cost and staff not counted")
        if n.parent is not None and n.parent not in node_ids:
            errors.append(f"{w}: parent {n.parent!r} is not a C2 node of this design")

    committed: set[str] = set()
    for dp in design.decision_points:
        w = f"decision point {dp.id}"
        tp = dp.trigger.params
        if "phase_line" in tp and tp["phase_line"] not in pls:
            errors.append(f"{w}: unknown phase line {tp['phase_line']!r}")
        if tp.get("sector") is not None and tp["sector"] not in sectors:
            errors.append(f"{w}: unknown sector {tp['sector']!r}")
        if "objective" in tp and tp["objective"] not in objs:
            errors.append(f"{w}: unknown objective {tp['objective']!r}")
        if dp.trigger.kind == "c2_node_lost" and tp.get("node") not in node_ids:
            errors.append(f"{w}: unknown C2 node {tp.get('node')!r}")
        if tp.get("unit") is not None and tp["unit"] not in el_ids:
            errors.append(f"{w}: unknown unit {tp['unit']!r}")
        for opt in dp.options:
            for a in opt.actions:
                ap = a.params
                for eid in ap.get("elements", []) or []:
                    # emcon may target C2 nodes as well as elements (sim/c2/decision_points.py)
                    if eid not in el_ids and not (a.kind == "emcon" and eid in node_ids):
                        errors.append(f"{w}/{opt.id}: action {a.kind} references unknown element {eid!r}")
                    elif a.kind == "commit_reserve":
                        committed.add(eid)
                to = ap.get("to")
                # relocate_c2 'to' is either a C2 node (command handover) or a position (displacement)
                to_ok = to in node_ids if a.kind == "relocate_c2" else False
                if isinstance(to, str) and not to_ok and to not in named and to not in sectors:
                    errors.append(f"{w}/{opt.id}: unknown destination {to!r}")
                elif isinstance(to, dict):
                    try:
                        check_ref(PositionRef.model_validate(to), f"{w}/{opt.id}.to")
                    except Exception as ex:  # noqa: BLE001
                        errors.append(f"{w}/{opt.id}: bad destination {to!r}: {ex}")
                area = ap.get("area")
                if isinstance(area, str) and area not in named and area not in sectors:
                    errors.append(f"{w}/{opt.id}: unknown area {area!r}")
                if a.kind == "relocate_c2" and ap.get("node") not in node_ids:
                    errors.append(f"{w}/{opt.id}: unknown C2 node {ap.get('node')!r}")
                if a.kind == "activate_obstacle" and ap.get("site") is not None and ap["site"] not in named:
                    errors.append(f"{w}/{opt.id}: unknown obstacle site {ap['site']!r}")
                if a.kind == "set_autonomy" and ap.get("level") is not None:
                    try:
                        AutonomyLevel(ap["level"])
                    except ValueError:
                        errors.append(f"{w}/{opt.id}: unknown autonomy level {ap['level']!r}")
    for el in design.elements:
        if el.reserve and el.id not in committed:
            warnings.append(f"element {el.id}: reserve is never committed by a decision point")

    summary = summarize_design(design, catalog, scenario)
    bc = scenario.blue_constraints or {}
    if "budget_cap_usd" in bc and summary.cost_usd > bc["budget_cap_usd"]:
        warnings.append(f"cost ${summary.cost_usd:,.0f} exceeds budget cap ${bc['budget_cap_usd']:,.0f}")
    if "personnel_cap" in bc and summary.personnel > bc["personnel_cap"]:
        warnings.append(f"personnel {summary.personnel} exceeds cap {int(bc['personnel_cap'])}")
    return errors, warnings
