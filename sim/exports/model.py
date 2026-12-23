"""Submission data model: one source of truth for the DSM workbook and the CONOPS slides.

``build_submission(design_id, scenario_id="oland_official")`` turns a force design into:

* **element groups** (CONOPS Slide 1 boxes = the "Lists" sheet Element list): HQ, main defense,
  reserve, ISR and screen, strike and fires, obstacles, air defense, port and littoral, enablers.
  Each design element is a sub-unit with quantity, platform, crew and a crewed / uncrewed /
  autonomous type;
* **DSM rows** (8-14): rows 1-3 are the required decisions (Commence Phase, Commit the reserve,
  Withdraw), then the design's other decision points, then proposed phase decisions. Each row
  carries If / And / Then in plain language, who decides, fallback, delays/rules and a map
  position for its numbered marker on Slide 2;
* **phases** and **map items** for Slide 2.

Text rules
----------
* Every place name comes from the scenario (named positions, phase lines, routes, sectors,
  objectives). Design names and descriptions are never copied wholesale because some still use
  the notional scenario's geography; element names are cleaned with ``clean_name`` (location
  suffixes with notional words are replaced by the official position name).
* Who decides: authority text containing "autonom"/"automatic" -> Autonomy; "pre-delegated" ->
  Human on the loop (a human set the rule and can veto; the systems execute at machine speed),
  or Autonomy if every acting element is itself autonomous; anything else -> Human. This mirrors
  ``sim.c2.decision_points.authority_mode``.
* Fallback reproduces the simulator's contingency rule (A-C2-25): if a commander's CP is cut
  off, subordinates execute the default option after 2 x the decision time; pre-delegated
  decisions execute on the platforms. Lost-link behaviours of the acting uncrewed elements are
  appended.
* Delays / rules: decision time (scaled to machine speed for pre-delegated authority with
  ModelParams latency_autonomous_s / latency_hitl_s), trigger hold time, once per mission,
  straight-line travel time at catalog road speed for moves, magazine / sortie data from the
  platform catalog, the ROE zone for autonomy releases, and the simulator DP id for traceability.
"""

from __future__ import annotations

import datetime as _dt
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from sim.core.contracts import AutonomyLevel, MissionKind

DRAFT_NOTE = "DRAFT — generated from the simulator; team must review"
PROPOSED_NOTE = "PROPOSED — team to confirm."
WHO_CHOICES = ("Human", "Human on the loop", "Autonomy")
HQ_GROUP = "Force commander and headquarters"

# Words from the notional scenario's geography that must never reach submission text.
BANNED = re.compile(r"hogberg|vessa|camp heights|highway|\bhwy\b|\bbridges?\b|\brivers?\b|airfield|"
                    r"route [0-9]|\bw bank\b", re.IGNORECASE)

# Slide 1 element groups: key -> (display name, short label, colour). Order = slide order.
GROUPS: dict[str, tuple[str, str, str]] = {
    "hq": (HQ_GROUP, "HQ", "#3a3a3a"),
    "maneuver": ("Main defense (maneuver)", "Main defense", "#2f6db5"),
    "reserve": ("Reserve", "Reserve", "#7b4fa0"),
    "isr": ("ISR and screen", "ISR", "#13827f"),
    "strike": ("Strike and fires", "Strike", "#c0571b"),
    "obstacle": ("Obstacles (engineers)", "Obstacles", "#8a6a12"),
    "air_defense": ("Air defense and C-UAS", "Air defense", "#4c7d22"),
    "maritime": ("Port and littoral defense", "Port", "#1b4f8a"),
    "enablers": ("Enablers (network, EW, cyber, sustainment)", "Enablers", "#6b6b6b"),
}

# Short platform abbreviations for map labels (fallback: first words of the platform name).
ABBR = {
    "blue_ifv": "IFV", "blue_mbt": "MBT", "blue_attack_helo": "AH", "blue_atgm_team": "ATGM tm",
    "blue_inf_squad": "inf sqd", "blue_engineer_squad": "eng sqd", "blue_obstacle_system": "obstacle sys",
    "blue_spg_155": "155 SPH", "blue_rocket_launcher": "rocket lchr", "blue_mortar_120": "120 mortar",
    "blue_lm_small": "LM-S", "blue_lm_large": "LM-L", "blue_uas_swarm": "swarm pkg",
    "blue_ugv_isr_small": "ISR UGV", "blue_ugv_armed_medium": "armed UGV", "blue_uas_g1_quad": "quad",
    "blue_uas_g2_isr": "G2 UAS", "blue_uas_g3_isr": "G3 UAS", "blue_uas_g4_male": "MALE UAS",
    "blue_space_isr_service": "space ISR", "blue_shorad": "SHORAD", "blue_mrad": "MRAD",
    "blue_cuas_kinetic": "C-UAS kin", "blue_cuas_rf": "C-UAS RF", "blue_ew_team": "EW tm",
    "blue_esm_sensor": "ESM node", "blue_cyber_team": "cyber tm", "blue_pleo_satcom": "SATCOM",
    "blue_alt_pnt": "PNT", "blue_usv_patrol": "USV", "blue_usv_attack": "attack USV",
    "blue_patrol_boat": "patrol boat", "blue_harbor_sensor": "harbor sensor", "blue_coastal_asm": "coastal ASM",
    "blue_uuv_mcm": "MCM UUV", "blue_supply_truck": "truck", "blue_ugv_resupply": "resupply UGV",
    "blue_charging_station": "charger", "blue_relay_node": "relay", "blue_relay_aerostat": "aerostat",
    "blue_cp_main": "main CP", "blue_cp_tac": "TAC CP", "blue_ew_uas_pod": "EW UAS",
}
SECTOR_SHORT = {"EA_EAST": "the rural Engagement Area (EA EAST)", "DEEP": "the Deep Area north of the FLET"}
MAP_BOX_KM = (9.0, 61.0, 2.6, 31.5)  # x0, x1, y0, y1 of the Slide 2 map crop (km)


# --------------------------------------------------------------------------------------
# Data classes
# --------------------------------------------------------------------------------------


@dataclass
class SubUnit:
    id: str
    name: str  # cleaned display name
    platform_id: str
    platform: str  # short platform label (no "notional" tags)
    abbr: str
    quantity: int
    crew: int  # total personnel (quantity x platform crew)
    kind: str  # crewed | uncrewed | autonomous
    autonomy: str  # human_directed | human_in_the_loop | human_on_the_loop | autonomous_within_constraints
    relationship: str  # OPCON / DS / GS / ...
    cp: str  # commanding CP tag: MAIN / TAC / ALT / ...
    group: str
    position_id: str | None
    xy: tuple[float, float] | None
    is_c2: bool = False

    @property
    def tag(self) -> str:
        return {"human_in_the_loop": "HITL", "human_on_the_loop": "HOTL",
                "autonomous_within_constraints": "AUTO"}.get(self.autonomy, "")


@dataclass
class ElementGroup:
    key: str
    name: str
    short: str
    color: str
    units: list[SubUnit] = field(default_factory=list)

    @property
    def platforms(self) -> int:
        return sum(u.quantity for u in self.units)

    @property
    def crew(self) -> int:
        return sum(u.crew for u in self.units)


