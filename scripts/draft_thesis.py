"""Draft the thesis and abstract for one design from the simulator's data (DRAFT for the team).

Usage:
    .venv/bin/python scripts/draft_thesis.py --design hybrid_resilient
        [--summary results/summary/official_v4]   (default: official_v4, else official_v3)
        [--compare results/summary/official_v3]   (default: the previous _v<N-1> study; 'none' to skip)
        [--scenario oland_official] [--out exports] [--no-figures]

Writes exports/<design>/thesis_draft.md and exports/<design>/abstract_draft.md (+ .docx copies if
python-docx is installed; otherwise Markdown only) and two small result figures in
exports/<design>/thesis_figures/.

What it does (plain language). It reads the design (sim.core.catalog.get_design), its cost and
personnel (sim.core.design_tools.summarize_design), the five-year fieldability register
(data/fielding.yaml), the Monte Carlo study summary CSVs (designs, variants, Red courses of action),
the adaptive worst-case Red result, the one-at-a-time sensitivity file, the decision points of the
exported Decision Support Matrix (exports/<design>/submission/), the verified source registry
(data/sources.yaml) and the assumption ids in ASSUMPTIONS.md. It then fills a fixed text skeleton
mapped to the Cycle 1 rubric (Evaluation Framework p. 3: 15/25/25/20/15). Every number in the text
comes from those files; nothing is typed in by hand. Every cited source must be `verified: true`
in data/sources.yaml and every cited assumption id must exist in ASSUMPTIONS.md, or the script
stops. The abstract is counted and must be <= 500 words.

Two further rules (21 Dec 2026). (1) Ranking check: every design is compared with the same design in the
previous calibration's study (official_v3 when drafting from official_v4; Table 4), so the draft states
which designs were robust in both and which lead only under the recalibrated Red. (2) Framing: the
narrative follows the design ("crewed_core" when crewed platforms are at least half of the defending
elements, else "uncrewed_forward"), so an autonomy-heavy design is not described as a crewed core. Inputs
that predate the study (worst-case Red, sensitivity) are flagged and their numbers are not quoted.

It is a DRAFT generated with AI assistance. The team must rewrite it in their own words and verify
every number (Competitor Guide pp. 9-10; Student Code of Conduct sections 1-3).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

ABSTRACT_MAX_WORDS = 500  # Competitor Guide p. 8; Submission Template p. 1-2; Eval Framework p. 2
WORDS_PER_PAGE_DOUBLE = 275  # rule of thumb: 12-pt, double-spaced, 1-inch margins, US Letter
TEAM_PARAGRAPH_WORDS = 60  # page-budget allowance for each "[[Team: your ...]]" paragraph still to be written
TEAM_NOTE = "> **Team: rewrite in your own words; verify every number.**"
OFFICIAL_PAGE = "https://www.vanderbilt.edu/national-security/research-challenge/"

# Short labels for the official Red courses of action (ids from scenario/red_coas_official.yaml).
COA_LABELS = {
    "official_standard": "Package plan (main effort E20 to the Port, SE1 to the airport)",
    "official_se1_main": "Main effort shifts west to the airport",
    "official_valley": "SE1 down the valley to the city crossings",
    "official_southbank": "Main effort via the harbor-mouth bridge",
    "official_swarm_night": "Night attack led by massed Geran-2 strikes",
    "official_littoral_cyber": "Port-focused maritime and cyber effort",
    "official_hasty": "Hasty attack at H+3 h before Blue is set",
    "official_three_axes": "All companies forward on three axes, no reserve",
}
VARIANT_LABELS = {
    "baseline": "Baseline",
    "attrition_heavy": "Attrition-heavy",
    "sensor_dominant": "Sensor-dominant",
    "ew_contested": "EW-contested",
    "conservative_autonomy": "Conservative autonomy",
    "translation_loss": "Translation loss (generic autonomy)",
    "doctrine_generic": "Doctrine not modelled (DS/GS off)",
}
AXIS_LABELS = {"AA_SOUTH": "eastern E20 avenue (main-effort axis)", "AA_NORTH": "west bank toward the airport (K1)",
               "AA_CENTRAL": "valley road", "AA_SOUTHBANK": "harbor-mouth bridge route"}
AUTONOMY_LABELS = {
    "human_directed": "crewed / human-directed",
    "human_in_the_loop": "human-in-the-loop",
    "human_on_the_loop": "human-on-the-loop",
    "autonomous_within_constraints": "autonomous within constraints",
}


# ------------------------------------------------------------------------------------------------
# Data loading
# ------------------------------------------------------------------------------------------------


def rel(p: Path) -> str:
    """Path relative to the repository root when inside it, else absolute."""
    try:
        return str(Path(p).resolve().relative_to(ROOT))
    except ValueError:
        return str(p)


def _read_csv(p: Path) -> list[dict[str, str]]:
    with p.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _f(x: Any) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return float("nan")


def default_summary_dir() -> Path:
    for name in ("official_v4", "official_v3"):
        p = ROOT / "results" / "summary" / name
        if (p / "designs_summary.csv").exists():
            return p
    raise FileNotFoundError("no results/summary/official_v4 or official_v3 with designs_summary.csv")


def study_label_for(design_id: str, rows: list[dict[str, str]], scenario_id: str) -> str:
    """Which row label the study uses for this design. Studies before v4 label the official
    (repositioned) layout `<id>_official` (D-046); v4 and later use the plain id."""
    ids = {r["design_id"] for r in rows}
    layout = ROOT / "data" / "designs" / scenario_id / f"{design_id}.yaml"
    if layout.exists() and f"{design_id}_official" in ids:
        return f"{design_id}_official"
    if design_id in ids:
        return design_id
    if f"{design_id}_official" in ids:
        return f"{design_id}_official"
    raise KeyError(f"design {design_id!r} not in study ({sorted(ids)})")


def load_assumption_ids() -> set[str]:
    text = (ROOT / "ASSUMPTIONS.md").read_text(encoding="utf-8")
    return set(re.findall(r"\|\s*(A-[A-Z0-9]+-\d+)\s*\|", text))


def load_dsm_detail(xlsx: Path) -> dict[int, dict[str, str]]:
    """DP # -> {if, and, then, who, fallback, delays} from the BLUFOR DSM sheet (openpyxl optional)."""
    try:
        import openpyxl
    except ImportError:
        return {}
    if not xlsx.exists():
        return {}
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    if "BLUFOR DSM" not in wb.sheetnames:
        return {}
    out: dict[int, dict[str, str]] = {}
    header: list[str] | None = None
    for row in wb["BLUFOR DSM"].iter_rows(values_only=True):
        cells = ["" if c is None else str(c).strip() for c in row]
        if header is None:
            if "DP #" in cells and "If" in cells:
                header = cells
            continue
        rec = dict(zip(header, cells, strict=False))
        try:
            n = int(float(rec.get("DP #", "")))
        except ValueError:
            continue
        out[n] = {"if": rec.get("If", ""), "and": rec.get("And", ""), "then": rec.get("Then", ""),
                  "who": rec.get("Who decides", ""), "fallback": rec.get("Fallback", ""),
                  "delays": rec.get("Delays / Rules", ""), "name": rec.get("Decision point", "")}
    return out


def study_start_ts(study: str) -> float | None:
    """Start time of a production study from its log (`== <date> START <study>`), if present."""
    log = ROOT / "results" / f"{study}.log"
    if not log.exists():
        return None
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines()[:5]:
        m = re.match(r"^== (.+?) START ", line)
        if m:
            try:
                return dt.datetime.strptime(m.group(1), "%a %b %d %H:%M:%S %Z %Y").timestamp()
            except ValueError:
                parts = m.group(1).split()
                try:
                    return dt.datetime.strptime(" ".join(parts[:4] + parts[-1:]), "%a %b %d %H:%M:%S %Y").timestamp()
                except ValueError:
                    return None
    return None


@dataclass
class Ctx:
    design_id: str
    scenario_id: str
    summary_dir: Path
    out_dir: Path
    design: Any = None
    catalog: dict[str, Any] = field(default_factory=dict)
    scenario: Any = None
    summary: Any = None
    warnings_: list[str] = field(default_factory=list)
    rows: list[dict[str, str]] = field(default_factory=list)
    label: str = ""
    row: dict[str, str] = field(default_factory=dict)
    variants: dict[str, dict[str, str]] = field(default_factory=dict)
    coas: dict[str, dict[str, str]] = field(default_factory=dict)
    study: str = ""
    n_variants: int = 0
    n_coas: int = 0
    n_seeds: int = 0
    adaptive: dict[str, Any] | None = None
    adaptive_path: Path | None = None
    adaptive_note: str = ""
    sens: dict[str, Any] | None = None
    sens_path: Path | None = None
    fielding: dict[str, dict[str, Any]] = field(default_factory=dict)
    manifest: dict[str, Any] | None = None
    dsm: dict[int, dict[str, str]] = field(default_factory=dict)
    sources: dict[str, Any] = field(default_factory=dict)
    assumption_ids: set[str] = field(default_factory=set)
    red_units: int = 0
    red_platforms: Counter = field(default_factory=Counter)
    cited_sources: list[str] = field(default_factory=list)
    cited_assumptions: list[str] = field(default_factory=list)
    figures: list[tuple[str, str]] = field(default_factory=list)  # (relative path, caption)
    notes_for_team: list[str] = field(default_factory=list)
    sub_dir: Path | None = None
    framing: str = "crewed_core"  # "crewed_core" | "uncrewed_forward" (from the design, see design_framing)
    adaptive_stale: bool = False
    sens_design: str = ""
    sens_stale: bool = False
    cmp_dir: Path | None = None  # previous calibration's study summary (official_v3 when drafting from v4)
    cmp_study: str = ""
    cross: list[dict[str, Any]] = field(default_factory=list)  # per design: this study vs previous study

    # -- citation helpers (validated: verified sources / existing assumption ids only) ----------
    def src(self, sid: str, where: str = "") -> str:
        s = self.sources.get(sid)
        if s is None or not s.verified:
            raise ValueError(f"source {sid} is not a verified entry of data/sources.yaml")
        if sid not in self.cited_sources:
            self.cited_sources.append(sid)
        n = self.cited_sources.index(sid) + 1
        return f"[{n}{', ' + where if where else ''}]"

    def pkg(self, pages: str) -> str:
        return self.src("SRC_FF_SCENARIO_PACKAGE", pages)

    def a(self, *ids: str) -> str:
        for i in ids:
            if i not in self.assumption_ids:
                raise ValueError(f"assumption id {i} not in ASSUMPTIONS.md")
            if i not in self.cited_assumptions:
                self.cited_assumptions.append(i)
        return "(" + ", ".join(ids) + ")"


def refine_means(rows: list[dict[str, str]], by_variant: list[dict[str, str]]) -> None:
    """designs_summary.csv rounds means to 2 decimals, so a value like 83.75 is ambiguous at one
    decimal. The run-weighted mean of the by-variant means (same runs) breaks the tie; it is used only
    when it agrees with the CSV value to within the rounding (0.006)."""
    for r in rows:
        vs = [v for v in by_variant if v["design_id"] == r["design_id"]]
        n = sum(_f(v["n"]) for v in vs)
        if not vs or not n:
            continue
        m = sum(_f(v["n"]) * _f(v["mean_total"]) for v in vs) / n
        if abs(m - _f(r["mean_total"])) < 0.006:
            r["mean_total"] = f"{m:.4f}"


def refine_pwin(rows: list[dict[str, str]]) -> None:
    """P(win) is a share of n runs but the CSVs round it to 3 decimals (0.905 could be 304/336 =
    0.9048); snap it back to the nearest k/n so two-decimal text matches the study log."""
    for r in rows:
        n = _f(r.get("n"))
        if n == n and n > 0:
            r["p_win"] = f"{round(_f(r['p_win']) * n) / n:.6f}"


