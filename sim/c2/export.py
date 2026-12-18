"""Decision Support Matrix / decision tree exports for the CONOPS (Cycle 1 & 3 deliverables).

* ``decision_matrix(design, scenario=None) -> list[dict]`` - one row per decision point with
  plain-language trigger, authority, options (with actions), default, contingency, decision time.
* ``decision_matrix_csv(design, scenario=None) -> str``
* ``decision_tree_mermaid(design, scenario=None) -> str`` - Mermaid flowchart (trigger ->
  authority -> options -> actions; dashed contingency edge to the default).
* ``command_hierarchy(design) -> list[dict]`` - element/node -> parent with relationship.
"""

from __future__ import annotations

import csv
import io
from typing import Any

from sim.c2._util import name_of

MATRIX_COLUMNS = ["DP", "Name", "Trigger", "Decision authority", "Decision time", "Options", "Default", "Contingency", "Description"]


def _scn(scenario: Any) -> Any:
    if scenario is not None:
        return scenario
    try:
        from sim.core.schemas import load_scenario

        return load_scenario()
    except Exception:  # noqa: BLE001
        return None


def _pct(v: Any) -> str:
    try:
        return f"{float(v):.0%}"
    except (TypeError, ValueError):
        return str(v)


def trigger_text(trig: Any, scn: Any = None) -> str:
    k, p = trig.kind, trig.params
    hold = f" for {float(p['hold_s']) / 60:.0f} min" if p.get("hold_s") else ""
    if k == "phase_line_crossed":
        s = f"Blue sensors report Red maneuver forces across {name_of(scn, p['phase_line'])}"
        if p.get("min_strength_frac"):
            s += f" (>= {_pct(p['min_strength_frac'])} of Red maneuver strength)"
        if p.get("axis"):
            s += f" on {name_of(scn, p['axis'])}"
        return s + hold
    if k == "enemy_in_sector":
        s = f"Red maneuver forces detected in {name_of(scn, p['sector'])}"
        if p.get("west_of_x") is not None:
            s += f" west of {float(p['west_of_x']) / 1000:.0f} km E"
        if p.get("min_strength_frac"):
            s += f" (>= {_pct(p['min_strength_frac'])} of Red maneuver strength)"
        return s + hold
    if k == "objective_threatened":
        r = p.get("radius_m")
        return f"Red maneuver forces within {float(r) / 1000:.1f} km of {name_of(scn, p['objective'])}" if r else \
            f"Red maneuver forces threaten {name_of(scn, p['objective'])}"
    if k == "objective_lost":
        return f"{name_of(scn, p['objective'])} falls to Red"
    if k == "isr_coverage_below":
        return f"Blue ISR coverage of {name_of(scn, p.get('sector')) if p.get('sector') else 'the AO'} below {_pct(p['threshold'])}{hold}"
    if k == "blue_strength_below":
        units = p.get("units") or ([p["unit"]] if p.get("unit") else [])
        return f"{', '.join(units) if units else 'Blue maneuver force'} below {_pct(p['threshold'])} strength{hold}"
    if k == "red_strength_below":
        return f"Red maneuver strength assessed below {_pct(p['threshold'])}{hold}"
    if k == "comms_degraded":
        return f"Fewer than {_pct(p['threshold'])} of Blue nodes connected to the command network{hold}"
    if k == "c2_node_lost":
        return f"{p['node']} destroyed or cyber-denied"
    if k == "time_elapsed":
        return f"H+{float(p['t_h']):g} h"
    return k


def action_text(a: Any, scn: Any = None) -> str:
    k, p = a.kind, a.params
    els = ", ".join(p.get("elements", []) or [])
    if k == "commit_reserve":
        return f"Commit {els} to {name_of(scn, p.get('to'))} ({p.get('mission', 'defend')})"
    if k == "retask_isr":
        return f"Retask {els} to screen {name_of(scn, p.get('area'))}"
    if k == "set_autonomy":
        s = f"Set {els} to {str(p.get('level')).replace('_', ' ')}"
        return s + (f" (lost link: {str(p['lost_link']).replace('_', ' ')})" if p.get("lost_link") else "")
    if k == "shift_fires":
        return f"Shift fires of {els} to {name_of(scn, p.get('area'))}"
    if k == "reposition":
        return f"Reposition {els} to {name_of(scn, p.get('to'))}"
    if k == "withdraw":
        return f"Withdraw {els} to {name_of(scn, p.get('to'))}"
    if k == "activate_obstacle":
        return f"Activate obstacle belt at {name_of(scn, p.get('site'))}" + (f" ({els})" if els else "")
    if k == "relocate_c2":
        return f"Move command from {p.get('node')} to {name_of(scn, p.get('to'))}"
    if k == "emcon":
        on = p.get("enabled", p.get("on", True))
        return f"{'Impose' if on else 'Lift'} EMCON on {els}"
    return "No action"