@dataclass
class DSMRow:
    dp_no: int
    element: str
    name: str
    if_: str
    and_: str
    then: str
    who: str
    fallback: str
    rules: str
    required: bool
    proposed: bool
    sim_dp: str | None
    marker_xy: tuple[float, float]
    arrows: list[tuple[tuple[float, float], tuple[float, float], str]] = field(default_factory=list)
    map_xy: tuple[float, float] | None = None  # km, set by the Slide 2 renderer after de-overlap


@dataclass
class Phase:
    no: int
    name: str
    start: str
    summary: str
    short: str = ""  # timeline label


@dataclass
class SubmissionModel:
    design_id: str
    design_title: str
    scenario_id: str
    scenario_name: str
    team: str
    date: _dt.date
    one_line: str
    groups: list[ElementGroup]
    rows: list[DSMRow]
    phases: list[Phase]
    hq_nodes: list[SubUnit]
    stats: dict[str, Any]
    scenario: Any = None
    design: Any = None

    @property
    def date_str(self) -> str:
        return self.date.strftime("%Y%m%d")

    @property
    def team_file(self) -> str:
        return re.sub(r"[^A-Za-z0-9_-]+", "", self.team.replace(" ", "")) or "TeamName"

    @property
    def dsm_filename(self) -> str:
        return f"{self.team_file}_DSM_{self.date_str}.xlsx"

    @property
    def conops_basename(self) -> str:
        return f"{self.team_file}_CONOPS_{self.date_str}"

    @property
    def element_names(self) -> list[str]:
        return [g.name for g in self.groups]

    def group_color(self, name_or_key: str) -> str:
        for g in self.groups:
            if name_or_key in (g.key, g.name):
                return g.color
        return GROUPS.get(name_or_key, ("", "", "#6b6b6b"))[2]


# --------------------------------------------------------------------------------------
# Names
# --------------------------------------------------------------------------------------


def _pct(v: Any) -> str:
    return f"{float(v) * 100:.0f}%"


def _mins(s: float) -> str:
    s = float(s)
    if s < 60:
        return f"{s:.0f} s"
    m = s / 60.0
    return f"{m:.0f} min" if m < 120 else f"{m / 60:.1f} h"


def platform_label(name: str) -> str:
    """Catalog platform name without the 'notional' tags: 'IFV (Bradley-class, notional)' -> 'IFV (Bradley-class)'."""
    s = re.sub(r"\(\s*notional[^)]*\)", "", name, flags=re.IGNORECASE)
    s = re.sub(r",\s*notional[^)]*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\(\s*NOTIONAL concept\s*\)", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).replace("( ", "(").replace(" )", ")").strip()
    return s


def _strip_banned_parens(s: str) -> tuple[str, bool]:
    removed = False

    def sub(m: re.Match) -> str:
        nonlocal removed
        if BANNED.search(m.group(1)):
            removed = True
            return ""
        return m.group(0)

    out = re.sub(r"\s*\(([^)]*)\)", sub, s)
    return re.sub(r"\s+", " ", out).strip(), removed


def clean_name(name: str, pos_short: str | None, fallback: str) -> str:
    """Element display name with notional location words replaced by the official position."""
    base, _sep, suffix = name.partition(" - ")
    base, base_removed = _strip_banned_parens(base)
    if BANNED.search(base):
        base = fallback
        base_removed = True
    if suffix:
        _s, suf_removed = _strip_banned_parens(suffix)
        if suf_removed or BANNED.search(suffix):
            suffix = pos_short or ""
        else:
            suffix = _s
    elif base_removed and pos_short:
        suffix = pos_short
    out = f"{base} - {suffix}" if suffix else base
    return out if not BANNED.search(out) else fallback


class Places:
    """Official names for every id a design can reference."""

    def __init__(self, scenario: Any, design: Any = None, cleaned: dict[str, str] | None = None):
        self.s = scenario
        self.cleaned = cleaned or {}
        self.pos = {p.id: p for p in scenario.named_positions}
        self.obj = {o.id: o for o in scenario.objectives}
        self.pl = {p.id: p for p in scenario.phase_lines}
        self.routes = {r.id: r for r in scenario.routes}
        self.sectors = {s.id: s for s in scenario.sectors}
        self.aliases = dict(getattr(scenario, "objective_aliases", {}) or {})
        self.c2 = {n.id: n for n in (design.c2_nodes if design is not None else [])}

    def name(self, ref: Any) -> str:
        if isinstance(ref, dict):
            ref = ref.get("named") or ref.get("sector") or ref.get("xy")
        if isinstance(ref, (list, tuple)):
            return f"grid {float(ref[0]) / 1000:.0f} km E / {float(ref[1]) / 1000:.0f} km N"
        if ref is None:
            return "its position"
        r = str(ref)
        r = self.aliases.get(r, r)
        if r in self.cleaned:
            return self.cleaned[r]
        if r in self.pos:
            return self.pos[r].name
        if r in self.obj:
            return self.obj[r].name
        if r in self.pl:
            return self.pl[r].name
        if r in self.routes:
            return self.routes[r].name.split(" - ")[0]
        if r in SECTOR_SHORT:
            return SECTOR_SHORT[r]
        if r in self.sectors:
            return "the " + self.sectors[r].name
        return r.replace("_", " ")

    def short(self, ref: Any) -> str:
        n = self.name(ref)
        r = str(ref)
        if r in self.pos and self.pos[r].kind in ("battle_position", "observation_post", "firing_point", "obstacle_site"):
            return n.split(" (")[0]
        return n

    def xy(self, ref: Any) -> tuple[float, float] | None:
        """Map position (m) of a named position / objective / sector (sector: centroid inside the map crop)."""
        if isinstance(ref, dict):
            if ref.get("xy") is not None:
                return (float(ref["xy"][0]), float(ref["xy"][1]))
            ref = ref.get("named") or ref.get("sector")
        if isinstance(ref, (list, tuple)) and len(ref) == 2:
            return (float(ref[0]), float(ref[1]))
        if ref is None:
            return None
        r = self.aliases.get(str(ref), str(ref))
        if r in self.pos:
            return tuple(map(float, self.pos[r].pos))  # type: ignore[return-value]
        if r in self.obj:
            return tuple(map(float, self.obj[r].pos))  # type: ignore[return-value]
        if r in self.c2:
            return position_xy(self, self.c2[r].position)
        if r in self.sectors:
            return clipped_centroid(self.sectors[r].polygon)
        return None


def position_xy(places: Places, pref: Any) -> tuple[float, float] | None:
    if pref is None:
        return None
    if pref.xy is not None:
        return (float(pref.xy[0]), float(pref.xy[1]))
    if pref.named:
        return places.xy(pref.named)
    if pref.sector:
        return places.xy(pref.sector)
    return None


def clipped_centroid(polygon: Any) -> tuple[float, float]:
    from shapely.geometry import Polygon, box

    x0, x1, y0, y1 = MAP_BOX_KM
    poly = Polygon(polygon)
    inter = poly.intersection(box(x0 * 1000, y0 * 1000, x1 * 1000, y1 * 1000))
    c = (inter if not inter.is_empty else poly).centroid
    return (float(c.x), float(c.y))