def default_compare_dir(summary_dir: Path) -> Path | None:
    """The previous calibration's study, for the cross-calibration check: official_v3 when drafting
    from official_v4 (any `<name>_v<N>` folder compares with `<name>_v<N-1>` if it exists)."""
    m = re.match(r"^(.*_v)(\d+)$", summary_dir.name)
    if not m:
        return None
    prev = summary_dir.parent / f"{m.group(1)}{int(m.group(2)) - 1}"
    return prev if (prev / "designs_summary.csv").exists() else None


def design_framing(c: Ctx) -> str:
    """'crewed_core' when crewed platforms are at least half of the defending (battle-position)
    elements, else 'uncrewed_forward'. Chooses which narrative the draft uses."""
    tot = crewed = 0
    for e in c.design.elements:
        if getattr(e.mission, "value", str(e.mission)) != "defend":
            continue
        tot += int(e.quantity)
        crewed += int(e.quantity) if c.catalog[e.platform].crewed else 0
    return "crewed_core" if tot and crewed / tot >= 0.5 else "uncrewed_forward"


def build_cross(c: Ctx) -> None:
    """Per design in this study: mean, P(win), robustness, worst variant and casualties, next to the
    same design (official layout) in the previous calibration's study."""
    prev_rows = _read_csv(c.cmp_dir / "designs_summary.csv") if c.cmp_dir else []
    prev_var = _read_csv(c.cmp_dir / "by_variant.csv") if c.cmp_dir else []
    refine_means(prev_rows, prev_var)
    refine_pwin(prev_rows)
    refine_pwin(prev_var)
    if prev_rows:
        c.cmp_study = prev_rows[0].get("study", c.cmp_dir.name)
    for r in c.rows:
        x: dict[str, Any] = {"id": r["design_id"], "mean": _f(r["mean_total"]), "p_win": _f(r["p_win"]),
                             "robust": r["robust"] == "True", "worst": r["worst_variant"],
                             "cas": _f(r.get("blue_personnel_cas")), "cost": _f(r.get("cost_usd"))}
        try:
            lab = study_label_for(r["design_id"], prev_rows, c.scenario_id) if prev_rows else None
        except KeyError:
            lab = None
        if lab:
            pr = next(q for q in prev_rows if q["design_id"] == lab)
            pv = {q["variant"]: q for q in prev_var if q["design_id"] == lab}
            x.update(prev_label=lab, prev_mean=_f(pr["mean_total"]), prev_p_win=_f(pr["p_win"]),
                     prev_robust=pr["robust"] == "True", prev_worst=pr["worst_variant"],
                     prev_ca_p_win=_f(pv.get("conservative_autonomy", {}).get("p_win")))
        c.cross.append(x)
    c.cross.sort(key=lambda x: -x["mean"])


def load_context(design_id: str, summary_dir: Path, scenario_id: str, out_root: Path,
                 compare_dir: Path | None = None) -> Ctx:
    from sim.core.catalog import get_catalog, get_design, get_red_oob, get_scenario
    from sim.core.design_tools import load_fielding, summarize_design, validate_design
    from sim.core.schemas import load_sources

    c = Ctx(design_id=design_id, scenario_id=scenario_id, summary_dir=summary_dir,
            out_dir=out_root / design_id)
    c.design = get_design(design_id, scenario_id)
    c.catalog = get_catalog()
    c.scenario = get_scenario(scenario_id)
    c.summary = summarize_design(c.design, c.catalog, c.scenario)
    errors, c.warnings_ = validate_design(c.design, c.catalog, c.scenario)
    if errors:
        raise ValueError(f"design {design_id} fails validation: {errors}")
    c.fielding = load_fielding()
    c.sources = load_sources()
    c.assumption_ids = load_assumption_ids()

    oob = get_red_oob(c.scenario)
    c.red_units = len(oob.units)
    for u in oob.units:
        c.red_platforms[u.platform] += int(u.quantity)

    c.rows = _read_csv(summary_dir / "designs_summary.csv")
    refine_means(c.rows, _read_csv(summary_dir / "by_variant.csv"))
    refine_pwin(c.rows)
    c.label = study_label_for(design_id, c.rows, scenario_id)
    c.row = next(r for r in c.rows if r["design_id"] == c.label)
    c.study = c.row.get("study", summary_dir.name)
    c.variants = {r["variant"]: r for r in _read_csv(summary_dir / "by_variant.csv") if r["design_id"] == c.label}
    c.coas = {r["coa_id"]: r for r in _read_csv(summary_dir / "by_coa.csv") if r["design_id"] == c.label}
    refine_pwin(list(c.variants.values()))
    refine_pwin(list(c.coas.values()))
    c.n_variants, c.n_coas = len(c.variants), len(c.coas)
    n = int(_f(c.row["n"]))
    c.n_seeds = n // max(1, c.n_variants * c.n_coas)
    c.framing = design_framing(c)
    c.cmp_dir = compare_dir if compare_dir is not None else default_compare_dir(summary_dir)
    build_cross(c)
    top = summary_dir.parent / f"{summary_dir.name}_top" / "designs_summary.csv"
    if top.exists():
        tops = ", ".join(f"`{r['design_id']}` {_f(r['mean_total']):.1f} (P(win) {_f(r['p_win']):.2f})"
                         for r in _read_csv(top))
        c.notes_for_team.append(f"A later optimizer re-run on this calibration ({rel(top.parent)}, study "
                                f"{_read_csv(top)[0].get('study', '')}) found {tops}. Not used in this draft's tables; "
                                "cite it separately if you discuss the optimizer.")

    # Adaptive worst-case Red on the official scenario. results/adaptive_official/<label>.json is
    # authoritative; <summary>/adaptive/ is used only if it was run against official COAs (some
    # summary folders hold a copy of the older notional-scenario search).
    summary_mtime = study_start_ts(c.study) or (summary_dir / "designs_summary.csv").stat().st_mtime
    for p in (ROOT / "results" / "adaptive_official" / f"{c.label}.json", summary_dir / "adaptive" / f"{c.label}.json"):
        if not p.exists():
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        if not str(d.get("standard_coa", "")).startswith("official"):
            c.notes_for_team.append(f"{rel(p)} is a notional-scenario search (standard COA "
                                    f"{d.get('standard_coa')}); not used.")
            continue
        c.adaptive, c.adaptive_path = d, p
        when = dt.datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        if p.stat().st_mtime < summary_mtime:
            c.adaptive_stale = True
            c.adaptive_note = (f"written {when}, BEFORE study {c.study} started: it comes from an earlier model "
                               "version, so the draft does not quote its numbers; re-run scripts/adaptive_red.py")
            c.notes_for_team.append(f"Worst-case Red file {rel(p)} predates study {c.study}: numbers not quoted.")
        else:
            c.adaptive_note = f"written {when}, during or after the {c.study} pipeline"
        break
    if c.adaptive is None:
        c.notes_for_team.append("No official-scenario adaptive worst-case Red result found for this design.")

    for p in (ROOT / "results" / "sensitivity" / f"{design_id}_oat.json",
              ROOT / "results" / "sensitivity" / "baseline_balanced_oat.json"):
        if p.exists():
            c.sens, c.sens_path = json.loads(p.read_text(encoding="utf-8")), p
            c.sens_design = str(c.sens.get("design_id", p.stem.replace("_oat", "")))
            c.sens_stale = p.stat().st_mtime < summary_mtime
            if c.sens_design != design_id:
                c.notes_for_team.append(f"No sensitivity run for {design_id}; the draft quotes {rel(p)} "
                                        f"({c.sens_design}) and says so.")
            break

    sub = c.out_dir / "submission"
    if not (sub / "submission_manifest.json").exists():
        sub = ROOT / "exports" / design_id / "submission"
    c.sub_dir = sub
    man = sub / "submission_manifest.json"
    if man.exists():
        c.manifest = json.loads(man.read_text(encoding="utf-8"))
        c.dsm = load_dsm_detail(sub / c.manifest.get("files", {}).get("dsm", ""))
    else:
        c.notes_for_team.append(f"No {rel(man)}: run scripts/export_submission.py --design "
                                f"{design_id} first so the decision points match the DSM numbering.")
    return c


# ------------------------------------------------------------------------------------------------
# Formatting helpers
# ------------------------------------------------------------------------------------------------


def money(x: float) -> str:
    return f"${x / 1e6:,.0f}M"


def pct(x: float, nd: int = 0) -> str:
    return f"{100 * x:.{nd}f}%"


def short_name(name: str) -> str:
    """Catalog names carry '(…-class, notional)' tags; keep the class hint, drop 'notional'."""
    name = re.sub(r",?\s*notional\b", "", name, flags=re.I)
    name = re.sub(r"\(\s*\)", "", name)
    name = re.sub(r"\(\s*concept\s*\)", "(concept)", name, flags=re.I)
    return re.sub(r"\s+", " ", name).strip()


def el_kind(c: Ctx, el: Any) -> str:
    p = c.catalog[el.platform]
    if p.crewed:
        return "crewed"
    lvl = (el.autonomy or p.default_autonomy)
    lvl = getattr(lvl, "value", lvl)
    return "autonomous" if lvl == "autonomous_within_constraints" else "uncrewed"


def el_level(c: Ctx, el: Any) -> str:
    p = c.catalog[el.platform]
    if p.crewed:
        return "human_directed"
    lvl = (el.autonomy or p.default_autonomy)
    return str(getattr(lvl, "value", lvl))


def position_name(c: Ctx, ref: Any) -> str:
    if ref is None:
        return "-"
    if getattr(ref, "named", None):
        for p in c.scenario.named_positions:
            if p.id == ref.named:
                return p.name or p.id
        return ref.named
    if getattr(ref, "sector", None):
        return f"sector {ref.sector}"
    return "map position"


def md_table(header: list[str], rows: list[list[Any]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(x).replace("|", "/").replace("\n", " ") for x in r) + " |")
    return "\n".join(out)


def first_sentence(s: str, limit: int = 220) -> str:
    s = s.strip()
    m = re.search(r"(?<=[.!?])\s", s)
    s = s[: m.start()] if m else s
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


WORD_RE = re.compile(r"[A-Za-z0-9$€£][^\s]*")


def count_words(text: str) -> int:
    """Words = whitespace-separated tokens that contain a letter or digit, after removing Markdown
    markup (headings, emphasis, links, table pipes). This matches how a word processor counts."""
    t = re.sub(r"`([^`]*)`", r"\1", text)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"[#*_>|]", " ", t)
    return sum(1 for tok in t.split() if re.search(r"[A-Za-z0-9]", tok))


def prose_words(md: str) -> int:
    """Words that count toward the thesis page budget: body prose only (no tables, headings,
    figure lines, team notes, the header block, the AI-use disclosure, references or appendix)."""
    body = md.split("<!-- THESIS BODY START -->", 1)[-1].split("<!-- THESIS BODY END -->", 1)[0]
    keep = []
    for line in body.splitlines():
        s = line.strip()
        if not s or s.startswith(("|", "#", ">", "![", "<!--", "*Figure", "*Table")):
            continue
        keep.append(s)
    text = "\n".join(keep)
    # [[...]] are instructions to the team, not thesis text; a "[[Team: your ...]]" placeholder stands for a
    # paragraph the team still has to write, budgeted at TEAM_PARAGRAPH_WORDS.
    n_team = len(re.findall(r"\[\[Team: your", text))
    text = re.sub(r"\[\[.*?\]\]", " ", text, flags=re.S)
    return count_words(text) + n_team * TEAM_PARAGRAPH_WORDS


# ------------------------------------------------------------------------------------------------
# Figures (matplotlib; static PNGs for the paper; single hue, recommended design labelled)
# ------------------------------------------------------------------------------------------------

INK, INK2, GRID, BLUE, GREY = "#191919", "#666666", "#e6e6e6", "#257de0", "#b3b3b3"


