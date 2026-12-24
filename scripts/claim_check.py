"""Re-fights the battles behind the drafts' headline claims with the two model errors corrected (D-055).

Same plans, seeds and designs as ``results/summary/final_layered_v1/battles.csv``, so each row pairs with a published one.
The 100 random plans are not repeated here: the final test (``scripts/scenario_sweep.py``, seed 2412) replaces them.

    FF_SCENARIO=official python scripts/claim_check.py --workers 3        # about 570 battles; continues if interrupted
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

FIX = {"esm_silent_factor": 0.0, "red_support_own_company": 1.0}
HOLD = {"owa_costly_hold_km": 5.0}
OLD = "opt_official_v4_01"
NAMES = {"layered_v1 without armed robots": "layered_v1+no_robots",
         "layered_v1 with 8 infantry squads instead of armed robots": "layered_v1+robots_to_inf", "layered_v1 without swarms": "layered_v1+no_swarm"}


def specs() -> list:
    from scenario_sweep import draw

    from sim.analytics.montecarlo import resolve_coas, resolve_variants
    from sim.core.contracts import RunSpec

    std = "official_standard"

    def mk(tag: str, d: str, coa: str, seed: int, extra: dict, variant: str = "baseline", plan: dict | None = None) -> RunSpec:
        return RunSpec(design_id=d, coa_id=coa, variant=variant, seed=seed, param_overrides={**FIX, **extra},
                       coa_overrides=plan or {}, keep_events=False, tag=f"claim:{tag}")

    out = [mk("night_combined_attack", d, "official_night_combined", 11000 + s, h, "combined_threat")
           for s in range(50) for d, h in (("layered_v1", HOLD), (OLD, {}))]
    out += [mk("harsher_assumptions", d, std, 11000 + s, h, "calibrated_all") for s in range(25) for d, h in (("layered_v1", HOLD), (OLD, {}))]
    out += [mk("official_plans_x_7_variants", d, c, s, {}, v) for d in ("layered_v1", OLD) for c in resolve_coas("all")
            for v in resolve_variants("all") for s in (7100, 7101, 7102)]
    out += [mk(f"attack_hour_h{h:02d}", "layered_v1", std, 11200 + s, HOLD, plan={"h_hour_h": float(h)}) for h in (2, 26) for s in range(10)]
    for i, f in enumerate(draw(40, 505)):
        out += [mk("without_new_systems_sweep", d, std, 12000 + i, {**f["params"], **HOLD}, plan=f["coa"]) for d in ("layered_v1", *NAMES.values())]
    out += [mk("without_new_systems_night", d, "official_night_combined", 12100 + s, HOLD, "combined_threat")
            for s in range(15) for d in ("layered_v1", *NAMES.values())]
    return out


def report(study: str) -> None:
    import pandas as pd

    from sim.analytics import results_db

    n = results_db.load_runs(study).drop_duplicates("run_id")
    n["test"], n["model"] = n["tag"].str.split(":").str[1], "corrected"
    n = n.rename(columns={"total": "score", "win": "won", "blue_personnel_cas": "blue_casualties"})
    for o in ("camp", "port", "airport", "crossings"):
        n[f"held_{o}"] = n[f"objfinal__OBJ_{o.upper()}"] == "blue"
    o = pd.read_csv(ROOT / "results" / "summary" / "final_layered_v1" / "battles.csv")
    o["model"], o["design_id"] = "published", o["design_id"].replace(NAMES)
    o = o[~((o.design_id == OLD) & (o.missile_hold_km > 0)) & (o.test != "random_red_plans")]
    d = pd.concat([o, n[[c for c in o.columns if c in n]]])
    d["won"] = d["won"].astype(bool)
    g = d.groupby(["test", "design_id", "model"])
    t = pd.DataFrame({"battles": g.size(), "score": g.score.mean(), "worst_10pct": g.score.apply(lambda s: s.nsmallest(max(1, len(s) // 10)).mean()),
                      "lowest": g.score.min(), "lost": (~d["won"]).groupby([d.test, d.design_id, d.model]).sum(),
                      "casualties": g.blue_casualties.mean(), "most_casualties": g.blue_casualties.max(),
                      **{f"held_{k}": g[f"held_{k}"].mean() for k in ("camp", "port", "airport", "crossings")}}).round(2)
    out = ROOT / "results" / "summary" / "gap_study" / "claim_check.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    t.to_csv(out)
    print(t.to_string())


def main() -> int:
    from sim.analytics import montecarlo as mc

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--study", default="claim_check")
    ap.add_argument("--report-only", action="store_true")
    a = ap.parse_args()
    if not a.report_only:
        rep = mc.execute(specs(), study=a.study, workers=a.workers, flush_every=10)
        print(f"ran {rep.n_done}, resumed {rep.n_skipped}, failed {rep.n_failed}, {rep.wall_s:.0f} s")
        if rep.errors:
            print(rep.errors[0]["error"], file=sys.stderr)
            return 1
    report(a.study)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