# --------------------------------------------------------------------------------------
# Element groups (Slide 1)
# --------------------------------------------------------------------------------------


def _group_of(e: Any, p: Any) -> str:
    m = e.mission
    dom = getattr(p.domain, "value", str(p.domain))
    cat = getattr(p.category, "value", str(p.category))
    if e.reserve or m == MissionKind.RESERVE:
        return "reserve"
    if m == MissionKind.OBSTACLE:
        return "obstacle"
    if m == MissionKind.AIR_DEFENSE:
        return "air_defense"
    if dom in ("sea", "subsurface") or m == MissionKind.PATROL or cat == "maritime":
        return "maritime"
    if m in (MissionKind.C2, MissionKind.EW_SUPPORT, MissionKind.SUSTAIN):
        return "enablers"
    if m == MissionKind.SCREEN:
        return "isr"
    if m == MissionKind.STRIKE:
        return "strike"
    return "maneuver"


def _kind(crewed: bool, level: AutonomyLevel) -> str:
    if crewed:
        return "crewed"
    return "autonomous" if level == AutonomyLevel.AUTONOMOUS else "uncrewed"


def _cp_tag(node_id: str | None, design: Any) -> str:
    if not node_id:
        return ""
    for n in design.c2_nodes:
        if n.id == node_id:
            return {"main_cp": "ALT" if "ALT" in n.id.upper() else "MAIN", "tac_cp": "TAC"}.get(
                n.kind, n.id.replace("C2_", ""))
    return node_id.replace("C2_", "")


def build_groups(design: Any, catalog: dict[str, Any], places: Places) -> tuple[list[ElementGroup], list[SubUnit], dict[str, str]]:
    """Group design elements for Slide 1; returns (groups incl. HQ, HQ CP nodes, id -> clean name)."""
    groups = {k: ElementGroup(k, *v) for k, v in GROUPS.items()}
    cleaned: dict[str, str] = {}
    hq_nodes: list[SubUnit] = []
    for n in design.c2_nodes:
        p = catalog.get(n.platform) if n.platform else None
        pos_id = n.position.named
        if pos_id and pos_id in places.pos and places.pos[pos_id].kind in ("command_post", "relay"):
            nm = places.pos[pos_id].name
        else:
            nm = clean_name(n.name, places.short(pos_id) if pos_id else None, n.kind.replace("_", " ").upper())
        cleaned[n.id] = nm
        su = SubUnit(id=n.id, name=nm, platform_id=n.platform or "", platform=platform_label(p.name) if p else n.kind,
                     abbr=ABBR.get(n.platform or "", n.kind), quantity=1, crew=int(p.crew + p.dismounts) if p and p.crewed else 0,
                     kind="crewed" if (p is None or p.crewed) else "uncrewed",
                     autonomy="human_directed", relationship="ORGANIC", cp=_cp_tag(n.parent, design),
                     group="hq" if n.kind in ("main_cp", "tac_cp", "fires_cell", "ship") else "enablers",
                     position_id=pos_id, xy=position_xy(places, n.position), is_c2=True)
        if su.group == "hq":
            hq_nodes.append(su)
            groups["hq"].units.append(su)
        else:
            groups["enablers"].units.append(su)
    for e in design.elements:
        p = catalog[e.platform]
        level = e.autonomy or p.default_autonomy
        pos_id = e.position.named
        pos_short = places.short(pos_id) if pos_id else (places.short(e.position.sector) if e.position.sector else None)
        nm = clean_name(e.name or e.id, pos_short, platform_label(p.name))
        cleaned[e.id] = nm
        g = _group_of(e, p)
        rel = getattr(e.relationship, "value", str(e.relationship))
        groups[g].units.append(SubUnit(
            id=e.id, name=nm, platform_id=e.platform, platform=platform_label(p.name),
            abbr=ABBR.get(e.platform, " ".join(platform_label(p.name).split()[:2])), quantity=int(e.quantity),
            crew=int(e.quantity) * (int(p.crew + p.dismounts) if p.crewed else 0), kind=_kind(p.crewed, level), autonomy=level.value,
            relationship=rel, cp=_cp_tag(e.parent, design), group=g, position_id=pos_id,
            xy=position_xy(places, e.position)))
    out = [g for g in groups.values() if g.units]
    return out, hq_nodes, cleaned


# --------------------------------------------------------------------------------------
# Decision points -> DSM rows
# --------------------------------------------------------------------------------------


class _Ctx:
    def __init__(self, design: Any, scenario: Any, catalog: dict[str, Any], places: Places,
                 groups: list[ElementGroup]):
        self.design, self.scenario, self.catalog, self.places, self.groups = design, scenario, catalog, places, groups
        self.units = {u.id: u for g in groups for u in g.units}
        self.elements = {e.id: e for e in design.elements}
        from sim.core.schemas import ModelParams

        mp = ModelParams()
        self.machine_scale = float(mp.latency_autonomous_s) / float(mp.latency_hitl_s)
        coa = None
        try:
            from sim.core.catalog import get_coas

            coas = get_coas(scenario)
            coa = coas.get(scenario.standard_coa) if scenario.standard_coa else None
        except Exception:  # noqa: BLE001 - the standard COA is only used for the expected main axis
            coa = None
        self.main_axis = coa.main_axis if coa is not None else (scenario.routes[0].id if scenario.routes else None)

    def n(self, ref: Any) -> str:
        return self.places.name(ref)

    def els(self, ids: list[str] | None) -> str:
        names = [self.places.cleaned.get(i, i) for i in (ids or [])]
        if len(names) <= 1:
            return "".join(names)
        return ", ".join(names[:-1]) + " and " + names[-1]

    def group_of(self, eid: str) -> str | None:
        u = self.units.get(eid)
        return u.group if u else None


def trigger_if_and(t: Any, c: _Ctx) -> tuple[str, str]:
    k, p = t.kind, t.params
    hold_s = p.get("hold_s")
    if hold_s is None and k in ("comms_degraded", "isr_coverage_below"):
        hold_s = 120.0  # sim.c2.decision_points.DEFAULT_HOLD_S
    hold = f"The condition has lasted at least {_mins(hold_s)}." if hold_s else ""
    strength = (f"The REDFOR force involved is at least {_pct(p['min_strength_frac'])} of its maneuver strength."
                if p.get("min_strength_frac") else "")
    if k == "phase_line_crossed":
        s = f"Blue sensors report REDFOR maneuver units crossing {c.n(p['phase_line'])}"
        if p.get("axis"):
            s += f" on the {c.n(p['axis'])}"
        return s + ".", strength or hold or "N/A"
    if k == "enemy_in_sector":
        s = f"REDFOR maneuver units detected in {c.n(p['sector'])}"
        if p.get("west_of_x") is not None:
            s += f" west of grid easting {float(p['west_of_x']) / 1000:.0f} km"
        return s + ".", strength or hold or "N/A"
    if k == "objective_threatened":
        r = p.get("radius_m")
        s = (f"REDFOR maneuver units within {float(r) / 1000:.0f} km of {c.n(p['objective'])}" if r
             else f"REDFOR maneuver units threaten {c.n(p['objective'])}")
        return s + ".", hold or "N/A"
    if k == "objective_lost":
        return f"{c.n(p['objective'])} reported held by REDFOR.", "N/A"
    if k == "isr_coverage_below":
        where = c.n(p["sector"]) if p.get("sector") else "the area of operations"
        return f"Blue ISR coverage of {where} falls below {_pct(p['threshold'])}.", hold or "N/A"
    if k == "blue_strength_below":
        units = p.get("units") or ([p["unit"]] if p.get("unit") else [])
        who = c.els(units) if units else "The Blue maneuver force"
        verb = "falls" if len(units) <= 1 else "fall"
        return f"{who} {verb} below {_pct(p['threshold'])} of starting strength.", hold or "N/A"
    if k == "red_strength_below":
        return f"REDFOR maneuver strength is assessed below {_pct(p['threshold'])}.", hold or "N/A"
    if k == "comms_degraded":
        return (f"Fewer than {_pct(p['threshold'])} of Blue nodes are connected to the command network "
                "(jamming, cyber or node losses).", hold or "N/A")
    if k == "c2_node_lost":
        return f"{c.n(p['node'])} is destroyed or cyber-denied (no reports from it).", "N/A"
    if k == "time_elapsed":
        return f"H+{float(p['t_h']):g} h is reached.", "N/A"
    return k.replace("_", " ") + ".", "N/A"


