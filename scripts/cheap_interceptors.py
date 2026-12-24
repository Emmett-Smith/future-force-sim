"""What cheap interceptor drones would do against the Geran-2 swarms (D-053). Changes no saved design.

Three cases per design, standard Red plan, first 12 hours: as it is; the same force holding its costly missiles
until the drones are 5 km from their target; and its Coyote-class launchers swapped one for one for the low-cost
interceptor launcher, with the same firing rule. Writes ``results/summary/geran_swarms/cheap_interceptors.csv``.

``--split`` (gap list, 24 December) is for a design that already has the cheap launchers, such as ``layered_v1``: it
separates the two halves of the saving in four cases, Coyote-class or cheap launchers, with and without the hold-fire
rule, and writes ``cheap_interceptors_split.csv`` with the spread over seeds.

    FF_SCENARIO=official python scripts/cheap_interceptors.py --designs layered_v1 --split --runs 10 --workers 3

    FF_SCENARIO=official python scripts/cheap_interceptors.py --workers 3
"""

from __future__ import annotations

import argparse
import sys
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SID = "oland_official"
OLD, NEW = "blue_cuas_kinetic", "blue_cuas_interceptor_drone"


HOLD = ("cheap_first", "swap", "coyote_hold", "cheap_hold")
PARAMS: dict = {}


def one(a: tuple[str, str, str, int]) -> dict:
    des, variant, case, seed = a
    from sim.core.catalog import get_design
    from sim.core.contracts import RunSpec
    from sim.core.engine import Engine, build_world

    d, n = get_design(des, SID).model_copy(deep=True), 0
    if case.startswith("coyote"):  # a design that already has the cheap launchers: swap them back
        for e in d.elements:
            if e.platform == NEW:
                e.platform, n = OLD, n + e.quantity
    if case == "swap":
        for e in d.elements:
            if e.platform == OLD:
                e.platform, n = NEW, n + e.quantity
    over = {**PARAMS, **({"owa_costly_hold_km": 5.0} if case in HOLD else {})}
    w = build_world(RunSpec(design_id=des, coa_id="official_standard", variant=variant, seed=seed, scenario_id=SID,
                            param_overrides=over, keep_events=False), design=d)
    Engine(w).run_until(12 * 3600.0)
    x = {k[4:]: v for k, v in w.metrics.extra.items() if k.startswith("owa.")}
    return {"variant": variant, "design": des, "case": case, "launchers_swapped": n, "launched": x["launched"],
            "intercepted": x["intercepted"], "leakers": x["leakers"], "hits": x["hits"], "missiles": x["shots_sam"],
            "interceptors": x["shots_interceptor"], "cost_usd_m": x["interceptor_cost_usd"] / 1e6,
            "cost_ratio": x["interceptor_cost_usd"] / x["red_cost_usd"]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--designs", default="opt_official_v4_01,autonomy_max,sensor_strike_mesh,hybrid_resilient,baseline_balanced")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--split", action="store_true")
    a = ap.parse_args()
    import pandas as pd

    todo = ("coyote", "coyote_hold", "cheap", "cheap_hold") if a.split else ("as_is", "cheap_first", "swap")
    jobs = [(d, v, c, 1000 + s) for d in a.designs.split(",") for v in ("geran_swarm", "geran_surge")
            for c in todo for s in range(a.runs)]
    with Pool(a.workers) as p:
        g = pd.DataFrame(p.map(one, jobs, chunksize=1)).groupby(["variant", "design", "case"])
    m = g.mean(numeric_only=True)
    if a.split:
        m["leakers_max"], m["battles"] = g["leakers"].max(), g.size()
        m["cost_usd_m_sd"] = g["cost_usd_m"].std()
        m.round(3).to_csv(ROOT / "results" / "summary" / "geran_swarms" / "cheap_interceptors_split.csv")
        print(m.round(1).to_string())
        return 0
    out = ROOT / "results" / "summary" / "geran_swarms" / "cheap_interceptors.csv"
    m.round(3).to_csv(out)
    print(m.round(1).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