def make_figures(c: Ctx) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        c.notes_for_team.append("matplotlib not installed: no thesis figures generated.")
        return
    figdir = c.out_dir / "thesis_figures"
    figdir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 9, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
                         "ytick.color": INK2, "font.family": "DejaVu Sans"})

    # Figure A: mean score (95% CI) and P(win) per design, two panels (no dual axis).
    rows = sorted(c.rows, key=lambda r: _f(r["mean_total"]))
    names = [r["design_id"] for r in rows]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.0, 0.42 * len(rows) + 1.0), sharey=True,
                                   gridspec_kw={"width_ratios": [1.3, 1]})
    for i, r in enumerate(rows):
        me = r["design_id"] == c.label
        col = BLUE if me else GREY
        m, lo, hi = _f(r["mean_total"]), _f(r["ci95_lo"]), _f(r["ci95_hi"])
        ax1.plot([lo, hi], [i, i], color=col, lw=2, solid_capstyle="round")
        ax1.plot([m], [i], "o", color=col, ms=7, mec="white", mew=1.5)
        ax1.text(m, i + 0.28, f"{m:.1f}", ha="center", va="bottom", color=INK, fontsize=8)
        ax2.barh(i, _f(r["p_win"]), height=0.55, color=col)
        ax2.text(_f(r["p_win"]) + 0.02, i, f"{_f(r['p_win']):.2f}", va="center", color=INK, fontsize=8)
    ax1.set_yticks(range(len(rows)))
    ax1.set_yticklabels([n + ("  (this design)" if n == c.label else "") for n in names])
    ax1.set_xlabel("Mean Cycle 2 mirror score (0-100), 95% CI")
    ax2.set_xlabel("Share of runs won, P(win)")
    ax2.set_xlim(0, 1.15)
    for ax in (ax1, ax2):
        ax.grid(axis="x", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    fig.suptitle(f"All designs, study {c.study} ({c.n_variants} model variants x {c.n_coas} Red COAs x "
                 f"{c.n_seeds} seeds)", color=INK, fontsize=9.5, x=0.02, ha="left")
    fig.tight_layout()
    pa = figdir / "fig_designs.png"
    fig.savefig(pa, dpi=200, bbox_inches="tight")
    plt.close(fig)
    c.figures.append((f"thesis_figures/{pa.name}", "Mean score and P(win) per design in our model "
                      f"(study {c.study}). Notional parameters; relative evidence only."))

    # Figure B: this design by Red COA and by model variant (two panels, same scale).
    coas = sorted(c.coas.items(), key=lambda kv: _f(kv[1]["mean_total"]))
    vars_ = sorted(c.variants.items(), key=lambda kv: _f(kv[1]["mean_total"]))
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.0, 0.36 * max(len(coas), len(vars_)) + 1.2), sharex=True)
    for ax, items, labels in ((ax1, coas, COA_LABELS), (ax2, vars_, VARIANT_LABELS)):
        for i, (_k, r) in enumerate(items):
            m, lo, hi = _f(r["mean_total"]), _f(r["ci_lo"]), _f(r["ci_hi"])
            ax.plot([lo, hi], [i, i], color=BLUE, lw=2, solid_capstyle="round")
            ax.plot([m], [i], "o", color=BLUE, ms=6, mec="white", mew=1.2)
            ax.text(hi + 1.5, i, f"{m:.1f}  (P(win) {_f(r['p_win']):.2f})", va="center", fontsize=7.5, color=INK)
        ax.set_yticks(range(len(items)))
        ax.set_yticklabels([_wrap(labels.get(k, k), 34) for k, _ in items], fontsize=7.5)
        ax.grid(axis="x", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    lo_all = min(_f(r["ci_lo"]) for _, r in coas + vars_)
    ax1.set_xlim(max(0, lo_all - 5), 112)
    ax1.set_title("By Red course of action", fontsize=9, color=INK, loc="left")
    ax2.set_title("By model variant", fontsize=9, color=INK, loc="left")
    ax1.set_xlabel("Mean score, 95% CI")
    ax2.set_xlabel("Mean score, 95% CI")
    fig.tight_layout(w_pad=3.0)
    pb = figdir / "fig_coa_variant.png"
    fig.savefig(pb, dpi=200, bbox_inches="tight")
    plt.close(fig)
    n_c = sorted({int(_f(r["n"])) for _k, r in coas})
    n_v = sorted({int(_f(r["n"])) for _k, r in vars_})
    c.figures.append((f"thesis_figures/{pb.name}", f"{c.design_id}: score by Red course of action "
                      f"({'/'.join(map(str, n_c))} runs each) and by model variant ({'/'.join(map(str, n_v))} runs "
                      f"each), study {c.study}."))


def _wrap(s: str, n: int) -> str:
    words, lines, cur = s.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > n and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    lines.append(cur)
    return "\n".join(lines[:2])


# ------------------------------------------------------------------------------------------------
# Section builders
# ------------------------------------------------------------------------------------------------


def groups(c: Ctx) -> list[tuple[str, list[Any]]]:
    """Element groups as on CONOPS Slide 1 (manifest) or, without it, by mission."""
    els = {e.id: e for e in c.design.elements}
    if c.manifest:
        out = []
        for g in c.manifest["elements"]:
            members = [els[u] for u in g["units"] if u in els]
            if members:
                out.append((g["name"], members))
        return out
    by: dict[str, list[Any]] = {}
    for e in c.design.elements:
        by.setdefault(getattr(e.mission, "value", str(e.mission)), []).append(e)
    return sorted(by.items())


def counts(c: Ctx) -> dict[str, int]:
    k: Counter = Counter()
    for e in c.design.elements:
        k[el_kind(c, e)] += int(e.quantity)
    return dict(k)


def qty_of(c: Ctx, platform_pred) -> int:
    return sum(int(e.quantity) for e in c.design.elements if platform_pred(e.platform))


def dominating(c: Ctx) -> list[dict[str, str]]:
    me = c.row
    return [r for r in c.rows if r["design_id"] != c.label and _f(r["mean_total"]) > _f(me["mean_total"])
            and _f(r["p_win"]) >= _f(me["p_win"])]


def short_study(name: str) -> str:
    """'production_official_v4' -> 'v4' (table headers)."""
    m = re.search(r"(v\d+)$", name or "")
    return m.group(1) if m else (name or "previous")


def me_cross(c: Ctx) -> dict[str, Any]:
    return next(x for x in c.cross if x["id"] == c.label)


def robust_both(c: Ctx) -> list[dict[str, Any]]:
    return [x for x in c.cross if x["robust"] and x.get("prev_robust")]


def higher_scorers(c: Ctx) -> list[dict[str, Any]]:
    me = me_cross(c)
    return [x for x in c.cross if x["id"] != c.label and x["mean"] > me["mean"]]


def calibration_change(c: Ctx) -> str:
    """One clause saying what changed between the two studies (only the documented v3 -> v4 change
    is spelled out; anything else points to DECISIONS.md)."""
    if c.study == "production_official_v4" and c.cmp_study == "production_official_v3":
        return ("we recalibrated three magnitudes toward the published record (D-044): Red now culminates at about "
                "30% losses instead of 45-50%, advances about four times more slowly through defended ground, and "
                "our loitering munitions are half as lethal against armour (plus two scoring refinements, D-043 and "
                "D-045)")
    return "the model changed (see DECISIONS.md)"


def autonomy_dependent(x: dict[str, Any]) -> bool:
    return x.get("worst") == "conservative_autonomy" and x.get("prev_worst", "conservative_autonomy") == \
        "conservative_autonomy"


def names(xs: list[dict[str, Any]]) -> str:
    ids = [f"`{x['id']}`" for x in xs]
    return ids[0] if len(ids) == 1 else ", ".join(ids[:-1]) + " and " + ids[-1]


def calibration_text(c: Ctx) -> str:
    """Section 4 paragraph: does the ranking survive the calibration change?"""
    if not c.cmp_study:
        return ""
    me = me_cross(c)
    both = robust_both(c)
    n_both = sum(1 for x in c.cross if "prev_label" in x)
    a, b = short_study(c.cmp_study), short_study(c.study)
    out = [f"**Does the ranking survive a change in calibration?** Between study `{c.cmp_study}` ({a}) and this one "
           f"({b}), {calibration_change(c)}. Table 4 shows the {n_both} designs scored in both."]
    if me["robust"] and me.get("prev_robust"):
        if len(both) == 1:
            out.append(f"`{c.label}` is the only design that was robust (P(win) at least 0.5 even in its worst model "
                       f"variant) in both calibrations: P(win) {me['prev_p_win']:.2f} in {a} and {me['p_win']:.2f} in {b}.")
        else:
            out.append(f"`{c.label}` is one of {len(both)} designs robust in both calibrations ({names(both)}).")
    elif me["robust"] and "prev_label" in me:
        ca = me.get("prev_ca_p_win")
        out.append(f"`{c.label}` is robust in {b} (P(win) {me['p_win']:.2f}) but was not in {a} (P(win) "
                   f"{me['prev_p_win']:.2f}" + (f"; {ca:.2f} under conservative autonomy" if ca == ca else "") + ").")
    elif not me["robust"]:
        out.append(f"`{c.label}` is not robust in {b} (P(win) {me['p_win']:.2f}).")
    hi = [x for x in higher_scorers(c) if "prev_label" in x and not x.get("prev_robust")]
    if hi:
        dep = all(autonomy_dependent(x) for x in hi)
        out.append(f"{names(hi)} score{'s' if len(hi) == 1 else ''} higher here (" + ", ".join(
            f"{x['mean']:.1f}" for x in hi) + f") but {'was' if len(hi) == 1 else 'were'} not robust in {a} (P(win) "
            + ", ".join(f"{x['prev_p_win']:.2f}" for x in hi) + ")"
            + ". " + ("That lead" if len(hi) == 1 else "Their lead") + " depends on Red being slow and breaking early"
            + (f"; in {a} they failed mainly under conservative autonomy (P(win) " + ", ".join(
                f"{x['prev_ca_p_win']:.2f}" for x in hi) + "), which is still their weakest variant here."
               if dep else "."))
    others = [x for x in both if x["id"] != c.label]
    if others and not (me["robust"] and me.get("prev_robust")):
        out.append(f"The only design{'s' if len(others) > 1 else ''} robust in both calibrations: " + "; ".join(
            f"`{x['id']}` (P(win) {x['prev_p_win']:.2f} in {a}, {x['p_win']:.2f} in {b}; mean {x['mean']:.1f} here, "
            f"{x['cas']:.0f} casualties per run against {me['cas']:.0f} for this design)" for x in others) + ".")
    lost = [x for x in c.cross if x.get("prev_robust") and not x["robust"]]
    if lost:
        out.append(f"{names(lost)} lost robustness (P(win) " + ", ".join(
            f"{x['prev_p_win']:.2f} to {x['p_win']:.2f}" for x in lost) + ").")
    out.append("We therefore use absolute scores only as relative evidence: the ranking moved with a documented "
               "calibration change, and the judges' simulator will have its own Red behaviour.")
    return " ".join(out)


def calibration_table(c: Ctx) -> str:
    a, b = short_study(c.cmp_study), short_study(c.study)
    rows = []
    for x in c.cross:
        if "prev_label" not in x:
            continue
        rows.append([f"`{x['id']}`" + (" (this design)" if x["id"] == c.label else ""),
                     f"{x['prev_mean']:.1f} / {x['prev_p_win']:.2f}", f"{x['mean']:.1f} / {x['p_win']:.2f}",
                     f"{'yes' if x['prev_robust'] else 'no'} / {'yes' if x['robust'] else 'no'}",
                     VARIANT_LABELS.get(x["worst"], x["worst"]).lower(), f"{x['cas']:.0f}"])
    return (f"*Table 4. The same designs under two calibrations (official layouts; {a} = `{c.cmp_study}`, {b} = "
            f"`{c.study}`).*\n\n" + md_table(["Design", f"{a} mean / P(win)", f"{b} mean / P(win)",
                                              f"Robust {a} / {b}", f"Worst variant ({b})",
                                              f"Casualties per run ({b})"], rows))


def calibration_abstract(c: Ctx) -> str:
    """One or two abstract sentences with the cross-calibration caveat."""
    if not c.cmp_study:
        return ""
    me = me_cross(c)
    n = sum(1 for x in c.cross if "prev_label" in x)
    both = robust_both(c)
    rank = 1 + sum(1 for x in c.cross if x["mean"] > me["mean"])
    if me["robust"] and me.get("prev_robust") and len(both) == 1:
        hi = [x for x in higher_scorers(c) if "prev_label" in x and not x.get("prev_robust")]
        s = (f"Of the {_num(n)} designs we compared, it was the only one that stayed robust (won at least half its runs "
             f"in every model variant) both before and after we recalibrated Red to stop earlier and advance more "
             f"slowly.")
        if hi:
            s += (" Uncrewed-heavy designs scored higher after recalibration, but they had failed before it, mainly "
                  "with degraded autonomy, so their lead depends on how Red behaves.")
        return s
    if me["robust"] and "prev_label" in me and not me.get("prev_robust"):
        s = (f"After we recalibrated Red to stop earlier and advance more slowly, it ranked {_ordinal(rank)} of "
             f"{_num(n)} designs; before, it won only {pct(me['prev_p_win'])} of runs, so its advantage depends on "
             "how Red behaves" + (" and on our autonomy assumptions." if autonomy_dependent(me) else "."))
        if both:
            s += f" Only our {design_title(c, both[0]['id'])} design stayed robust under both calibrations." \
                if len(both) == 1 else f" Only {names(both).replace('`', '')} stayed robust under both calibrations."
        return s
    return ""


def design_title(c: Ctx, design_id: str) -> str:
    try:
        from sim.core.catalog import get_design

        return get_design(design_id, c.scenario_id).name.split(" — ")[0].split(" (")[0]
    except Exception:  # noqa: BLE001 - display only
        return design_id


def _and_join(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _ordinal(n: int) -> str:
    return {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", 6: "sixth"}.get(n, f"{n}th")


def dp_no(c: Ctx, prefix: str) -> str | None:
    for r in (c.manifest or {}).get("rows", []):
        if str(r["name"]).lower().startswith(prefix.lower()):
            return str(r["dp_no"])
    return None


def lethal_autonomous(c: Ctx) -> list[str]:
    """Names of armed uncrewed platform classes set to 'autonomous within constraints'."""
    out: list[str] = []
    for e in c.design.elements:
        p = c.catalog[e.platform]
        if not p.crewed and p.weapons and el_level(c, e) == "autonomous_within_constraints":
            nm = short_name(p.name).split(" (")[0].lower()
            nm = re.sub(r"\s+stock$", "", nm)
            nm = nm if nm.endswith("s") else nm + "s"
            if nm not in out:
                out.append(nm)
    return out


def crewed_by_group(c: Ctx) -> str:
    parts = []
    for gname, members in groups(c):
        q = sum(int(e.quantity) for e in members if c.catalog[e.platform].crewed)
        if q:
            parts.append(f"{gname.split(' (')[0].lower()} {q}")
    return ", ".join(parts)


def header_block(c: Ctx, today: str) -> str:
    hi = higher_scorers(c)
    both = robust_both(c)
    lines = [
        f"# THESIS DRAFT: {c.design.name.split(' — ')[0]}",
        "",
        "> **DRAFT generated with AI assistance** by `scripts/draft_thesis.py` (Claude Code, Anthropic) from the "
        "simulator's data on " + today + ". The AI-use disclosure applies (Competitor Guide pp. 9-10; Submission "
        "Template p. 3; Student Code of Conduct section 3). This is scaffolding, not submission text: the team must "
        "rewrite every section in its own words, make the design decisions, and verify every number and citation "
        "against the files named below. Delete this header before submitting.",
        "",
        "**Required format (verify against the current official documents).**",
        "",
        "- Thesis: 5-10 pages, double-spaced; references excluded from the page limit (Competitor Guide p. 8; "
        "Submission Template pp. 1-2; Evaluation Framework p. 2).",
        "- English; 8.5 x 11-inch pages; 12-point font; 1-inch margins; figures, tables and charts may use "
        "8-10-point font (Competitor Guide p. 9, Formatting Requirements).",
        "- Submission Template (pp. 1-3): cover information (force design title, team name, Research Challenge ID, "
        "faculty adviser, student point of contact), abstract, thesis, AI Use Disclosure, References. Its six thesis "
        "content areas are guidance, not mandatory headings; this draft orders them to follow the Cycle 1 rubric.",
        "- Any recognised citation style, applied consistently; sources must be traceable; fabricated citations are "
        "prohibited (Competitor Guide p. 9).",
        "",
        "**Rubric map (Cycle 1, Evaluation Framework p. 3; Competitor Guide p. 11).**",
        "",
        md_table(["Section", "Cycle 1 criterion", "Points", "Submission Template area"], [
            ["1", "Understanding of the Mission & Problem", 15, "1. Central Thesis and Operational Rationale"],
            ["2", "Force Design & Integration", 25, "2. Proposed Force Design; 3. Integration and Dependencies"],
            ["3", "Concept of Operations", 25, "(CONOPS shell + DSM carry the detail)"],
            ["4", "Evidence, Assumptions & Analysis", 20, "4. Evidence, Assumptions, and Analysis"],
            ["5", "Feasibility, Risk & Tradeoffs", 15, "5. Feasibility, Risks, Vulnerabilities, and Tradeoffs"],
            ["6", "(synthesis)", "-", "6. Conclusion"],
        ]),
        "",
        "**Data this draft was built from** (re-run the script after any change):",
        "",
        f"- Design `{c.design_id}`, official layout `data/designs/{c.scenario_id}/{c.design_id}.yaml` "
        f"(scenario `{c.scenario_id}`); narrative framing `{c.framing}`.",
        f"- Monte Carlo study `{c.study}`: `{rel(c.summary_dir)}/` (designs_summary, by_variant, "
        f"by_coa); row label `{c.label}`.",
        (f"- Previous calibration for the ranking check: `{c.cmp_study}` (`{rel(c.cmp_dir)}/`)." if c.cmp_dir
         else "- Previous calibration: none found (no ranking check)."),
        f"- Worst-case Red: `{rel(c.adaptive_path)}` ({c.adaptive_note})." if c.adaptive_path else
        "- Worst-case Red: none found.",
        f"- Sensitivity: `{rel(c.sens_path)}` (design `{c.sens_design}`)." if c.sens_path else "- Sensitivity: none found.",
        "- Decision points: `" + (rel(c.sub_dir / "submission_manifest.json") if c.manifest and c.sub_dir
                                  else "(no submission manifest)") + "` and the DSM workbook.",
        "- Fieldability: `data/fielding.yaml`; sources: `data/sources.yaml` (verified entries only); assumption "
        "ids: `ASSUMPTIONS.md`.",
    ]
    if hi:
        nm = ", ".join(f"`{x['id']}` (mean {x['mean']:.1f}, P(win) {x['p_win']:.3f})" for x in hi)
        txt = (f"> **DECISION FOR THE TEAM.** In study `{c.study}`, {nm} score{'s' if len(hi) == 1 else ''} higher than "
               f"`{c.label}` (mean {_f(c.row['mean_total']):.1f}, P(win) {_f(c.row['p_win']):.3f}) on mean score.")
        if both and c.cmp_study:
            txt += (f" Only {names(both)} {'is' if len(both) == 1 else 'are'} robust in both `{c.cmp_study}` and "
                    f"`{c.study}`; the higher scorers that were not robust before the recalibration depend on Red behaving "
                    "as recalibrated, and before it they failed mainly under conservative autonomy (section 4, Table 4).")
        txt += (" This draft argues for the design it was asked to draft; section 5 lists the arguments for and "
                "against. Decide which design you submit and say why, or regenerate with `--design <id>`.")
        lines += ["", txt]
    if c.notes_for_team:
        lines += ["", "**Generator notes:**", ""] + [f"- {n}" for n in c.notes_for_team]
    lines += ["", "---", "", "## Cover information (Submission Template p. 1)", "",
              f"- Force Design Title: {c.design.name.split(' — ')[0]}  [[team: final title]]",
              "- Team Name: [[Team name]]", "- Research Challenge ID: [[assigned Team ID from the registration "
              "confirmation email (Competitor Guide p. 8)]]", "- Faculty Adviser: [[Name]]",
              "- Student Point of Contact: [[Name and email]]", ""]
    return "\n".join(lines)


def sec_mission(c: Ctx) -> str:
    rp = c.red_platforms
    ifv = rp.get("red_bmp2m", 0) + rp.get("red_bmp1ksh", 0)
    tanks = rp.get("red_t90m", 0) + rp.get("red_t90m_plow", 0)
    claim = ("a crewed core on the decisive ground, wrapped in uncrewed layers that attrit Red before it reaches "
             "people, defeats the E20 main effort and keeps the Camp, Port and airport working"
             if c.framing == "crewed_core" else
             "uncrewed systems take the first contact and most of the attrition on the avenues of approach, so a "
             "small crewed force in depth can hold the Camp, Port and airport with far fewer people exposed")
    s = [
        "## 1. The mission and the problem",
        "",
        f"Starting on 18 November 2026, Joint Force Next conducts an area defense centered on Camp Oland to deny "
        f"the enemy advance and ensure friendly access to key terrain {c.pkg('p. 6')}. The Camp is co-located with "
        f"the Port of Oland (K2), Arnland's only deep-water port on its western coast {c.pkg('p. 4')}, and our "
        f"aviation flies from Oland Airport (K1) about five miles away; both are key terrain, and the Port is where "
        f"additional forces will enter {c.pkg('p. 6')}. The end state: we hold the "
        f"Camp and the Port with capability to spare, Torrike cannot break through and must retrograde, and "
        f"civilian damage is limited {c.pkg('p. 7')}. The judges score the same four things: key terrain, Red's "
        f"offensive, Blue combat power and infrastructure {c.src('SRC_FF_EVAL_FRAMEWORK', 'pp. 3-4')}.",
        "",
        f"The threat is the Torrike 1133 Mechanized Infantry Battalion, about 20 miles north of Oland and preparing "
        f"to seize the Port {c.pkg('p. 5')}. In our transcription of its task organisation {c.pkg('pp. 9-27')} it has "
        f"{c.red_units} units, including about {ifv} BMP-class infantry fighting vehicles, {tanks} T-90 tanks, "
        f"engineers, artillery and FPV and ISR drones. Higher-echelon enablers add "
        f"{rp.get('red_ka52', 0)} Ka-52 helicopters, glide-bomb and missile strikes from protected airspace, "
        f"{rp.get('red_geran2', 0)} Geran-2 one-way attack drones, uncrewed vessels and cyber attacks on "
        f"ports {c.pkg('pp. 6, 23-27')}. Red's plan is a main effort down the eastern E20 avenue to the Port, a "
        f"supporting effort down the west bank to the airport, and a reserve following the main effort "
        f"{c.pkg('pp. 10-22')}. We assume all enablers are approved, the harder case {c.a('A-SCN-33')}, and, as the "
        f"package lists no Red jammers, test jamming only as a model variant {c.a('A-SCN-34')}.",
        "",
        f"Three constraints shape the design: lethal force only against positively identified Torrike forces under "
        f"the Law of War {c.pkg('pp. 5-6')}, protecting civilians and infrastructure {c.pkg('p. 7')}; systems fielded "
        f"within five years {c.pkg('p. 3')}; and a fast targeting cycle synchronising human, crewed, uncrewed and "
        f"autonomous decisions {c.pkg('p. 7')}. The problem is to stop a mechanised battalion while drones and glide "
        f"bombs strike the Camp, the Port and our positions, without putting people where the strikes land.",
        "",
        f"**Central claim.** [[Team: your claim in one or two sentences, e.g.: {claim}.]]",
        "",
        TEAM_NOTE,
    ]
    return "\n".join(s)


def sec_force(c: Ctx) -> str:
    sm = c.summary
    tab_rows = []
    for gname, members in groups(c):
        agg: dict[str, int] = {}
        kinds: Counter = Counter()
        for e in members:
            nm = short_name(c.catalog[e.platform].name)
            agg[nm] = agg.get(nm, 0) + int(e.quantity)
            kinds[el_kind(c, e)] += int(e.quantity)
        tab_rows.append([gname, "; ".join(f"{q} {nm}" for nm, q in agg.items()),
                         ", ".join(f"{v} {kk}" for kk, v in sorted(kinds.items()))])
    tab = md_table(["Element (CONOPS Slide 1)", "Composition", "Crewed / uncrewed / autonomous"], tab_rows)
    lv = Counter()
    for e in c.design.elements:
        lv[el_level(c, e)] += int(e.quantity)
    levels = ", ".join(f"{v} {AUTONOMY_LABELS.get(kk, kk)}" for kk, v in sorted(lv.items(), key=lambda kv: -kv[1]))
    fires = [e for e in c.design.elements if getattr(e.mission, "value", "") == "strike"
             and c.catalog[e.platform].crewed]
    ds = [e.name for e in fires if getattr(e.relationship, "value", "") == "DS"]
    gs = [e.name for e in fires if getattr(e.relationship, "value", "") == "GS"]
    kinds_of = Counter(str(getattr(n.kind, "value", n.kind)) for n in c.design.c2_nodes)
    cps = [n.name for n in c.design.c2_nodes if str(getattr(n.kind, "value", n.kind)).endswith("cp")]
    n_relay, n_aero = kinds_of.get("relay", 0), kinds_of.get("aerostat", 0)
    roe = c.scenario.roe
    lm = qty_of(c, lambda p: p.startswith("blue_lm_"))
    swarm = qty_of(c, lambda p: p == "blue_uas_swarm")
    ugv_armed = qty_of(c, lambda p: p == "blue_ugv_armed_medium")
    ugv_isr = qty_of(c, lambda p: p == "blue_ugv_isr_small")
    uas = qty_of(c, lambda p: p.startswith("blue_uas_g"))
    satcom = qty_of(c, lambda p: p == "blue_pleo_satcom")
    n_mech = sum(1 for e in c.design.elements if e.platform == "blue_ifv"
                 and getattr(e.mission, "value", "") == "defend")
    s = [
        "## 2. Force design and integration",
        "",
        f"The force has {sm.n_platforms} platforms in {sm.n_elements} elements, plus {len(c.design.c2_nodes)} command "
        f"and relay nodes. {sm.crewed_platforms} platforms are crewed and {sm.uncrewed_platforms} uncrewed "
        f"({pct(sm.uncrewed_fraction)}; this count includes {lm} loitering munitions and {satcom} SATCOM terminals), "
        f"with {sm.personnel} personnel (crews plus dismounted infantry). The catalog "
        f"cost is {money(sm.cost_usd)}, using notional class-level costs, not prices {c.a('A-SCN-22')}. Table 1 uses "
        f"the element names from CONOPS Slide 1.",
        "",
        "*Table 1. Force composition (quantity and platform class; loitering munitions are counted as munitions).*",
        "",
        tab,
        "",
    ]
    if c.framing == "crewed_core":
        s += [
            f"**Crewed core.** {_num(n_mech).capitalize()} mechanised infantry companies hold the avenues Red will use, "
            "the strongest on the E20 main-effort axis, with a tank and attack-helicopter reserve, artillery, rockets, "
            "mortars, city infantry and engineers. People are where judgment is needed: holding ground, "
            "counterattacking, and using lethal force near the city.",
            "",
            f"**Uncrewed depth.** {uas} ISR aircraft and {ugv_isr} ISR ground robots watch the approaches. "
            f"{ugv_armed} armed UGVs hold the obstacle belts, and {lm} loitering munitions and {swarm} swarm packages "
            f"strike in the rural engagement area, to find and hurt Red before it reaches crewed positions (authority "
            f"levels: {levels}).",
            "",
        ]
    else:
        s += [
            f"**Uncrewed forward.** {ugv_armed} armed UGVs hold the forward positions on the avenues of "
            f"approach, supervised by human operators (human-on-the-loop). {uas} ISR aircraft and {ugv_isr} ISR "
            f"ground robots watch the approaches, and {lm} loitering munitions and {swarm} swarm packages strike Red in "
            f"the rural engagement area. Machines take the first contact, where Red's drones, artillery and glide "
            f"bombs land (authority levels: {levels}).",
            "",
            f"**Crewed in depth.** Only {sm.crewed_platforms} platforms are crewed ({crewed_by_group(c)}), with "
            f"{sm.personnel} personnel. People hold the city, form the reserve, run air defense and command, and keep "
            "the decisions that commit crewed forces.",
            "",
        ]
    links = f"{n_relay} relays" + (f" and {n_aero} aerostat relay{'s' if n_aero > 1 else ''}" if n_aero else "")
    sup = ""
    if ds:
        sup += f" The {', '.join(ds).lower()} {'is' if len(ds) == 1 else 'are'} in direct support of the forward companies"
    if gs:
        sup += ("; the " if ds else " The ") + f"{' and '.join(gs).lower()} {'is' if len(gs) == 1 else 'are'} in general support"
    if sup:
        sup += f" {c.a('A-C2-08', 'A-C2-09')}."
    s += [
        f"**Command and dependencies.** Command runs through {_num(len(cps))} command posts ({', '.join(cps)}), "
        f"connected by {links} and {satcom} proliferated-LEO SATCOM terminals, with assured PNT.{sup} The critical "
        f"dependency is the sensor-network-shooter chain, so every uncrewed element has a lost-link rule.",
        "",
    ]
    la = lethal_autonomous(c)
    dp4 = dp_no(c, "Release autonomous")
    zones = ", ".join(roe.autonomous_engagement_zones or [])
    s += [
        "**Rules for autonomy.** Every lethal engagement requires positive identification. No Blue indirect fire "
        "goes into urban areas, and the Port and power plant are no-strike areas. "
        + (f"Only the {' and '.join(la)} are set to engage without a human link, and only inside the rural "
           f"engagement area ({zones}). " if la else
           f"No armed system engages without a human link except inside the rural engagement area ({zones}). ")
        + "Every other uncrewed engagement needs a live link to a human operator"
        + (f"; when the network degrades, the commander's pre-delegated decision DP {dp4} lets the other armed "
           f"uncrewed systems engage autonomously in the same area. " if dp4 else ". ")
        + f"This is our reading of the package ROE {c.a('A-SCN-21')}. DoD Directive 3000.09 sets U.S. "
        f"policy on autonomy in weapon systems {c.src('SRC_DODD_3000_09_2023')}. [[Team: map our levels to its "
        f"definitions.]]",
        "",
        "**How integration creates advantage.** [[Team: your paragraph. Suggested logic: "
        + ("uncrewed layers buy time and attrition; obstacles hold Red under observed fire; the crewed core and "
           "reserve decide the fight; air defense keeps the Camp, Port and airport working.]]"
           if c.framing == "crewed_core" else
           "persistent uncrewed sensing finds Red early; loitering munitions and armed UGVs attrit it at the "
           "obstacle belts; human operators supervise many machines from protected command posts; the crewed "
           "reserve is committed only once Red is weakened; air defense keeps the Camp, Port and airport working.]]"),
        "",
        TEAM_NOTE,
    ]
    return "\n".join(s)


def sec_conops(c: Ctx) -> str:
    s = ["## 3. Concept of operations", ""]
    phases = (c.manifest or {}).get("phases", [])
    if phases:
        s.append(f"The operation has {len(phases)} phases, shown on CONOPS Slide 2: " + "; ".join(
            f"({p['no']}) {p['name'].lower()}, {p['start'][0].lower() + p['start'][1:]}" for p in phases) + ".")
        s.append("")
    main = [e for e in c.design.elements if getattr(e.mission, "value", "") == "defend"]
    bp = Counter()
    for e in main:
        bp[position_name(c, e.position).split(" (")[0]] += int(e.quantity)
    has_eng = any(e.platform == "blue_engineer_squad" for e in c.design.elements)
    has_obst = any(e.platform == "blue_obstacle_system" for e in c.design.elements)
    dp2 = dp_no(c, "Commit the reserve")
    s += [
        "**Phase 1, screen and shape.** Air, ground, space and passive RF sensors watch the three avenues; "
        + ("engineers prepare obstacle belts; " if has_eng else
           "remote obstacle systems prepare the obstacle belts; " if has_obst else "")
        + f"air defenses cover the Camp, Port and airport; fires and loitering munitions strike Red artillery, command "
        f"posts and reconnaissance as soon as they are found (key tasks i-ii) {c.pkg('p. 7')}.",
        "",
        "**Phase 2, main defense.** Defending platforms (counts in brackets) are concentrated at " + ", ".join(
            f"{k} [{v}]" for k, v in bp.most_common(4)) + ". When Red crosses the forward line, the obstacle belt "
        "on its axis holds it under observed fire and uncrewed strike; the reserve is "
        + (f"committed on the DP {dp2} trigger (Table 2)." if dp2 else "committed when the main effort is fixed."),
        "",
        f"**Phase 3, counterattack and consolidate.** When Red's main effort stalls short of PL CHARLIE at or "
        f"below its assessed break-point {c.a('A-RED-01', 'A-RED-02')}, the reserve counterattacks to restore the "
        f"battle positions and the uncrewed screen re-forms; there is no pursuit beyond Arnland's borders "
        f"{c.pkg('p. 5')}.",
        "",
    ]
    if c.manifest:
        rows = []
        for r in c.manifest["rows"]:
            d = c.dsm.get(int(r["dp_no"]), {})
            trig = first_sentence(d.get("if", ""), 80)
            rows.append([r["dp_no"], r["name"] + (" (required)" if r.get("required") else ""),
                         trig or "(see DSM)", r["who"]])
        s += ["*Table 2. Decision points (numbers match the DSM workbook and the CONOPS Slide 2 markers; the full "
              "If / And / Then, fallback and delays are in the DSM).*", "",
              md_table(["DP", "Decision", "Trigger (If)", "Who decides"], rows), ""]
        who = Counter(r["who"] for r in c.manifest["rows"])
        prop = [str(r["dp_no"]) for r in c.manifest["rows"] if r.get("proposed")]
        s += [
            f"Of the {len(c.manifest['rows'])} decisions, " + _and_join(
                [f"{v} {'is' if v == 1 else 'are'} {k.lower()}" for k, v in who.most_common()]) +
            ". People keep every decision that commits crewed forces or changes the phase; extra machine authority "
            "is pre-delegated only for a degraded network, only in the rural engagement area, and is reversible. "
            "Every decision has a lost-comms default."
            + (f" DPs {' and '.join(prop)} are team proposals that the simulator does not model as decisions."
               if prop else ""),
            "",
        ]
    branch = [str(k) for k, d in sorted(c.dsm.items()) if "Branches: If the REDFOR main effort is on the Western"
              in d.get("then", "")]
    dp6 = dp_no(c, "Transfer command")
    s += ["**Adapting to events:**", ""]
    if branch:
        s.append(f"- Red shifts west to the airport: the DSM branches of DPs {', '.join(branch)} switch the reserve, "
                 "ISR and obstacle effort to the western avenue.")
    if dp6:
        s.append(f"- Main CP lost or cyber-denied: the alternate CP takes command (DP {dp6}).")
    s += ["- Early attack before Blue is set: [[Team: no DSM row covers this (the hardest Red course of action in our "
          "runs); add one, or explain the default.]]", ""]
    sub = c.sub_dir or (c.out_dir / "submission")
    pngs = sorted(sub.glob("*_slide1_force_design.png")) + sorted(sub.glob("*_slide2_concept.png"))
    if pngs:
        s += ["<!-- Optional figures (the CONOPS already carries them; each costs ~0.5 page): "
              + ", ".join(f"submission/{p.name}" for p in pngs) + " -->", ""]
    s.append(TEAM_NOTE)
    return "\n".join(s)


SENS_GLOSS = {
    "autonomy_pk_mult": "uncrewed kill probability", "autonomy_pd_mult": "uncrewed detection",
    "red_ad_mult": "Red air defense", "pk_mult": "overall lethality", "visibility_ref_km": "visibility",
    "c2_processing_s": "staff processing time", "track_quality_window_s": "track quality",
    "track_current_s": "track staleness",
}


def sec_evidence(c: Ctx) -> str:
    r, v = c.row, c.variants
    n = int(_f(r["n"]))
    base = _f(v.get("baseline", {}).get("mean_total"))
    delta = {k: _f(v[k]["mean_total"]) - base for k in v if k != "baseline"}
    tl, dg, ca = delta.get("translation_loss"), delta.get("doctrine_generic"), delta.get("conservative_autonomy")
    coas_sorted = sorted(c.coas.items(), key=lambda kv: _f(kv[1]["mean_total"]))
    hardest = coas_sorted[:2]
    easiest = coas_sorted[-1]
    s = [
        "## 4. Evidence, assumptions and analysis",
        "",
        f"**Method.** We built a Monte Carlo wargame model of the official scenario to compare designs, not to "
        f"predict the judges' scores. Detection and kill probability tables and attrition coefficients give a "
        f"representative abstraction in the tradition of Lanchester "
        f"{c.src('SRC_LANCHESTER_1916', 'sect. 27')} and standard combat modelling {c.src('SRC_WASHBURN_KRESS_2009')}. "
        f"Red follows the package plan or one of {c.n_coas - 1} variations (our assumptions). Runs are scored on "
        f"our mirror of the Cycle 2 criteria {c.src('SRC_FF_EVAL_FRAMEWORK', 'pp. 3-4')} under {c.n_variants} "
        f"model variants that bracket how a different engine might behave. A win means Blue holds the Camp and Port "
        f"and Red did not cross the city crossings before culminating {c.a('A-SCN-10')}.",
        "",
        f"**Results.** Study `{c.study}` had {n} runs per design ({c.n_variants} variants x {c.n_coas} Red courses of "
        f"action x {c.n_seeds} seeds). The design's mean score was {_f(r['mean_total']):.1f}/100 (95% CI "
        f"{_f(r['ci95_lo']):.1f}-{_f(r['ci95_hi']):.1f}), and it won {pct(_f(r['p_win']), 1)} of runs"
        + f", with P(win) of at least {min(_f(x['p_win']) for x in v.values()):.2f} in every model variant"
        + f". Its worst variant was {VARIANT_LABELS.get(r['worst_variant'], r['worst_variant']).lower()} "
        f"({_f(r['worst_variant_mean']):.1f}). The judges average three runs per design "
        f"{c.src('SRC_FF_EVAL_FRAMEWORK', 'p. 3')}; the 10th percentile of our three-run averages is "
        f"{_f(r['three_run_avg_p10']):.1f}. Criterion scores: Mission {_f(r['mission_accomplishment']):.0f}, Human "
        f"risk {_f(r['human_risk_survivability']):.0f}, Resources {_f(r['resource_efficiency']):.0f}, Speed "
        f"{_f(r['speed_responsiveness']):.0f}, Resilience {_f(r['resilience']):.0f}, Force efficiency "
        f"{_f(r['force_efficiency_scalability']):.0f}" + _weakest(r) + ".",
        "",
        "The hardest Red courses of action were " + " and ".join(
            f"“{COA_LABELS.get(k, k)}” ({_f(x['mean_total']):.1f}, P(win) {_f(x['p_win']):.2f})"
            for k, x in hardest)
        + ". The easiest was "
          f"“{COA_LABELS.get(easiest[0], easiest[0])}” ({_f(easiest[1]['mean_total']):.1f})"
        + (": a Red that spreads its effort is defeated easily." if easiest[0] == "official_three_axes" else "."),
        "",
    ]
    if c.adaptive and not c.adaptive_stale:
        w = c.adaptive["worst_coa"]
        s += [
            f"**Worst-case Red.** An adaptive search over Red's axis, timing, split and intensity "
            f"({c.adaptive['evaluations']} plans x {c.adaptive['seeds_per_eval']} seeds) found that the worst plan was a "
            f"{w.get('attack_type')} attack at H+{_f(w.get('h_hour_h')):.0f} h on the "
            f"{AXIS_LABELS.get(w.get('main_axis'), w.get('main_axis'))}. It lowered the score from "
            f"{c.adaptive['standard_score']:.1f} against the package plan (same seeds) to {c.adaptive['worst_score']:.1f}"
            + (": an early attack on the main axis is the threat to plan against." if _f(w.get("h_hour_h")) <= 4
               else "."),
            "",
        ]
    elif c.adaptive_stale:
        s += ["**Worst-case Red.** [[Team: the adaptive worst-case Red search for this design predates study "
              f"`{c.study}`; re-run `scripts/adaptive_red.py` on the official scenario before quoting a worst case.]]",
              ""]
    if tl is not None:
        txt = (f"**Does the advantage survive the judges' translation?** The judges may use generic parameters "
               f"{c.src('SRC_FF_EVAL_FRAMEWORK', 'p. 4')}. Generic autonomy values changed our mean by {tl:+.1f} points")
        txt += f"; dropping the DS/GS doctrine, by {dg:+.1f}." if dg is not None else "."
        if ca is not None:
            cpw = _f(v["conservative_autonomy"]["p_win"])
            txt += (f" Conservative autonomy (lower uncrewed detection, kill probability and reliability) changed it "
                    f"by {ca:+.1f} points, with P(win) {cpw:.2f}")
            if c.framing == "crewed_core" and cpw >= 0.5:
                txt += ": the crewed core holds even if autonomy disappoints."
            elif r["worst_variant"] == "conservative_autonomy":
                txt += ": this is the design's weakest variant, so its result rests most on our autonomy assumptions."
            else:
                txt += "."
        s += [txt, ""]
    if c.sens:
        top = sorted(c.sens["params"], key=lambda p: -abs(_f(p["swing"])))[:4]
        for p in top:
            c.a(p["assumption"])
        notional_scn = c.sens_path.stat().st_mtime < dt.datetime(2026, 12, 20, 12).timestamp()
        when = dt.datetime.fromtimestamp(c.sens_path.stat().st_mtime).strftime("%d %b %Y")
        gloss = ", ".join(SENS_GLOSS.get(p["param"], p["param"]) for p in top)
        other = c.sens_design and c.sens_design != c.design_id
        all_notional = all(_assumption_is_notional(p["assumption"]) for p in top)
        stale_txt = (f"[[Team: this analysis ({when}) was run on the notional scenario before the official one "
                     "was ingested; re-run it on the official scenario before quoting swings.]]" if notional_scn else
                     f"[[Team: this analysis ({when}) predates study `{c.study}`; re-run it before quoting swings.]]"
                     if c.sens_stale else "")
        tail = ("All are notional and logged in ASSUMPTIONS.md." if all_notional else
                "Their values and sources are logged in ASSUMPTIONS.md.")
        ids = "; ".join(f"{p['assumption']} ({_f(p['swing']):+.1f})" for p in top) if not stale_txt else \
            ", ".join(p["assumption"] for p in top)
        s += [
            "**Which assumptions matter most.** A one-at-a-time sensitivity analysis"
            + (f" of `{c.sens_design}` (none has been run for this design)" if other else "")
            + f" ranked {ids} highest: {gloss}. {tail} {stale_txt}".rstrip(),
            "",
        ]
    cal = calibration_text(c)
    if cal:
        s += [cal, "", calibration_table(c), ""]
    s += [
        f"**How credible is the model?** Before that recalibration, an official-scenario study had loss-exchange "
        f"ratios inside or just below the range CSIS reports for Ukraine "
        f"{c.src('SRC_CSIS_BATTLEFIELD_WOES_2025', 'pp. 2, 11')} and doctrinal unopposed march rates "
        f"{c.src('SRC_ATP_5_0_2_1_2020', 'p. 218')}. The three recalibrated magnitudes were the ones that disagreed with "
        f"break-point data {c.src('SRC_RAND_R772_HELMBOLD_1971', 'pp. v-vi, 91')}{c.src('SRC_RUSI_TACTICAL_2025', 'p. 8')}, "
        f"doctrinal opposed advance rates {c.src('SRC_ATP_5_0_2_1_2020', 'p. 219')} and field reports on drone "
        f"lethality {c.src('SRC_RUSI_TACTICAL_2025', 'p. 10')}. The sources support the direction of each change, not "
        f"its exact value, and the benchmark comparison has not yet been repeated on this study.",
        "",
        f"**Established versus assumed.** Red's composition and capabilities are the package's established "
        f"planning assumptions {c.pkg('p. 3')}. The map scale and terrain {c.a('A-SCN-03', 'A-SCN-04')}, weather "
        f"{c.a('A-SCN-20')}, objective weights {c.a('A-SCN-07')}, scoring anchors {c.a('A-SCN-23')} and the "
        f"36-hour window {c.a('A-SCN-24')} are ours, as are most Blue performance values (notional, each with a "
        f"rationale).",
        "",
    ]
    for path, cap in c.figures:
        if path.endswith("fig_designs.png") and c.cross and c.cmp_study:
            s += [f"<!-- Optional figure (Table 4 carries the same comparison; ~0.4 page): ![{cap}]({path}) -->", ""]
            continue
        s += [f"![{cap}]({path})", f"*Figure: {cap}*", ""]
    s.append(TEAM_NOTE)
    return "\n".join(s)


def _weakest(r: dict[str, str]) -> str:
    crit = {"Mission": "mission_accomplishment", "Human risk": "human_risk_survivability",
            "Resources": "resource_efficiency", "Speed": "speed_responsiveness", "Resilience": "resilience",
            "Force efficiency": "force_efficiency_scalability"}
    k = min(crit, key=lambda kk: _f(r[crit[kk]]))
    cas = f"{_f(r['blue_personnel_cas']):.0f} Blue casualties per run"
    return f"; {k.lower()} is weakest" + (f" ({cas})" if k == "Human risk" else f"; {cas}")


_NOTIONAL_CACHE: dict[str, bool] = {}


def _assumption_is_notional(aid: str) -> bool:
    if not _NOTIONAL_CACHE:
        for line in (ROOT / "ASSUMPTIONS.md").read_text(encoding="utf-8").splitlines():
            m = re.match(r"\|\s*(A-[A-Z0-9]+-\d+)\s*\|", line)
            if m:
                _NOTIONAL_CACHE[m.group(1)] = "NOTIONAL" in line.upper()
    return _NOTIONAL_CACHE.get(aid, False)


def sec_feasibility(c: Ctx) -> str:
    sm = c.summary
    plats = sorted({e.platform for e in c.design.elements} | {n.platform for n in c.design.c2_nodes if n.platform})
    st = Counter(c.fielding.get(p, {}).get("status", "unknown") for p in plats)
    near = [p for p in plats if c.fielding.get(p, {}).get("status") == "near_term"]
    near_txt = []
    for p in near:
        f = c.fielding[p]
        cite = " " + c.src(f["source"]) if f.get("source") else " (team judgement)"
        near_txt.append(f"{short_name(c.catalog[p].name).split(' (')[0]}"
                        f"{' (contested)' if f.get('contested') else ''}{cite}")
    lm_src = "".join(c.src(c.fielding[p]["source"]) for p in ("blue_lm_small", "blue_lm_large")
                     if p in plats and c.fielding.get(p, {}).get("source"))
    r = c.row
    ca = c.variants.get("conservative_autonomy", {})
    me = me_cross(c) if c.cross else {}
    crewed = c.framing == "crewed_core"
    s = [
        "## 5. Feasibility, risks and tradeoffs",
        "",
        f"**Fieldability.** Of the {len(plats)} platform classes, {st.get('fielded', 0)} are in service today as a "
        f"class and {st.get('near_term', 0)} are near-term: " + "; ".join(near_txt) + ". None is beyond five years, "
        f"as the package requires {c.pkg('p. 3')}. The loitering munitions are classes in current production "
        f"{lm_src}. [[Team: justify the contested swarm package, or replace it with more loitering munitions and "
        f"show the score change.]]",
        "",
        f"**Resources.** The design costs {money(sm.cost_usd)} in our notional catalog and needs {sm.personnel} "
        f"personnel; its resource and force-efficiency scores are {_f(r['resource_efficiency']):.0f} and "
        f"{_f(r['force_efficiency_scalability']):.0f}. Sustainment (trucks, "
        f"resupply UGVs, charging stations) sits at the Camp under the air-defense umbrella.",
        "",
        "*Table 3. Main risks and how the design responds.*",
        "",
    ]
    risk_rows = [
        ["Glide-bomb, Geran-2 and FPV strikes on crewed positions and the Camp",
         f"{_f(r['blue_personnel_cas']):.0f} casualties per run; human-risk score {_f(r['human_risk_survivability']):.0f}",
         ("Layered SHORAD, MRAD and C-UAS; dispersal; uncrewed systems forward [[team: more?]]" if crewed else
          "Crewed elements kept in depth under SHORAD, MRAD and C-UAS; machines forward [[team: more?]]")],
        ["Early attack on the main axis",
         (f"worst-case Red score {c.adaptive['worst_score']:.1f}" if c.adaptive and not c.adaptive_stale else
          "hasty-attack results in section 4 [[team: re-run worst-case Red]]"),
         "Main belt and strongest element on the E20; uncrewed screen gives warning"],
        ["Autonomy performs worse than assumed",
         (f"score {_f(ca.get('mean_total')):.1f}, P(win) {_f(ca.get('p_win')):.2f}" if ca else "-"),
         ("The crewed core still wins most runs in the conservative-autonomy variant" if crewed else
          "Crewed reserve and city infantry; operators can take back control [[team: is that enough?]]")],
    ]
    if me.get("prev_label"):
        risk_rows.append(["Red fights on longer and advances faster than in our recalibration",
                          f"{short_study(c.cmp_study)} calibration: P(win) {me['prev_p_win']:.2f}, "
                          f"{'robust' if me['prev_robust'] else 'not robust'}",
                          ("Robust under both calibrations (Table 4)" if me["prev_robust"] else
                           "[[Team: what changes if Red does not break early?]]")])
    risk_rows += [
        ["Network loss (jamming, cyber, CP destroyed)", f"resilience score {_f(r['resilience']):.0f}",
         f"{_num(len([n for n in c.design.c2_nodes if str(getattr(n.kind, 'value', n.kind)).endswith('cp')])).capitalize()}"
         f" CPs, relays, aerostat, pLEO SATCOM; lost-link rules"
         + (f"; DP {dp_no(c, 'Transfer command')}" if dp_no(c, "Transfer command") else "")],
        ["Heavier attrition than we assume",
         f"attrition-heavy {_f(c.variants.get('attrition_heavy', {}).get('mean_total')):.1f}",
         "Reserve; prepared positions; obstacle belts"],
    ]
    s += [md_table(["Risk or vulnerability", "Effect in our model", "Response in the design"], risk_rows), ""]
    if crewed:
        s += [
            f"**Tradeoffs.** The main tradeoff is human risk against robustness. The crewed core held in every model "
            f"variant (P(win) at least {min(_f(x['p_win']) for x in c.variants.values()):.2f}) but puts people where "
            f"Red's drones and glide bombs land; an uncrewed-heavy force risks fewer people and costs less but rests "
            f"on unbenchmarked autonomy assumptions and on how Red behaves. Our model's Blue casualties are high by "
            f"historical standards {c.src('SRC_RAND_R772_HELMBOLD_1971', 'p. 91')}, so read them only as comparisons "
            f"between designs.",
            "",
        ]
    else:
        ref = [x for x in robust_both(c) if x["id"] != c.label]
        s += [
            f"**Tradeoffs.** The main tradeoff is human risk against dependence on assumptions. Keeping people back "
            f"cuts Blue casualties to {_f(r['blue_personnel_cas']):.0f} per run"
            + (f" (against {ref[0]['cas']:.0f} for `{ref[0]['id']}`)" if ref else "")
            + f", but the mission then rests on unbenchmarked autonomy values (P(win) {_f(ca.get('p_win')):.2f} under "
            f"conservative autonomy) and on Red breaking early"
            + (f" (P(win) {me['prev_p_win']:.2f} in the {short_study(c.cmp_study)} calibration)"
               if me.get("prev_label") else "")
            + f". Casualty figures should be read only as comparisons between designs; our model's Blue losses are "
            f"high by historical standards {c.src('SRC_RAND_R772_HELMBOLD_1971', 'p. 91')}.",
            "",
        ]
    s += _alternatives(c)
    s.append(TEAM_NOTE)
    return "\n".join(s)


def _alternatives(c: Ctx) -> list[str]:
    """Section 5 paragraph on higher-scoring or more robust alternatives, from the study data."""
    r = c.row
    hi = higher_scorers(c)
    both = [x for x in robust_both(c) if x["id"] != c.label]
    me = me_cross(c)
    if not hi and not both:
        return []
    from sim.core.catalog import get_design
    from sim.core.design_tools import summarize_design

    def brief(x: dict[str, Any]) -> str:
        try:
            alt = summarize_design(get_design(x["id"], c.scenario_id), c.catalog, c.scenario)
            return f"{pct(alt.uncrewed_fraction)} uncrewed, {alt.personnel} personnel, {money(alt.cost_usd)}"
        except Exception:  # noqa: BLE001 - optional detail only
            return money(x["cost"])

    a = short_study(c.cmp_study) if c.cmp_study else ""
    out: list[str] = []
    if hi:
        top = hi[0]
        txt = (f"**Higher-scoring alternatives in our own model.** `{top['id']}` ({brief(top)}) scored "
               f"{top['mean']:.1f} with P(win) {top['p_win']:.3f} and {top['cas']:.0f} casualties per run, against "
               f"{_f(r['mean_total']):.1f}, {_f(r['p_win']):.3f} and {_f(r['blue_personnel_cas']):.0f} for this design"
               + (f"; {names(hi[1:])} also scored higher (Table 4)." if len(hi) > 1 else "."))
        args = []
        if me.get("prev_robust") and "prev_label" in top and not top.get("prev_robust"):
            args.append(f"under the {a} calibration `{top['id']}` was not robust (P(win) {top['prev_p_win']:.2f}"
                        + (f", {top['prev_ca_p_win']:.2f} under conservative autonomy"
                           if top.get("prev_ca_p_win") == top.get("prev_ca_p_win") else "")
                        + ") while this design was, so its lead depends on Red behaving as recalibrated")
        if top["id"].startswith("opt_"):
            args.append("the optimizer searched this same model, so part of its margin is tuning to our own notional "
                        "parameters (an earlier optimizer design lost about 7 points between search and full Monte "
                        "Carlo)")
        if args:
            txt += f" Arguments for submitting `{c.design_id}` anyway: " + "; and ".join(args) + "."
            txt += (f" Against: here `{top['id']}` wins {pct(top['p_win'])} of runs, even under conservative autonomy, "
                    "and the recalibration moved the model toward the published record.")
        out.append(txt + " [[Team: decide and say why.]]")
    if both and not me.get("prev_robust"):
        x = both[0]
        out.append(f"**The robust alternative.** `{x['id']}` ({brief(x)}) is the only design robust in both "
                   f"calibrations (P(win) {x['prev_p_win']:.2f} in {a}, {x['p_win']:.2f} here) but scores "
                   f"{x['mean']:.1f} with {x['cas']:.0f} casualties per run. Submitting `{c.design_id}` is a bet that "
                   f"Red breaks early and that autonomy performs at least at our conservative level. [[Team: decide "
                   f"and say why.]]")
    return [p for t in out for p in (t, "")]


def sec_conclusion(c: Ctx) -> str:
    r = c.row
    me = me_cross(c) if c.cross else {}
    a = short_study(c.cmp_study) if c.cmp_study else ""
    if c.framing == "crewed_core":
        body = (f"The design puts crewed strength where Red's main effort will go, lets uncrewed layers attrit Red "
                f"before it reaches people, and keeps humans on the decisions that matter. In our model it "
                f"won {pct(_f(r['p_win']))} of {int(_f(r['n']))} runs"
                + (" and was the only design robust under both calibrations" if me.get("prev_robust") and
                   len(robust_both(c)) == 1 else "")
                + "; its weaknesses are casualties from air and drone strikes and the need to read Red's main axis "
                "early. The conclusion depends on the package's Red plan holding and on the force being in position "
                "before an early attack.")
    else:
        body = (f"The design keeps people out of the first contact, lets uncrewed systems hold the forward positions "
                f"and do most of the attrition, and keeps humans on the decisions that commit crewed forces. In our "
                f"model it won {pct(_f(r['p_win']))} of {int(_f(r['n']))} runs with "
                f"{_f(r['blue_personnel_cas']):.0f} Blue casualties per run. The conclusion depends on Red stopping "
                f"early and moving slowly through defended ground"
                + (f" (under the {a} calibration it won {pct(me['prev_p_win'])})" if me.get("prev_label") else "")
                + ", and on the uncrewed systems performing at least at our conservative-autonomy level.")
    s = ["## 6. Conclusion", "", body + " [[Team: final synthesis in your words.]]", "", TEAM_NOTE]
    return "\n".join(s)


def sec_ai_and_refs(c: Ctx) -> str:
    s = [
        "## AI Use Disclosure (Submission Template p. 3)",
        "",
        "[[Team: paste and edit the paragraph from docs/AI_USE_DISCLOSURE.md section 2. It must also say that "
        "this thesis and abstract were first drafted by an AI tool from the simulator's data (scripts/draft_thesis.py) "
        "and then rewritten by the team, if that is what happened.]]",
        "",
        "## References (excluded from the page limit)",
        "",
        "Only entries marked `verified: true` in data/sources.yaml are cited. Entries marked \"bibliographic record "
        "only\" were confirmed to exist (Crossref) but their full text was not read; they are cited for method, "
        "never for numbers. [[Team: put these in one citation style and check every page reference.]]",
        "",
    ]
    for i, sid in enumerate(c.cited_sources, 1):
        src = c.sources[sid]
        url = OFFICIAL_PAGE if sid.startswith("SRC_FF_") else (src.url or "")
        meta = "Crossref metadata only" in (src.notes or "")
        bits = [src.author or src.publisher or "", f"({src.year})" if src.year else "", f"*{src.title}*."]
        if src.author and src.publisher:
            bits.append(f"{src.publisher}.")
        bits.append(f"{url} (accessed {src.accessed}).")
        if meta:
            bits.append("[bibliographic record only; cited for method]")
        s.append(f"{i}. " + " ".join(b for b in bits if b) + f" `{sid}`")
    s += ["", "Assumption ids cited (ASSUMPTIONS.md): " + ", ".join(c.cited_assumptions) + "."]
    return "\n".join(s)


def build_thesis(c: Ctx, today: str) -> str:
    body = [sec_mission(c), sec_force(c), sec_conops(c), sec_evidence(c), sec_feasibility(c), sec_conclusion(c)]
    tail = sec_ai_and_refs(c)  # after the body so citation numbers follow first use
    md = header_block(c, today) + "\n<!-- THESIS BODY START -->\n\n" + "\n\n".join(body) + \
        "\n\n<!-- THESIS BODY END -->\n\n" + tail + "\n"
    words = prose_words(md)
    est = words / WORDS_PER_PAGE_DOUBLE
    n_tab, n_fig = md.count("*Table "), md.count("*Figure")
    lo, hi = est + 0.3 * (n_tab + n_fig), est + 0.6 * (n_tab + n_fig)
    stamp = (f"\n> **Length check (generator):** {words} words of body prose (instructions in [[...]] excluded; "
             f"{TEAM_PARAGRAPH_WORDS} words budgeted per paragraph the team still has to write) ≈ {est:.1f} double-spaced pages at "
             f"~{WORDS_PER_PAGE_DOUBLE} words/page, plus {n_tab} tables and {n_fig} figures (≈0.3-0.6 page each): "
             f"total ≈ {lo:.1f}-{hi:.1f} pages against the 5-10 page limit (references excluded)."
             + (" **Over the limit at the high end: cut prose, or drop Table 2 (CONOPS Slide 3 and the DSM carry it) or the figure.**" if hi > 10 else "")
             + " Check the real page count in your word processor after formatting.\n")
    return md.replace("\n---\n\n## Cover information", stamp + "\n---\n\n## Cover information", 1)


def build_abstract(c: Ctx, today: str) -> tuple[str, int]:
    sm, r = c.summary, c.row
    lm = qty_of(c, lambda p: p.startswith("blue_lm_"))
    swarm = qty_of(c, lambda p: p == "blue_uas_swarm")
    uas = qty_of(c, lambda p: p.startswith("blue_uas_g"))
    ugv = qty_of(c, lambda p: p.startswith("blue_ugv_") and p != "blue_ugv_resupply")
    ugv_armed = qty_of(c, lambda p: p == "blue_ugv_armed_medium")
    ugv_isr = qty_of(c, lambda p: p == "blue_ugv_isr_small")
    ifv = qty_of(c, lambda p: p == "blue_ifv")
    n_mech = sum(1 for e in c.design.elements if e.platform == "blue_ifv"
                 and getattr(e.mission, "value", "") == "defend")
    mbt = qty_of(c, lambda p: p == "blue_mbt")
    v = c.variants
    title = c.design.name.split(" — ")[0].split(" (")[0]
    n_cp = sum(1 for n in c.design.c2_nodes if str(getattr(n.kind, "value", n.kind)).endswith("cp"))
    n_aero = sum(1 for n in c.design.c2_nodes if str(getattr(n.kind, "value", n.kind)) == "aerostat")
    has_harbor_missiles = any(e.platform == "blue_coastal_asm" for e in c.design.elements)
    la = lethal_autonomous(c)
    who = Counter(row["who"] for row in (c.manifest or {}).get("rows", []))
    ca = v.get("conservative_autonomy", {})
    intro = ("Torrike's 1133 Mechanized Infantry Battalion, backed by attack helicopters, glide-bomb strikes and "
             "long-range drones, is preparing to seize the Port of Oland. Joint Force Next must hold Camp Oland, the "
             "Port and Oland Airport so that reinforcements can still arrive. ")
    if c.framing == "crewed_core":
        intro += (f"We propose {title}: a crewed combined-arms core wrapped in uncrewed layers of sensing and strike, "
                  f"built only from systems that are fielded today or could be within five years.")
        force = (
            f"The force has {sm.n_platforms} platforms and munitions, {pct(sm.uncrewed_fraction)} of them uncrewed, "
            f"and {sm.personnel} personnel. {_num(n_mech).capitalize()} mechanized infantry companies ({ifv} infantry fighting vehicles) "
            f"hold battle positions on the avenues of approach. The strongest of them sits on the eastern E20 avenue, "
            f"where the Scenario Package places Red's main effort. A tank company ({mbt} tanks) and attack "
            f"helicopters form the reserve. Artillery, rockets and mortars provide fires, and engineers build obstacle "
            f"belts. In front of and above this core, {uas} ISR aircraft and {ugv} ground robots, some of them armed, "
            f"watch and hold the approaches. {lm} loitering munitions and {swarm} swarm packages strike Red in the "
            f"rural engagement area before it reaches crewed positions.")
    else:
        intro += (f"We propose {title}: uncrewed systems take the first contact and a small crewed force waits in "
                  f"depth, built only from systems that are fielded today or could be within five years.")
        force = (
            f"The force has {sm.n_platforms} platforms and munitions, {pct(sm.uncrewed_fraction)} of them uncrewed, "
            f"and only {sm.personnel} personnel. {ugv_armed} armed ground robots, supervised by human operators, hold "
            f"forward positions at the obstacle belts. {uas} ISR aircraft, {ugv_isr} ISR ground robots, "
            f"space and passive RF sensors find Red early, and {lm} loitering munitions, {swarm} swarm packages and "
            f"rockets strike it in the rural engagement area before it reaches the city. A mechanized reserve ({ifv} "
            f"infantry fighting vehicles) and infantry in the city are the only crewed maneuver forces.")
    force += (" Layered short- and medium-range air defense and counter-drone systems protect the Camp, the Port and "
              "the airport. Uncrewed surface vessels" + (", coastal missiles" if has_harbor_missiles else "")
              + f" and harbor sensors guard the port. {_num(n_cp).capitalize()} command posts, mesh relays, "
              + (f"{_num(n_aero)} aerostat{'s' if n_aero > 1 else ''} " if n_aero else "")
              + "and satellite links keep the force connected, and every uncrewed system has a lost-link rule.")
    who_txt = (f"Of its {len(c.manifest['rows'])} decision points, {who.get('Human', 0)} rest with a human commander"
               if c.manifest else "Humans make the decisions")
    conops = (
        f"The concept has three phases: screen and shape, main defense, and counterattack. {who_txt}, including "
        f"committing the reserve and withdrawing. Lethal force requires positive identification, "
        + (f"and only {' and '.join(la)} may engage without a human link, inside the rural engagement area; other "
           f"armed robots gain that authority there only if the network degrades." if la else
           "and no system engages without a human link outside the rural engagement area.")
        + " No indirect fire goes into the city.")
    results = (
        f"We tested the design in our own Monte Carlo wargame model of the official scenario: {int(_f(r['n']))} "
        f"runs over {_num(c.n_coas)} Red courses of action and {_num(c.n_variants)} model variants that bracket how a "
        f"different simulation might behave. It held the Camp and the Port and stopped Red in "
        f"{pct(_f(r['p_win']))} of runs, and in at least {pct(min(_f(x['p_win']) for x in v.values()))} under every "
        f"variant, including conservative and generic autonomy parameters, with "
        f"{_f(r['blue_personnel_cas']):.0f} Blue casualties per run. ")
    cal = calibration_abstract(c)
    results += (cal + " " if cal else "")
    results += ("Most performance parameters are notional, so we treat these results as comparisons between "
                "designs, not predictions.")
    if c.framing == "crewed_core":
        close = ("We expect it to succeed because it puts people where judgment matters and machines where exposure "
                 "is highest, and because it still holds if its autonomy performs worse than we assume"
                 + (f" (P(win) {_f(ca.get('p_win')):.2f})." if ca else "."))
    else:
        close = ("We expect it to succeed because machines, not people, absorb the drone and glide-bomb strikes that "
                 "dominate this battlefield. The condition is that the uncrewed systems perform at least at our "
                 f"conservative level (P(win) {_f(ca.get('p_win')):.2f}) and that Red breaks early.")
    body = "\n\n".join([intro, force, conops, results, close])
    words = count_words(body)
    md = "\n".join([
        f"# ABSTRACT DRAFT: {c.design.name.split(' — ')[0]}",
        "",
        "> **DRAFT generated with AI assistance** by `scripts/draft_thesis.py` on " + today + " from the simulator's "
        "data. The AI-use disclosure applies. Team: rewrite in your own words and verify every number. Limit: "
        f"{ABSTRACT_MAX_WORDS} words (Competitor Guide p. 8; Submission Template p. 2). Delete this header before "
        "submitting.",
        "",
        f"> **Word count (generator): {words} / {ABSTRACT_MAX_WORDS}.** Counted on the abstract text only, between "
        "the ABSTRACT START / END markers (whitespace-separated tokens containing a letter or digit).",
        "",
        "<!-- ABSTRACT START -->",
        body,
        "<!-- ABSTRACT END -->",
        "",
        f"Numbers: study `{c.study}` (`{rel(c.summary_dir)}`)"
        + (f", compared with `{c.cmp_study}` for the calibration sentence" if cal else "")
        + "; design summary from the catalog (notional costs).",
        "",
        TEAM_NOTE,
        "",
    ])
    return md, words


def _num(n: int) -> str:
    return {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}.get(n, str(n))


def write_docx(md: str, path: Path) -> bool:
    try:
        import docx  # python-docx
        from docx.shared import Inches, Pt
    except ImportError:
        return False
    doc = docx.Document()
    for s in doc.sections:
        s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Inches(1)
        s.page_width, s.page_height = Inches(8.5), Inches(11)
    st = doc.styles["Normal"]
    st.font.size = Pt(12)
    st.paragraph_format.line_spacing = 2.0
    for line in md.splitlines():
        if line.startswith("<!--"):
            continue
        if line.startswith("#"):
            doc.add_heading(line.lstrip("#").strip(), level=min(3, len(line) - len(line.lstrip("#"))))
        elif line.strip():
            doc.add_paragraph(re.sub(r"[*`]", "", line))
    doc.save(str(path))
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--design", required=True)
    ap.add_argument("--summary", default=None, help="study summary folder (default official_v4, else official_v3)")
    ap.add_argument("--scenario", default="oland_official")
    ap.add_argument("--out", default=str(ROOT / "exports"))
    ap.add_argument("--compare", default=None, help="previous calibration's study summary for the ranking check "
                    "(default: <summary>_v<N-1>, i.e. official_v3 when drafting from official_v4; 'none' to skip)")
    ap.add_argument("--no-figures", action="store_true")
    ap.add_argument("--date", default=None, help="date stamp YYYY-MM-DD (default today)")
    a = ap.parse_args(argv)
    sdir = Path(a.summary).resolve() if a.summary else default_summary_dir()
    if not (sdir / "designs_summary.csv").exists():
        fb = ROOT / "results" / "summary" / "official_v3"
        print(f"warning: {sdir} has no designs_summary.csv; falling back to {fb}")
        sdir = fb
    today = a.date or dt.date.today().isoformat()
    cmp = None
    if a.compare and a.compare.lower() != "none":
        cmp = Path(a.compare).resolve()
    c = load_context(a.design, sdir, a.scenario, Path(a.out).resolve(), compare_dir=cmp)
    if a.compare and a.compare.lower() == "none":
        c.cmp_dir, c.cmp_study, c.cross = None, "", []
        build_cross(c)
    c.out_dir.mkdir(parents=True, exist_ok=True)
    if not a.no_figures:
        make_figures(c)
    thesis = build_thesis(c, today)
    abstract, words = build_abstract(c, today)
    if words > ABSTRACT_MAX_WORDS:  # hard limit (Competitor Guide p. 8); not an assert, so -O cannot skip it
        raise SystemExit(f"abstract body is {words} words (> {ABSTRACT_MAX_WORDS}); shorten build_abstract")
    unverified = [sid for sid in c.cited_sources if not c.sources[sid].verified]
    if unverified:
        raise SystemExit(f"unverified sources cited: {unverified}")
    if count_words(abstract.split("<!-- ABSTRACT START -->", 1)[1].split("<!-- ABSTRACT END -->", 1)[0]) != words:
        raise SystemExit("abstract word count mismatch between body and file")
    (c.out_dir / "thesis_draft.md").write_text(thesis, encoding="utf-8")
    (c.out_dir / "abstract_draft.md").write_text(abstract, encoding="utf-8")
    docx_ok = write_docx(thesis, c.out_dir / "thesis_draft.docx") and write_docx(abstract, c.out_dir / "abstract_draft.docx")
    pw = prose_words(thesis)
    print(f"wrote {rel(c.out_dir)}/thesis_draft.md ({pw} prose words ≈ {pw / WORDS_PER_PAGE_DOUBLE:.1f} "
          f"pages double-spaced + tables/figures) and abstract_draft.md ({words}/{ABSTRACT_MAX_WORDS} words)"
          + ("; .docx copies written" if docx_ok else "; python-docx not installed: Markdown only"))
    print(f"study {c.study} ({rel(c.summary_dir)}), {len(c.cited_sources)} verified sources, "
          f"{len(c.cited_assumptions)} assumption ids cited, {len(c.figures)} figures")
    for n in c.notes_for_team:
        print("note:", n)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