def action_text(a: Any, c: _Ctx) -> str:
    k, p = a.kind, a.params
    els = c.els(p.get("elements"))
    if k == "commit_reserve":
        mission = str(p.get("mission", "defend"))
        verb = {"counterattack": "counterattack toward", "strike": "strike toward"}.get(mission, "move to and defend")
        return f"{els} {verb} {c.n(p.get('to'))}."
    if k == "retask_isr":
        return f"{els} re-task to screen {c.n(p.get('area'))}."
    if k == "set_autonomy":
        lvl = str(p.get("level", ""))
        if lvl == AutonomyLevel.AUTONOMOUS.value:
            zones = [c.n(z) for z in (c.scenario.roe.autonomous_engagement_zones or [])]
            where = f" (lethal engagement only inside {' and '.join(zones)})" if zones else ""
            s = f"{els} switch to autonomous engagement within ROE{where}"
        else:
            s = f"{els} switch to {lvl.replace('_', ' ')}"
        if p.get("lost_link"):
            s += f"; on lost link they {str(p['lost_link']).replace('_', ' ')}"
        return s + "."
    if k == "shift_fires":
        return f"{els} shift fires to {c.n(p.get('area'))}."
    if k == "reposition":
        return f"{els} reposition to {c.n(p.get('to'))}."
    if k == "withdraw":
        return f"{els} withdraw to {c.n(p.get('to'))}."
    if k == "activate_obstacle":
        who = f"{els} emplace" if els else "Engineers emplace"
        return f"{who} the obstacle belt at {c.n(p.get('site'))}."
    if k == "relocate_c2":
        to = p.get("to")
        if to in c.places.c2:
            return f"Command passes from {c.n(p.get('node'))} to {c.n(to)}."
        return f"{c.n(p.get('node'))} displaces to {c.n(to)}."
    if k == "emcon":
        on = p.get("enabled", p.get("on", True))
        return f"{els} {'go to' if on else 'lift'} emissions control (EMCON)."
    return "No action."


def rule_text(rule: dict[str, Any], c: _Ctx) -> str:
    parts = []
    for k, v in rule.items():
        if k == "red_axis":
            parts.append(f"the REDFOR main effort is on the {c.n(v)}")
        elif k == "red_axis_in":
            parts.append("the REDFOR main effort is on the " + " or the ".join(c.n(x) for x in v))
        elif k == "comms_connected_above":
            parts.append(f"more than {_pct(v)} of Blue nodes are still connected")
        elif k == "comms_connected_below":
            parts.append(f"fewer than {_pct(v)} of Blue nodes are connected")
        elif k == "blue_strength_below":
            parts.append(f"{c.els(rule.get('units')) or 'Blue strength'} is below {_pct(v)}")
        elif k == "blue_strength_above":
            parts.append(f"{c.els(rule.get('units')) or 'Blue strength'} is above {_pct(v)}")
        elif k == "red_strength_below":
            parts.append(f"REDFOR strength is below {_pct(v)}")
        elif k == "isr_coverage_below":
            parts.append(f"ISR coverage of {c.n(rule.get('sector')) if rule.get('sector') else 'the AO'} is below {_pct(v)}")
        elif k == "c2_node_lost":
            parts.append(f"{c.n(v)} is lost")
        elif k == "time_after_h":
            parts.append(f"it is after H+{v} h")
        elif k == "time_before_h":
            parts.append(f"it is before H+{v} h")
        elif k == "any":
            parts.append("(" + " or ".join(rule_text(r, c) for r in v) + ")")
        elif k == "not":
            parts.append("not (" + rule_text(v, c) + ")")
    return " and ".join(parts)


def _default(dp: Any) -> Any:
    return next(o for o in dp.options if o.id == dp.default_option)


def _acting(opt: Any) -> list[str]:
    out: list[str] = []
    for a in opt.actions:
        for e in a.params.get("elements", []) or []:
            if e not in out:
                out.append(e)
    return out


def who_decides(dp: Any, c: _Ctx) -> str:
    a = dp.authority.lower()
    if "autonom" in a or "automatic" in a:
        return "Autonomy"
    if "delegated" in a:
        acting = [e for e in _acting(_default(dp)) if e in c.units and not c.units[e].is_c2]
        if acting and all(c.units[e].autonomy == AutonomyLevel.AUTONOMOUS.value for e in acting):
            return "Autonomy"
        return "Human on the loop"
    return "Human"


def _authority_clean(dp: Any) -> str:
    a = dp.authority
    return a if not BANNED.search(a) else "the decision authority"


def fallback_text(dp: Any, who: str, c: _Ctx) -> str:
    d = _default(dp)
    acts = " ".join(action_text(x, c) for x in d.actions) or "no action"
    mode_pre = "autonom" in dp.authority.lower() or "delegated" in dp.authority.lower()
    if mode_pre:
        s = ("Pre-delegated: the systems execute even if the CP is unreachable; "
             "the commander can veto or reverse it when comms return.")
    else:
        s = (f"If {_authority_clean(dp)} is cut off (CP lost or out of comms), subordinates execute the "
             f"default on their own after {_mins(2 * dp.decision_time_s)}: {acts}")
    lost = []
    for eid in _acting(d):
        e = c.elements.get(eid)
        u = c.units.get(eid)
        if e is None or u is None or u.kind == "crewed":
            continue
        ll = e.lost_link
        if ll is None:
            continue
        txt = {"hold": "holds in place, sensors on, weapons tight", "return_to_base": "returns to base",
               "continue_last_order": "continues its last order",
               "autonomous_engage_within_roe": "keeps engaging autonomously within ROE"}.get(ll.value, ll.value)
        lost.append(f"{u.name}: {txt}")
    if lost:
        s += " On lost link: " + "; ".join(lost) + "."
    return s


