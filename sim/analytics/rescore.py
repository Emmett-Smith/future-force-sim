"""Re-score a stored Monte Carlo study under any scoring profile (no re-simulation).

Plain-language summary
----------------------
Every stored run row keeps the raw outcome measures (``montecarlo.metrics_row``), so a run's
Cycle 2 score can be recomputed under a different scoring profile from the row alone:

1. rebuild a :class:`RunMetrics` from the row (the inverse of ``metrics_row``; lists that were
   stored as a median are rebuilt as a one-element list, which has the same median, and scoring
   only ever uses the median);
2. score it with :func:`sim.analytics.scoring.score_metrics` under the requested profile (the design
   YAML, when found, supplies the C2-node count, exactly as during the original run);
3. replace the ``total``/``win``/``crit_*``/``sub_*`` columns and summarise with ``stats.summarize``
   (so design-level resilience/scalability blending is identical to a normal study summary).

Re-scoring under the default profile reproduces the stored totals (checked by the CLI and tests).

CLI::

    python -m sim.analytics.rescore --study production_v2 [--profiles default,eval_framework_2026]
                                    [--out results/summary/rescore_production_v2.csv]
"""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from sim.analytics import results_db, scoring, stats
from sim.core.contracts import RunMetrics

_SCORE_PREFIXES = ("crit_", "sub_")


def _num(v: Any) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def row_to_metrics(row: dict[str, Any]) -> RunMetrics:
    """Rebuild :class:`RunMetrics` from a stored results row (inverse of ``metrics_row``)."""
    from sim.analytics.montecarlo import _SCALAR_METRICS

    defaults = RunMetrics()
    kw: dict[str, Any] = {}
    for k in _SCALAR_METRICS:
        v = _num(row.get(k))
        if k in ("red_culminated_t", "time_to_defense_s"):
            kw[k] = v
        elif v is not None:
            cur = getattr(defaults, k)
            kw[k] = int(round(v)) if isinstance(cur, int) and not isinstance(cur, bool) else v
    ctl, fin, lost, pls, extra = {}, {}, {}, {}, {}
    for col, v in row.items():
        if col.startswith("objctl__"):
            if _num(v) is not None:
                ctl[col[8:]] = _num(v)
        elif col.startswith("objfinal__"):
            if isinstance(v, str) and v:
                fin[col[10:]] = v
        elif col.startswith("objlost__"):
            lost[col[9:]] = _num(v)
        elif col.startswith("pl__"):
            pls[col[4:]] = _num(v)
        elif col.startswith("extra__"):
            if isinstance(v, str):
                extra[col[7:]] = v
            elif _num(v) is not None:
                extra[col[7:]] = _num(v)
    s2s = _num(row.get("s2s_median"))
    if _num(row.get("s2s_track_ramp")) is not None:
        extra["s2s_track_ramp"] = _num(row.get("s2s_track_ramp"))
    dl = _num(row.get("declat_median"))
    return RunMetrics(
        **kw,
        objective_control=ctl,
        objective_final=fin,
        objective_lost_t=lost,
        phase_lines_crossed=pls,
        sensor_to_shooter_s=[s2s] if s2s is not None and (_num(row.get("s2s_n")) or 0) > 0 else [],
        decision_latency_s=[dl] if dl is not None and (_num(row.get("declat_n")) or 0) > 0 else [],
        extra=extra,
    )


def rescore_frame(df: pd.DataFrame, profile: str | None, *, scenario: Any | None = None,
                  designs: dict[str, Any] | None = None) -> pd.DataFrame:
    """Copy of ``df`` with total/win/crit_*/sub_* recomputed under ``profile``."""
    from sim.analytics.montecarlo import load_designs

    if df.empty:
        return df.copy()
    if designs is None:
        designs = load_designs(sorted(df["design_id"].astype(str).unique()))
    scen_cache: dict[str, Any] = {}
    cfg = scoring.load_config(profile=profile)
    rows = []
    for row in df.to_dict("records"):
        if scenario is not None:
            scen = scenario
        else:
            sid = str(row.get("scenario_id") or "oland_notional")
            scen = scen_cache.setdefault(sid, scoring._default_scenario(sid))
        bd = scoring.score_metrics(row_to_metrics(row), designs.get(str(row["design_id"])), scen,
                                   config=cfg, profile=profile or scoring.DEFAULT_PROFILE)
        rows.append(scoring.flatten_breakdown(bd))
    keep = [c for c in df.columns if not c.startswith(_SCORE_PREFIXES) and c not in ("total", "win")]
    return pd.concat([df[keep].reset_index(drop=True), pd.DataFrame(rows)], axis=1)


def compare_profiles(study: str, profiles: Sequence[str] | None = None,
                     root: str | Path | None = None) -> pd.DataFrame:
    """Per-design comparison table: one row per design, columns ``<profile>__mean_total``,
    ``<profile>__mission``, ``<profile>__p_win`` and the stored-vs-recomputed check."""
    profiles = list(profiles or scoring.list_profiles())
    df = results_db.load_runs(study, root)
    if df.empty:
        raise SystemExit(f"study {study!r} has no runs under {results_db.results_root(root)}")
    scen = scoring._default_scenario(str(df["scenario_id"].iloc[0]))
    std_coa = getattr(scen, "standard_coa", None)
    out: dict[str, dict[str, Any]] = {}
    for prof in profiles:
        rs = rescore_frame(df, prof)
        if prof == scoring.DEFAULT_PROFILE:
            dev = float((rs["total"] - df["total"].reset_index(drop=True)).abs().max())
            for d in rs["design_id"].unique():
                out.setdefault(str(d), {})["default_max_abs_dev_vs_stored"] = dev
        res = stats.summarize(rs, job_id=f"rescore-{prof}", study=study, standard_coa=std_coa)
        for s in res.designs:
            r = out.setdefault(s.design_id, {})
            r[f"{prof}__mean_total"] = round(float(s.mean_total), 2)
            r[f"{prof}__mission"] = round(float(s.criteria_mean["mission_accomplishment"]), 2)
            r[f"{prof}__p_win"] = round(float(s.p_win), 3)
            r[f"{prof}__n"] = int(s.n)
    tab = pd.DataFrame.from_dict(out, orient="index").rename_axis("design_id").reset_index()
    last = f"{profiles[-1]}__mean_total"
    return tab.sort_values(last, ascending=False, kind="stable").reset_index(drop=True)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Re-score a stored MC study under scoring profiles")
    ap.add_argument("--study", required=True)
    ap.add_argument("--profiles", default=",".join(scoring.list_profiles()))
    ap.add_argument("--out", default=None, help="CSV path (default results/summary/rescore_<study>.csv)")
    a = ap.parse_args(argv)
    profiles = [p.strip() for p in a.profiles.split(",") if p.strip()]
    tab = compare_profiles(a.study, profiles)
    out = Path(a.out) if a.out else results_db.results_root() / "summary" / f"rescore_{a.study}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    tab.to_csv(out, index=False)
    results_db.save_json(out.with_suffix(".json"), {"study": a.study, "profiles": profiles,
                                                    "designs": json.loads(tab.to_json(orient="records"))})
    with pd.option_context("display.width", 200, "display.max_columns", 30):
        print(tab.to_string(index=False))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
