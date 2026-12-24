"""Named what-if edits of a design (D-055): ``get_design("layered_v1+tighten+security")``.

An edit never touches the YAML file: it returns a changed copy whose id carries the edit names, so a what-if can be run
through the same tools as any design and can never be mistaken for the design itself.

=============  ==============================================================================================
tighten        A lost link means weapons tight. Every element in autonomous mode holds when cut off, and a decision
               point that would have released autonomy when the network degrades takes it back instead.
no_swarm       Without the autonomous swarm packages.
no_robots      Without the armed ground robots.
robots_to_inf  Eight infantry squads at the three obstacle sites instead of the armed ground robots (the drafts' comparison).
swarm_fwd      Swarm packages launch from BP Central 2 instead of the Camp (from the Camp almost no target is in reach).
lm_fwd         Small loitering munitions launch from BP Central 2 instead of the Camp (same reason).
coyote         Coyote-class interceptor launchers in place of the low-cost ones (one for one).
security       A security unit: four infantry squads at the Port and four more at the airport (72 people).
support_co     The support company the drafts describe: 190 people and 70 vehicles, about $35 million.
decoys         Three decoy sets (dummy vehicles and emitters) with the three obstacle sites' defenders.
lasers         Four 30 kW-class laser vehicles at the Port and the Camp.
=============  ==============================================================================================
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

AUTO, HOTL = "autonomous_within_constraints", "human_on_the_loop"


def _el(eid: str, name: str, platform: str, qty: int, mission: str, named: str, parent: str | None, **kw: Any) -> dict[str, Any]:
    return {"id": eid, "name": name, "platform": platform, "quantity": qty, "mission": mission,
            "position": {"named": named}, "parent": parent, "notes": "what-if edit, not in the design", **kw}


def _root(d: dict[str, Any]) -> str | None:
    return next((n["id"] for n in d["c2_nodes"] if n["kind"] == "main_cp"), None)


def _tighten(d: dict[str, Any]) -> None:
    for e in d["elements"]:
        if e["autonomy"] == AUTO:
            e["lost_link"] = "hold"
    for dp in d["decision_points"]:
        for o in dp["options"]:
            for a in o["actions"]:
                if a["kind"] == "set_autonomy" and a["params"].get("level") == AUTO:
                    a["params"].update(level=HOTL, lost_link="hold")
                    dp["name"], o["name"] = "Take back autonomous engagement when the network degrades", "Human on the loop, hold when cut off"


def _drop(platform: str) -> Callable[[dict[str, Any]], None]:
    def f(d: dict[str, Any]) -> None:
        gone = {e["id"] for e in d["elements"] if e["platform"] == platform}
        d["elements"] = [e for e in d["elements"] if e["id"] not in gone]
        for dp in d["decision_points"]:
            for o in dp["options"]:
                for a in o["actions"]:
                    if "elements" in a["params"]:
                        a["params"]["elements"] = [x for x in a["params"]["elements"] if x not in gone]
    return f


def _move(platform: str, named: str) -> Callable[[dict[str, Any]], None]:
    def f(d: dict[str, Any]) -> None:
        for e in d["elements"]:
            if e["platform"] == platform:
                e["position"] = {**e["position"], "named": named, "xy": None, "sector": None}
    return f


def _swap(old: str, new: str) -> Callable[[dict[str, Any]], None]:
    def f(d: dict[str, Any]) -> None:
        for e in d["elements"]:
            if e["platform"] == old:
                e["platform"] = new
    return f


def _add(*rows: tuple) -> Callable[[dict[str, Any]], None]:
    def f(d: dict[str, Any]) -> None:
        d["elements"] += [_el(*r, parent=_root(d)) for r in rows]
    return f


def _robots_to_infantry(d: dict[str, Any]) -> None:
    _drop("blue_ugv_armed_medium")(d)
    tac = next((n["id"] for n in d["c2_nodes"] if n["kind"] == "tac_cp"), _root(d))
    d["elements"] += [_el(f"X_INF_{i}", "Infantry at obstacle site", "blue_inf_squad", n, "defend", p, tac)
                      for i, (p, n) in enumerate((("OBS_N", 3), ("OBS_S", 2), ("OBS_C", 3)))]


EDITS: dict[str, Callable[[dict[str, Any]], None]] = {
    "tighten": _tighten,
    "no_swarm": _drop("blue_uas_swarm"),
    "no_robots": _drop("blue_ugv_armed_medium"),
    "robots_to_inf": _robots_to_infantry,
    "swarm_fwd": _move("blue_uas_swarm", "BP_C2"),
    "lm_fwd": _move("blue_lm_small", "BP_C2"),
    "coyote": _swap("blue_cuas_interceptor_drone", "blue_cuas_kinetic"),
    "security": _add(("X_SEC_PORT", "Security squads (Port)", "blue_inf_squad", 4, "defend", "AD_PORT"),
                     ("X_SEC_AIR", "Security squads (airport)", "blue_inf_squad", 4, "defend", "LS_AIRFIELD")),
    "support_co": _add(("X_SUP_CAMP", "Support company: launch and recovery sections", "blue_uxs_support_section", 30, "sustain", "LS_CAMP"),
                       ("X_SUP_AIR", "Support company: airfield sections", "blue_uxs_support_section", 20, "sustain", "LS_AIRFIELD"),
                       ("X_SUP_MAINT", "Support company: maintenance teams", "blue_uxs_maintenance_team", 20, "sustain", "SP_CAMP")),
    "decoys": _add(("X_DECOY_N", "Decoy set (E6)", "blue_decoy_set", 1, "defend", "OBS_N"),
                   ("X_DECOY_C", "Decoy set (Rte 45)", "blue_decoy_set", 1, "defend", "OBS_C"),
                   ("X_DECOY_S", "Decoy set (E20)", "blue_decoy_set", 1, "defend", "OBS_S")),
    "lasers": _add(("X_LASER_PORT", "Laser vehicles (Port)", "blue_cuas_laser", 2, "air_defense", "AD_PORT"),
                   ("X_LASER_CAMP", "Laser vehicles (Camp)", "blue_cuas_laser", 2, "air_defense", "AD_CAMP")),
}


def apply_edits(design: Any, names: list[str]) -> Any:
    unknown = [n for n in names if n not in EDITS]
    if unknown:
        raise KeyError(f"unknown design edits {unknown}; known: {sorted(EDITS)}")
    d = design.model_dump(mode="json")
    for n in names:
        EDITS[n](d)
    d["id"] = "+".join([design.id, *names])
    d["name"] = f"{design.name} (what-if: {', '.join(names)})"
    return type(design).model_validate(d)