def _travel(eid: str, to: Any, c: _Ctx) -> str | None:
    u = c.units.get(eid)
    if u is None or u.xy is None:
        return None
    dest = c.places.xy(to)
    p = c.catalog.get(u.platform_id)
    if dest is None or p is None or not p.speed_road_kph:
        return None
    d_km = math.dist(u.xy, dest) / 1000.0
    if d_km < 0.5:
        return None
    mins = d_km / float(p.speed_road_kph) * 60.0
    return (f"{u.name}: about {max(1, round(mins)):.0f} min to reach {c.n(to)} "
            f"({d_km:.0f} km straight line at {p.speed_road_kph:.0f} km/h, catalog).")


def _limits(eid: str, c: _Ctx) -> str | None:
    u = c.units.get(eid)
    p = c.catalog.get(u.platform_id) if u else None
    if u is None or p is None:
        return None
    weapons = [w for w in p.weapons if w.ammo]
    loiter = [w for w in weapons if getattr(w.kind, "value", str(w.kind)) == "loitering"]
    if loiter:
        return (f"{u.name}: magazine of {u.quantity} one-shot munitions, "
                f"{loiter[0].range_m / 1000:.0f} km reach.")
    if p.endurance_h and p.turnaround_h:
        return f"{u.name}: {p.endurance_h:g} h per sortie, {p.turnaround_h:g} h turnaround."
    if weapons and getattr(weapons[0].kind, "value", "") in ("indirect", "sam", "c_uas_kinetic", "air_to_ground"):
        w = weapons[0]
        return f"{u.name}: {w.ammo:g} rounds per launcher before resupply."
    return None


def rules_text(dp: Any, who: str, c: _Ctx, required_kind: str | None) -> str:
    parts: list[str] = []
    pre = "autonom" in dp.authority.lower() or "delegated" in dp.authority.lower()
    if pre:
        parts.append(f"Executes about {_mins(dp.decision_time_s * c.machine_scale)} after the trigger "
                     f"(pre-delegated, machine speed; {_mins(dp.decision_time_s)} if a human decides).")
    else:
        parts.append(f"Decision time {_mins(dp.decision_time_s)}, then orders travel over the network.")
    d = _default(dp)
    for a in d.actions:
        if a.kind in ("commit_reserve", "withdraw", "reposition"):
            for eid in a.params.get("elements", []) or []:
                t = _travel(eid, a.params.get("to"), c)
                if t:
                    parts.append(t)
                    break
        if a.kind == "set_autonomy":
            roe = c.scenario.roe
            parts.append("ROE: PID required" if roe.require_pid_for_lethal else "ROE applies")
            parts[-1] += "; no indirect fire into urban areas." if not roe.urban_indirect_fire_allowed else "."
    seen_pf: set[str] = set()
    lim = []
    for e in _acting(d):
        u = c.units.get(e)
        if u is None or u.platform_id in seen_pf:
            continue
        x = _limits(e, c)
        if x:
            seen_pf.add(u.platform_id)
            lim.append(x)
    parts.extend(lim[:2])
    if required_kind == "reserve" or dp.once:
        parts.append("Once per mission.")
    else:
        parts.append("Re-arms 30 min after the condition clears.")
    parts.append(f"Simulator DP: {dp.id}.")
    return " ".join(parts)


def then_text(dp: Any, c: _Ctx) -> str:
    d = _default(dp)
    s = " ".join(action_text(a, c) for a in d.actions) or "No action."
    branches = []
    for o in dp.options:
        if o.id == d.id or not o.when:
            continue
        alt = " ".join(action_text(a, c) for a in o.actions) or "no action"
        branches.append(f"If {rule_text(o.when, c)}: {alt}")
    if branches:
        s += " Branches: " + " ".join(branches)
    return s


def _row_element(dp: Any, c: _Ctx) -> str:
    d = _default(dp)
    kinds = {a.kind for a in d.actions}
    if kinds and kinds <= {"set_autonomy", "relocate_c2", "emcon"} or kinds & {"relocate_c2", "set_autonomy"}:
        return HQ_GROUP
    gs = [c.group_of(e) for e in _acting(d)]
    gs = [g for g in gs if g]
    if not gs:
        return HQ_GROUP
    counts = Counter(gs)
    best = max(counts.values())
    key = next(g for g in gs if counts[g] == best)
    return GROUPS[key][0]


def _pl_point(c: _Ctx, pl_id: str, route_id: str | None) -> tuple[float, float]:
    """Where a route crosses a (horizontal-ish) phase line; falls back to the line's midpoint."""
    pl = c.places.pl.get(pl_id)
    if pl is None:
        return (35000.0, 15000.0)
    from shapely.geometry import LineString

    line = LineString(pl.points)
    r = c.places.routes.get(route_id or "")
    if r is not None:
        inter = line.intersection(LineString(r.points))
        if not inter.is_empty:
            pt = inter if inter.geom_type == "Point" else list(getattr(inter, "geoms", [inter]))[0]
            return (float(pt.x), float(pt.y))
    m = line.interpolate(0.5, normalized=True)
    return (float(m.x), float(m.y))


def marker_and_arrows(dp: Any, c: _Ctx) -> tuple[tuple[float, float], list]:
    d = _default(dp)
    arrows: list = []
    marker: tuple[float, float] | None = None
    for a in d.actions:
        p = a.params
        if a.kind in ("commit_reserve", "withdraw", "reposition"):
            dest = c.places.xy(p.get("to"))
            for eid in p.get("elements", []) or []:
                u = c.units.get(eid)
                if u and u.xy and dest and math.dist(u.xy, dest) > 1500:
                    arrows.append((u.xy, dest, u.group))
            if marker is None:
                if a.kind == "withdraw":
                    u0 = c.units.get((p.get("elements") or [""])[0])
                    marker = u0.xy if u0 and u0.xy else dest
                else:
                    marker = dest
        elif a.kind == "activate_obstacle" and marker is None:
            marker = c.places.xy(p.get("site"))
        elif a.kind == "relocate_c2" and marker is None:
            marker = c.places.xy(p.get("node"))
        elif a.kind in ("retask_isr", "shift_fires") and marker is None:
            marker = c.places.xy(p.get("area"))
        elif a.kind == "set_autonomy" and marker is None:
            zones = c.scenario.roe.autonomous_engagement_zones or []
            marker = c.places.xy(zones[0]) if zones else None
    if marker is None:
        t = dp.trigger
        if t.kind == "phase_line_crossed":
            marker = _pl_point(c, t.params["phase_line"], t.params.get("axis") or c.main_axis)
        elif t.kind in ("enemy_in_sector", "isr_coverage_below") and t.params.get("sector"):
            marker = c.places.xy(t.params["sector"])
        elif t.kind in ("objective_threatened", "objective_lost"):
            marker = c.places.xy(t.params.get("objective"))
        elif t.kind == "c2_node_lost":
            marker = c.places.xy(t.params.get("node"))
    return marker or (35000.0, 15000.0), arrows


def _dp_row(dp: Any, c: _Ctx, dp_no: int, name: str, required: bool, required_kind: str | None) -> DSMRow:
    if_, and_ = trigger_if_and(dp.trigger, c)
    who = who_decides(dp, c)
    marker, arrows = marker_and_arrows(dp, c)
    return DSMRow(dp_no=dp_no, element=_row_element(dp, c), name=name, if_=if_, and_=and_, then=then_text(dp, c),
                  who=who, fallback=fallback_text(dp, who, c), rules=rules_text(dp, who, c, required_kind),
                  required=required, proposed=False, sim_dp=dp.id, marker_xy=marker, arrows=arrows)


