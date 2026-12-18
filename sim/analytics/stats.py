"""Monte Carlo statistics per design (plain-language definitions; see docs/model_notes/analytics.md).

* **mean / std / 95% CI** of the total score over all *main-grid* runs (tag ""): Student-t interval
  ``mean +/- t(0.975, n-1) * std / sqrt(n)``.
* **P(win)**: fraction of runs meeting the PLAN §6 win definition.
* **worst variant**: ensemble variant with the lowest mean total; **robust** = P(win) >= 0.5 in that
  variant (PROMPT §5.2: "a design is robust when it wins in the worst variant").
* **3-run averages** (the judges average 3 runs): bootstrap -- pick an engine variant uniformly at
  random, use the standard COA (or a random COA if the standard one was not run), draw 3 runs with
  replacement from that cell, average; repeat 4000x. Reported: mean, std, P10 (bad-luck case).
* **convergence**: running mean of the total in seed order; converged if over the last 25% of runs
  it moved by less than 1 point (and n >= 8).
* **design-level resilience**: mission score in degraded runs / paired nominal runs (same seeds),
  capped at 1, averaged over the available excursions (ew_contested, C2-node loss, ISR loss).
* **design-level scalability**: :func:`sim.analytics.scoring.scaling_score` on mission scores at
  force_scale 0.75 / 1.0 / 1.25 (paired seeds, standard COA, baseline variant).
* Criteria 5 and 6 per run are then ``0.5 * run proxy + 0.5 * 100 * design-level value`` and the
  total is recomputed with the Cycle 2 weights (``total_final``); all headline numbers use it.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats as sps

from sim.analytics import scoring
from sim.core.contracts import CYCLE2_NAMES, CYCLE2_WEIGHTS

CRIT_COLS = [f"crit_{k}" for k in CYCLE2_WEIGHTS]
MISSION = "crit_mission_accomplishment"
RES = "crit_resilience"
FES = "crit_force_efficiency_scalability"
NOMINAL_TAGS = ("", "resilience:nominal")


# --------------------------------------------------------------------------------------
# Generic statistics
# --------------------------------------------------------------------------------------


def ci95_t(x: Any) -> tuple[float, float]:
    a = np.asarray(x, dtype=float)
    a = a[np.isfinite(a)]
    n = len(a)
    if n == 0:
        return (float("nan"), float("nan"))
    m = float(a.mean())
    if n == 1:
        return (m, m)
    half = float(sps.t.ppf(0.975, n - 1) * a.std(ddof=1) / math.sqrt(n))
    return (m - half, m + half)


def bootstrap_ci(x: Any, stat: Any = np.mean, n_boot: int = 2000, seed: int = 0,
                 alpha: float = 0.05) -> tuple[float, float]:
    a = np.asarray(x, dtype=float)
    a = a[np.isfinite(a)]
    if len(a) == 0:
        return (float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(a), size=(n_boot, len(a)))
    s = np.apply_along_axis(stat, 1, a[idx])
    return (float(np.quantile(s, alpha / 2)), float(np.quantile(s, 1 - alpha / 2)))


def three_run_average_dist(groups: list[np.ndarray], n_boot: int = 4000, seed: int = 0) -> dict[str, float]:
    """Bootstrap distribution of the mean of 3 runs drawn (with replacement) from one randomly chosen
    group (cell). ``groups`` = list of 1-D arrays of totals; empty groups are ignored."""
    groups = [np.asarray(g, dtype=float) for g in groups if len(g) > 0]
    if not groups:
        nan = float("nan")
        return {"mean": nan, "std": nan, "p10": nan, "p50": nan, "p90": nan}
    rng = np.random.default_rng(seed)
    gi = rng.integers(0, len(groups), size=n_boot)
    avgs = np.empty(n_boot)
    for i, g in enumerate(gi):
        arr = groups[g]
        avgs[i] = arr[rng.integers(0, len(arr), size=3)].mean()
    return {"mean": float(avgs.mean()), "std": float(avgs.std(ddof=1)) if n_boot > 1 else 0.0,
            "p10": float(np.quantile(avgs, 0.10)), "p50": float(np.quantile(avgs, 0.50)),
            "p90": float(np.quantile(avgs, 0.90))}


def convergence(x_ordered: Any, tol: float = 1.0, tail_frac: float = 0.25, min_n: int = 8) -> tuple[bool, float]:
    """(converged, max |running mean - final mean| over the last ``tail_frac`` of runs)."""
    a = np.asarray(x_ordered, dtype=float)
    a = a[np.isfinite(a)]
    n = len(a)
    if n < 2:
        return False, float("nan")
    rm = np.cumsum(a) / np.arange(1, n + 1)
    start = max(0, int(math.floor(n * (1.0 - tail_frac))) - 1)
    dev = float(np.max(np.abs(rm[start:] - rm[-1])))
    return (n >= min_n and dev < tol), dev


def histogram(x: Any, bins: int = 20, lo: float = 0.0, hi: float = 100.0) -> dict[str, list[float]]:
    a = np.asarray(x, dtype=float)
    a = a[np.isfinite(a)]
    counts, edges = np.histogram(np.clip(a, lo, hi), bins=bins, range=(lo, hi))
    return {"bins": [float(e) for e in edges], "counts": [float(c) for c in counts]}


# --------------------------------------------------------------------------------------
# Design-level resilience & scalability
# --------------------------------------------------------------------------------------


def _no_overrides(df: pd.DataFrame) -> pd.Series:
    if "param_overrides" not in df:
        return pd.Series(True, index=df.index)
    return df["param_overrides"].fillna("{}").isin(["{}", ""])


def _nominal(df: pd.DataFrame, standard_coa: str | None) -> pd.DataFrame:
    m = (df["variant"] == "baseline") & (df["force_scale"].astype(float) == 1.0) & df["tag"].isin(NOMINAL_TAGS)
    m &= _no_overrides(df)
    if standard_coa is not None:
        m &= df["coa_id"] == standard_coa
    return df[m]


def _paired_ratio(deg: pd.DataFrame, nom: pd.DataFrame, on: list[str]) -> tuple[float | None, int]:
    if deg.empty or nom.empty:
        return None, 0
    j = deg[on + [MISSION]].merge(nom[on + [MISSION]], on=on, suffixes=("_d", "_n"))
    j = j.dropna()
    if j.empty:
        return None, 0
    mn = float(j[f"{MISSION}_n"].mean())
    md = float(j[f"{MISSION}_d"].mean())
    if mn <= 1e-9:
        return (1.0 if md <= 1e-9 else 1.0), len(j)
    return float(min(1.0, md / mn)), len(j)


def design_resilience(df: pd.DataFrame, standard_coa: str | None) -> tuple[float | None, dict[str, Any]]:
    """Mean over excursions of min(1, mean degraded mission / mean paired nominal mission)."""
    details: dict[str, Any] = {}
    ratios = []
    # EW: ew_contested vs baseline on every (coa, seed) present in the main grid + resilience:ew runs
    base_all = df[(df["variant"] == "baseline") & df["tag"].isin(NOMINAL_TAGS) & _no_overrides(df)
                  & (df["force_scale"].astype(float) == 1.0)]
    ew = df[(df["variant"] == "ew_contested") & df["tag"].isin(["", "resilience:ew"])
            & (df["force_scale"].astype(float) == 1.0) & _no_overrides(df)]
    r, n = _paired_ratio(ew, base_all, ["coa_id", "seed"])
    details["ew_ratio"], details["ew_pairs"] = r, n
    if r is not None:
        ratios.append(r)
    nom = _nominal(df, standard_coa)
    for tag, name in (("resilience:cp_loss", "c2_node_loss"), ("resilience:isr_loss", "isr_loss")):
        r, n = _paired_ratio(df[df["tag"] == tag], nom, ["seed"])
        details[f"{name}_ratio"], details[f"{name}_pairs"] = r, n
        if r is not None:
            ratios.append(r)
    if not ratios:
        return None, details
    val = float(np.mean(ratios))
    details["degraded_ratio"] = val
    return val, details


def design_scalability(df: pd.DataFrame, standard_coa: str | None,
                       config: dict[str, Any] | None = None) -> tuple[float | None, dict[str, Any]]:
    nom = _nominal(df, standard_coa)
    lo = df[df["tag"] == "scale:0.75"]
    hi = df[df["tag"] == "scale:1.25"]
    details: dict[str, Any] = {}
    if nom.empty or (lo.empty and hi.empty):
        return None, details
    seeds = set(nom["seed"])
    if not lo.empty:
        seeds &= set(lo["seed"])
    if not hi.empty:
        seeds &= set(hi["seed"])
    if not seeds:
        return None, details

    def mean_m(d: pd.DataFrame) -> float | None:
        d = d[d["seed"].isin(seeds)]
        return float(d[MISSION].mean()) if len(d) else None

    m_lo, m_nom, m_hi = mean_m(lo), mean_m(nom), mean_m(hi)
    details.update({"mission_at_0.75": m_lo, "mission_at_1.00": m_nom, "mission_at_1.25": m_hi,
                    "paired_seeds": len(seeds)})
    val = scoring.scaling_score(m_lo, m_nom, m_hi, config)
    details["scaling_score"] = val
    return val, details


def apply_design_blend(df_main: pd.DataFrame, res_ratio: float | None, scal: float | None,
                       config: dict[str, Any] | None = None) -> pd.DataFrame:
    """Adds ``crit_resilience_final``, ``crit_force_efficiency_scalability_final``, ``total_final``."""
    out = df_main.copy()
    cfg = config or scoring.load_config()
    out[f"{RES}_final"] = [scoring.blend(v, res_ratio, cfg) for v in out[RES]]
    out[f"{FES}_final"] = [scoring.blend(v, scal, cfg) for v in out[FES]]
    out["total_final"] = (
        out["total"]
        + CYCLE2_WEIGHTS["resilience"] * (out[f"{RES}_final"] - out[RES])
        + CYCLE2_WEIGHTS["force_efficiency_scalability"] * (out[f"{FES}_final"] - out[FES])
    )
    return out


# --------------------------------------------------------------------------------------
# Per-design summary
# --------------------------------------------------------------------------------------


def _group_table(d: pd.DataFrame, col: str) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for g, sub in d.groupby(col, sort=True):
        lo, hi = ci95_t(sub["total_final"])
        row = {
            "n": float(len(sub)),
            "mean_total": float(sub["total_final"].mean()),
            "std_total": float(sub["total_final"].std(ddof=1)) if len(sub) > 1 else 0.0,
            "ci_lo": lo,
            "ci_hi": hi,
            "p_win": float(sub["win"].astype(float).mean()),
        }
        for k in CYCLE2_WEIGHTS:
            c = f"crit_{k}_final" if f"crit_{k}_final" in sub else f"crit_{k}"
            row[k] = float(sub[c].mean())
        out[str(g)] = row
    return out


def _finite_or(x: Any, default: float = 0.0) -> float:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return default
    return f if math.isfinite(f) else default


def design_stats(df_design: pd.DataFrame, design_id: str, *, standard_coa: str | None = None,
                 cost_usd: float | None = None, config: dict[str, Any] | None = None,
                 seed: int = 0) -> Any:
    """Build a ``sim.api.schema.DesignMCStats`` from all stored runs of one design."""
    from sim.api.schema import DesignMCStats

    cfg = config or scoring.load_config()
    res_ratio, res_det = design_resilience(df_design, standard_coa)
    scal, scal_det = design_scalability(df_design, standard_coa, cfg)
    main = df_design[df_design["tag"] == ""]
    if main.empty:  # nothing but excursions: fall back to nominal runs so the design still shows
        main = _nominal(df_design, standard_coa)
    main = apply_design_blend(main, res_ratio, scal, cfg)
    main = main.sort_values(["seed", "coa_id", "variant"], kind="stable")
    tot = main["total_final"].to_numpy(dtype=float)
    n = len(tot)
    lo, hi = ci95_t(tot)
    by_variant = _group_table(main, "variant")
    by_coa = _group_table(main, "coa_id")
    if by_variant:
        worst = min(by_variant, key=lambda v: by_variant[v]["mean_total"])
        worst_mean = by_variant[worst]["mean_total"]
        robust = by_variant[worst]["p_win"] >= 0.5
    else:
        worst, worst_mean, robust = "", float("nan"), False
    coas_run = set(main["coa_id"])
    groups = []
    for (_v, c), sub in main.groupby(["variant", "coa_id"]):
        if standard_coa in coas_run and c != standard_coa:
            continue
        groups.append(sub["total_final"].to_numpy(dtype=float))
    tra = three_run_average_dist(groups, seed=seed)
    conv, conv_dev = convergence(tot)
    crit_mean = {}
    crit_std = {}
    for k in CYCLE2_WEIGHTS:
        c = f"crit_{k}_final" if f"crit_{k}_final" in main else f"crit_{k}"
        crit_mean[k] = _finite_or(main[c].mean()) if n else 0.0
        crit_std[k] = _finite_or(main[c].std(ddof=1)) if n > 1 else 0.0
    sub_cols = [c for c in main.columns if c.startswith("sub_")]
    sub_mean = {c[4:]: _finite_or(main[c].mean()) for c in sub_cols}
    if cost_usd is None:
        cost_usd = _finite_or(main["blue_force_cost_usd"].mean()) if "blue_force_cost_usd" in main else 0.0
    p_win = float(main["win"].astype(float).mean()) if n else 0.0
    pw_lo, pw_hi = _wilson(p_win, n)
    extras: dict[str, Any] = {
        "resilience": res_det,
        "scalability": scal_det,
        "design_degraded_ratio": res_ratio,
        "design_scaling_score": scal,
        "mean_total_run_level": _finite_or(main["total"].mean()) if n else 0.0,
        "p_win_ci95": [pw_lo, pw_hi],
        "three_run_avg_p50": tra["p50"],
        "three_run_avg_p90": tra["p90"],
        "convergence_tail_dev": conv_dev,
        "criteria_std": crit_std,
        "submetrics_mean": sub_mean,
        "n_excursion_runs": int((df_design["tag"] != "").sum()),
        "mean_personnel_cas": _finite_or(main["blue_personnel_cas"].mean()) if "blue_personnel_cas" in main else 0.0,
        "criteria_names": dict(CYCLE2_NAMES),
        "weights": dict(CYCLE2_WEIGHTS),
    }
    return DesignMCStats(
        design_id=design_id,
        n=n,
        mean_total=_finite_or(tot.mean()) if n else 0.0,
        ci95=[_finite_or(lo), _finite_or(hi)],
        std_total=_finite_or(tot.std(ddof=1)) if n > 1 else 0.0,
        worst_variant=worst,
        worst_variant_mean=_finite_or(worst_mean),
        p_win=p_win,
        robust=bool(robust),
        three_run_avg_mean=_finite_or(tra["mean"]),
        three_run_avg_std=_finite_or(tra["std"]),
        three_run_avg_p10=_finite_or(tra["p10"]),
        criteria_mean=crit_mean,
        by_variant=by_variant,
        by_coa=by_coa,
        histogram=histogram(tot),
        cost_usd=float(cost_usd or 0.0),
        converged=bool(conv),
        extras=_jsonable(extras),
    )


def _wilson(p: float, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 1.0)
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def _jsonable(o: Any) -> Any:
    return json.loads(json.dumps(o, default=lambda v: None if v is None else float(v)),
                      parse_constant=lambda c: None)


def summarize(df: pd.DataFrame, *, job_id: str, study: str = "", standard_coa: str | None = None,
              variants: list[str] | None = None, coas: list[str] | None = None,
              config: dict[str, Any] | None = None) -> Any:
    """``sim.api.schema.MCResults`` for every design in ``df`` (designs sorted by mean total)."""
    from sim.api.schema import MCResults

    designs = []
    if len(df):
        for d, sub in df.groupby("design_id", sort=True):
            designs.append(design_stats(sub, str(d), standard_coa=standard_coa, config=config))
    designs.sort(key=lambda s: -s.mean_total)
    main = df[df["tag"] == ""] if len(df) else df
    return MCResults(
        job_id=job_id,
        created=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        designs=designs,
        n_runs_total=int(len(df)),
        variants=variants if variants is not None else (sorted(main["variant"].unique()) if len(main) else []),
        coas=coas if coas is not None else (sorted(main["coa_id"].unique()) if len(main) else []),
        study=study,
    )


def summary_table(res: Any) -> str:
    """Fixed-width text table of an MCResults (CLI output)."""
    hdr = (f"{'design':<24} {'n':>5} {'mean':>6} {'95% CI':>13} {'P(win)':>7} {'worst variant':>26} "
           f"{'robust':>6} {'3run P10':>8} {'cost $M':>8} {'conv':>5}")
    lines = [hdr, "-" * len(hdr)]
    for d in res.designs:
        lines.append(
            f"{d.design_id[:24]:<24} {d.n:>5} {d.mean_total:>6.1f} {f'[{d.ci95[0]:.1f},{d.ci95[1]:.1f}]':>13} "
            f"{d.p_win:>7.2f} {f'{d.worst_variant} ({d.worst_variant_mean:.1f})'[:26]:>26} "
            f"{'yes' if d.robust else 'no':>6} {d.three_run_avg_p10:>8.1f} {d.cost_usd / 1e6:>8.0f} "
            f"{'yes' if d.converged else 'no':>5}"
        )
    if res.designs:
        lines.append("")
        lines.append("criteria means (0-100): " + ", ".join(CYCLE2_NAMES[k].split(" ")[0] for k in CYCLE2_WEIGHTS))
        for d in res.designs:
            lines.append(f"  {d.design_id[:24]:<24} " + "  ".join(f"{d.criteria_mean[k]:5.1f}" for k in CYCLE2_WEIGHTS))
    return "\n".join(lines)
