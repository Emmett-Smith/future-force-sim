"""Exports: ASSUMPTIONS.md generation, CSV tables, per-design Markdown evidence summaries, figures.

CLI::

    python -m sim.analytics.export assumptions [--out ASSUMPTIONS.md]   (make assumptions)
    python -m sim.analytics.export tables      # results/tables/*.csv from results/mc/latest.json
    python -m sim.analytics.export figures     # results/figures/*.png|svg (300 dpi)
    python -m sim.analytics.export evidence --design ID|all   # results/evidence/<id>.md
    python -m sim.analytics.export all

ASSUMPTIONS.md is regenerated from code + data (never hand-edit the tables): ModelParams metadata,
ensemble variants, scoring anchors, scenario/Red provenance and platform provenance. The
"Sensitivity" column comes from the latest OAT/Sobol results in results/sensitivity/. Text between
``<!-- MANUAL START -->`` and ``<!-- MANUAL END -->`` in an existing file is preserved.
"""

from __future__ import annotations

import argparse
import csv
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sim.analytics import results_db
from sim.core.contracts import CYCLE2_NAMES, CYCLE2_WEIGHTS
from sim.core.schemas import REPO_ROOT

MANUAL_START, MANUAL_END = "<!-- MANUAL START -->", "<!-- MANUAL END -->"


def _md_cell(x: Any) -> str:
    return str(x).replace("|", "\\|").replace("\n", " ").strip()


def _table(headers: list[str], rows: list[list[Any]]) -> list[str]:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(_md_cell(c) for c in r) + " |" for r in rows]
    return out


def _fmt(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:,.0f}" if abs(v) >= 1000 else f"{v:g}"
    return str(v)


# --------------------------------------------------------------------------------------
# Sensitivity merge
# --------------------------------------------------------------------------------------


def sensitivity_index(root: Any = None) -> dict[str, dict[str, Any]]:
    """param -> {swing (max |swing| over designs), design, rank, st, n_designs}."""
    d = results_db.results_root(root) / "sensitivity"
    out: dict[str, dict[str, Any]] = {}
    if not d.exists():
        return out
    for p in sorted(d.glob("*_oat.json")):
        data = results_db.load_json(p) or {}
        for rank, prm in enumerate(data.get("params", []), 1):
            sw = abs(prm.get("swing") or 0.0)
            cur = out.setdefault(prm["param"], {"swing": -1.0, "n_designs": 0})
            cur["n_designs"] += 1
            if sw > cur["swing"]:
                cur.update(swing=sw, design=data.get("design_id"), rank=rank, sign=prm.get("swing", 0.0))
    for p in sorted(d.glob("*_sobol.json")):
        data = results_db.load_json(p) or {}
        for prm in data.get("params", []):
            if prm.get("ST") is not None:
                cur = out.setdefault(prm["param"], {"swing": -1.0, "n_designs": 0})
                cur["st"] = max(cur.get("st", 0.0), float(prm["ST"]))
    return out


def _sens_text(s: dict[str, Any] | None) -> str:
    if not s:
        return "not yet analysed"
    parts = []
    if s.get("swing", -1) >= 0:
        level = "HIGH" if s["swing"] >= 5 else "medium" if s["swing"] >= 2 else "low"
        parts.append(f"{level}: swing {s['sign']:+.1f} pts low->high (rank {s['rank']}, {s['design']})")
    if "st" in s:
        parts.append(f"Sobol ST {s['st']:.2f}")
    return "; ".join(parts)


# --------------------------------------------------------------------------------------
# ASSUMPTIONS.md
# --------------------------------------------------------------------------------------


def _sources() -> dict[str, Any]:
    try:
        from sim.core.schemas import load_sources

        return load_sources()
    except Exception:
        return {}


def _prov_text(p: Any, sources: dict[str, Any]) -> str:
    if p is None:
        return "MISSING provenance"
    if p.source:
        s = sources.get(p.source)
        if s is None:
            return f"source `{p.source}` (NOT in data/sources.yaml)"
        return f"source `{p.source}`{' (verified)' if s.verified else ' (unverified)'}"
    return f"NOTIONAL - {p.rationale}"