def _short_dp_name(dp: Any, c: _Ctx) -> str:
    """Decision-point title from the default option's action kinds (never the design's free text)."""
    d = _default(dp)
    kinds = [a.kind for a in d.actions]
    t = dp.trigger.kind
    if "commit_reserve" in kinds:
        first = (_acting(d) or [""])[0]
        u = c.units.get(first)
        p = c.catalog.get(u.platform_id) if u else None
        if p is not None and getattr(p.domain, "value", "") == "air":
            return "Commit the aviation reserve"
        return "Commit the reserve"
    if "withdraw" in kinds:
        return "Withdraw"
    if "activate_obstacle" in kinds:
        return "Activate the obstacle belt"
    if "set_autonomy" in kinds:
        return "Release autonomous engagement"
    if "retask_isr" in kinds:
        return "Retask ISR to restore coverage"
    if "shift_fires" in kinds:
        return "Shift fires to the main effort"
    if "relocate_c2" in kinds and t == "c2_node_lost":
        return "Transfer command to the alternate CP"
    if "relocate_c2" in kinds or "emcon" in kinds:
        return "Displace the CP / go EMCON"
    if "reposition" in kinds:
        return "Reposition forces"
    return dp.name if not BANNED.search(dp.name) else dp.id


def _withdraw_label(dp: Any, c: _Ctx) -> str:
    d = _default(dp)
    groups = {c.group_of(e) for e in _acting(d)}
    if groups == {"isr"}:
        return "Withdraw (forward screen)"
    if groups and groups <= {"maneuver", "reserve"}:
        return "Withdraw (main defense)"
    return "Withdraw"


# ---- proposed (synthesised) rows -------------------------------------------------------


def _bp_list(c: _Ctx, group: str, limit: int = 4) -> list[tuple[str, str]]:
    out = []
    for g in c.groups:
        if g.key != group:
            continue
        for u in g.units:
            if u.position_id:
                out.append((u.name.split(" - ")[0], c.places.short(u.position_id)))
    return out[:limit]


def _proposed_phase2(c: _Ctx, dp_no: int) -> DSMRow:
    pl = sorted(c.scenario.phase_lines, key=lambda p: p.order)[0]
    defenders = _bp_list(c, "maneuver")
    strike = [u for g in c.groups if g.key == "strike" for u in g.units][:3]
    then = []
    if defenders:
        then.append("Main defense: " + "; ".join(f"{n} defends from {bp}" for n, bp in defenders) + ".")
    if strike:
        zones = [c.n(z) for z in (c.scenario.roe.autonomous_engagement_zones or [])]
        then.append(f"{c.els([u.id for u in strike])} engage REDFOR "
                    f"{'in ' + zones[0] if zones else 'on the avenues of approach'}.")
    then.append("The forward screen keeps reporting and hands the fight to the battle positions.")
    marker = _pl_point(c, pl.id, c.main_axis)
    return DSMRow(
        dp_no=dp_no, element=HQ_GROUP, name="Commence Phase 2 (main defense)",
        if_=f"Blue sensors report REDFOR maneuver units crossing {pl.name}.",
        and_=f"ISR identifies the REDFOR main-effort axis (expected: the {c.n(c.main_axis)}).",
        then=" ".join(then), who="Human",
        fallback="If the TF CP cannot be reached, companies fight from their battle positions on their own "
                 "(standing order); uncrewed systems follow their lost-link rules.",
        rules=f"{PROPOSED_NOTE} Not a simulator decision point: in the simulator units occupy their positions "
              "from the start and engage on contact. Once per mission.",
        required=True, proposed=True, sim_dp=None, marker_xy=marker)


def _proposed_phase3(c: _Ctx, dp_no: int, reserve_dest: Any) -> DSMRow:
    pls = sorted(c.scenario.phase_lines, key=lambda p: p.order)
    pl = pls[min(2, len(pls) - 1)]
    res = [u for g in c.groups if g.key == "reserve" for u in g.units]
    then = []
    if res:
        dest = c.n(reserve_dest) if reserve_dest else "the penetration"
        then.append(f"{c.els([u.id for u in res])} counterattack toward {dest} if not yet committed.")
    then.append("Main-defense units consolidate on their battle positions; the uncrewed screen re-establishes "
                f"forward toward {pls[0].name}; strike elements engage withdrawing REDFOR.")
    return DSMRow(
        dp_no=dp_no, element=HQ_GROUP, name="Commence Phase 3 (counterattack and consolidate)",
        if_=f"The REDFOR main effort has stopped advancing short of {pl.name}.",
        and_="REDFOR is assessed at or below its break-point strength (losses about 30%).",
        then=" ".join(then), who="Human",
        fallback="If comms are lost, units consolidate on their current positions and hold.",
        rules=f"{PROPOSED_NOTE} Not a simulator decision point. Break-point as model assumption A-RED-01 "
              "(notional). Once per mission.",
        required=False, proposed=True, sim_dp=None,
        marker_xy=c.places.xy(reserve_dest) if reserve_dest else _pl_point(c, pl.id, c.main_axis))


def _proposed_phase1(c: _Ctx, dp_no: int) -> DSMRow:
    isr = [u for g in c.groups if g.key == "isr" for u in g.units][:3]
    return DSMRow(
        dp_no=dp_no, element=GROUPS["isr"][0], name="Commence Phase 1 (screen and shape)",
        if_="Blue ISR detects REDFOR maneuver units leaving their assembly areas (H-hour).",
        and_="N/A",
        then=(f"{c.els([u.id for u in isr])} screen forward of {sorted(c.scenario.phase_lines, key=lambda p: p.order)[0].name}; "
              "strike elements engage high-value targets in depth; engineers prepare the obstacle belts."),
        who="Human", fallback="If comms are lost, the screen keeps reporting on its last orders.",
        rules=f"{PROPOSED_NOTE} Not a simulator decision point (the simulator starts in Phase 1). Once per mission.",
        required=False, proposed=True, sim_dp=None,
        marker_xy=c.places.xy("OP_S") or _pl_point(c, c.scenario.phase_lines[0].id, c.main_axis))


def _proposed_reserve(c: _Ctx, dp_no: int) -> DSMRow:
    res = [u for g in c.groups if g.key == "reserve" for u in g.units]
    pls = sorted(c.scenario.phase_lines, key=lambda p: p.order)
    pl = pls[min(1, len(pls) - 1)]
    who = c.els([u.id for u in res]) if res else "The designated reserve (none in this design: team must designate one)"
    return DSMRow(
        dp_no=dp_no, element=GROUPS["reserve"][0], name="Commit the reserve",
        if_=f"REDFOR has advanced past {pl.name}.", and_="REDFOR is still at least 80% strength.",
        then=f"{who} counterattack(s) toward the penetration on the {c.n(c.main_axis)}.", who="Human",
        fallback="If comms are lost, the reserve holds its position.",
        rules=f"{PROPOSED_NOTE} Once per mission.", required=True, proposed=True, sim_dp=None,
        marker_xy=_pl_point(c, pl.id, c.main_axis))


