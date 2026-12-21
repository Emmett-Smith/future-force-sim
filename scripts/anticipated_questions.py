#!/usr/bin/env python
"""Cycle 3 prep (NEXT_STEPS P2.3): generate likely judge questions for a design from its weakest results.

Reads a summary folder written by scripts/summarize_study.py (designs_summary.csv, by_variant.csv,
by_coa.csv, adaptive/<design>.json), the translation-loss study if present, the OAT sensitivity ranking,
and docs/VALIDATION.md flags, then writes exports/<design>/anticipated_questions.md: each question with the
evidence that answers it (numbers + file paths), weakest first.

Usage: python scripts/anticipated_questions.py --summary results/summary/official_v3 --design hybrid_resilient_official
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VARIANT_Q = {
    "attrition_heavy": "What if combat is bloodier than you assume (higher lethality, Red fights to lower break-points)?",
    "sensor_dominant": "What if whoever sees first wins (kill-chain-driven engine)?",
    "ew_contested": "What happens when your networks are jammed and GNSS is denied?",
    "conservative_autonomy": "What if your uncrewed systems are less capable and reliable than you claim?",
    "translation_loss": "What if the judges' simulator can't represent your autonomy and fire-support doctrine?",
}
COA_Q = {
    "official_hasty": "Red attacks three hours in, before you are set. Can you establish the defense in time?",
    "official_se1_main": "What if Red makes the airport its main effort instead of the Port?",
    "official_valley": "What if Red comes down the Gota valley to the city crossings?",
    "official_southbank": "What if Red bypasses the city crossings via the harbor-mouth bridge?",
    "official_swarm_night": "How do you survive a night attack led by massed Geran-2 swarms and glide bombs?",
    "official_littoral_cyber": "How do you keep the Port working under UUV/USV and cyber attack?",
    "official_three_axes": "What if Red attacks on all three axes at once with no reserve?",
    "official_standard": "Walk us through the package's own Red plan: where is it stopped, and by what?",
}


def _rows(p: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(p.open())) if p.exists() else []


def build(summary: Path, design: str) -> str:
    ds = next((r for r in _rows(summary / "designs_summary.csv") if r["design_id"] == design), None)
    if ds is None:
        raise SystemExit(f"{design} not in {summary}/designs_summary.csv")
    mean = float(ds["mean_total"])
    qs: list[tuple[float, str, str]] = []  # (severity, question, evidence)
    for r in _rows(summary / "by_variant.csv"):
        if r["design_id"] != design or r["variant"] == "baseline":
            continue
        d = float(r["mean_total"]) - mean
        q = VARIANT_Q.get(r["variant"], f"How does the design do under the {r['variant']} assumptions?")
        qs.append((-d, q, f"Model variant `{r['variant']}`: mean {float(r['mean_total']):.1f} ({d:+.1f} vs overall "
                          f"{mean:.1f}), P(win) {float(r['p_win']):.2f}. Source: {summary}/by_variant.csv"))
    for r in _rows(summary / "by_coa.csv"):
        if r["design_id"] != design:
            continue
        d = float(r["mean_total"]) - mean
        q = COA_Q.get(r["coa_id"], f"What if Red follows COA {r['coa_id']}?")
        qs.append((-d, q, f"Red COA `{r['coa_id']}`: mean {float(r['mean_total']):.1f} ({d:+.1f}), P(win) "
                          f"{float(r['p_win']):.2f}, mission {float(r['mission_accomplishment']):.1f}. "
                          f"Source: {summary}/by_coa.csv"))
    adp = summary / "adaptive" / f"{design}.json"
    if adp.exists():
        a = json.loads(adp.read_text())
        worst = a.get("worst") or a.get("best") or {}
        qs.append((10.0, "What is the worst thing Red could do to you, and does the design survive it?",
                   f"Adaptive worst-case Red search: {json.dumps({k: a.get(k) for k in ('standard_score', 'worst_score') if k in a})}; "
                   f"worst plan {json.dumps(worst)[:400]}. Source: {adp}"))
    crit = {k: float(ds[k]) for k in ("mission_accomplishment", "human_risk_survivability", "resource_efficiency",
                                      "speed_responsiveness", "resilience", "force_efficiency_scalability") if ds.get(k)}
    low = min(crit, key=crit.get)
    qs.append((8.0, f"Your weakest Cycle 2 criterion is {low.replace('_', ' ')} ({crit[low]:.0f}/100). Why, and what would you trade to fix it?",
               f"Per-criterion means: {', '.join(f'{k} {v:.0f}' for k, v in crit.items())}; Blue casualties/run "
               f"{float(ds.get('blue_personnel_cas') or 0):.0f}; cost ${float(ds['cost_usd']) / 1e6:,.0f}M. Source: {summary}/designs_summary.csv"))
    qs.append((7.0, "Which assumptions does your result depend on most?",
               "OAT/Sobol ranking: results/sensitivity/*_oat.json, *_sobol.json and ASSUMPTIONS.md (Sensitivity column). "
               "Lead with the top three and the score swing across their bounds."))
    qs.append((6.0, "How do you know the model is credible?",
               "docs/VALIDATION.md: outcome ranges vs ATP 5-0.2-1, Helmbold (RAND R-772), RUSI 2025 and CSIS 2025; "
               "say which magnitudes are high (opposed advance speed, Red losses before culmination, Blue LM kills per launch) "
               "and why the design ranking is robust to them."))
    qs.append((5.0, "Can every system you propose be fielded within five years?",
               "data/fielding.yaml (validator enforces it; D-034). Be ready to defend any near_term or contested entry "
               "(e.g. blue_uas_swarm)."))
    qs.sort(key=lambda q: -q[0])
    lines = [f"# Anticipated Cycle 3 questions: `{design}`", "",
             f"Generated by scripts/anticipated_questions.py from `{summary}` (overall mean {mean:.1f}, P(win) "
             f"{float(ds['p_win']):.2f}, worst variant {ds['worst_variant']} {float(ds['worst_variant_mean']):.1f}). "
             "Weakest results first. Answers must be the team's own words; the evidence line says where the numbers are.", ""]
    for i, (_, q, ev) in enumerate(qs, 1):
        lines += [f"{i}. **{q}**", f"   - Evidence: {ev}", ""]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", default=str(ROOT / "results/summary/official_v3"))
    ap.add_argument("--design", action="append", required=True)
    a = ap.parse_args()
    for d in a.design:
        out = ROOT / "exports" / d / "anticipated_questions.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(build(Path(a.summary), d))
        print("wrote", out)


if __name__ == "__main__":
    main()