def generate_assumptions(out: str | Path | None = None, root: Any = None) -> Path:
    from sim.analytics.scoring import load_config
    from sim.core.schemas import (
        PLATFORM_DIR,
        CatalogFile,
        ModelParams,
        load_coas,
        load_red_oob,
        load_scenario,
        load_variants,
        numeric_leaves,
    )

    out = Path(out) if out else REPO_ROOT / "ASSUMPTIONS.md"
    manual = ""
    if out.exists():
        old = out.read_text()
        if MANUAL_START in old and MANUAL_END in old:
            manual = old[old.index(MANUAL_START): old.index(MANUAL_END) + len(MANUAL_END)]
    sources = _sources()
    sens = sensitivity_index(root)
    rows = ModelParams.assumption_table()
    n_notional = sum(1 for r in rows if r.get("notional"))
    L: list[str] = [
        "# Assumptions Register",
        "",
        "> GENERATED by `make assumptions` (`python -m sim.analytics.export assumptions`) from code and data on "
        f"{datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}. Do not hand-edit the tables: edit the source "
        "(`sim/core/schemas.py` ModelParams metadata, platform `provenance` blocks, scenario `provenance`, "
        "`sim/analytics/scoring.yaml`) and regenerate. Hand-written notes go between the MANUAL markers.",
        "",
        f"**Summary:** {len(rows)} global model assumptions ({n_notional} notional, {len(rows) - n_notional} "
        f"sourced); sensitivity analysed for {sum(1 for r in rows if r['param'] in sens)} of them. "
        "Sensitivity = OAT swing in mean total Cycle 2 score (0-100) when the parameter moves from its low to "
        "its high bound with everything else at default (standard Red COA, baseline variant, paired seeds); "
        "HIGH >= 5 pts, medium >= 2 pts. Sobol ST = share of score variance attributable to the parameter "
        "including interactions (top-k parameters only).",
        "",
        manual or f"{MANUAL_START}\n{MANUAL_END}",
        "",
        "## 1. Global model parameters (ModelParams)",
        "",
    ]
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault(r.get("group", "general"), []).append(r)
    for g, rs in groups.items():
        L.append(f"### {g}")
        L.append("")
        trs = []
        for r in sorted(rs, key=lambda r: r["assumption"]):
            src = r.get("source")
            prov = (f"source `{src}`" + ("" if src in sources else " (NOT in sources.yaml)")) if src else "NOTIONAL"
            lo, hi = r["bounds"]
            trs.append([r["assumption"], f"`{r['param']}`", r["description"], _fmt(r["default"]),
                        f"{_fmt(lo)} - {_fmt(hi)}", prov, r.get("rationale", ""), _sens_text(sens.get(r["param"]))])
        L += _table(["ID", "Parameter", "Description", "Default", "Range", "Source", "Rationale", "Sensitivity"], trs)
        L.append("")

    L += ["## 2. Model-ensemble variants", "",
          "Each variant is a set of ModelParams overrides representing a plausible way the judges' "
          "representative-parameter engine might behave. A design is robust when it wins in the worst variant.", ""]
    L += _table(["Variant", "Overrides", "Rationale"],
                [[f"`{v.id}` {v.name}", ", ".join(f"{k}={_fmt(x)}" for k, x in v.overrides.items()) or "(none)",
                  v.rationale] for v in load_variants().values()])
    L.append("")

    extra = [(n, f) for n, f in ModelParams.model_fields.items()
             if not (isinstance(f.json_schema_extra, dict) and "assumption" in f.json_schema_extra)]
    L += ["## 3. Fidelity switches and excursion settings (not sensitivity parameters)", ""]
    L += _table(["Field", "Default", "Meaning"], [[f"`{n}`", _fmt(f.default), f.description or ""] for n, f in extra])
    L.append("")

    cfg = load_config()
    scenario = load_scenario()
    L += ["## 4. Scoring model (Cycle 2 mirror)", "",
          "Top-level weights are the published Cycle 2 weights (fixed). Sub-metric weights and normalisation "
          "anchors are the team's notional model (`sim/analytics/scoring.yaml`; scenario `scoring_refs` override). "
          "Formulas: `sim/analytics/scoring.py` docstring and docs/model_notes/analytics.md.", ""]
    L += _table(["Criterion", "Weight", "Sub-metrics (weight)"],
                [[CYCLE2_NAMES[k], f"{CYCLE2_WEIGHTS[k]:.0%}",
                  ", ".join(f"{s} ({w:g})" for s, w in cfg["criteria"][k]["submetrics"].items())]
                 for k in CYCLE2_WEIGHTS])
    L.append("")
    refs = {**cfg["refs"], **scenario.scoring_refs}
    L += _table(["Anchor", "Value", "Origin", "Provenance"],
                [[f"`{k}`", _fmt(float(v)), "scenario.scoring_refs" if k in scenario.scoring_refs else "scoring.yaml",
                  "NOTIONAL - " + (cfg["provenance"]["rationale"] if k not in scenario.scoring_refs else
                                   (scenario.provenance.get("scoring_refs").rationale
                                    if scenario.provenance.get("scoring_refs") else "scenario"))]
                 for k, v in refs.items()])
    L += ["", "Design-level blend: resilience = 0.5 x run proxy + 0.5 x degraded/nominal mission ratio; "
          "scalability = 0.5 x run proxy + 0.5 x scaling score (force at 0.75 / 1.25). Win = Camp AND Port held "
          "at end AND (no PL DELTA crossing OR Red culminated first).", ""]

    L += ["## 5. Scenario provenance", "",
          f"Scenario `{scenario.id}` ({'NOTIONAL' if scenario.notional else 'official'}): {scenario.name}.", ""]
    L += _table(["Item", "Provenance"], [[k, _prov_text(p, sources)] for k, p in scenario.provenance.items()])
    L += [""] + _table(["Blue constraint", "Value"], [[k, _fmt(float(v))] for k, v in scenario.blue_constraints.items()])
    L.append("")
    try:
        oob = load_red_oob(scenario)
        coas = load_coas(scenario)
        L += ["## 6. Red force (OOB and COAs)", "",
              f"OOB `{oob.id}` ({'NOTIONAL' if oob.notional else 'sourced'}), {len(oob.units)} units, "
              f"{sum(u.quantity for u in oob.units)} platforms. COAs: " + ", ".join(f"`{c}`" for c in coas)
              + f" (standard: `{scenario.standard_coa}`).", ""]
        L += _table(["Item", "Provenance"], [[k, _prov_text(p, sources)] for k, p in oob.provenance.items()])
        L.append("")
    except Exception as exc:  # pragma: no cover
        L += ["## 6. Red force", "", f"(could not load: {exc})", ""]

    L += ["## 7. Platform catalog provenance", "",
          "Share of each platform's numeric parameters that are notional vs cited (per-field provenance overrides "
          "the block default).", ""]
    prow = []
    missing_src: set[str] = set()
    for f in sorted(PLATFORM_DIR.glob("*.yaml")):
        try:
            cat = CatalogFile.model_validate(results_db_yaml(f))
        except Exception as exc:
            prow.append([f.name, "(failed to load)", "", "", str(exc)[:120]])
            continue
        for p in cat.platforms:
            leaves = numeric_leaves(p)
            n_not, cited = 0, set()
            for path, _ in leaves:
                pv = p.provenance.lookup(path)
                if pv is None or pv.notional or not pv.source:
                    n_not += 1
                else:
                    cited.add(pv.source)
                    if pv.source not in sources:
                        missing_src.add(pv.source)
            frac = n_not / len(leaves) if leaves else 1.0
            rat = p.provenance.default.rationale if p.provenance.default else ""
            prow.append([f.name, f"`{p.id}` {p.name}", f"{frac:.0%}", ", ".join(sorted(cited)) or "-", rat or ""])
    L += _table(["File", "Platform", "Notional share", "Sources cited", "Default rationale"], prow) if prow else \
        ["(no platform catalog files yet)"]
    L.append("")
    if missing_src:
        L += ["**Cited source ids missing from data/sources.yaml (must be fixed):** "
              + ", ".join(f"`{s}`" for s in sorted(missing_src)), ""]
    L += ["## 8. Analytics method assumptions", ""]
    L += _table(["ID", "Assumption", "Rationale"], [
        ["A-AN-01", "Judges' 3 runs are modelled as 3 draws from one engine variant on the standard COA",
         "The guide says each design is run 3 times against the standardized Red force"],
        ["A-AN-02", "Robust = P(win) >= 0.5 in the worst ensemble variant", "PROMPT section 5.2 definition"],
        ["A-AN-03", "Common random numbers (same seeds) across designs, variants and excursions",
         "Paired comparisons reduce noise in differences and ratios"],
        ["A-AN-04", "Resilience excursions: ew_contested, main-CP loss at H-hour, 50% ISR loss at H-hour",
         "Covers EW/cyber/space degradation and key-node loss named in the Cycle 2 criterion"],
        ["A-AN-05", "Scalability measured at force_scale 0.75 and 1.25", "Guide/brief: performance when scaled +/-25%"],
        ["A-AN-06", "Optimizer objective = mean - 0.5 x std over variants x COAs", "Penalises fragile designs"],
    ])
    L.append("")
    L += _domain_constants_section()
    L += _official_scenario_section()
    out.write_text("\n".join(L) + "\n")
    return out