def _proposed_withdraw(c: _Ctx, dp_no: int) -> DSMRow:
    pls = sorted(c.scenario.phase_lines, key=lambda p: p.order)
    last = pls[-1]
    defenders = [u for g in c.groups if g.key == "maneuver" for u in g.units][:3]
    return DSMRow(
        dp_no=dp_no, element=GROUPS["maneuver"][0], name="Withdraw (main defense)",
        if_="Forward battle positions fall below 50% strength.",
        and_=f"REDFOR maneuver units are within 3 km of {last.name}.",
        then=f"{c.els([u.id for u in defenders]) or 'Forward units'} withdraw behind {last.name} under cover of fires and obstacles.",
        who="Human", fallback="If the route is blocked, units defend in place.",
        rules=f"{PROPOSED_NOTE} Once per mission.", required=True, proposed=True, sim_dp=None,
        marker_xy=_pl_point(c, last.id, c.main_axis))


def _units_of(c: _Ctx, key: str) -> list[SubUnit]:
    return [u for g in c.groups if g.key == key for u in g.units]


def _pad_row(c: _Ctx, dp_no: int, element_key: str, name: str, if_: str, and_: str, then: str, who: str,
             fallback: str, marker: tuple[float, float] | None) -> DSMRow:
    return DSMRow(dp_no=dp_no, element=GROUPS[element_key][0] if element_key != "hq" else HQ_GROUP, name=name,
                  if_=if_, and_=and_, then=then, who=who, fallback=fallback,
                  rules=f"{PROPOSED_NOTE} Not a simulator decision point in this design. Once per mission.",
                  required=False, proposed=True, sim_dp=None,
                  marker_xy=marker or _pl_point(c, c.scenario.phase_lines[0].id, c.main_axis))


def _pad_isr(c: _Ctx, n: int) -> DSMRow | None:
    isr = [u for u in _units_of(c, "isr") if u.kind != "crewed"][:3]
    if not isr:
        return None
    zone = (c.scenario.roe.autonomous_engagement_zones or [None])[0]
    return _pad_row(c, n, "isr", "Retask ISR to restore coverage",
                    f"Blue ISR coverage of {c.n(zone) if zone else 'the main avenue'} falls below 30%.",
                    "The condition has lasted at least 5 min.",
                    f"{c.els([u.id for u in isr])} re-task to screen {c.n(zone) if zone else 'the main avenue'}.",
                    "Human", "If comms are lost, ISR systems follow their lost-link rules.", c.places.xy(zone))


def _pad_autonomy(c: _Ctx, n: int) -> DSMRow | None:
    armed = [u for g in ("strike", "maneuver") for u in _units_of(c, g)
             if u.kind == "uncrewed" and c.catalog.get(u.platform_id) is not None and c.catalog[u.platform_id].weapons]
    if not armed:
        return None
    zones = [c.n(z) for z in (c.scenario.roe.autonomous_engagement_zones or [])]
    return _pad_row(c, n, "hq", "Release autonomous engagement",
                    "Fewer than 70% of Blue nodes are connected to the command network.",
                    "The condition has lasted at least 5 min.",
                    f"{c.els([u.id for u in armed[:3]])} switch to autonomous engagement within ROE"
                    + (f" (lethal engagement only inside {zones[0]})." if zones else "."),
                    "Human on the loop", "Pre-delegated: executes even if the CP is unreachable.",
                    c.places.xy((c.scenario.roe.autonomous_engagement_zones or [None])[0]))


def _pad_c2(c: _Ctx, n: int) -> DSMRow | None:
    cps = [u for u in _units_of(c, "hq") if u.is_c2]
    if len(cps) < 2:
        return None
    return _pad_row(c, n, "hq", "Transfer command to the alternate CP",
                    f"{cps[0].name} is destroyed or cyber-denied (no reports from it).", "N/A",
                    f"Command passes from {cps[0].name} to {cps[1].name}.", "Human",
                    "Automatic succession to the next surviving CP.", cps[0].xy)


def _pad_fires(c: _Ctx, n: int) -> DSMRow | None:
    fires = _units_of(c, "strike")[:3]
    if not fires:
        return None
    return _pad_row(c, n, "strike", "Shift fires to the main effort",
                    f"Blue sensors report REDFOR maneuver units crossing {c.n(c.scenario.phase_lines[0].id)}.",
                    f"The main-effort axis is identified (expected: the {c.n(c.main_axis)}).",
                    f"{c.els([u.id for u in fires])} shift fires to the {c.n(c.main_axis)}.", "Human",
                    "If comms are lost, fires continue on the last assigned area.", None)


def _pad_hold(c: _Ctx, n: int) -> DSMRow:
    pls = sorted(c.scenario.phase_lines, key=lambda p: p.order)
    return _pad_row(c, n, "hq", "Defend in place or reinforce the main effort",
                    f"REDFOR maneuver units are within 3 km of {pls[-1].name}.", "N/A",
                    "The commander chooses between holding current positions and moving uncommitted units "
                    f"toward the {c.n(c.main_axis)}.", "Human", "If comms are lost, units hold their positions.",
                    _pl_point(c, pls[-1].id, c.main_axis))


def _pad_withdraw_aux(c: _Ctx, n: int) -> DSMRow:
    return _pad_row(c, n, "isr", "Recover uncrewed systems for re-launch",
                    "Uncrewed systems report low endurance or are below 50% of their number.", "N/A",
                    "Surviving uncrewed systems return to their launch sites to recharge and re-launch.",
                    "Autonomy", "Systems follow their lost-link rules.", c.places.xy("LS_CAMP"))


_PADDING = [_pad_isr, _pad_autonomy, _pad_c2, _pad_fires, _pad_hold, _pad_withdraw_aux]


def build_rows(design: Any, c: _Ctx) -> list[DSMRow]:
    dps = list(design.decision_points)
    used: set[str] = set()

    def first(pred) -> Any:
        for dp in dps:
            if dp.id not in used and pred(dp):
                used.add(dp.id)
                return dp
        return None

    def kinds(dp: Any) -> set[str]:
        return {a.kind for a in _default(dp).actions}

    phase_dp = first(lambda dp: "phase" in dp.name.lower() and "commence" in dp.name.lower())
    reserve_dp = first(lambda dp: "commit_reserve" in kinds(dp)
                       and any(c.group_of(e) == "reserve" for e in _acting(_default(dp))))
    if reserve_dp is None:
        reserve_dp = first(lambda dp: "commit_reserve" in kinds(dp))
    withdraw_dp = first(lambda dp: "withdraw" in kinds(dp))

    rows: list[DSMRow] = []
    rows.append(_dp_row(phase_dp, c, 1, phase_dp.name, True, "phase") if phase_dp else _proposed_phase2(c, 1))
    rows.append(_dp_row(reserve_dp, c, 2, "Commit the reserve", True, "reserve") if reserve_dp
                else _proposed_reserve(c, 2))
    rows.append(_dp_row(withdraw_dp, c, 3, _withdraw_label(withdraw_dp, c), True, "withdraw") if withdraw_dp
                else _proposed_withdraw(c, 3))
    for dp in dps:
        if dp.id in used:
            continue
        used.add(dp.id)
        rows.append(_dp_row(dp, c, len(rows) + 1, _short_dp_name(dp, c), False, None))
    reserve_dest = None
    if reserve_dp is not None:
        for a in _default(reserve_dp).actions:
            if a.kind == "commit_reserve":
                reserve_dest = a.params.get("to")
                break
    if not phase_dp:
        rows.append(_proposed_phase3(c, len(rows) + 1, reserve_dest))
    if len(rows) < 8:
        rows.append(_proposed_phase1(c, len(rows) + 1))
    for make in _PADDING:
        if len(rows) >= 8:
            break
        r = make(c, len(rows) + 1)
        if r is not None and r.name not in {x.name for x in rows}:
            rows.append(r)
    rows = rows[:14]
    # disambiguate duplicate titles (e.g. two obstacle DPs)
    seen: Counter = Counter()
    for r in rows:
        seen[r.name] += 1
        if seen[r.name] > 1:
            r.name = f"{r.name} ({seen[r.name]})"
    for i, r in enumerate(rows, 1):
        r.dp_no = i
    return rows


