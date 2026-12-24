"""Runs every case of the team's 24 December gap list on a design (D-055) and writes one table.

    FF_SCENARIO=official python scripts/gap_study.py --seeds 8 --workers 3 [--groups fix,close,time] [--part 0/10]
    FF_SCENARIO=official python scripts/gap_study.py --report-only

Each case is fought on three Red plans (the package plan, the airport plan and the combined night attack) with the same
seeds, twice: ``published`` = the model as every study up to 23 December used it, ``corrected`` = with the two model
errors found on 24 December fixed (variant ``model_corrections``). These seeds (from 24000) were never used for tuning.
Writes ``results/summary/<study>/cases.csv``: means, and the paired difference from the group's reference case with a
95% interval.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PLANS = ("official_standard", "official_se1_main", "official_night_combined")
MODELS: dict[str, dict[str, Any]] = {"published": {}, "corrected": {"esm_silent_factor": 0.0, "red_support_own_company": 1.0}}
SWARM = {"owa_swarm_size": 30.0, "owa_interval_h": 0.5}
BLACKOUT = {"lr_jam_intensity": 1.0, "jam_comms_effect": 0.9}
RED_LOUD, RED_QUIET = {"cyber_intensity": 1.0}, {"cyber_intensity": 0.0}
CYBER = {"cyber_order_delay_min": 15.0, "cyber_port_cut": 0.5}


def cases(d: str) -> list[dict[str, Any]]:
    """name, group, reference case, design, params, force scale, plan overrides."""
    rows: list[tuple] = [
        ("base", "fix", None, d, {}),
        ("hold_fire", "fix", "base", d, {"owa_costly_hold_km": 5.0}),
        ("esm_radio_traffic", "fix", "base", d, {"esm_silent_factor": 0.1}),
        # 1 autonomous fire near towns, 2 autonomy when jammed, 4 swarm packages
        ("town_cutout", "fix", "base", d, {"autonomy_town_buffer_m": 500.0}),
        ("swarm_fwd", "fix", "base", f"{d}+swarm_fwd", {}),
        ("swarm_fwd_town_cutout", "fix", "swarm_fwd", f"{d}+swarm_fwd", {"autonomy_town_buffer_m": 500.0}),
        ("no_swarm", "fix", "base", f"{d}+no_swarm", {}),
        ("lm_fwd", "fix", "base", f"{d}+lm_fwd", {}),
        ("jam_moderate", "fix", "base", d, {"lr_jam_intensity": 0.8}),
        ("jam_strong", "fix", "base", d, {"lr_jam_intensity": 1.0, "jam_comms_effect": 0.75}),
        ("jam_strong_tighten", "fix", "jam_strong", f"{d}+tighten", {"lr_jam_intensity": 1.0, "jam_comms_effect": 0.75}),
        ("jam_blackout", "fix", "base", d, BLACKOUT),
        ("jam_blackout_tighten", "fix", "jam_blackout", f"{d}+tighten", BLACKOUT),
        # 5 damage to port, fuel and power
        ("surge", "close", "base", d, SWARM),
        ("surge_damage", "close", "surge", d, {**SWARM, "owa_damage_per_hit": 0.1}),
        ("surge_damage_no_interceptors", "close", "surge_damage", d, {**SWARM, "owa_damage_per_hit": 0.1, "excursion_interceptor_loss_frac": 1.0}),
        ("surge_no_damage_no_interceptors", "close", "surge", d, {**SWARM, "excursion_interceptor_loss_frac": 1.0}),
        # 6 loss of a key capability at H-hour
        ("lose_command_post", "close", "base", d, {"excursion_blue_cp_loss_h": "H"}),
        ("lose_relays", "close", "base", d, {"excursion_relay_loss_frac": 1.0}),
        ("lose_satellites", "close", "base", d, {"excursion_space_loss": True}),
        ("lose_interceptors", "close", "base", d, {"excursion_interceptor_loss_frac": 1.0}),
        ("lose_half_attack_drones", "close", "base", d, {"excursion_strike_loss_frac": 0.5}),
        ("lose_half_sensors", "close", "base", d, {"excursion_isr_loss_frac": 0.5}),
        # 7 smaller and larger force
        ("scale_75", "close", "base", d, {}, 0.75),
        ("scale_125", "close", "base", d, {}, 1.25),
        # 8 special-forces raids
        ("raids", "close", "base", d, {"sof_teams": 4.0}),
        ("security", "close", "base", f"{d}+security", {}),
        ("raids_security", "close", "raids", f"{d}+security", {"sof_teams": 4.0}),
        # 10 breaking point
        *[(f"red_x{m:g}", "close", "base", d, {"red_strength_mult": m}) for m in (1.25, 1.5, 2.0, 2.5, 3.0)],
        # 12 civilians and misidentification, 13 support company
        ("civilians", "close", "base", d, {"civ_present": 0.3}),
        ("civilians_all_stay", "close", "base", d, {"civ_present": 1.0}),
        ("civilians_strict", "close", "civilians", d, {"civ_present": 0.3, "civ_pid_quality": 0.7}),
        ("support_company", "close", "base", f"{d}+support_co", {}),
        # add if time allows
        ("red_hq_survives", "time", "base", d, {"excursion_red_hq_loss_h": 999.0, "red_hq_loss_delay_min": 60.0}),
        ("red_hq_lost_at_attack", "time", "red_hq_survives", d, {"excursion_red_hq_loss_h": "H", "red_hq_loss_delay_min": 60.0}),
        ("cyber_none", "time", None, d, {}, 1.0, RED_QUIET),
        ("cyber_max_old_model", "time", "cyber_none", d, {"cyber_success_prob": 0.5}, 1.0, RED_LOUD),
        ("cyber_max_real", "time", "cyber_none", d, {"cyber_success_prob": 0.5, **CYBER}, 1.0, RED_LOUD),
        *[(f"air_denied_{int(100 * f)}", "time", "base", d, {"blue_flight_denial": f}) for f in (0.15, 0.3, 0.6)],
        ("red_jets_stopped_50", "time", "base", d, {"red_jet_denial": 0.5}),
        ("decoys", "time", "base", f"{d}+decoys", {}),
        ("surge_lasers", "time", "surge", f"{d}+lasers", SWARM),
        ("underwater_attack", "time", "base", d, {"uuv_port_damage": 0.25, "uuv_mine_intensity": 0.5}),
        ("radio_silence", "time", "base", d, {"red_radio_silence": 1.0}),
    ]
    keys = ("case", "group", "ref", "design", "params", "scale", "coa")
    return [dict(zip(keys, (*r, None, None)[:7], strict=True)) for r in rows]


def specs(d: str, seeds: list[int], groups: set[str]) -> list[Any]:
    from sim.core.catalog import get_coas, get_scenario
    from sim.core.contracts import RunSpec

    coas = get_coas(get_scenario())
    out = []
    for c in cases(d):
        if c["group"] not in groups:
            continue
        for plan in PLANS:
            h = float(coas[plan].h_hour_h)
            # the night plan is meant to be fought with swarms and jammers (variant combined_threat), except where a case sets its own swarm
            variant = "combined_threat" if plan == "official_night_combined" else "baseline"
            for model, fix in MODELS.items():
                p = {k: (h if v == "H" else v) for k, v in {**fix, **c["params"]}.items()}
                p["task_measures"] = True
                out += [RunSpec(design_id=c["design"], coa_id=plan, variant=variant, seed=s, param_overrides=p,
                                coa_overrides=dict(c["coa"] or {}), force_scale=float(c["scale"] or 1.0), keep_events=False,
                                tag=f"gap:{model}:{c['case']}") for s in seeds]
    return out


COLS = {"total": "score", "win": "won", "blue_personnel_cas": "casualties", "red_penetration_frac": "red_advance",
        "port_throughput_frac": "port_throughput", "comms_uptime_frac": "network_up", "blue_force_cost_usd": "force_cost_usd",
        "crit_mission_accomplishment": "mission", "crit_resilience": "resilience"}
EXTRA = ("roe.autonomous_shots", "roe.autonomous_shots_in_town", "roe.no_veto_shots", "roe.built_up_engagements", "roe.ground_engagements",
         "owa.launched", "owa.hits", "owa.interceptor_cost_usd", "owa.shots_sam", "owa.shots_interceptor", "sof.tasks_port", "sof.tasks_airport",
         "sof.teams_alive", "civil.incidents", "civil.id_errors", "civil.area_fire", "civil.expected_incidents", "civil.harm_index", "civil.infrastructure_damage_frac",
         "air.lm_launched_blue", "air.red_jet_strikes_stopped", "cyber.order_delay_h", "cyber.port_attack_h", "uuv.reached_port")


def report(study: str, d: str) -> Any:
    import numpy as np
    import pandas as pd

    from sim.analytics import results_db

    df = results_db.load_runs(study)
    df = df[df["tag"].str.startswith("gap:")].copy()
    df[["_", "model", "case"]] = df["tag"].str.split(":", expand=True)
    df = df.drop_duplicates("run_id")
    held = [c for c in df.columns if c.startswith("objfinal__")]
    launch = [c for c in df.columns if c.startswith(("extra__el.launched", "extra__el.kills"))]
    kt = [c for c in df.columns if c.startswith("extra__kt")]
    for c in ("total", "blue_personnel_cas"):
        df[c] = df[c].astype(float)
    idx = ["coa_id", "seed"]
    rows, tasks, elements = [], [], []
    for model in MODELS:
        for c in cases(d):
            g = df[(df.model == model) & (df.case == c["case"])]
            if g.empty:
                continue
            r: dict[str, Any] = {"model": model, "case": c["case"], "group": c["group"], "battles": len(g)}
            r.update({v: g[k].astype(float).mean() for k, v in COLS.items() if k in g})
            r["lowest_score"], r["most_casualties"] = g["total"].min(), g["blue_personnel_cas"].max()
            r["people"] = g["blue_personnel_exposed"].mean() if "blue_personnel_exposed" in g else np.nan
            r.update({f"held_{h.split('OBJ_')[1].lower()}": (g[h] == "blue").mean() for h in held})
            r.update({k: g[f"extra__{k}"].astype(float).fillna(0.0).mean() for k in EXTRA if f"extra__{k}" in g})
            if c["ref"]:
                ref = df[(df.model == model) & (df.case == c["ref"])].set_index(idx)
                x = g.set_index(idx)
                r["compared_with"] = c["ref"]
                for col, name in (("total", "score"), ("blue_personnel_cas", "casualties")):
                    dif = (x[col] - ref[col]).dropna()
                    r[f"d_{name}"], r[f"d_{name}_ci95"] = dif.mean(), 1.96 * dif.std(ddof=1) / np.sqrt(max(1, len(dif)))
            rows.append(r)
            tasks.append({"model": model, "case": c["case"], **{k[7:]: g[k].astype(float).mean() for k in kt}})
            if c["case"] in ("base", "swarm_fwd", "lm_fwd", "surge"):
                for k in launch:
                    kind, el = k[7:].split(".", 2)[1:]
                    elements.append({"model": model, "case": c["case"], "element": el, "what": kind, "per_battle": g[k].astype(float).fillna(0.0).mean()})
    out = ROOT / "results" / "summary" / study
    out.mkdir(parents=True, exist_ok=True)
    t = pd.DataFrame(rows)
    t.round(4).to_csv(out / "cases.csv", index=False)
    pd.DataFrame(tasks).round(4).to_csv(out / "key_tasks.csv", index=False)
    e = pd.DataFrame(elements)
    if len(e):
        e.pivot_table(index=["model", "case", "element"], columns="what", values="per_battle").reset_index().round(3).to_csv(out / "elements.csv", index=False)
    show = ["model", "case", "battles", "score", "lowest_score", "won", "casualties", "most_casualties", "d_score", "d_score_ci95", "d_casualties", "d_casualties_ci95"]
    print(t[[c for c in show if c in t]].round(2).to_string(index=False))
    return t


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--design", default="layered_v1")
    ap.add_argument("--seeds", type=int, default=8)
    ap.add_argument("--seed0", type=int, default=24000)
    ap.add_argument("--groups", default="fix,close,time")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--study", default="gap_study")
    ap.add_argument("--part", default=None, help="i/n: every n-th battle starting at i, no report (GitHub study workflow)")
    ap.add_argument("--report-only", action="store_true")
    a = ap.parse_args(argv)
    from sim.analytics import montecarlo as mc
    from sim.core.scenario_select import default_scenario_id

    if default_scenario_id() != "oland_official":
        ap.error("set FF_SCENARIO=official")
    if not a.report_only:
        todo = specs(a.design, [a.seed0 + i for i in range(a.seeds)], set(a.groups.split(",")))
        if a.part:
            i, n = map(int, a.part.split("/"))
            todo = todo[i::n]
        rep = mc.execute(todo, study=a.study, workers=a.workers, flush_every=20)
        print(f"ran {rep.n_done}, resumed {rep.n_skipped}, failed {rep.n_failed}, {rep.wall_s:.0f} s")
        if rep.errors:
            print(rep.errors[0]["error"], file=sys.stderr)
            return 1
        if a.part:
            return 0
    report(a.study, a.design)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
