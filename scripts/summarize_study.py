"""Write the small, git-tracked summary tables for one or more Monte Carlo studies.

Reads ``results/mc/<study>/summary.json`` (written by ``sim.analytics.montecarlo``) plus the raw runs
(for loss/casualty means) and writes into ``results/summary/<out>/``:

* ``designs_summary.csv`` - one row per design: mean, CI, P(win), worst variant, robust flag,
  3-run-average distribution, cost, per-criterion means, mean losses.
* ``by_variant.csv`` / ``by_coa.csv`` - per design x model variant / Red COA.
* ``adaptive/<design>.json`` - copies of ``results/adaptive/<design>.json`` for the designs present.

Usage::

    python scripts/summarize_study.py --studies production_v2,production_v2_top --out v2
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sim.analytics import results_db  # noqa: E402
from sim.analytics.scoring import CYCLE2_WEIGHTS  # noqa: E402

CRIT = list(CYCLE2_WEIGHTS)
LOSS_COLS = ["blue_personnel_cas", "blue_crewed_platforms_lost", "blue_uncrewed_platforms_lost", "red_platforms_lost",
             "blue_c2_nodes_lost"]


def _loss_means(study: str) -> dict[str, dict[str, float]]:
    try:
        df = results_db.load_runs(study)
    except Exception:  # noqa: BLE001
        return {}
    if df is None or not len(df):
        return {}
    df = df[df["tag"] == ""] if "tag" in df else df
    out: dict[str, dict[str, float]] = {}
    for d, sub in df.groupby("design_id"):
        row = {}
        for c in LOSS_COLS:
            if c in sub:
                row[c] = round(float(sub[c].astype(float).mean()), 2)
        for c in sub.columns:  # metrics extras exported as columns (e.g. logistics/reliability counters)
            if c.startswith(("extra__logistics", "extra__reliab")):
                row[c] = round(float(sub[c].astype(float).mean()), 2)
        out[str(d)] = row
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--studies", required=True, help="comma list of MC study names")
    ap.add_argument("--out", required=True, help="sub-directory of results/summary/")
    a = ap.parse_args(argv)
    out = ROOT / "results" / "summary" / a.out
    out.mkdir(parents=True, exist_ok=True)
    designs, losses = [], {}
    for st in a.studies.split(","):
        js = results_db.load_json(results_db.study_dir(st) / "summary.json")
        if not js:
            print(f"!! no summary.json for study {st}")
            continue
        for d in js["designs"]:
            d["_study"] = st
            designs.append(d)
        losses.update(_loss_means(st))
    designs.sort(key=lambda d: -d["mean_total"])
    loss_keys = sorted({k for v in losses.values() for k in v})
    with open(out / "designs_summary.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["study", "design_id", "n", "mean_total", "ci95_lo", "ci95_hi", "std_total", "p_win", "worst_variant",
                    "worst_variant_mean", "robust", "three_run_avg_mean", "three_run_avg_std", "three_run_avg_p10",
                    "cost_usd", "converged", *CRIT, *loss_keys])
        for d in designs:
            w.writerow([d["_study"], d["design_id"], d["n"], round(d["mean_total"], 2), round(d["ci95"][0], 2),
                        round(d["ci95"][1], 2), round(d["std_total"], 2), round(d["p_win"], 3), d["worst_variant"],
                        round(d["worst_variant_mean"], 2), d["robust"], round(d["three_run_avg_mean"], 2),
                        round(d["three_run_avg_std"], 2), round(d["three_run_avg_p10"], 2), int(d["cost_usd"]),
                        d["converged"], *[round(d["criteria_mean"].get(k, 0.0), 2) for k in CRIT],
                        *[losses.get(d["design_id"], {}).get(k, "") for k in loss_keys]])
    for key, fname, col in (("by_variant", "by_variant.csv", "variant"), ("by_coa", "by_coa.csv", "coa_id")):
        with open(out / fname, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["design_id", col, "n", "mean_total", "std_total", "ci_lo", "ci_hi", "p_win", *CRIT])
            for d in designs:
                for g, r in sorted(d[key].items()):
                    w.writerow([d["design_id"], g, int(r["n"]), round(r["mean_total"], 2), round(r["std_total"], 2),
                                round(r["ci_lo"], 2), round(r["ci_hi"], 2), round(r["p_win"], 3),
                                *[round(r.get(k, 0.0), 2) for k in CRIT]])
    adir = out / "adaptive"
    for d in designs:
        src = ROOT / "results" / "adaptive" / f"{d['design_id']}.json"
        if src.exists():
            adir.mkdir(exist_ok=True)
            shutil.copy(src, adir / src.name)
    print(f"wrote {out} ({len(designs)} designs)")
    for d in designs:
        print(f"  {d['design_id']:<24} n={d['n']:<4} mean={d['mean_total']:.1f} p_win={d['p_win']:.2f} "
              f"worst={d['worst_variant']}({d['worst_variant_mean']:.1f}) p10={d['three_run_avg_p10']:.1f}")
    print(json.dumps({k: v for k, v in losses.items()}, indent=None)[:2000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
