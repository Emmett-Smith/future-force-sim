"""Budget cross-check (D-053): what each design's rounds cost on top of its platforms, and which budget and
personnel levels it fits. The cost of a design in the simulator counts platforms and command posts, not rounds.

    FF_SCENARIO=official python scripts/cost_check.py --designs hybrid_resilient,autonomy_max

Writes ``results/summary/cost_check.csv``. Rounds = one full load per platform x catalog cost per shot. Loitering
munitions are bought as platforms, so they are already in the platform cost.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

BUDGETS_B = (1.0, 1.5, 2.0)
PEOPLE = (1000, 1500, 2000)


def ammunition_usd(design, catalog) -> tuple[float, dict[str, float]]:
    """(total, by weapon) cost of one full ammunition load."""
    by: dict[str, float] = {}
    for e in design.elements:
        p = catalog[e.platform]
        for w in p.weapons:
            if math.isfinite(w.ammo or math.inf) and w.ammo and w.cost_per_shot_usd:
                by[w.id] = by.get(w.id, 0.0) + e.quantity * w.ammo * w.cost_per_shot_usd
    return sum(by.values()), by


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--designs", default="opt_official_v4_01,autonomy_max,sensor_strike_mesh,hybrid_resilient,baseline_balanced")
    a = ap.parse_args(argv)
    from sim.analytics.optimizer import design_cost_personnel
    from sim.core.catalog import get_catalog, get_design
    from sim.core.scenario_select import default_scenario_id

    cat, sid, rows = get_catalog(), default_scenario_id(), []
    for d in a.designs.split(","):
        des = get_design(d, sid)
        cost, people = design_cost_personnel(des, cat)
        ammo, by = ammunition_usd(des, cat)
        top = max(by, key=by.get) if by else ""
        rows.append({"design": d, "platforms_usd_m": round(cost / 1e6), "ammunition_usd_m": round(ammo / 1e6),
                     "total_usd_m": round((cost + ammo) / 1e6), "people": people, "largest_round_cost": top,
                     **{f"fits_{b:g}b": cost + ammo <= b * 1e9 for b in BUDGETS_B}, **{f"fits_{n}_people": people <= n for n in PEOPLE}})
    out = ROOT / "results" / "summary" / "cost_check.csv"
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
