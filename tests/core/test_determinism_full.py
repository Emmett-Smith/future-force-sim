"""Determinism with ALL domain providers on a real design, across processes.

The Monte Carlo runner executes many specs in long-lived worker processes (spawned, so each has its
own random string-hash seed). A run must give the same event-log hash whether it runs directly, first
in a fresh worker, or after a different run in the same worker (no state leaks between runs through
module-level caches, and no dependence on set/dict ordering of strings). Added in wave 2 after QA saw
one unreproducible pool discrepancy while other agents were editing the code.
"""

from __future__ import annotations

import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor

from sim.core.contracts import RunSpec
from sim.core.engine import run


def _spec(seed: int, design: str = "baseline_balanced") -> RunSpec:
    return RunSpec(design_id=design, coa_id="frontal_central", seed=seed, duration_h=8, keep_events=False)


def _hash(args: tuple[int, str]) -> str:
    return run(_spec(*args)).event_hash


def test_full_provider_determinism_across_processes():
    a, b = (11, "baseline_balanced"), (12, "autonomy_max")
    direct = _hash(a)
    with ProcessPoolExecutor(max_workers=1, mp_context=mp.get_context("spawn")) as ex:
        h = list(ex.map(_hash, [a, b, a]))
    assert h[0] == direct, "fresh worker differs from in-process run"
    assert h[2] == direct, "run after another run in the same worker differs (state leak)"
    assert h[1] != direct
