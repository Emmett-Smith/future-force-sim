"""Adaptive worst-case Red per design (PROMPT §5.5): evolutionary search over RedCOA parameters
minimising the Blue Cycle 2 score. Writes results/adaptive/<design>.json. Usage:
    python scripts/adaptive_red.py --designs baseline_balanced,legacy_heavy --budget 24 --seeds 4
"""

from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _score(args):
    design_id, coa_dict, seed, params = args
    from sim.analytics.scoring import score_run
    from sim.core.contracts import RunSpec
    from sim.core.engine import run
    base_id = coa_dict["id"] if coa_dict.get("_base") is None else coa_dict["_base"]
    overrides = {k: v for k, v in coa_dict.items() if k not in ("id", "name", "description", "_base")}
    r = run(RunSpec(design_id=design_id, coa_id=base_id, seed=seed, coa_overrides=overrides, param_overrides=params, keep_events=False))
    return score_run(r).total


def _reach(sid: str):
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    from scenario_sweep import REACH

    return REACH if sid == "oland_official" else None


def _sweep_starts(design: str, n: int, standard):
    """The design's worst sweep scenarios as starting plans (their swarm and jammer settings are not part of a plan)."""
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    from scenario_sweep import draw

    s = json.loads((ROOT / "results" / "summary" / "scenario_sweep_v2" / "summary.json").read_text())
    plans = draw(s["scenarios"], s["lhs_seed"])
    return [type(standard).model_validate({**standard.model_dump(), **plans[i]["coa"], "id": f"sweep-{i:04d}", "name": f"Sweep scenario {i}"})
            for i in s["designs"][design]["worst_scenarios"][:n]]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--designs", default="baseline_balanced,legacy_heavy,autonomy_max,sensor_strike_mesh")
    ap.add_argument("--budget", type=int, default=24)
    ap.add_argument("--seeds", type=int, default=4)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    ap.add_argument("--out", default=None, help="sub-directory of results/ (default: adaptive or adaptive_<scenario>)")
    ap.add_argument("--from-sweep", type=int, default=0,
                    help="also start from the design's N worst plans in the scenario sweep (results/summary/scenario_sweep_v2)")
    ap.add_argument("--params", type=json.loads, default={}, help="JSON model parameters for every battle")
    ap.add_argument("--confirm", type=int, default=0,
                    help="re-fight the worst plan and the standard plan on this many fresh seeds (the search picks lucky seeds)")
    a = ap.parse_args()
    from sim.core.schemas import load_coas, load_scenario
    from sim.red.adaptive import search_worst_coa
    scen = load_scenario()
    coas = load_coas(scen)
    from sim.core.scenario_select import default_scenario_id

    sid = default_scenario_id()
    out_dir = ROOT / "results" / (a.out if a.out else "adaptive" if sid == "oland_notional" else f"adaptive_{sid.removeprefix('oland_')}")
    out_dir.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        for d in a.designs.split(","):
            t0 = time.time()
            calls = [0]

            def evaluate(coa, d=d, calls=calls):
                calls[0] += 1
                cd = coa.model_dump(mode="json")
                cd["_base"] = coa.id if coa.id in coas else scen.standard_coa
                vals = list(ex.map(_score, [(d, cd, 9000 + i, a.params) for i in range(a.seeds)]))
                return sum(vals) / len(vals)

            std = evaluate(coas[scen.standard_coa])
            base = [c for c in coas.values() if not c.excursion]
            if a.from_sweep:
                base += _sweep_starts(d, a.from_sweep, coas[scen.standard_coa])
            res = search_worst_coa(evaluate, base, budget=a.budget, seed=a.seed, reach=_reach(sid))
            worst = res.coa.model_dump(mode="json")
            rec = {"design": d, "standard_coa": scen.standard_coa, "standard_score": std,
                   "worst_score": res.score, "worst_coa": worst, "evaluations": calls[0],
                   "seeds_per_eval": a.seeds, "wall_s": round(time.time() - t0, 1),
                   "history": [getattr(h, "__dict__", h) if not isinstance(h, (int, float, str, list, dict, tuple)) else h
                               for h in (res.history or [])][:200]}
            if a.confirm:
                cd = {**worst, "_base": scen.standard_coa}
                sd = {**coas[scen.standard_coa].model_dump(mode="json"), "_base": scen.standard_coa}
                for key, plan in (("confirmed_worst", cd), ("confirmed_standard", sd)):
                    v = list(ex.map(_score, [(d, plan, 90000 + i, a.params) for i in range(a.confirm)]))
                    rec[key] = {"seeds": a.confirm, "mean": round(sum(v) / len(v), 2), "lowest": round(min(v), 2)}
                print(d, "fresh seeds:", rec["confirmed_worst"], rec["confirmed_standard"], flush=True)
            (out_dir / f"{d}.json").write_text(json.dumps(rec, indent=2, default=str))
            print(f"{d}: standard {std:.1f} -> adaptive worst {res.score:.1f} "
                  f"(main axis {worst.get('main_axis')}, h_hour {worst.get('h_hour_h')}) in {rec['wall_s']}s", flush=True)


if __name__ == "__main__":
    main()
