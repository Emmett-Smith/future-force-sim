"""Does the design still rank first if our inner score weights are wrong? (gap list, D-055; no new battles)

The six criterion weights are published and never change. The weights inside each criterion are ours. This draws them
at random, 2,000 times (each criterion's sub-metric weights uniform over everything that sums to 1), re-scores the stored
battles of a study and counts how often each design has the best average.

    FF_SCENARIO=official python scripts/score_weights.py --study final_test_published --study final_test_corrected
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def rank_under_random_weights(df: pd.DataFrame, n: int = 2000, seed: int = 1) -> pd.DataFrame:
    from sim.analytics.scoring import load_config
    from sim.core.contracts import CYCLE2_WEIGHTS

    cfg = load_config(profile="eval_framework_2026")
    means = df.groupby("design_id").mean(numeric_only=True)
    ours = np.zeros(len(means))
    tot = np.zeros((n, len(means)))
    rng = np.random.default_rng(seed)
    for crit, w in CYCLE2_WEIGHTS.items():
        subs = cfg["criteria"][crit]["submetrics"]
        x = means[[f"sub_{crit}__{s}" for s in subs]].to_numpy()  # design x sub-metric; the score is linear in both
        ours += 100 * w * x @ np.array([float(v) for v in subs.values()])
        tot += 100 * w * rng.dirichlet(np.ones(len(subs)), n) @ x.T
    best = np.argmax(tot, axis=1)
    top = np.sort(tot, axis=1)[:, -1]
    return pd.DataFrame({"design": means.index, "score_with_our_weights": ours.round(2), "ranked_first": [(best == i).mean() for i in range(len(means))],
                         "score_mean": tot.mean(0).round(2), "score_5th_percentile": np.percentile(tot, 5, axis=0).round(2),
                         "largest_gap_to_first": (top[:, None] - tot).max(0).round(2)}).sort_values("score_with_our_weights", ascending=False)


def main() -> int:
    from sim.analytics import results_db

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--study", action="append", required=True)
    ap.add_argument("--out", default="score_weights.csv")
    a = ap.parse_args()
    rows = []
    for s in a.study:
        t = rank_under_random_weights(results_db.load_runs(s).drop_duplicates("run_id"))
        print(s, "\n", t.to_string(index=False))
        rows.append(t.assign(study=s))
    pd.concat(rows).to_csv(ROOT / "results" / "summary" / a.out, index=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