def _official_scenario_section() -> list[str]:
    """Section 10: assumption entries of the official Scenario Package ingestion (if ingested)."""
    import importlib.util

    script = REPO_ROOT / "scripts" / "ingest_scenario.py"
    if not (REPO_ROOT / "scenario" / "oland_official.yaml").exists() or not script.exists():
        return []
    spec = importlib.util.spec_from_file_location("ingest_scenario", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rows = mod.assumptions("oland_official")
    L = ["", "## 10. Official scenario (Scenario Package ingestion)", "",
         "Values in `scenario/oland_official.yaml` and `scenario/red_oob_official.yaml` that the team INFERRED "
         "(digitised from the package maps or filling a gap it leaves open). Everything else there is tagged "
         "`source: SRC_FF_SCENARIO_PACKAGE` with a page note. Official Red platform values inferred from the threat "
         "matrix are in section 7 (`data/platforms/red_official.yaml`, entries citing the package with a rationale). "
         "Procedure: docs/SCENARIO_INGEST_CHECKLIST.md.", ""]
    L += _table(["ID", "Item", "Assumption (rationale)", "Inferred from"],
                [[f"A-SCN-{i:02d}", f"`{k}`", r, s or "-"] for i, (k, r, s) in enumerate(rows, 1)])
    L.append("")
    return L


def _domain_constants_section() -> list[str]:
    """Section 9: structural constants owned by domain packages (not sensitivity knobs).

    Collected defensively so a missing package never breaks generation (orchestrator addition)."""
    import yaml as _yaml
    L: list[str] = ["## 9. Domain model constants (structural, notional unless cited)", "",
                    "These are fixed modelling constants inside each domain package. They are not part of the "
                    "sensitivity sweep; any of them can be promoted to a ModelParams field if analysis shows it matters.", ""]
    rows: list[list[str]] = []
    try:
        from sim.c2.runtime import c2_assumption_rows
        for r in c2_assumption_rows():
            rows.append([r["assumption"], f"`{r['param']}`", str(r["default"]), r["description"], "NOTIONAL", r["rationale"]])
    except Exception as e:  # pragma: no cover
        rows.append(["A-C2-1x", "c2 constants", "-", f"unavailable: {e}", "-", "-"])
    try:
        from sim.red import doctrine as _d
        for aid, attr, desc in _d.DOCTRINE_ASSUMPTIONS:
            val = getattr(_d, attr, getattr(_d, attr.upper(), "see sim/red/doctrine.py"))
            rows.append([aid, f"`sim.red.doctrine.{attr}`", str(val), desc, "NOTIONAL", "Generic mechanised-offence doctrine abstraction"])
    except Exception as e:  # pragma: no cover
        rows.append(["RD-xx", "red doctrine", "-", f"unavailable: {e}", "-", "-"])
    root = Path(__file__).resolve().parents[2]
    for pkg in ("space", "maritime", "land", "air"):
        f = root / "sim" / "domains" / pkg / "params.yaml"
        if not f.exists():
            continue
        try:
            data = _yaml.safe_load(f.read_text()) or {}
        except Exception:
            continue

        def walk(node: Any, path: str, pkg: str = pkg) -> None:
            if isinstance(node, dict) and "value" in node and ("notional" in node or "source" in node):
                src = node.get("source") or "NOTIONAL"
                rows.append([f"{pkg.upper()}", f"`{path}`", str(node["value"]), "", src, str(node.get("rationale", ""))])
                return
            if isinstance(node, dict):
                for k, v in node.items():
                    walk(v, f"{path}.{k}" if path else str(k), pkg)
        walk(data, pkg)
    L += _table(["ID", "Constant", "Value", "Description", "Source", "Rationale"], rows)
    L += ["", "Cyber/EW constants CE-01..CE-11 are documented in `sim/domains/cyber_ew/common.py` and "
          "`docs/model_notes/cyber_ew.md`; core structural constants (sensor height, signature exponents, "
          "LOC buffer, defence-established test) in `docs/model_notes/core.md`.", ""]
    return L


def results_db_yaml(path: Path) -> Any:
    import yaml

    with open(path) as f:
        return yaml.safe_load(f)


# --------------------------------------------------------------------------------------
# Tables and evidence
# --------------------------------------------------------------------------------------


def tables_dir(root: Any = None) -> Path:
    return results_db.results_root(root) / "tables"


def write_tables(mc: dict[str, Any] | None = None, root: Any = None) -> list[Path]:
    mc = mc or results_db.load_json(results_db.results_root(root) / "mc" / "latest.json")
    if not mc:
        return []
    d = tables_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    keys = list(CYCLE2_WEIGHTS)
    paths = []
    p = d / "designs_summary.csv"
    with open(p, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["design_id", "n", "mean_total", "ci95_lo", "ci95_hi", "std_total", "p_win", "worst_variant",
                    "worst_variant_mean", "robust", "three_run_avg_mean", "three_run_avg_std", "three_run_avg_p10",
                    "cost_usd", "converged", *keys])
        for x in mc["designs"]:
            w.writerow([x["design_id"], x["n"], f"{x['mean_total']:.2f}", f"{x['ci95'][0]:.2f}", f"{x['ci95'][1]:.2f}",
                        f"{x['std_total']:.2f}", f"{x['p_win']:.3f}", x["worst_variant"],
                        f"{x['worst_variant_mean']:.2f}", x["robust"], f"{x['three_run_avg_mean']:.2f}",
                        f"{x['three_run_avg_std']:.2f}", f"{x['three_run_avg_p10']:.2f}", f"{x['cost_usd']:.0f}",
                        x["converged"], *(f"{x['criteria_mean'][k]:.2f}" for k in keys)])
    paths.append(p)
    for table, col in (("by_variant", "variant"), ("by_coa", "coa")):
        p = d / f"{table}.csv"
        with open(p, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["design_id", col, "n", "mean_total", "std_total", "ci_lo", "ci_hi", "p_win", *keys])
            for x in mc["designs"]:
                for g, r in x[table].items():
                    w.writerow([x["design_id"], g, int(r["n"]), f"{r['mean_total']:.2f}", f"{r['std_total']:.2f}",
                                f"{r['ci_lo']:.2f}", f"{r['ci_hi']:.2f}", f"{r['p_win']:.3f}",
                                *(f"{r.get(k, float('nan')):.2f}" for k in keys)])
        paths.append(p)
    return paths


def _find_design_stats(design_id: str, root: Any = None) -> dict[str, Any] | None:
    r = results_db.results_root(root) / "mc"
    cands = [r / "latest.json"] + sorted(r.glob("*/summary.json"), key=lambda p: p.stat().st_mtime, reverse=True) \
        if r.exists() else []
    for p in cands:
        data = results_db.load_json(p) or {}
        for d in data.get("designs", []):
            if d["design_id"] == design_id:
                return {**d, "_source": str(p.relative_to(results_db.results_root(root))),
                        "_variants": data.get("variants"), "_coas": data.get("coas")}
    return None


def evidence_markdown(design_id: str, root: Any = None) -> str:
    from sim.analytics import montecarlo as mc

    L = [f"# Evidence summary: `{design_id}`", "",
         f"_Generated {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')} by sim.analytics.export. "
         "Notional scenario and parameters; see ASSUMPTIONS.md._", ""]
    path = mc.find_design_path(design_id)
    dsg = None
    if path is not None:
        from sim.core.schemas import load_design

        try:
            dsg = load_design(path)
        except Exception as exc:
            L += [f"(design file {path.name} failed to load: {exc})", ""]
    if dsg is not None:
        from sim.core.schemas import load_catalog

        L += [f"**{dsg.name}** - {dsg.description}".strip(), ""]
        if dsg.concept:
            L += [f"Concept: {dsg.concept}", ""]
        try:
            from sim.analytics.optimizer import design_cost_personnel

            cost, pers = design_cost_personnel(dsg, load_catalog())
            L += [f"Elements: {len(dsg.elements)}; platforms: {sum(e.quantity for e in dsg.elements)}; "
                  f"cost (catalog): ${cost / 1e6:,.0f}M; crewed personnel: {pers}; decision points: "
                  f"{len(dsg.decision_points)}.", ""]
        except Exception:
            pass
    s = _find_design_stats(design_id, root)
    if s is None:
        L += ["No Monte Carlo results for this design yet (run `make mc` or POST /api/mc).", ""]
    else:
        ex = s.get("extras", {})
        L += ["## Monte Carlo (Cycle 2 mirror)", "",
              f"Source: `results/{s['_source']}`; {s['n']} main-grid runs over variants "
              f"{', '.join(s.get('_variants') or [])} and Red COAs {', '.join(s.get('_coas') or [])}.", ""]
        L += _table(["Measure", "Value"], [
            ["Mean total score (95% CI)", f"{s['mean_total']:.1f} ({s['ci95'][0]:.1f} - {s['ci95'][1]:.1f})"],
            ["Std of run scores", f"{s['std_total']:.1f}"],
            ["P(win)", f"{s['p_win']:.2f}" + (f" (95% CI {ex['p_win_ci95'][0]:.2f}-{ex['p_win_ci95'][1]:.2f})"
                                               if ex.get("p_win_ci95") else "")],
            ["Worst variant", f"{s['worst_variant']} (mean {s['worst_variant_mean']:.1f})"],
            ["Robust (wins in worst variant)", "YES" if s["robust"] else "no"],
            ["3-run average: mean / std / P10", f"{s['three_run_avg_mean']:.1f} / {s['three_run_avg_std']:.1f} / "
                                                f"{s['three_run_avg_p10']:.1f}"],
            ["Design-level degraded/nominal ratio", _opt(ex.get("design_degraded_ratio"))],
            ["Design-level scaling score", _opt(ex.get("design_scaling_score"))],
            ["Converged (running mean < 1 pt over last 25%)", "yes" if s["converged"] else "no"],
        ])
        L += ["", "### Per criterion", ""]
        L += _table(["Criterion", "Weight", "Mean score"],
                    [[CYCLE2_NAMES[k], f"{CYCLE2_WEIGHTS[k]:.0%}", f"{s['criteria_mean'][k]:.1f}"]
                     for k in CYCLE2_WEIGHTS])
        L += ["", "### By ensemble variant", ""]
        L += _table(["Variant", "n", "Mean", "P(win)"], [[v, int(r["n"]), f"{r['mean_total']:.1f}", f"{r['p_win']:.2f}"]
                                                          for v, r in s["by_variant"].items()])
        L += ["", "### By Red COA", ""]
        L += _table(["COA", "n", "Mean", "P(win)"], [[c, int(r["n"]), f"{r['mean_total']:.1f}", f"{r['p_win']:.2f}"]
                                                      for c, r in s["by_coa"].items()])
        res = ex.get("resilience") or {}
        if res:
            L += ["", "### Resilience excursions (mission score degraded / nominal, paired seeds)", ""]
            L += _table(["Excursion", "Ratio", "Pairs"],
                        [[n, _opt(res.get(f"{n}_ratio")), res.get(f"{n}_pairs", 0)]
                         for n in ("ew", "c2_node_loss", "isr_loss")])
        L.append("")
    sp = results_db.results_root(root) / "sensitivity" / f"{design_id}_oat.json"
    sens = results_db.load_json(sp)
    if sens:
        L += ["## Most influential assumptions (OAT)", "",
              f"Baseline mean score {sens['baseline_score']:.1f} (standard COA, baseline variant).", ""]
        L += _table(["ID", "Parameter", "Low -> score", "High -> score", "Swing"],
                    [[p["assumption"], p["param"], f"{p['low']:g} -> {p['score_low']:.1f}",
                      f"{p['high']:g} -> {p['score_high']:.1f}", f"{p['swing']:+.1f}"] for p in sens["params"][:10]])
        L.append("")
    ev = results_db.load_json(results_db.results_root(root) / "optimizer" / "evidence" / f"{design_id}.json")
    if ev:
        L += ["## Optimizer provenance", "",
              f"Rank {ev.get('rank')} of run; robust {ev.get('robust', 0):.1f} (mean {ev.get('mean', 0):.1f}, "
              f"std {ev.get('std', 0):.1f}, lambda {ev.get('lam')}); cost ${ev.get('cost', 0) / 1e6:,.0f}M; "
              f"on Pareto front: {ev.get('on_front')}. Genome: "
              + ", ".join(f"{k}={v}" for k, v in (ev.get("params") or {}).items() if v not in (0, 1.0, "keep")), ""]
    L += ["## Figures", "", "See `results/figures/` (score_distributions, criteria_radar, variant_heatmap, "
          "three_run_average, tornado_<design>, pareto_front).", "",
          "## Caveats", "", "- Scenario, Red force and most parameters are notional (ASSUMPTIONS.md).",
          "- The judges' engine is unknown; scores are a robustness estimate across an ensemble, not a prediction.",
          ""]
    return "\n".join(L)


def _opt(v: Any) -> str:
    return "n/a" if v is None else f"{float(v):.2f}"


def write_evidence(design_ids: Sequence[str] | str = "all", root: Any = None) -> list[Path]:
    if design_ids == "all":
        mcj = results_db.load_json(results_db.results_root(root) / "mc" / "latest.json") or {}
        design_ids = [d["design_id"] for d in mcj.get("designs", [])]
    d = results_db.results_root(root) / "evidence"
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for i in design_ids:
        p = d / f"{i}.md"
        p.write_text(evidence_markdown(i, root))
        out.append(p)
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m sim.analytics.export")
    ap.add_argument("what", choices=["assumptions", "tables", "figures", "evidence", "all"])
    ap.add_argument("--out", default=None, help="ASSUMPTIONS.md path (assumptions)")
    ap.add_argument("--design", default="all", help="design id or 'all' (evidence)")
    a = ap.parse_args(argv)
    if a.what in ("assumptions", "all"):
        print(f"wrote {generate_assumptions(a.out)}")
    if a.what in ("tables", "all"):
        print("wrote " + ", ".join(str(p) for p in write_tables()) or "no MC results")
    if a.what in ("figures", "all"):
        from sim.analytics import figures

        made = figures.make_all()
        print(f"wrote {len(made)} figures to {figures.fig_dir()}: " + ", ".join(m["name"] for m in made))
    if a.what in ("evidence", "all"):
        ids: Sequence[str] | str = "all" if a.design == "all" else a.design.split(",")
        print("wrote " + ", ".join(str(p) for p in write_evidence(ids)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
