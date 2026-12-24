"""Scenario sweep: a few hundred mixed Red plans, spread evenly over everything that can vary.

Asked for in the team gap list (23 Dec 2026, D-053). Instead of hand-writing more enemy plans, a Latin
hypercube sample draws the start hour, main effort, attack style, reserve, feint, drones, cyber, sea effort,
jamming and enabler approval together. Each draw becomes overrides on the package's standard plan, so the
plans file is not touched. Every design meets the same scenarios with the same seeds.

    FF_SCENARIO=official python scripts/scenario_sweep.py --scenarios 200 --runs 3 --workers 3
    FF_SCENARIO=official python scripts/scenario_sweep.py --report-only

Writes ``results/summary/<study>/``: ``scenarios.csv`` (what was drawn), ``scores.csv`` (mean score per design and
scenario), ``factors.csv`` (which factors go with low scores) and ``summary.json``. Runs are saved as they finish;
the same command continues an interrupted sweep. Use another ``--lhs-seed`` for a fresh set to confirm a design
that was changed after looking at the first set.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DESIGNS = "hybrid_resilient,opt_official_v4_01,autonomy_max"
COMPANIES = {c: [f"R_{c}_{k}" for k in ("IFV", "TK", "PLOW")] for c in ("ME", "SE1", "SE2")}
MAIN = ["AA_SOUTH", "AA_NORTH", "AA_CENTRAL", "AA_SOUTHBANK"]
MAIN_OBJ = {"AA_SOUTH": "OBJ_PORT", "AA_NORTH": "OBJ_AIRPORT", "AA_CENTRAL": "OBJ_CROSSINGS", "AA_SOUTHBANK": "OBJ_CAMP"}
OBJS = ["OBJ_PORT", "OBJ_CAMP", "OBJ_AIRPORT", "OBJ_CROSSINGS"]
#: Routes each company can reach from its own assembly area without driving through Blue's defence. The main effort
#: starts in the far east and SE1 in the west (package pp.11-13), so sending ME to the airport would route it down E20
#: and through the city. The first version of this sweep did that (D-054).
REACH = {"R_ME": ["AA_SOUTH", "AA_SOUTHBANK"], "R_SE1": ["AA_NORTH", "AA_CENTRAL"],
         "R_SE2": ["AA_SOUTH", "AA_SOUTHBANK", "AA_NORTH", "AA_CENTRAL"]}
ENABLERS = {  # package pp.17-22
    "helicopters": ["R_E1_KA52"], "jets": ["R_E2_SU57", "R_E2_SU34"], "undersea_drones": ["R_E3_UUV"],
    "attack_boats": ["R_E4_ASV"], "long_artillery": ["R_E5_2S43", "R_E5_2S44"], "geran": ["R_E6_GERAN"]}
DIMS = ["start_h", "main", "second", "third_forward", "hasty", "prep_h", "speed", "reserve_rule", "reserve_delay_h",
        "reserve_other_route", "feint", "feint_offset_h", "drones", "cyber", "sea", "jam_intensity", "jammers",
        "swarm_size", "swarm_gap_h", "helo_delay_h", "red_fires", *[f"en_{k}" for k in ENABLERS],
        *[f"late_{k}" for k in ENABLERS]]


def _pick(u: float, opts: list[Any]) -> Any:
    return opts[min(len(opts) - 1, int(u * len(opts)))]


def _span(u: float, lo: float, hi: float) -> float:
    return round(lo + u * (hi - lo), 3)


def scenario_from_unit(u: dict[str, float]) -> dict[str, Any]:
    """One Latin hypercube row (values 0..1) -> readable factors plus ``coa`` and ``params`` overrides."""
    main = _pick(u["main"], MAIN)
    east = main in REACH["R_ME"]
    lead, other = ("ME", "SE1") if east else ("SE1", "ME")
    second = _pick(u["second"], REACH[f"R_{other}"])
    feint = u["feint"] < 0.25  # one plan in four
    se2 = "third_route" if u["third_forward"] < 0.25 else ("mass" if u["third_forward"] < 0.5 else "reserve")
    third = se2 != "reserve"  # half of the plans commit everything forward: a third route, or massed on the main one
    h = _span(u["start_h"], 2.0, 24.0)
    f: dict[str, Any] = {
        "start_h": h, "night_start": h < 7.6 or h > 15.25,  # sunrise 07:35, sunset 15:15 (18 Nov, MODEL_REFERENCE)
        "main": main, "second": second, "feint": feint, "se2": se2, "attack": "hasty" if u["hasty"] < 0.5 else "deliberate",
        "prep_h": _span(u["prep_h"], 0.0, 3.0), "speed": _span(u["speed"], 0.8, 1.25),
        "drones": _span(u["drones"], 0.0, 1.0), "cyber": _span(u["cyber"], 0.0, 1.0), "sea": _span(u["sea"], 0.0, 1.0),
        "jammers": _pick(u["jammers"], [0, 1, 2, 3]), "jam_intensity": _span(u["jam_intensity"], 0.0, 1.0),
        "swarm_size": 0 if u["swarm_size"] < 0.5 else int(round(_span(2 * u["swarm_size"] - 1, 20, 30))),
        "swarm": u["swarm_size"] >= 0.5, "swarm_gap_h": _span(u["swarm_gap_h"], 0.5, 3.0), "helo_delay_h": _span(u["helo_delay_h"], 0.0, 4.0),
        "red_fires": _span(u["red_fires"], 1.0, 1.3)}
    third_route = main if se2 == "mass" else next(r for r in ("AA_CENTRAL", "AA_NORTH") if r not in (main, second))
    groups = {lead: main, other: "feint" if feint else second, "SE2": third_route if third else "reserve"}
    split = {main: 0.4}
    if not feint:
        split[second] = 0.3
    if third:
        split[third_route] = round(split.get(third_route, 0.0) + 0.3, 3)
    rem = 1.0 - sum(split.values())  # reserve and feint share; companies are assigned whole, below
    if sum(split.values()) < 0.5:
        split[main] = 0.6
        rem = 0.4
    rule = _pick(u["reserve_rule"], ["follow_and_assume", "main_axis_success", "time"])
    delay = _span(u["reserve_delay_h"], 0.5, 6.0)
    f["reserve"] = "none" if third else rule
    f["reserve_delay_h"] = delay if rule == "time" and not third else None
    f["reserve_other_route"] = bool(u["reserve_other_route"] < 0.33 and not third)
    arrivals: dict[str, float | None] = {}
    for k, units in ENABLERS.items():
        x = u[f"en_{k}"]
        state = "refused" if x < 0.2 else ("late" if x < 0.4 else "on_time")
        f[f"en_{k}"] = state
        if state != "on_time":
            at = None if state == "refused" else round(h + _span(u[f"late_{k}"], 0.0, 6.0), 2)
            arrivals.update({unit: at for unit in units})
    f["enablers_missing"] = sum(f[f"en_{k}"] != "on_time" for k in ENABLERS)
    prio = [MAIN_OBJ[main], *[o for o in OBJS if o != MAIN_OBJ[main]]]
    f["coa"] = {
        "main_axis": main, "force_split": split, "reserve_fraction": 0.0 if third else round(min(0.4, max(0.0, rem)), 3),
        "assignments": {unit: groups[c] for c, units in COMPANIES.items() for unit in units},
        "commit_reserve_on": f"time:{h + delay:.2f}" if rule == "time" else rule,
        "reserve_route": second if f["reserve_other_route"] else None,
        "feint": {"route": second, "fraction": 0.3, "t_offset_h": _span(u["feint_offset_h"], -2.0, 0.0)} if feint else None,
        "h_hour_h": h, "attack_type": f["attack"], "prep_fires_h": f["prep_h"], "speed_mult": f["speed"],
        "ew_intensity": f["jam_intensity"], "uas_intensity": f["drones"], "cyber_intensity": f["cyber"],
        "maritime_intensity": f["sea"], "objective_priority": prio, "helo_delay_h": f["helo_delay_h"],
        "enabler_arrivals_h": arrivals}
    f["params"] = {"red_fires_mult": f["red_fires"]}
    if f["jammers"]:
        f["params"].update(red_ew_jammers=float(f["jammers"]), red_ew_hold=1.0)
    if f["swarm_size"]:
        f["params"].update(owa_swarm_size=float(f["swarm_size"]), owa_interval_h=f["swarm_gap_h"])
    else:
        f["swarm_gap_h"] = None
    return f


def draw(n: int, seed: int) -> list[dict[str, Any]]:
    from scipy.stats import qmc

    x = qmc.LatinHypercube(d=len(DIMS), seed=seed).random(n)
    return [scenario_from_unit(dict(zip(DIMS, map(float, row)))) for row in x]


def specs(designs: list[str], scen: list[dict[str, Any]], seeds: list[int], standard: str, lhs_seed: int,
          params: dict[str, Any] | None = None, design_params: dict[str, dict[str, Any]] | None = None) -> list[Any]:
    from sim.core.contracts import RunSpec

    return [RunSpec(design_id=d, coa_id=standard, seed=s, coa_overrides=f["coa"],
                    param_overrides={**f["params"], **(params or {}), **(design_params or {}).get(d, {})},
                    keep_events=False, tag=f"sweep:{lhs_seed}:{i:04d}")
            for i, f in enumerate(scen) for s in seeds for d in designs]


def _factor_table(scen: Any, score: Any) -> list[dict[str, Any]]:
    """Per factor: mean score at its worst setting against the rest, and how over-represented that setting is in the
    worst 10% of scenarios. Numeric factors are cut into thirds. A screening aid, not a causal estimate."""
    import numpy as np
    import pandas as pd

    worst = score <= score.quantile(0.1)
    rows = []
    for c in scen.columns:
        col = scen[c]
        if pd.api.types.is_numeric_dtype(col) and col.dtype != bool and col.nunique() > 5:
            cut = pd.qcut(col, 3, labels=False, duplicates="drop")
            lab = cut.map({k: f"{col[cut == k].min():g} to {col[cut == k].max():g}" for k in cut.dropna().unique()})
        else:
            lab = col.astype(str)
        for v in sorted(x for x in lab.dropna().unique() if x not in ("nan", "None")):
            m = (lab == v).to_numpy()
            if m.sum() < 10 or (~m).sum() < 10:
                continue
            a, b = score[m], score[~m]
            se = math.sqrt(a.var() / len(a) + b.var() / len(b))
            rows.append({"factor": c, "setting": v, "n": int(m.sum()), "mean": round(float(a.mean()), 2),
                         "diff_vs_rest": round(float(a.mean() - b.mean()), 2), "se": round(se, 2),
                         "share_of_worst": round(float(np.mean(m[worst.to_numpy()])), 2), "share_of_all": round(float(m.mean()), 2)})
    return sorted(rows, key=lambda r: r["diff_vs_rest"] / max(r["se"], 1e-9))


def report(study: str, scen: list[dict[str, Any]], lhs_seed: int) -> dict[str, Any]:
    import pandas as pd

    from sim.analytics import results_db

    df = results_db.load_runs(study)
    df = df[df["tag"].str.startswith(f"sweep:{lhs_seed}:")].copy()
    df["scenario"] = df["tag"].str.rsplit(":", n=1).str[1].astype(int)
    out = ROOT / "results" / "summary" / study
    out.mkdir(parents=True, exist_ok=True)
    fac = pd.DataFrame([{k: v for k, v in f.items() if k not in ("coa", "params")} for f in scen])
    fac.rename_axis("scenario").to_csv(out / "scenarios.csv")
    g = df.groupby(["scenario", "design_id"])
    score, win = g["total"].mean().unstack(), g["win"].mean().unstack()
    score.round(2).to_csv(out / "scores.csv")
    res: dict[str, Any] = {"study": study, "lhs_seed": lhs_seed, "scenarios": int(score.shape[0]), "runs": int(len(df)), "designs": {}}
    tables = []
    for d in score.columns:
        s = score[d].dropna()
        k = max(1, int(round(0.1 * len(s))))
        tail = s.nsmallest(k)
        res["designs"][d] = {
            "mean": round(float(s.mean()), 2), "worst_10pct_mean": round(float(tail.mean()), 2), "min": round(float(s.min()), 2),
            "share_won": round(float((win[d] > 0.5).mean()), 3), "p_win_runs": round(float(df[df.design_id == d]["win"].mean()), 3),
            "ranked_first": round(float((score.idxmax(axis=1) == d).mean()), 3), "worst_scenarios": [int(i) for i in tail.index]}
        t = _factor_table(fac.loc[s.index], s)
        tables += [{"design": d, **r} for r in t]
        res["designs"][d]["worst_factors"] = t[:6]
    pd.DataFrame(tables).to_csv(out / "factors.csv", index=False)
    (out / "summary.json").write_text(json.dumps(res, indent=2))
    for d, r in sorted(res["designs"].items(), key=lambda q: -q[1]["mean"]):
        print(f"{d:<24} mean {r['mean']:.1f}  worst 10% {r['worst_10pct_mean']:.1f}  min {r['min']:.1f}  scenarios won {r['share_won']:.0%}  first in {r['ranked_first']:.0%}")
        for t in r["worst_factors"]:
            print(f"    {t['factor']} = {t['setting']}: {t['diff_vs_rest']:+.1f} (se {t['se']}), {t['share_of_worst']:.0%} of worst vs {t['share_of_all']:.0%} of all")
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--designs", default=DESIGNS)
    ap.add_argument("--scenarios", type=int, default=200)
    ap.add_argument("--runs", type=int, default=3, help="seeds per design and scenario")
    ap.add_argument("--seed0", type=int, default=1000)
    ap.add_argument("--lhs-seed", type=int, default=53)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--study", default="scenario_sweep")
    ap.add_argument("--params", type=json.loads, default={}, help="JSON model parameters for every battle")
    ap.add_argument("--design-params", type=json.loads, default={},
                    help='JSON model parameters per design, for a standing order that is part of its concept: {"layered_v1": {"owa_costly_hold_km": 5}}')
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--part", default=None, help="i/n: run only every n-th scenario starting at i, without a report (GitHub study workflow)")
    a = ap.parse_args(argv)
    from sim.analytics import montecarlo as mc
    from sim.core.catalog import get_scenario
    from sim.core.scenario_select import default_scenario_id

    sid = default_scenario_id()
    if sid != "oland_official":
        ap.error("the sweep mixes the official package's companies and enablers: set FF_SCENARIO=official")
    scen = draw(a.scenarios, a.lhs_seed)
    if not a.report_only:
        todo = specs([d for d in a.designs.split(",") if d], scen, [a.seed0 + i for i in range(a.runs)],
                     get_scenario(sid).standard_coa, a.lhs_seed, a.params, a.design_params)
        if a.part:
            i, n = map(int, a.part.split("/"))
            todo = [t for t in todo if int(t.tag.rsplit(":", 1)[1]) % n == i]
        rep = mc.execute(todo, study=a.study, workers=a.workers, flush_every=1,
                         on_progress=lambda k, n: print(f"  progress {k}/{n}", flush=True))
        print(f"ran {rep.n_done}, resumed {rep.n_skipped}, failed {rep.n_failed}, {rep.wall_s:.0f} s")
        if rep.errors:
            print(rep.errors[0]["error"], file=sys.stderr)
        if a.part:
            return 1 if rep.errors else 0
    report(a.study, scen, a.lhs_seed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
