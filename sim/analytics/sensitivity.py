"""Sensitivity analysis over the global model assumptions (``ModelParams.assumption_table()``).

OAT (one-at-a-time, "tornado")
    For every assumption parameter p: run the design with p at its LOW bound and at its HIGH bound
    (all other parameters at default), standard Red COA, baseline variant, the same seeds for every
    point (common random numbers). ``swing = mean score(high) - mean score(low)``; parameters are
    ranked by |swing|. Cheap (2 x n_params points) and easy to explain, but blind to interactions.

Sobol (variance-based, SALib)
    For the top-k parameters from OAT, sample the k-dimensional box with Saltelli/Sobol' sequences
    (``N x (k + 2)`` points, no second-order terms) and estimate first-order indices S1 (share of
    score variance explained by p alone) and total-order indices ST (including interactions).
    Parameter values are rounded to 3 decimals so every point maps to a unique ``RunSpec.key()``.

Runs go through the Monte Carlo runner (parallel + resumable) in the study ``sens_<design>``.
Results: ``results/sensitivity/<design>_<method>.json`` (``SensitivityResults``) + ``latest.json``.
``export.py`` merges the OAT swings / Sobol ST into the ASSUMPTIONS.md sensitivity column.

CLI (``make sensitivity``)::

    python -m sim.analytics.sensitivity --design baseline_balanced --method oat|sobol|both \
        [--runs 4] [--n-base 64] [--top-k 6] [--coas standard] [--workers K] [--fake]
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Sequence
from typing import Any

import numpy as np

from sim.analytics import montecarlo as mc
from sim.analytics import results_db
from sim.core.contracts import Fidelity, RunSpec

DEFAULT_TOP_K = 6


def sens_dir(root: Any = None):
    return results_db.results_root(root) / "sensitivity"


def _table(params: Sequence[str] | None) -> list[dict[str, Any]]:
    from sim.core.schemas import ModelParams

    rows = ModelParams.assumption_table()
    if params:
        want = set(params)
        unknown = want - {r["param"] for r in rows}
        if unknown:
            raise ValueError(f"not assumption parameters: {sorted(unknown)}")
        rows = [r for r in rows if r["param"] in want]
    return rows


def _specs(design_id: str, coas: list[str], seeds: list[int], overrides: dict[str, float], tag: str,
           fidelity: str, duration_h: float | None) -> list[RunSpec]:
    return [RunSpec(design_id=design_id, coa_id=c, variant="baseline", seed=s, fidelity=Fidelity(fidelity),
                    param_overrides=dict(overrides), tag=tag, keep_events=False, duration_h=duration_h)
            for c in coas for s in seeds]


def _mean_by_point(specs_by_point: list[list[RunSpec]], study: str, designs: dict[str, Any],
                   root: Any) -> list[float]:
    df = results_db.load_runs(study, root)
    if df.empty:
        return [float("nan")] * len(specs_by_point)
    tot = dict(zip(df["run_id"], df["total"]))
    h = {d: mc.design_hash(o) for d, o in designs.items()}
    out = []
    for specs in specs_by_point:
        vals = [tot.get(mc.run_id(s, h.get(s.design_id, "none"))) for s in specs]
        vals = [v for v in vals if v is not None]
        out.append(float(np.mean(vals)) if vals else float("nan"))
    return out


def _save(res: Any, root: Any) -> None:
    d = sens_dir(root)
    data = res.model_dump()
    results_db.save_json(d / f"{res.design_id}_{res.method}.json", data)
    results_db.save_json(d / "latest.json", data)


def run_oat(design_id: str, *, params: Sequence[str] | None = None, coas: Any = "standard", runs_per_point: int = 4,
            seed0: int = 5000, fidelity: str = "aggregate", duration_h: float | None = None,
            workers: int | None = None, run_fn: Any = None, designs: dict[str, Any] | None = None,
            on_progress: Any = None, cancel_event: Any = None, job_id: str = "", root: Any = None) -> Any:
    from sim.api.schema import SensitivityParam, SensitivityResults

    rows = _table(params)
    coa_ids = mc.resolve_coas(coas)
    seeds = [seed0 + i for i in range(max(1, runs_per_point))]
    designs = designs if designs is not None else mc.load_designs([design_id])
    base = _specs(design_id, coa_ids, seeds, {}, "sens:oat", fidelity, duration_h)
    points = [base]
    for r in rows:
        lo, hi = r["bounds"]
        points.append(_specs(design_id, coa_ids, seeds, {r["param"]: float(lo)}, "sens:oat", fidelity, duration_h))
        points.append(_specs(design_id, coa_ids, seeds, {r["param"]: float(hi)}, "sens:oat", fidelity, duration_h))
    study = f"sens_{design_id}"
    mc.execute([s for p in points for s in p], study=study, designs=designs, run_fn=run_fn, workers=workers,
               on_progress=on_progress, cancel_event=cancel_event, root=root)
    means = _mean_by_point(points, study, designs, root)
    out = []
    for i, r in enumerate(rows):
        lo, hi = r["bounds"]
        s_lo, s_hi = means[1 + 2 * i], means[2 + 2 * i]
        out.append(SensitivityParam(param=r["param"], assumption=r["assumption"], description=r["description"] or "",
                                    low=float(lo), high=float(hi), score_low=s_lo, score_high=s_hi,
                                    swing=float(s_hi - s_lo)))
    out.sort(key=lambda p: -abs(p.swing) if np.isfinite(p.swing) else 0.0)
    res = SensitivityResults(job_id=job_id or study, design_id=design_id, method="oat", baseline_score=means[0],
                             params=out)
    _save(res, root)
    return res


def top_k_from_oat(design_id: str, k: int, root: Any = None) -> list[str] | None:
    data = results_db.load_json(sens_dir(root) / f"{design_id}_oat.json")
    if not data:
        return None
    ps = sorted(data["params"], key=lambda p: -abs(p["swing"] or 0.0))
    return [p["param"] for p in ps[:k]]


def run_sobol(design_id: str, *, params: Sequence[str] | None = None, top_k: int = DEFAULT_TOP_K,
              coas: Any = "standard", n_base: int = 64, runs_per_point: int = 1, seed0: int = 6000,
              fidelity: str = "aggregate", duration_h: float | None = None, workers: int | None = None,
              run_fn: Any = None, designs: dict[str, Any] | None = None, on_progress: Any = None,
              cancel_event: Any = None, job_id: str = "", root: Any = None, oat_runs: int = 4) -> Any:
    from SALib.analyze import sobol as sobol_analyze
    from SALib.sample import sobol as sobol_sample

    from sim.api.schema import SensitivityParam, SensitivityResults

    designs = designs if designs is not None else mc.load_designs([design_id])
    if not params:
        params = top_k_from_oat(design_id, top_k, root)
        if params is None:
            run_oat(design_id, coas=coas, runs_per_point=oat_runs, fidelity=fidelity, duration_h=duration_h,
                    workers=workers, run_fn=run_fn, designs=designs, on_progress=on_progress,
                    cancel_event=cancel_event, root=root)
            params = top_k_from_oat(design_id, top_k, root) or []
    rows = _table(params)
    if len(rows) < 2:
        raise ValueError("Sobol needs at least 2 parameters")
    problem = {"num_vars": len(rows), "names": [r["param"] for r in rows],
               "bounds": [[float(r["bounds"][0]), float(r["bounds"][1])] for r in rows]}
    n = 1 << max(1, int(np.ceil(np.log2(max(2, n_base)))))  # Sobol' sequences want a power of 2
    X = sobol_sample.sample(problem, n, calc_second_order=False, seed=seed0)
    X = np.round(X, 3)
    coa_ids = mc.resolve_coas(coas)
    seeds = [seed0 + i for i in range(max(1, runs_per_point))]
    points = [_specs(design_id, coa_ids, seeds, dict(zip(problem["names"], map(float, x))), "sens:sobol",
                     fidelity, duration_h) for x in X]
    study = f"sens_{design_id}"
    mc.execute([s for p in points for s in p], study=study, designs=designs, run_fn=run_fn, workers=workers,
               on_progress=on_progress, cancel_event=cancel_event, root=root)
    Y = np.asarray(_mean_by_point(points, study, designs, root), dtype=float)
    if not np.all(np.isfinite(Y)):
        raise RuntimeError(f"Sobol: {int((~np.isfinite(Y)).sum())} sample points have no result (cancelled?)")
    Si = sobol_analyze.analyze(problem, Y, calc_second_order=False, seed=seed0, print_to_console=False)
    out = []
    for j, r in enumerate(rows):
        q_lo, q_hi = np.quantile(X[:, j], [0.2, 0.8])
        s_lo = float(Y[X[:, j] <= q_lo].mean())
        s_hi = float(Y[X[:, j] >= q_hi].mean())
        out.append(SensitivityParam(param=r["param"], assumption=r["assumption"], description=r["description"] or "",
                                    low=float(r["bounds"][0]), high=float(r["bounds"][1]), score_low=s_lo,
                                    score_high=s_hi, swing=s_hi - s_lo, S1=float(Si["S1"][j]), ST=float(Si["ST"][j])))
    out.sort(key=lambda p: -(p.ST or 0.0))
    res = SensitivityResults(job_id=job_id or study, design_id=design_id, method="sobol",
                             baseline_score=float(Y.mean()), params=out)
    _save(res, root)
    return res


def run_sensitivity(design_id: str, *, method: str = "oat", params: Sequence[str] | None = None,
                    coas: Any = "standard", n_base: int = 64, runs_per_point: int = 2, **kw: Any) -> Any:
    """Entry point used by the job API (``SensitivityRequest``)."""
    if method == "sobol":
        return run_sobol(design_id, params=params, coas=coas, n_base=n_base, runs_per_point=runs_per_point, **kw)
    return run_oat(design_id, params=params, coas=coas, runs_per_point=runs_per_point, **kw)


def format_results(res: Any, limit: int = 15) -> str:
    lines = [f"{res.method.upper()} sensitivity  design={res.design_id}  baseline={res.baseline_score:.1f}",
             f"{'param':<28} {'id':<9} {'low':>8} {'high':>8} {'s_low':>6} {'s_high':>6} {'swing':>6} {'ST':>5}"]
    for p in res.params[:limit]:
        st = f"{p.ST:.2f}" if p.ST is not None else "  -"
        lines.append(f"{p.param:<28} {p.assumption:<9} {p.low:>8.3g} {p.high:>8.3g} {p.score_low:>6.1f} "
                     f"{p.score_high:>6.1f} {p.swing:>+6.1f} {st:>5}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m sim.analytics.sensitivity")
    ap.add_argument("--design", required=True)
    ap.add_argument("--method", default="oat", choices=["oat", "sobol", "both"])
    ap.add_argument("--runs", type=int, default=4, help="seeds per point (OAT); Sobol uses --sobol-runs")
    ap.add_argument("--sobol-runs", type=int, default=1)
    ap.add_argument("--n-base", type=int, default=64)
    ap.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    ap.add_argument("--coas", default="standard")
    ap.add_argument("--fidelity", default="aggregate", choices=["aggregate", "entity"])
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--fake", action="store_true", help="synthetic fake engine (smoke test only)")
    a = ap.parse_args(argv)
    run_fn = "sim.analytics.fakes:fake_run" if a.fake else None
    t0 = time.perf_counter()
    common = dict(coas=a.coas, fidelity=a.fidelity, workers=a.workers, run_fn=run_fn)
    if a.method in ("oat", "both"):
        print(format_results(run_oat(a.design, runs_per_point=a.runs, **common)))
    if a.method in ("sobol", "both"):
        print(format_results(run_sobol(a.design, top_k=a.top_k, n_base=a.n_base, runs_per_point=a.sobol_runs,
                                       oat_runs=a.runs, **common)))
    print(f"wall {time.perf_counter() - t0:.1f}s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
