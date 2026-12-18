"""Static checks of a design's C2 content (decision points, references, autonomy settings).

``validate_design_c2(design, scenario) -> (errors, warnings)``; sim-core's design validator
may merge these. Errors = references that would break at runtime; warnings = legal but
probably unintended (e.g. AUTONOMOUS_ENGAGE lost-link on a non-autonomous element, which the
runtime treats as HOLD).
"""

from __future__ import annotations

from typing import Any

from sim.c2._util import resolve_xy
from sim.c2.policy import RULE_KEYS
from sim.core.contracts import AutonomyLevel, LostLinkBehavior, MissionKind

TRIGGER_PARAMS: dict[str, tuple[set[str], set[str]]] = {  # kind -> (required, optional)
    "phase_line_crossed": ({"phase_line"}, {"side", "min_strength_frac", "min_combat_power", "axis", "hold_s"}),
    "enemy_in_sector": ({"sector"}, {"min_combat_power", "min_strength_frac", "west_of_x", "hold_s"}),
    "objective_threatened": ({"objective"}, {"radius_m", "hold_s"}),
    "objective_lost": ({"objective"}, {"hold_s"}),
    "isr_coverage_below": ({"threshold"}, {"sector", "hold_s"}),
    "blue_strength_below": ({"threshold"}, {"unit", "units", "hold_s"}),
    "red_strength_below": ({"threshold"}, {"hold_s"}),
    "comms_degraded": ({"threshold"}, {"hold_s"}),
    "c2_node_lost": ({"node"}, {"include_cyber", "hold_s"}),
    "time_elapsed": ({"t_h"}, set()),
}
ACTION_PARAMS: dict[str, tuple[set[str], set[str]]] = {
    "commit_reserve": ({"elements", "to"}, {"mission"}),
    "retask_isr": ({"elements", "area"}, set()),
    "set_autonomy": ({"elements", "level"}, {"lost_link"}),
    "shift_fires": ({"elements", "area"}, set()),
    "reposition": ({"elements", "to"}, set()),
    "withdraw": ({"elements", "to"}, set()),
    "activate_obstacle": ({"site"}, {"elements"}),
    "relocate_c2": ({"node", "to"}, set()),
    "emcon": ({"elements"}, {"enabled", "on"}),
    "none": (set(), set()),
}


def validate_design_c2(design: Any, scenario: Any) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warns: list[str] = []
    elem_ids = {e.id for e in design.elements}
    node_ids = {n.id for n in design.c2_nodes}
    ids = elem_ids | node_ids
    pls = {p.id for p in scenario.phase_lines}
    sectors = {s.id for s in scenario.sectors}
    objs = {o.id for o in scenario.objectives}
    for n in design.c2_nodes:
        if n.parent and n.parent not in node_ids:
            errors.append(f"c2 node {n.id}: unknown parent {n.parent}")
    for e in design.elements:
        if e.parent and e.parent not in ids:
            errors.append(f"element {e.id}: unknown parent {e.parent}")
        if e.lost_link is LostLinkBehavior.AUTONOMOUS_ENGAGE and e.autonomy is not AutonomyLevel.AUTONOMOUS:
            warns.append(f"element {e.id}: autonomous_engage lost-link needs autonomy=autonomous (runtime treats as hold)")
    for dp in design.decision_points:
        where = f"{dp.id}"
        req, opt = TRIGGER_PARAMS[dp.trigger.kind]
        pr = dp.trigger.params
        for k in req - set(pr):
            errors.append(f"{where}: trigger {dp.trigger.kind} missing param '{k}'")
        for k in set(pr) - req - opt:
            warns.append(f"{where}: trigger param '{k}' ignored")
        if "phase_line" in pr and pr["phase_line"] not in pls:
            errors.append(f"{where}: unknown phase line {pr['phase_line']}")
        if pr.get("sector") and pr["sector"] not in sectors:
            errors.append(f"{where}: unknown sector {pr['sector']}")
        if pr.get("objective") and pr["objective"] not in objs:
            errors.append(f"{where}: unknown objective {pr['objective']}")
        if pr.get("node") and pr["node"] not in node_ids:
            errors.append(f"{where}: unknown c2 node {pr['node']}")
        for u in (pr.get("units") or []) + ([pr["unit"]] if pr.get("unit") else []):
            if u not in ids:
                errors.append(f"{where}: unknown unit {u}")
        for o in dp.options:
            for k in set(o.when) - RULE_KEYS:
                errors.append(f"{where}/{o.id}: unknown rule key '{k}'")
            for a in o.actions:
                req, opt = ACTION_PARAMS[a.kind]
                for k in req - set(a.params):
                    errors.append(f"{where}/{o.id}: action {a.kind} missing '{k}'")
                for u in a.params.get("elements", []) or []:
                    if u not in ids:
                        errors.append(f"{where}/{o.id}: unknown element {u}")
                for key in ("to", "area", "site"):
                    v = a.params.get(key)
                    if v is not None and not (isinstance(v, str) and v in node_ids) and resolve_xy(scenario, v) is None:
                        errors.append(f"{where}/{o.id}: cannot resolve {key}={v}")
                if a.kind == "set_autonomy":
                    try:
                        AutonomyLevel(a.params["level"])
                    except (KeyError, ValueError):
                        errors.append(f"{where}/{o.id}: bad autonomy level {a.params.get('level')}")
                if a.kind == "commit_reserve" and "mission" in a.params:
                    try:
                        MissionKind(a.params["mission"])
                    except ValueError:
                        errors.append(f"{where}/{o.id}: bad mission {a.params['mission']}")
                if a.kind == "relocate_c2" and a.params.get("node") not in node_ids:
                    errors.append(f"{where}/{o.id}: relocate_c2 unknown node {a.params.get('node')}")
    return errors, warns