def rule_text(rule: dict[str, Any], scn: Any = None) -> str:
    parts = []
    for k, v in rule.items():
        if k == "red_axis":
            parts.append(f"Red main effort on {name_of(scn, v)}")
        elif k == "red_axis_in":
            parts.append("Red main effort on " + " or ".join(name_of(scn, x) for x in v))
        elif k.endswith("_below") or k.endswith("_above"):
            what = k.rsplit("_", 1)[0].replace("_", " ")
            parts.append(f"{what} {'<' if k.endswith('_below') else '>'} {_pct(v)}")
        elif k == "c2_node_lost":
            parts.append(f"{v} lost")
        elif k in ("time_after_h", "time_before_h"):
            parts.append(f"{'after' if k == 'time_after_h' else 'before'} H+{v} h")
        elif k == "any":
            parts.append("(" + " OR ".join(rule_text(r, scn) for r in v) + ")")
        elif k == "not":
            parts.append("NOT (" + rule_text(v, scn) + ")")
        elif k in ("units", "sector"):
            parts.append(f"[{k}: {v}]")
    return " AND ".join(parts)


def decision_matrix(design: Any, scenario: Any = None) -> list[dict[str, Any]]:
    scn = _scn(scenario)
    rows = []
    for dp in design.decision_points:
        opts = []
        for o in dp.options:
            when = f" [if {rule_text(o.when, scn)}]" if o.when else (" [default]" if o.id == dp.default_option else "")
            acts = "; ".join(action_text(a, scn) for a in o.actions) or "No action"
            opts.append(f"{o.id} {o.name}{when}: {acts}")
        default = next(o for o in dp.options if o.id == dp.default_option)
        rows.append({
            "DP": dp.id,
            "Name": dp.name,
            "Trigger": trigger_text(dp.trigger, scn),
            "Decision authority": dp.authority,
            "Decision time": f"{dp.decision_time_s / 60:.0f} min" if dp.decision_time_s >= 60 else f"{dp.decision_time_s:.0f} s",
            "Options": " | ".join(opts),
            "Default": f"{default.id} {default.name}",
            "Contingency": dp.contingency or f"Default ({default.id}) executed by subordinates if the authority is cut off",
            "Description": dp.description,
        })
    return rows


def decision_matrix_csv(design: Any, scenario: Any = None) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=MATRIX_COLUMNS, lineterminator="\n")
    w.writeheader()
    for r in decision_matrix(design, scenario):
        w.writerow(r)
    return buf.getvalue()


def _esc(s: str) -> str:
    return s.replace('"', "'").replace("\n", " ")


def decision_tree_mermaid(design: Any, scenario: Any = None) -> str:
    scn = _scn(scenario)
    out = ["flowchart TD"]
    for dp in design.decision_points:
        d = dp.id
        out.append(f'  {d}_T["{_esc(dp.id + ": " + trigger_text(dp.trigger, scn))}"]')
        out.append(f'  {d}_D{{"{_esc(dp.name + " - " + dp.authority)}"}}')
        out.append(f"  {d}_T --> {d}_D")
        for o in dp.options:
            label = rule_text(o.when, scn) if o.when else ("default" if o.id == dp.default_option else "")
            acts = "; ".join(action_text(a, scn) for a in o.actions) or "No action"
            out.append(f'  {d}_{o.id}["{_esc(o.name + ": " + acts)}"]')
            out.append(f'  {d}_D -->|"{_esc(label)}"| {d}_{o.id}' if label else f"  {d}_D --> {d}_{o.id}")
        out.append(f'  {d}_T -.->|"contingency: authority cut off"| {d}_{dp.default_option}')
    return "\n".join(out) + "\n"


def command_hierarchy(design: Any) -> list[dict[str, Any]]:
    rows = [{"id": n.id, "name": n.name, "type": n.kind, "parent": n.parent, "relationship": "ORGANIC"} for n in design.c2_nodes]
    rows += [{"id": e.id, "name": e.name or e.id, "type": e.platform, "parent": e.parent,
              "relationship": e.relationship.value} for e in design.elements]
    return rows
