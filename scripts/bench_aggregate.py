"""Aggregate-mode throughput benchmark (PROMPT §7 budget: >= 100 runs/min on an 8-core laptop).

Runs N aggregate runs per design on the scenario's standard Red COA through the same
worker path the production Monte Carlo uses (``sim.analytics.montecarlo._run_one``: engine
run + scoring, events dropped), then estimates parallel throughput with a process pool.

Usage::

    .venv/bin/python scripts/bench_aggregate.py                       # 5 seeds x 2 designs, serial + pool
    .venv/bin/python scripts/bench_aggregate.py --runs 8 --workers 4  # custom pool size
    .venv/bin/python scripts/bench_aggregate.py --no-parallel --profile 25   # cProfile top-25 (serial)

Prints mean wall and CPU time per run (serial, single process), mean total score per design, and
runs/min with ``--workers`` processes (default ``os.cpu_count()``).
"""

from __future__ import annotations

import argparse
import cProfile
import os
import pstats
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sim.analytics import montecarlo as mc  # noqa: E402
from sim.core.contracts import Fidelity, RunSpec  # noqa: E402

DEFAULT_DESIGNS = ("baseline_balanced", "autonomy_max")


def _specs(designs: list[str], runs: int, seed0: int) -> list[RunSpec]:
    coa = mc.resolve_coas("standard")[0]
    return [RunSpec(design_id=d, coa_id=coa, seed=seed0 + s, fidelity=Fidelity.AGGREGATE, keep_events=False)
            for d in designs for s in range(runs)]


def _check(row: dict) -> dict:
    if row.get("__error__"):
        raise RuntimeError(f"run failed: {row.get('error')}\n{row.get('traceback')}")
    return row


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--designs", default=",".join(DEFAULT_DESIGNS))
    ap.add_argument("--runs", type=int, default=5, help="seeds per design")
    ap.add_argument("--seed0", type=int, default=0)
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--no-parallel", action="store_true")
    ap.add_argument("--profile", type=int, default=0, help="print cProfile top-N (cumulative) of the serial pass")
    a = ap.parse_args(argv)

    designs = [d.strip() for d in a.designs.split(",") if d.strip()]
    loaded = mc.load_designs(designs)
    specs = _specs(designs, a.runs, a.seed0)
    mc._worker_init(None, loaded)
    _check(mc._run_one(specs[0]))  # warm caches/imports outside the timing

    prof = cProfile.Profile() if a.profile else None
    rows, walls, cpus = [], [], []
    for s in specs:
        t0, c0 = time.perf_counter(), time.process_time()
        if prof:
            prof.enable()
        rows.append(_check(mc._run_one(s)))
        if prof:
            prof.disable()
        walls.append(time.perf_counter() - t0)
        cpus.append(time.process_time() - c0)

    print(f"serial: {len(specs)} runs, mean {statistics.mean(walls):.3f} s/run "
          f"(min {min(walls):.3f}, max {max(walls):.3f}) => {60.0 / statistics.mean(walls):.1f} runs/min/core; "
          f"CPU {statistics.mean(cpus):.3f} s/run (robust to other load on the machine)")
    for d in designs:
        tot = [r["total"] for r in rows if r["design_id"] == d]
        w = [w for r, w in zip(rows, walls, strict=True) if r["design_id"] == d]
        print(f"  {d:22s} mean total {statistics.mean(tot):7.3f}  totals {[round(x, 2) for x in tot]}  "
              f"mean wall {statistics.mean(w):.3f} s")

    if not a.no_parallel:
        par = specs * max(1, -(-2 * a.workers // len(specs)))  # >= 2 runs per worker
        with ProcessPoolExecutor(a.workers, initializer=mc._worker_init, initargs=(None, loaded)) as ex:
            list(ex.map(mc._run_one, specs[: a.workers]))  # warm every worker
            t0 = time.perf_counter()
            out = [_check(r) for r in ex.map(mc._run_one, par)]
            el = time.perf_counter() - t0
        print(f"parallel: {len(out)} runs on {a.workers} workers in {el:.1f} s => {60.0 * len(out) / el:.1f} runs/min")

    if prof:
        pstats.Stats(prof).sort_stats("cumulative").print_stats(a.profile)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