# --------------------------------------------------------------------------------------
# Phases, summary, stats
# --------------------------------------------------------------------------------------


def build_phases(c: _Ctx, rows: list[DSMRow]) -> list[Phase]:
    pls = sorted(c.scenario.phase_lines, key=lambda p: p.order)
    dp_of = {r.name.split(" (")[0]: r.dp_no for r in rows}
    p2 = next((r.dp_no for r in rows if r.name.startswith("Commence Phase 2")), None)
    p3 = next((r.dp_no for r in rows if r.name.startswith("Commence Phase 3")), None)
    isr = [g for g in c.groups if g.key == "isr"]
    strike = [g for g in c.groups if g.key == "strike"]
    isr_txt = f"{isr[0].platforms} ISR systems" if isr else "The screen"
    strike_txt = f"{strike[0].platforms} strike systems" if strike else "fires"
    man = [g for g in c.groups if g.key == "maneuver"]
    bps = sorted({c.places.short(u.position_id) for u in (man[0].units if man else []) if u.position_id})
    res = [g for g in c.groups if g.key == "reserve"]
    res_txt = c.els([u.id for u in res[0].units]) if res else "The reserve"
    return [
        Phase(1, "Screen and shape", "From H-hour", short="H-hour", summary=
              f"{isr_txt} screen forward of {pls[0].name}; {strike_txt} attrit REDFOR in depth in "
              f"{SECTOR_SHORT.get('EA_EAST', 'the engagement area')}; obstacle belts ready."),
        Phase(2, "Main defense", f"On contact at {pls[0].name}" + (f" (DP {p2})" if p2 else ""),
              f"Crewed and uncrewed units hold {', '.join(bps[:5]) if bps else 'their battle positions'}; "
              f"obstacles close the main-effort axis" + (f" (DP {dp_of['Activate the obstacle belt']})"
                                                         if "Activate the obstacle belt" in dp_of else "") + ".",
              short=f"Contact at {pls[0].name.split(' (')[0]}" + (f" (DP {p2})" if p2 else "")),
        Phase(3, "Counterattack and consolidate",
              "When REDFOR stalls" + (f" (DP {p3})" if p3 else ""),
              f"{res_txt} counterattack(s) on order (DP 2); the force consolidates on its battle positions "
              f"and keeps REDFOR short of {pls[-1].name}.",
              short="REDFOR stalls" + (f" (DP {p3})" if p3 else "")),
    ]


def build_stats(design: Any, catalog: dict[str, Any], groups: list[ElementGroup], rows: list[DSMRow],
                scenario: Any) -> dict[str, Any]:
    units = [u for g in groups for u in g.units]
    plat = sum(u.quantity for u in units if not u.is_c2)
    by_kind = Counter()
    for u in units:
        if not u.is_c2:
            by_kind[u.kind] += u.quantity
    crew = sum(u.crew for u in units)
    cost = 0.0
    for e in design.elements:
        cost += float(catalog[e.platform].unit_cost_usd) * int(e.quantity)
    for n in design.c2_nodes:
        if n.platform and n.platform in catalog:
            cost += float(catalog[n.platform].unit_cost_usd)
    bc = scenario.blue_constraints
    cap = float((bc.get("budget_cap_usd") if isinstance(bc, dict) else getattr(bc, "budget_cap_usd", 0)) or 0)
    who = Counter(r.who for r in rows)
    return {"elements": len(design.elements), "c2_nodes": len(design.c2_nodes), "platforms": plat,
            "crewed": by_kind["crewed"], "uncrewed": by_kind["uncrewed"], "autonomous": by_kind["autonomous"],
            "personnel": crew, "cost_usd": cost, "budget_cap_usd": cap, "decisions": len(rows),
            "who": {k: who.get(k, 0) for k in WHO_CHOICES}, "proposed": sum(r.proposed for r in rows)}


def one_line(c: _Ctx, groups: list[ElementGroup], stats: dict[str, Any]) -> str:
    man = next((g for g in groups if g.key == "maneuver"), None)
    res = next((g for g in groups if g.key == "reserve"), None)
    n_unc = stats["uncrewed"] + stats["autonomous"]
    bps = sorted({c.places.short(u.position_id) for u in (man.units if man else []) if u.position_id})
    s = (f"Area defense of Camp Oland: {n_unc} uncrewed systems and munitions attrit REDFOR in depth; "
         f"crewed and uncrewed units hold {len(bps)} positions on the {c.n(c.main_axis)} and toward Oland Airport (K1)")
    if res:
        names = ", ".join(u.name.split(" - ")[0] for u in res.units)
        s += f"; the reserve ({names}) counterattacks on order"
    return s + "."


def design_title(design: Any) -> str:
    t = design.name.split(" — ")[0].split(" - official")[0].strip()
    return t if not BANNED.search(t) else design.id.replace("_", " ").title()


# --------------------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------------------


def build_submission(design_id: str, scenario_id: str = "oland_official", team: str = "TeamName",
                     date: _dt.date | None = None) -> SubmissionModel:
    """Build the submission model for ``design_id`` on ``scenario_id`` (default: the official scenario)."""
    from sim.core.catalog import get_catalog, get_design, get_scenario

    scenario = get_scenario(scenario_id)
    design = get_design(design_id, scenario_id)
    catalog = get_catalog()
    places = Places(scenario, design)
    groups, hq_nodes, cleaned = build_groups(design, catalog, places)
    places.cleaned = cleaned
    c = _Ctx(design, scenario, catalog, places, groups)
    rows = build_rows(design, c)
    stats = build_stats(design, catalog, groups, rows, scenario)
    phases = build_phases(c, rows)
    return SubmissionModel(
        design_id=design.id, design_title=design_title(design), scenario_id=scenario.id,
        scenario_name=scenario.name, team=team, date=date or _dt.date.today(), one_line=one_line(c, groups, stats),
        groups=groups, rows=rows, phases=phases, hq_nodes=hq_nodes, stats=stats, scenario=scenario, design=design)
