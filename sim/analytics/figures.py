"""Thesis-ready figures (matplotlib, Agg backend): 300-dpi PNG + SVG in ``results/figures/``.

Figures (each also listed in ``results/figures/index.json`` for ``GET /api/export/figures``):
  score_distributions   small multiples: total-score histogram per design, mean + 3-run-average P10
  criteria_radar        per-design mean of the six Cycle 2 criteria (0-100)
  variant_heatmap       design x ensemble variant mean total score (sequential blue)
  three_run_average     per design: 3-run-average mean with P10-P90 band vs single-run 95% CI
  tornado_<design>      OAT sensitivity: score at each assumption's low (blue) / high (red) bound
  pareto_front          optimizer candidates: robust score vs cost and vs human risk; front highlighted

Palette: validated reference categorical order (blue, orange, aqua, yellow, magenta, green, violet,
red), sequential blue ramp, diverging blue<->red; text always in neutral ink. Colours that sit below
3:1 contrast are always paired with direct labels or a legend, and every figure has a CSV twin
(``export.py tables``) as the table view.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

from sim.analytics import results_db  # noqa: E402
from sim.core.contracts import CYCLE2_NAMES, CYCLE2_WEIGHTS  # noqa: E402

SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
SEQ = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
LOW_C, HIGH_C, NEUTRAL = "#2a78d6", "#e34948", "#c9c8c2"
SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
DPI = 300


def fig_dir(root: Any = None) -> Path:
    return results_db.results_root(root) / "figures"


def _style() -> None:
    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
        "text.color": INK, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
        "axes.spines.top": False, "axes.spines.right": False, "font.size": 9, "axes.titlesize": 10,
        "axes.titleweight": "bold", "legend.frameon": False, "svg.fonttype": "none",
    })


def _save(fig: Any, name: str, title: str, root: Any = None) -> dict[str, Any]:
    d = fig_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    fig.savefig(d / f"{name}.png", dpi=DPI, bbox_inches="tight")
    fig.savefig(d / f"{name}.svg", bbox_inches="tight")
    plt.close(fig)
    entry = {"name": name, "title": title, "formats": ["png", "svg"],
             "created": datetime.now(UTC).isoformat(timespec="seconds")}
    idx = results_db.load_json(d / "index.json") or {}
    idx[name] = entry
    results_db.save_json(d / "index.json", idx)
    return entry


def list_figures(root: Any = None) -> list[dict[str, Any]]:
    idx = results_db.load_json(fig_dir(root) / "index.json") or {}
    return [v for _, v in sorted(idx.items()) if (fig_dir(root) / f"{v['name']}.png").exists()]


def _short(s: str, n: int = 22) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


# --------------------------------------------------------------------------------------
# Monte Carlo figures (input: MCResults JSON dict)
# --------------------------------------------------------------------------------------


def score_distributions(mc: dict[str, Any], root: Any = None) -> dict[str, Any] | None:
    ds = mc.get("designs", [])[:12]
    if not ds:
        return None
    _style()
    n = len(ds)
    cols = min(3, n)
    rows = math.ceil(n / cols)
    fig, axes = plt.subplots(rows, cols, figsize=(3.2 * cols, 2.1 * rows), sharex=True, squeeze=False)
    ymax = max(max(d["histogram"]["counts"] or [1]) / max(d["n"], 1) for d in ds) * 1.15
    for ax, d in zip(axes.flat, ds):
        edges = np.asarray(d["histogram"]["bins"])
        frac = np.asarray(d["histogram"]["counts"]) / max(d["n"], 1)
        ax.bar(edges[:-1], frac, width=np.diff(edges) - 0.6, align="edge", color=SERIES[0], linewidth=0)
        ax.axvline(d["mean_total"], color=INK, linewidth=1.2)
        ax.axvline(d["three_run_avg_p10"], color=INK2, linewidth=1, linestyle=(0, (3, 2)))
        ax.set_title(_short(d["design_id"], 30), loc="left")
        ax.text(0.02, 0.95, f"mean {d['mean_total']:.1f}\nP(win) {d['p_win']:.2f}", transform=ax.transAxes,
                va="top", fontsize=7.5, color=INK2)
        ax.set_xlim(0, 100)
        ax.set_ylim(0, ymax)
        ax.grid(axis="x", visible=False)
    for ax in list(axes.flat)[n:]:
        ax.axis("off")
    for ax in axes[-1]:
        ax.set_xlabel("Total score (0-100)")
    for ax in axes[:, 0]:
        ax.set_ylabel("Share of runs")
    fig.suptitle("Score distribution per design (solid: mean; dashed: 3-run-average P10)", x=0.01, ha="left",
                 fontsize=10, fontweight="bold")
    fig.tight_layout()
    return _save(fig, "score_distributions", "Score distribution per design", root)


def criteria_radar(mc: dict[str, Any], root: Any = None) -> dict[str, Any] | None:
    ds = mc.get("designs", [])[:8]  # never more than 8 categorical hues
    if not ds:
        return None
    _style()
    keys = list(CYCLE2_WEIGHTS)
    labels = [f"{CYCLE2_NAMES[k]}\n({int(CYCLE2_WEIGHTS[k] * 100)}%)" for k in keys]
    ang = np.linspace(0, 2 * np.pi, len(keys), endpoint=False).tolist()
    fig = plt.figure(figsize=(6.4, 5.2))
    ax = fig.add_subplot(111, polar=True)
    ax.set_theta_offset(np.pi / 2)
    ax.set_theta_direction(-1)
    for i, d in enumerate(ds):
        vals = [d["criteria_mean"].get(k, 0.0) for k in keys]
        ax.plot(ang + ang[:1], vals + vals[:1], color=SERIES[i], linewidth=2,
                label=f"{_short(d['design_id'], 26)}  ({d['mean_total']:.1f})")
        ax.scatter(ang, vals, s=14, color=SERIES[i], edgecolors=SURFACE, linewidths=1, zorder=3)
    ax.set_xticks(ang)
    ax.set_xticklabels(labels, fontsize=7.5, color=INK2)
    ax.set_ylim(0, 100)
    ax.set_yticks([25, 50, 75, 100])
    ax.set_yticklabels(["25", "50", "75", "100"], fontsize=7, color=INK2)
    ax.spines["polar"].set_color(GRID)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=2, fontsize=7.5, title="design (mean total)",
              title_fontsize=7.5)
    ax.set_title("Cycle 2 criteria, mean score per design (0-100)", loc="left", pad=18)
    return _save(fig, "criteria_radar", "Cycle 2 criteria per design", root)


def variant_heatmap(mc: dict[str, Any], root: Any = None) -> dict[str, Any] | None:
    ds = mc.get("designs", [])
    variants = mc.get("variants") or sorted({v for d in ds for v in d["by_variant"]})
    if not ds or not variants:
        return None
    _style()
    M = np.array([[d["by_variant"].get(v, {}).get("mean_total", np.nan) for v in variants] for d in ds])
    fig, ax = plt.subplots(figsize=(1.3 * len(variants) + 2.4, 0.42 * len(ds) + 1.4))
    cmap = LinearSegmentedColormap.from_list("seq_blue", SEQ)
    im = ax.imshow(M, cmap=cmap, vmin=np.nanmin(M) if np.isfinite(M).any() else 0,
                   vmax=np.nanmax(M) if np.isfinite(M).any() else 100, aspect="auto")
    lo, hi = im.get_clim()
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            if np.isfinite(M[i, j]):
                dark = (M[i, j] - lo) / max(hi - lo, 1e-9) > 0.55
                ax.text(j, i, f"{M[i, j]:.1f}", ha="center", va="center", fontsize=7.5,
                        color="#ffffff" if dark else INK)
    ax.set_xticks(range(len(variants)))
    ax.set_xticklabels([v.replace("_", "\n") for v in variants], fontsize=7.5)
    ax.set_yticks(range(len(ds)))
    ax.set_yticklabels([_short(d["design_id"], 28) for d in ds], fontsize=7.5)
    ax.grid(False)
    for s in ax.spines.values():
        s.set_visible(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02)
    cb.outline.set_visible(False)
    cb.set_label("mean total score", color=INK2)
    ax.set_title("Mean total score by ensemble variant (worst column = robustness test)", loc="left")
    return _save(fig, "variant_heatmap", "Mean score by design and ensemble variant", root)


def three_run_average(mc: dict[str, Any], root: Any = None) -> dict[str, Any] | None:
    ds = mc.get("designs", [])
    if not ds:
        return None
    _style()
    fig, ax = plt.subplots(figsize=(6.4, 0.45 * len(ds) + 1.3))
    y = np.arange(len(ds))[::-1]
    for yi, d in zip(y, ds):
        p10, p90 = d["three_run_avg_p10"], d["extras"].get("three_run_avg_p90", d["three_run_avg_mean"])
        ax.plot([p10, p90], [yi, yi], color=SERIES[0], linewidth=4, solid_capstyle="round", alpha=0.45)
        ax.plot(d["ci95"], [yi - 0.22, yi - 0.22], color=INK2, linewidth=1.5)
        ax.scatter([d["three_run_avg_mean"]], [yi], s=40, color=SERIES[0], edgecolors=SURFACE, linewidths=1.5,
                   zorder=3)
        ax.text(p90 + 0.8, yi, f"P10 {p10:.1f}", va="center", fontsize=7, color=INK2)
    ax.set_yticks(y)
    ax.set_yticklabels([_short(d["design_id"], 28) for d in ds], fontsize=7.5)
    ax.set_xlabel("Total score")
    ax.grid(axis="y", visible=False)
    from matplotlib.lines import Line2D

    ax.legend(handles=[Line2D([], [], color=SERIES[0], lw=4, alpha=0.45, label="3-run average, P10-P90"),
                       Line2D([], [], color=SERIES[0], marker="o", lw=0, label="3-run average, mean"),
                       Line2D([], [], color=INK2, lw=1.5, label="mean, 95% CI (all runs)")],
              loc="lower left", bbox_to_anchor=(0, 1.02), ncol=3, fontsize=7)
    ax.set_title("What the judges' 3-run average could look like", loc="left", pad=22)
    return _save(fig, "three_run_average", "Distribution of 3-run averages", root)


# --------------------------------------------------------------------------------------
# Sensitivity / optimizer figures
# --------------------------------------------------------------------------------------


def tornado(sens: dict[str, Any], root: Any = None, top: int = 15) -> dict[str, Any] | None:
    ps = [p for p in sens.get("params", []) if p.get("score_low") is not None][:top]
    if not ps:
        return None
    _style()
    base = float(sens.get("baseline_score", 0.0))
    fig, ax = plt.subplots(figsize=(7.0, 0.32 * len(ps) + 1.3))
    y = np.arange(len(ps))[::-1]
    for yi, p in zip(y, ps):
        ax.barh(yi, p["score_low"] - base, left=base, height=0.62, color=LOW_C, linewidth=0)
        ax.barh(yi, p["score_high"] - base, left=base, height=0.62, color=HIGH_C, linewidth=0)
    ax.axvline(base, color=INK, linewidth=1)
    ax.set_yticks(y)
    ax.set_yticklabels([f"{p['assumption']}  {p['param']}" for p in ps], fontsize=7)
    ax.set_xlabel(f"Mean total score (baseline {base:.1f})")
    ax.grid(axis="y", visible=False)
    from matplotlib.patches import Patch

    ax.legend(handles=[Patch(color=LOW_C, label="parameter at LOW bound"),
                       Patch(color=HIGH_C, label="parameter at HIGH bound")],
              loc="lower left", bbox_to_anchor=(0, 1.01), ncol=2, fontsize=7.5)
    ax.set_title(f"Sensitivity ({sens.get('method', 'oat').upper()}): {sens.get('design_id', '')}", loc="left",
                 pad=20)
    return _save(fig, f"tornado_{sens.get('design_id', 'design')}", f"Tornado: {sens.get('design_id', '')}", root)


def pareto_front(opt: dict[str, Any], root: Any = None) -> dict[str, Any] | None:
    pts = opt.get("points", [])
    if not pts:
        return None
    _style()
    fig, axes = plt.subplots(1, 2, figsize=(9.0, 3.6), sharey=True)
    top = set(opt.get("top_designs", []))
    for ax, key, label, scale in ((axes[0], "cost_usd", "Force cost ($M)", 1e-6),
                                  (axes[1], "human_risk", "Human risk (mean Blue casualties)", 1.0)):
        off = [p for p in pts if not p["on_front"]]
        on = [p for p in pts if p["on_front"]]
        ax.scatter([p[key] * scale for p in off], [p["robust_score"] for p in off], s=16, color=NEUTRAL,
                   linewidths=0, label="evaluated design")
        ax.scatter([p[key] * scale for p in on], [p["robust_score"] for p in on], s=30, color=SERIES[0],
                   edgecolors=SURFACE, linewidths=1.5, label="Pareto front", zorder=3)
        for p in pts:
            if p["design_id"] in top and p["design_id"].endswith(("_01", "_02", "_03")):
                ax.annotate(p["design_id"].rsplit("_", 1)[-1], (p[key] * scale, p["robust_score"]),
                            xytext=(4, 4), textcoords="offset points", fontsize=7, color=INK2)
        ax.set_xlabel(label)
    axes[0].set_ylabel("Robust score (mean - λ·std)")
    axes[0].legend(loc="lower right", fontsize=7.5)
    fig.suptitle("Optimizer: robust score vs cost and vs human risk (labels = top-3 rank)", x=0.01, ha="left",
                 fontsize=10, fontweight="bold")
    fig.tight_layout()
    return _save(fig, "pareto_front", "Optimizer Pareto front", root)


def make_all(root: Any = None) -> list[dict[str, Any]]:
    """Render every figure for which results exist. Returns the index entries produced."""
    out = []
    r = results_db.results_root(root)
    mc = results_db.load_json(r / "mc" / "latest.json")
    if mc:
        for f in (score_distributions, criteria_radar, variant_heatmap, three_run_average):
            e = f(mc, root)
            if e:
                out.append(e)
    for p in sorted((r / "sensitivity").glob("*_oat.json")) if (r / "sensitivity").exists() else []:
        e = tornado(results_db.load_json(p), root)
        if e:
            out.append(e)
    opt = results_db.load_json(r / "optimizer" / "latest.json")
    if opt:
        e = pareto_front(opt, root)
        if e:
            out.append(e)
    return out
