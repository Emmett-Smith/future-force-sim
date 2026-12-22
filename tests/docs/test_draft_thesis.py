"""Tests for scripts/draft_thesis.py (thesis + abstract draft generator, NEXT_STEPS B3).

The generator reads the committed official study summaries, so these tests run it end to end into a
temporary folder and check the rules the team relies on: abstract <= 500 words (body only), DRAFT +
AI-use header, a team note after every section, only verified sources cited, numbers equal to the
study CSVs, and the cross-calibration caveat.
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import draft_thesis as dt  # noqa: E402

V4 = ROOT / "results" / "summary" / "official_v4"
V3 = ROOT / "results" / "summary" / "official_v3"
need_data = pytest.mark.skipif(not (V4 / "designs_summary.csv").exists() or not (V3 / "designs_summary.csv").exists(),
                               reason="official_v4 / official_v3 study summaries not present")


def _abstract_body(md: str) -> str:
    return md.split("<!-- ABSTRACT START -->", 1)[1].split("<!-- ABSTRACT END -->", 1)[0]


@pytest.fixture(scope="module")
def drafts(tmp_path_factory):
    out = tmp_path_factory.mktemp("drafts")
    res = {}
    for d in ("hybrid_resilient", "autonomy_max"):
        assert dt.main(["--design", d, "--out", str(out), "--no-figures", "--date", "2026-12-21"]) == 0
        res[d] = ((out / d / "thesis_draft.md").read_text(), (out / d / "abstract_draft.md").read_text())
    return res


# --- unit / property tests (no data needed) -------------------------------------------------------


def test_count_words_ignores_markdown_markup():
    plain = "The force has 576 platforms and 754 personnel."
    marked = "**The force** has `576` platforms and [754](http://x) personnel. |"
    assert dt.count_words(plain) == dt.count_words(marked) == 8


@pytest.mark.parametrize("a,b", [("one two", "three"), ("Port of Oland", "Camp Oland 18 Nov"), ("", "x y z")])
def test_count_words_is_additive(a, b):
    assert dt.count_words(a + "\n\n" + b) == dt.count_words(a) + dt.count_words(b)


def test_refine_pwin_snaps_to_k_over_n():
    rows = [{"n": "336", "p_win": "0.905"}, {"n": "48", "p_win": "0.938"}]
    dt.refine_pwin(rows)
    assert f"{float(rows[0]['p_win']):.2f}" == "0.90"  # 304/336 = 0.9048, not 0.91
    assert abs(float(rows[1]["p_win"]) - 45 / 48) < 1e-9


def test_refine_means_breaks_rounding_ties_only_when_consistent():
    rows = [{"design_id": "a", "mean_total": "83.75"}, {"design_id": "b", "mean_total": "50.00"}]
    by_var = [{"design_id": "a", "n": "48", "mean_total": "83.74"}, {"design_id": "a", "n": "48", "mean_total": "83.7572"},
              {"design_id": "b", "n": "48", "mean_total": "60.0"}]
    dt.refine_means(rows, by_var)
    assert f"{float(rows[0]['mean_total']):.1f}" == "83.7"
    assert rows[1]["mean_total"] == "50.00"  # inconsistent by-variant data: left alone


def test_prose_words_excludes_instructions_and_budgets_team_paragraphs():
    md = ("<!-- THESIS BODY START -->\n## 1\n\nOne two three. [[Team: drop this]]\n\n"
          "**Claim.** [[Team: your claim here]]\n\n| a | b |\n<!-- THESIS BODY END -->")
    assert dt.prose_words(md) == 3 + 1 + dt.TEAM_PARAGRAPH_WORDS  # "Claim." counts, the placeholder is budgeted


# --- end-to-end on the committed official studies -------------------------------------------------


@need_data
@pytest.mark.parametrize("design", ["hybrid_resilient", "autonomy_max"])
def test_abstract_within_limit_and_marked_draft(drafts, design):
    thesis, abstract = drafts[design]
    body = _abstract_body(abstract)
    n = dt.count_words(body)
    assert 0 < n <= dt.ABSTRACT_MAX_WORDS
    assert f"Word count (generator): {n} / 500" in abstract
    for md in (thesis, abstract):
        assert "DRAFT generated with AI assistance" in md
        assert "AI-use disclosure applies" in md
        assert "Team: rewrite in your own words; verify every number" in md


@need_data
@pytest.mark.parametrize("design", ["hybrid_resilient", "autonomy_max"])
def test_team_note_after_every_section(drafts, design):
    thesis, _ = drafts[design]
    body = thesis.split("<!-- THESIS BODY START -->", 1)[1].split("<!-- THESIS BODY END -->", 1)[0]
    sections = re.split(r"(?m)^## ", body)[1:]
    assert len(sections) == 6
    for s in sections:
        assert s.rstrip().endswith(dt.TEAM_NOTE), s[:40]


@need_data
@pytest.mark.parametrize("design", ["hybrid_resilient", "autonomy_max"])
def test_only_verified_sources_and_known_assumptions(drafts, design):
    from sim.core.schemas import load_sources

    thesis, _ = drafts[design]
    sources = load_sources()
    refs = re.findall(r"`(SRC_[A-Z0-9_]+)`$", thesis, flags=re.M)
    assert refs, "reference list is empty"
    assert all(sources[s].verified for s in refs)
    n_refs = len(refs)
    body = "\n".join(ln for ln in thesis.split("## References", 1)[0].splitlines()
                     if not ln.startswith(("**Phase 2", "|")))  # "[20]" there are platform counts, not citations
    for m in re.finditer(r"\[(\d+)(?:,[^\]]*)?\]", body):
        assert 1 <= int(m.group(1)) <= n_refs
    known = dt.load_assumption_ids()
    cited = re.findall(r"\b(A-[A-Z0-9]+-\d+)\b", thesis)
    assert cited and set(cited) <= known


@need_data
def test_numbers_match_official_v4(drafts):
    thesis, abstract = drafts["hybrid_resilient"]
    rows = {r["design_id"]: r for r in csv.DictReader((V4 / "designs_summary.csv").open())}
    h = rows["hybrid_resilient"]
    assert f"mean score was {float(h['mean_total']):.1f}/100" in thesis
    assert f"won {100 * float(h['p_win']):.1f}% of runs" in thesis
    assert f"{float(h['blue_personnel_cas']):.0f} Blue casualties per run" in thesis
    # W4.0 table values (MORNING_REPORT): 74.2 / 0.98 hybrid, 83.7 / 0.90 autonomy_max, 91.8 opt
    assert "| `hybrid_resilient` (this design) | 71.6 / 0.84 | 74.2 / 0.98 | yes / yes |" in thesis
    assert "| `autonomy_max` | 67.0 / 0.42 | 83.7 / 0.90 | no / yes |" in thesis
    assert "| `opt_official_01` | 87.3 / 0.74 | 91.8 / 0.99 | no / yes |" in thesis
    assert "98% of runs" in abstract


@need_data
def test_ranking_caveat_present_in_both_framings(drafts):
    h_thesis, h_abs = drafts["hybrid_resilient"]
    a_thesis, a_abs = drafts["autonomy_max"]
    assert "is the only design that was robust" in h_thesis
    assert "depends on Red being slow and breaking early" in h_thesis
    assert "only one that stayed robust" in _abstract_body(h_abs)
    assert "was not in v3" in a_thesis and "The robust alternative" in a_thesis
    assert "depends on how Red behaves" in _abstract_body(a_abs)
    # framing follows the design, so the autonomy draft does not claim a crewed core
    assert "narrative framing `uncrewed_forward`" in a_thesis
    assert "Crewed core." not in a_thesis and "Uncrewed forward." in a_thesis
    assert "Crewed core." in h_thesis


@need_data
def test_stale_worst_case_not_quoted(drafts):
    a_thesis, _ = drafts["autonomy_max"]
    # results/adaptive_official/autonomy_max.json predates the v4 study: no numbers, a placeholder instead
    if "predates study" in a_thesis:
        sec = a_thesis.split("**Worst-case Red.**", 1)[1].split("\n", 1)[0]
        assert "[[Team:" in sec and not re.search(r"\d+\.\d", sec)
