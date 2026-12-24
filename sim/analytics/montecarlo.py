"""Parallel, resumable Monte Carlo runner.

Plan (what gets run)
--------------------
``cells = designs x Red COAs x ensemble variants x seeds`` with seeds ``seed0 + i`` (i < n_runs).
The same seeds are used for every design, COA and variant (common random numbers), so design
comparisons and degraded/nominal ratios are *paired*.

With ``include_resilience`` (default) every design also gets, on the standard COA and baseline
variant, with the same seeds:

* ``resilience:cp_loss``  -- Blue main CP destroyed at the standard COA's H-hour
  (``param_overrides={"excursion_blue_cp_loss_h": H}``)
* ``resilience:isr_loss`` -- 50% of Blue ISR platforms lost at H-hour
  (``param_overrides={"excursion_isr_loss_frac": 0.5}``)
* ``resilience:ew``       -- the ``ew_contested`` variant (only added if the main grid does not
  already contain ew_contested x standard COA)
* ``resilience:nominal``  -- baseline x standard COA (only if the main grid lacks it)
* ``scale:0.75`` / ``scale:1.25`` -- the force scaled -/+25% (``RunSpec.force_scale``)

Execution
---------
Runs are executed in a ``ProcessPoolExecutor`` (``max_workers = os.cpu_count()`` by default,
spawn context), in chunks. Each worker loads the designs/scenario/scoring config once (pool
initializer), calls the engine with ``keep_events=False``, scores the run in-process and returns a
flat row. The parent appends rows to Parquet part files every ``flush_every`` rows. Before running,
every ``RunSpec.key()`` already in the study's store is skipped, so an interrupted study resumes
where it stopped (and a finished study re-runs nothing).

CLI (``make mc``)::

    python -m sim.analytics.montecarlo --designs all --variants all --coas all --runs 20 \
        --fidelity aggregate --study default [--workers K] [--no-resilience] [--fake]
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import math
import multiprocessing as mp
import os
import sys
import time
import traceback
from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from typing import Any

from sim.analytics import results_db
from sim.core.contracts import Fidelity, RunMetrics, RunResult, RunSpec

DEFAULT_RUN_FN = "sim.core.engine:run"
RunFnRef = str | Callable[..., RunResult]

TAG_NOMINAL_EXTRA = "resilience:nominal"
TAG_EW = "resilience:ew"
TAG_CP = "resilience:cp_loss"
TAG_ISR = "resilience:isr_loss"
TAG_SCALE_DOWN = "scale:0.75"
TAG_SCALE_UP = "scale:1.25"


# --------------------------------------------------------------------------------------
# Resolution helpers
# --------------------------------------------------------------------------------------


def resolve_design_ids(designs: str | Sequence[str]) -> list[str]:
    from sim.core.schemas import list_designs

    if isinstance(designs, str):
        if designs == "all":
            return list_designs()
        return [d.strip() for d in designs.split(",") if d.strip()]
    return list(designs)


def resolve_variants(variants: str | Sequence[str]) -> list[str]:
    from sim.core.schemas import load_variants

    if isinstance(variants, str):
        if variants == "all":
            return [k for k, v in load_variants().items() if not v.excursion]
        if variants == "excursions":
            return ["baseline"] + [k for k, v in load_variants().items() if v.excursion]
        return [v.strip() for v in variants.split(",") if v.strip()]
    return list(variants)


def resolve_coas(coas: str | Sequence[str], scenario: Any | None = None) -> list[str]:
    from sim.core.schemas import load_coas, load_scenario

    scenario = scenario or load_scenario()
    if isinstance(coas, str):
        if coas == "all":
            return [k for k, c in load_coas(scenario).items() if not c.excursion]
        if coas == "standard":
            return [scenario.standard_coa]
        return [c.strip() for c in coas.split(",") if c.strip()]
    return list(coas)


def find_design_path(design_id: str, scenario_id: str | None = None) -> Path | None:
    """data/designs/<scenario>/<id>.yaml (scenario layout, D-046), data/designs/<id>.yaml, else
    results/optimizer/designs/<id>.yaml (optimizer output)."""
    from sim.core.scenario_select import default_scenario_id
    from sim.core.schemas import DESIGN_DIR

    sid = Path(scenario_id or default_scenario_id()).stem
    for p in (DESIGN_DIR / sid / f"{design_id}.yaml", DESIGN_DIR / f"{design_id}.yaml",
              results_db.results_root() / "optimizer" / "designs" / f"{design_id}.yaml"):
        if p.exists():
            return p
    return None


def load_designs(ids: Sequence[str]) -> dict[str, Any]:
    """design id -> ForceDesign (None if no YAML is found: the engine then resolves the id)."""
    from sim.core.schemas import load_design

    out: dict[str, Any] = {}
    for d in ids:
        if "+" in d:  # what-if edits of a design (sim/core/design_edits.py)
            from sim.core.catalog import get_design

            out[d] = get_design(d)
            continue
        p = find_design_path(d)
        out[d] = load_design(p) if p is not None else None
    return out


# --------------------------------------------------------------------------------------
# Plan
# --------------------------------------------------------------------------------------


def build_plan(
    design_ids: Sequence[str],
    coa_ids: Sequence[str],
    variants: Sequence[str],
    n_runs: int,
    *,
    fidelity: Fidelity | str = Fidelity.AGGREGATE,
    seed0: int = 1000,
    include_resilience: bool = True,
    include_scalability: bool | None = None,
    standard_coa: str | None = None,
    h_hour_h: float | None = None,
    duration_h: float | None = None,
    scenario_id: str | None = None,
) -> list[RunSpec]:
    """All RunSpecs of a study, ordered seed-major (so partial results are balanced)."""
    fid = Fidelity(fidelity)
    if scenario_id is None:
        from sim.core.scenario_select import default_scenario_id

        scenario_id = default_scenario_id()
    if include_scalability is None:
        include_scalability = include_resilience
    if (include_resilience or include_scalability) and (standard_coa is None or h_hour_h is None):
        from sim.core.catalog import scenario_path
        from sim.core.schemas import load_coas, load_scenario

        sc = load_scenario(scenario_path(scenario_id))
        standard_coa = standard_coa or sc.standard_coa
        if h_hour_h is None:
            h_hour_h = float(load_coas(sc)[standard_coa].h_hour_h)

    def mk(d: str, c: str, v: str, seed: int, **kw: Any) -> RunSpec:
        return RunSpec(design_id=d, coa_id=c, variant=v, seed=seed, fidelity=fid, scenario_id=scenario_id,
                       duration_h=duration_h, keep_events=False, **kw)

    main_has_nominal = "baseline" in variants and standard_coa in coa_ids
    main_has_ew = "ew_contested" in variants and standard_coa in coa_ids
    specs: list[RunSpec] = []
    for i in range(n_runs):
        seed = seed0 + i
        for d in design_ids:
            for c in coa_ids:
                for v in variants:
                    specs.append(mk(d, c, v, seed))
            if include_resilience or include_scalability:
                std = str(standard_coa)
                if not main_has_nominal:
                    specs.append(mk(d, std, "baseline", seed, tag=TAG_NOMINAL_EXTRA))
            if include_resilience:
                std = str(standard_coa)
                if not main_has_ew:
                    specs.append(mk(d, std, "ew_contested", seed, tag=TAG_EW))
                specs.append(mk(d, std, "baseline", seed, tag=TAG_CP,
                                param_overrides={"excursion_blue_cp_loss_h": float(h_hour_h or 0.0)}))
                specs.append(mk(d, std, "baseline", seed, tag=TAG_ISR,
                                param_overrides={"excursion_isr_loss_frac": 0.5}))
            if include_scalability:
                std = str(standard_coa)
                specs.append(mk(d, std, "baseline", seed, tag=TAG_SCALE_DOWN, force_scale=0.75))
                specs.append(mk(d, std, "baseline", seed, tag=TAG_SCALE_UP, force_scale=1.25))
    return specs


# --------------------------------------------------------------------------------------
# Rows
# --------------------------------------------------------------------------------------

_SCALAR_METRICS = (
    "duration_s", "red_max_penetration_m", "red_penetration_frac", "red_culminated_t", "loc_open_frac",
    "port_throughput_frac", "blue_personnel_cas", "blue_personnel_exposed", "blue_crewed_platforms_lost",
    "blue_uncrewed_platforms_lost", "blue_platforms_initial", "blue_combat_power_final_frac",
    "red_platforms_lost", "red_personnel_cas", "red_combat_power_final_frac", "blue_force_cost_usd",
    "blue_loss_cost_usd", "blue_munitions_cost_usd", "time_to_defense_s", "comms_uptime_frac",
    "kill_chain_attempts", "kill_chain_completions", "blue_c2_nodes_lost",
)


def _num(v: Any) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def metrics_row(m: RunMetrics) -> dict[str, Any]:
    """Flatten RunMetrics to scalar columns (lists -> median/count, dicts -> one column per key)."""
    row: dict[str, Any] = {k: _num(getattr(m, k)) for k in _SCALAR_METRICS}
    for oid, v in m.objective_control.items():
        row[f"objctl__{oid}"] = _num(v)
    for oid, v in m.objective_final.items():
        row[f"objfinal__{oid}"] = str(v)
    for oid, v in m.objective_lost_t.items():
        row[f"objlost__{oid}"] = _num(v)
    for pl, v in m.phase_lines_crossed.items():
        row[f"pl__{pl}"] = _num(v)
    s2s = [x for x in (_num(v) for v in m.sensor_to_shooter_s) if x is not None]
    row["s2s_n"] = len(s2s)
    row["s2s_median"] = median(s2s) if s2s else None
    row["s2s_mean"] = sum(s2s) / len(s2s) if s2s else None
    # per-track prompt-response share at the eval-framework anchors (D-045), so rescoring is exact
    row["s2s_track_ramp"] = (sum(max(0.0, min(1.0, (3600.0 - x) / (3600.0 - 120.0))) for x in s2s) / len(s2s)
                             if s2s else None)
    dl = [x for x in (_num(v) for v in m.decision_latency_s) if x is not None]
    row["declat_n"] = len(dl)
    row["declat_median"] = median(dl) if dl else None
    row["n_decision_points"] = len(m.decision_points_fired)
    for k, v in (m.extra or {}).items():
        if isinstance(v, bool):
            row[f"extra__{k}"] = float(v)
        elif isinstance(v, (int, float)):
            row[f"extra__{k}"] = _num(v)
        elif isinstance(v, str) and len(v) < 200:
            row[f"extra__{k}"] = v
    return row


def design_hash(design: Any | None) -> str:
    """Content hash of a ForceDesign ("none" if the engine resolves the id itself). Part of the run
    identity so that editing a design under the same id never reuses stale stored runs."""
    if design is None:
        return "none"
    return hashlib.sha256(design.model_dump_json().encode()).hexdigest()[:12]


def run_id(spec: RunSpec, dhash: str) -> str:
    """Run identity used for resume/dedup: ``RunSpec.key()`` + design content hash."""
    return f"{spec.key()}-{dhash}"


def spec_row(spec: RunSpec, dhash: str = "none") -> dict[str, Any]:
    return {
        "run_id": run_id(spec, dhash),
        "key": spec.key(),
        "design_hash": dhash,
        "design_id": spec.design_id,
        "coa_id": spec.coa_id,
        "variant": spec.variant,
        "seed": int(spec.seed),
        "fidelity": spec.fidelity.value,
        "scenario_id": spec.scenario_id,
        "duration_h": _num(spec.duration_h),
        "dt_s": _num(spec.dt_s),
        "force_scale": float(spec.force_scale),
        "tag": spec.tag,
        "param_overrides": json.dumps(spec.param_overrides, sort_keys=True),
        "coa_overrides": json.dumps(spec.coa_overrides, sort_keys=True),
    }


def result_row(spec: RunSpec, result: RunResult, design: Any, scenario: Any, config: dict[str, Any],
               catalog: dict[str, Any] | None = None) -> dict[str, Any]:
    from sim.analytics.scoring import flatten_breakdown, score_run

    bd = score_run(result, design, scenario, config=config, catalog=catalog)
    row = spec_row(spec, design_hash(design))
    row.update(metrics_row(result.metrics))
    row.update(flatten_breakdown(bd))
    row.update({
        "event_hash": result.event_hash,
        "wall_time_s": float(result.wall_time_s),
        "n_ticks": int(result.n_ticks),
        "code_version": result.code_version,
        "created_ts": time.time(),
    })
    return row


# --------------------------------------------------------------------------------------
# Worker side (module-level so it pickles under spawn)
# --------------------------------------------------------------------------------------

_W: dict[str, Any] = {}


def resolve_run_fn(ref: RunFnRef | None) -> Callable[..., RunResult]:
    if ref is None:
        ref = DEFAULT_RUN_FN
    if callable(ref):
        return ref
    mod, _, attr = ref.partition(":")
    return getattr(importlib.import_module(mod), attr or "run")


def _worker_init(run_fn_ref: RunFnRef | None, designs: dict[str, Any]) -> None:
    from sim.analytics.scoring import _default_scenario, load_config

    _W["run_fn"] = resolve_run_fn(run_fn_ref)
    _W["designs"] = designs
    _W["config"] = load_config()
    _W["scenario"] = _default_scenario
    try:
        from sim.core.schemas import load_catalog

        _W["catalog"] = load_catalog()
    except Exception:
        _W["catalog"] = {}


def _run_one(spec: RunSpec) -> dict[str, Any]:
    design = _W["designs"].get(spec.design_id)
    try:
        if not spec.keep_events and spec.record_frames:
            spec = replace(spec, record_frames=False)
        res = _W["run_fn"](spec, design=design)
        return result_row(spec, res, design, _W["scenario"](spec.scenario_id), _W["config"], _W["catalog"])
    except Exception as exc:  # keep the pool alive; failures are retried on resume
        return {"__error__": True, "key": spec.key(), "spec": spec_row(spec, design_hash(design)), "error": repr(exc),
                "traceback": traceback.format_exc(limit=8), "created_ts": time.time()}


def _run_chunk(specs: list[RunSpec]) -> list[dict[str, Any]]:
    return [_run_one(s) for s in specs]


# --------------------------------------------------------------------------------------
# Execution
# --------------------------------------------------------------------------------------


@dataclass
class ExecReport:
    study: str
    n_planned: int = 0
    n_skipped: int = 0
    n_done: int = 0
    n_failed: int = 0
    wall_s: float = 0.0
    cancelled: bool = False
    errors: list[dict[str, Any]] = field(default_factory=list)

    @property
    def runs_per_min(self) -> float:
        return 60.0 * self.n_done / self.wall_s if self.wall_s > 0 else 0.0


ProgressFn = Callable[[int, int], None]


def execute(
    specs: Sequence[RunSpec],
    *,
    study: str,
    designs: dict[str, Any] | None = None,
    run_fn: RunFnRef | None = None,
    workers: int | None = None,
    chunk_size: int | None = None,
    flush_every: int = 200,
    on_progress: ProgressFn | None = None,
    on_rows: Callable[[list[dict[str, Any]]], None] | None = None,
    cancel_event: Any | None = None,
    root: str | Path | None = None,
    resume: bool = True,
) -> ExecReport:
    """Run ``specs`` (skipping keys already stored when ``resume``), storing one row per run.

    ``on_progress(done, total)`` counts runs completed in this call against runs to execute.
    ``cancel_event`` is any object with ``is_set()``; pending chunks are cancelled when it fires.
    ``workers``: None -> os.cpu_count(); <= 1 -> in-process (serial).
    """
    rep = ExecReport(study=study, n_planned=len(specs))
    t0 = time.perf_counter()
    seen: set[str] = set()
    todo: list[RunSpec] = []
    if designs is None:
        designs = load_designs(sorted({s.design_id for s in specs}))
    hashes = {d: design_hash(obj) for d, obj in designs.items()}
    done_keys = results_db.completed_keys(study, root) if resume else set()
    for s in specs:
        k = run_id(s, hashes.get(s.design_id, "none"))
        if k in done_keys or k in seen:
            rep.n_skipped += 1
            continue
        seen.add(k)
        todo.append(s)
    total = len(todo)
    workers = (os.cpu_count() or 1) if workers is None else int(workers)
    workers = max(1, min(workers, total)) if total else 1
    if chunk_size is None:
        chunk_size = max(1, min(16, total // (workers * 6) if workers else total))
    chunks = [todo[i:i + chunk_size] for i in range(0, total, chunk_size)]

    buf: list[dict[str, Any]] = []

    def flush() -> None:
        nonlocal buf
        if buf:
            results_db.write_part(study, buf, root)
            buf = []

    def handle(rows: list[dict[str, Any]]) -> None:
        good = []
        for r in rows:
            if r.get("__error__"):
                rep.n_failed += 1
                rep.errors.append(r)
            else:
                good.append(r)
        rep.n_done += len(good)
        buf.extend(good)
        if on_rows and good:
            on_rows(good)
        if len(buf) >= flush_every:
            flush()
        if on_progress:
            on_progress(rep.n_done + rep.n_failed, total)

    def cancelled() -> bool:
        return bool(cancel_event is not None and cancel_event.is_set())

    if on_progress:
        on_progress(0, total)
    try:
        if not chunks:
            pass
        elif workers <= 1:
            _worker_init(run_fn, designs)
            for ch in chunks:
                if cancelled():
                    rep.cancelled = True
                    break
                handle(_run_chunk(ch))
        else:
            ctx = mp.get_context("spawn")
            with ProcessPoolExecutor(max_workers=workers, mp_context=ctx, initializer=_worker_init,
                                     initargs=(run_fn, designs)) as ex:
                pending = {ex.submit(_run_chunk, ch) for ch in chunks}
                try:
                    while pending:
                        finished, pending = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
                        for f in finished:
                            handle(f.result())
                        if cancelled():
                            rep.cancelled = True
                            for f in pending:
                                f.cancel()
                            # collect chunks already running so their work is not lost
                            for f in pending:
                                if not f.cancelled():
                                    try:
                                        handle(f.result())
                                    except Exception:
                                        pass
                            break
                except BaseException:
                    for f in pending:
                        f.cancel()
                    raise
    finally:
        flush()
        results_db.append_errors(study, rep.errors, root)
        rep.wall_s = time.perf_counter() - t0
    return rep


# --------------------------------------------------------------------------------------
# High level: run a study and summarise
# --------------------------------------------------------------------------------------


def run_study(
    design_ids: str | Sequence[str] = "all",
    coas: str | Sequence[str] = "all",
    variants: str | Sequence[str] = "all",
    n_runs: int = 20,
    *,
    study: str = "default",
    fidelity: str = "aggregate",
    seed0: int = 1000,
    include_resilience: bool = True,
    workers: int | None = None,
    run_fn: RunFnRef | None = None,
    designs: dict[str, Any] | None = None,
    duration_h: float | None = None,
    on_progress: ProgressFn | None = None,
    cancel_event: Any | None = None,
    job_id: str | None = None,
    root: str | Path | None = None,
    save_latest: bool = True,
) -> tuple[ExecReport, Any]:
    """Plan + execute + summarise. Returns (ExecReport, sim.api.schema.MCResults)."""
    from sim.analytics import stats
    from sim.core.schemas import load_coas, load_scenario

    scenario = load_scenario()
    ids = list(designs) if designs is not None and design_ids == "all" else resolve_design_ids(design_ids)
    coa_ids = resolve_coas(coas, scenario)
    var_ids = resolve_variants(variants)
    if not ids:
        raise ValueError("no designs to run (data/designs/ is empty?)")
    specs = build_plan(
        ids, coa_ids, var_ids, n_runs, fidelity=fidelity, seed0=seed0, include_resilience=include_resilience,
        standard_coa=scenario.standard_coa, h_hour_h=float(load_coas(scenario)[scenario.standard_coa].h_hour_h),
        duration_h=duration_h,
    )
    if designs is None:
        designs = load_designs(ids)
    rep = execute(specs, study=study, designs=designs, run_fn=run_fn, workers=workers,
                  on_progress=on_progress, cancel_event=cancel_event, root=root)
    hashes = {d: design_hash(obj) for d, obj in designs.items()}
    ids_planned = {run_id(s, hashes.get(s.design_id, "none")) for s in specs}
    df = results_db.load_runs(study, root)
    if len(df):
        df = df[df["run_id"].isin(ids_planned)]
    results = stats.summarize(df, job_id=job_id or study, study=study, standard_coa=scenario.standard_coa,
                              variants=var_ids, coas=coa_ids)
    out = results.model_dump()
    results_db.save_json(results_db.study_dir(study, root) / "summary.json", out)
    if save_latest:
        save_mc_run(out, study=study, scenario_id=getattr(scenario, "id", None), designs=ids, coas=coa_ids,
                    variants=var_ids, n_runs=n_runs, job_id=job_id, root=root)
    return rep, results


def save_mc_run(out: dict[str, Any], *, study: str, scenario_id: str | None, designs: Sequence[str],
                coas: Sequence[str], variants: Sequence[str], n_runs: int, job_id: str | None = None,
                root: str | Path | None = None) -> Path:
    """Keep every MC result: results/mc/runs/<run_id>.json (+ index). latest.json is a copy of the newest
    plus a ``run_file`` pointer, so a teammate's run never overwrites another's."""
    import datetime as _dt
    import getpass
    import re

    now = _dt.datetime.now()
    rid = f"{now.strftime('%Y%m%d-%H%M%S')}_{re.sub(r'[^A-Za-z0-9_-]', '_', study)[:40]}"
    meta = {"run_id": rid, "study": study, "scenario_id": scenario_id, "created": now.isoformat(timespec="seconds"),
            "user": getpass.getuser(), "designs": list(designs), "coas": list(coas), "variants": list(variants),
            "n_runs": int(n_runs), "job_id": job_id}
    mc_dir = results_db.results_root(root) / "mc"
    path = mc_dir / "runs" / f"{rid}.json"
    results_db.save_json(path, {**out, "run_meta": meta})
    index = results_db.load_json(mc_dir / "runs" / "index.json") or []
    index = [m for m in index if m.get("run_id") != rid] + [meta]
    results_db.save_json(mc_dir / "runs" / "index.json", index)
    results_db.save_json(mc_dir / "latest.json", {**out, "run_meta": meta, "run_file": f"runs/{rid}.json"})
    return path


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="python -m sim.analytics.montecarlo", description=__doc__.split("\n")[0])
    ap.add_argument("--designs", default="all", help="all | id,id,...")
    ap.add_argument("--variants", default="all", help="all | id,id,...")
    ap.add_argument("--coas", default="all", help="all | standard | id,id,...")
    ap.add_argument("--runs", type=int, default=20, help="seeds per (design, COA, variant) cell")
    ap.add_argument("--fidelity", default="aggregate", choices=["aggregate", "entity"])
    ap.add_argument("--study", default="default")
    ap.add_argument("--seed0", type=int, default=1000)
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--duration-h", type=float, default=None)
    ap.add_argument("--no-resilience", action="store_true", help="skip resilience + scalability excursions")
    ap.add_argument("--fake", action="store_true", help="use the synthetic fake engine (smoke test only)")
    ap.add_argument("--run-fn", default=None, help="module:function engine entry point")
    return ap.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    from sim.analytics import stats

    a = _parse(argv)
    run_fn = "sim.analytics.fakes:fake_run" if a.fake else a.run_fn
    last = [0.0]

    def prog(done: int, total: int) -> None:
        now = time.perf_counter()
        if done == total or now - last[0] > 5:
            last[0] = now
            print(f"  progress {done}/{total}", file=sys.stderr, flush=True)

    t0 = time.perf_counter()
    rep, res = run_study(a.designs, a.coas, a.variants, a.runs, study=a.study, fidelity=a.fidelity,
                         seed0=a.seed0, include_resilience=not a.no_resilience, workers=a.workers,
                         run_fn=run_fn, duration_h=a.duration_h, on_progress=prog)
    print(stats.summary_table(res))
    print(f"\nstudy={a.study}  planned={rep.n_planned}  skipped(resumed)={rep.n_skipped}  ran={rep.n_done}  "
          f"failed={rep.n_failed}  wall={time.perf_counter() - t0:.1f}s  runs/min={rep.runs_per_min:.0f}  "
          f"workers={a.workers or os.cpu_count()}  at {datetime.now(UTC).isoformat(timespec='seconds')}")
    if rep.errors:
        print(f"first error: {rep.errors[0]['error']}\n{rep.errors[0]['traceback']}", file=sys.stderr)
    return 0 if rep.n_failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
