"""Tests for scripts/check_submission.py and docs/submission_checklist.json (NEXT_STEPS B5)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import check_submission as cs  # noqa: E402

CL = json.loads((ROOT / "docs" / "submission_checklist.json").read_text(encoding="utf-8"))


def _status(res, check_prefix):
    hits = [r for r in res if r.check.startswith(check_prefix)]
    assert hits, f"no result for {check_prefix!r}: {[r.check for r in res]}"
    return hits[0].status


# --- the checklist itself -------------------------------------------------------------------------


def test_checklist_deadlines_match_official_documents():
    d = {x["id"]: x for x in CL["deadlines"]}
    assert d["D-REG"]["date"] == "2027-02-01" and d["D-REG"]["time"] == "23:59"
    assert d["D-SUBMIT"]["date"] == "2027-02-17" and d["D-SUBMIT"]["time"] == "23:59"
    assert d["D-C0"]["date"] == "2027-02-18" and d["D-C0"]["end"] == "2027-02-23"
    assert d["D-C1"]["date"] == "2027-02-24" and d["D-C2"]["end"] == "2027-03-25"
    assert d["D-C3"]["date"] == "2027-04-14" and d["D-AWARDS"]["date"] == "2027-04-16"
    assert CL["timezone"].startswith("America/Chicago")


def test_checklist_rubric_and_limits():
    pts = [c["points"] for c in CL["cycle1_rubric"]["criteria"]]
    assert pts == [15, 25, 25, 20, 15] and sum(pts) == 100
    fc = CL["file_checks"]
    assert fc["abstract"]["max_words"] == 500
    assert (fc["thesis"]["min_pages"], fc["thesis"]["max_pages"]) == (5, 10)
    assert fc["conops"]["min_slides"] == 4 and abs(fc["conops"]["aspect"] - 16 / 9) < 1e-3
    assert fc["video"]["max_seconds"] == 180 and (fc["video"]["min_width"], fc["video"]["min_height"]) == (1280, 720)
    assert "BLUFOR DSM" in fc["dsm"]["required_sheets"]


def test_every_requirement_cites_a_known_document_and_page():
    docs = set(CL["documents"])
    ids = [r["id"] for r in CL["requirements"]]
    assert len(ids) == len(set(ids))
    for r in CL["requirements"]:
        assert r["source"] in docs and str(r["page"]).strip(), r["id"]
    for x in CL["deadlines"]:
        assert x["source"] in docs and x["page"], x["id"]


def test_official_documents_say_what_the_checklist_says():
    """Spot-check the key limits against the official text transcripts in scenario/official/."""
    off = ROOT / "scenario" / "official"
    if not (off / "Future_Force_Competitor_Guide.txt").exists():
        pytest.skip("official transcripts not present")
    cg = " ".join((off / "Future_Force_Competitor_Guide.txt").read_text(encoding="utf-8").split())
    for phrase in ("register by February 1, 2027", "February 17, 2027", "Maximum 500 Words", "5-10 Pages, Double-Spaced",
                   "Maximum 3 Minutes", "minimum 1280 x 720", "3-8 undergraduate students", "12-point font"):
        assert phrase in cg, phrase
    shell = " ".join((off / "Future_Force_CONOPS_Shell.txt").read_text(encoding="utf-8").split())
    assert "[TeamName]_DSM_[date].xlsx" in shell and "16:9" in shell


# --- the checker on synthetic folders -------------------------------------------------------------


def _make_pptx(path: Path, n: int, w_in: float = 13.333, h_in: float = 7.5, text: str = "Team ID: FF-042"):
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(w_in), Inches(h_in)
    for i in range(n):
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = f"Slide {i} {text}"
    prs.save(str(path))


def _make_dsm(path: Path, rows: list[tuple], sheets=("BLUFOR DSM", "Slide 3 Index", "Lists")):
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheets[0]
    ws.append(["Team ID: FF-042"])
    ws.append(["Element", "DP #", "Decision point", "If", "And", "Then", "Who decides", "Fallback", "Delays / Rules"])
    for r in rows:
        ws.append(list(r))
    for s in sheets[1:]:
        wb.create_sheet(s)
    wb.save(str(path))


GOOD_ROWS = [("HQ", 1, "Commence Phase 2", "Red crosses PL A", "N/A", "Defend", "Human", "Hold", "")] + \
            [("Reserve", 2, "Commit the reserve", "Red crosses PL B", "N/A", "Counterattack", "Human", "Hold", "")] + \
            [("Screen", 3, "Withdraw", "Screen < 50%", "N/A", "Withdraw", "Human", "Hold", "")] + \
            [("X", i, f"Decision {i}", "cond", "N/A", "act", "Autonomy", "fb", "") for i in range(4, 9)]


def _folder(tmp_path: Path, abstract_words: int = 300, slides: int = 4, rows=GOOD_ROWS, pdf: bool = True) -> Path:
    f = tmp_path / "sub"
    f.mkdir()
    words = " ".join(["word"] * abstract_words)
    (f / "abstract.md").write_text(f"# Abstract\nResearch Challenge ID: FF-042\n<!-- ABSTRACT START -->\n{words}\n"
                                   "<!-- ABSTRACT END -->\n")
    (f / "thesis.md").write_text("Research Challenge ID: FF-042\n\n" + ("text " * 1800) +
                                 "\n\n## AI Use Disclosure\n\nWe used a coding assistant to write the simulator.\n")
    _make_pptx(f / "Falcons_CONOPS_2027-02-10.pptx", slides)
    if pdf:
        (f / "Falcons_CONOPS_2027-02-10.pdf").write_bytes(b"%PDF-1.4\n1 0 obj << /Type /Page >> endobj\n%%EOF")
    _make_dsm(f / "Falcons_DSM_2027-02-10.xlsx", rows)
    return f


def test_clean_synthetic_folder_passes_except_video(tmp_path):
    res = cs.run(_folder(tmp_path), CL)
    fails = {r.check for r in res if r.status == "FAIL"}
    assert fails == {"Video present (MP4)"}
    assert _status(res, "Abstract <= 500") == "PASS"
    assert _status(res, "Cover + >= 3") == "PASS"
    assert _status(res, "16:9 slides") == "PASS"
    assert _status(res, "Required decisions in rows 1-3") == "PASS"
    assert _status(res, "Team ID") in ("PASS", "WARN")  # the stub PDF has no extractable text
    assert _status(res, "AI Use Disclosure") == "PASS"
    assert _status(res, "Thesis 5-10") in ("WARN", "FAIL")  # an .md is only ever an estimate


@pytest.mark.parametrize("n_words,expected", [(500, "PASS"), (501, "FAIL")])
def test_abstract_limit_boundary(tmp_path, n_words, expected):
    assert _status(cs.run(_folder(tmp_path, abstract_words=n_words), CL), "Abstract <= 500") == expected


def test_too_few_slides_wrong_aspect_and_missing_pdf(tmp_path):
    f = _folder(tmp_path, slides=3, pdf=False)
    (f / "Falcons_CONOPS_2027-02-10.pptx").unlink()
    _make_pptx(f / "Falcons_CONOPS_2027-02-10.pptx", 3, w_in=10, h_in=7.5)
    res = cs.run(f, CL)
    assert _status(res, "Cover + >= 3") == "FAIL"
    assert _status(res, "16:9 slides") == "FAIL"
    assert _status(res, "CONOPS exported as PDF") == "FAIL"


def test_dsm_errors_detected(tmp_path):
    rows = [r for r in GOOD_ROWS]
    rows[1] = ("Reserve", 2, "Commit the reserve", "", "N/A", "Counterattack", "Commander", "", "")
    res = cs.run(_folder(tmp_path, rows=rows[:5]), CL)
    assert _status(res, "8-14 decisions") == "WARN"
    assert _status(res, "Who decides") == "FAIL"
    assert _status(res, "Every row has If") == "FAIL"


def test_placeholders_flagged(tmp_path):
    f = _folder(tmp_path)
    (f / "thesis.md").write_text((f / "thesis.md").read_text() + "\n[[Team: your claim]]\n")
    assert _status(cs.run(f, CL), "No placeholders") == "FAIL"


def test_exit_code_reflects_failures(tmp_path):
    assert cs.main([str(_folder(tmp_path))]) == 1  # no video
    assert cs.main([str(tmp_path / "does-not-exist")]) == 2


def test_on_repo_export_if_present():
    f = ROOT / "exports" / "hybrid_resilient"
    if not (f / "abstract_draft.md").exists():
        pytest.skip("no exports/hybrid_resilient")
    res = cs.run(f, CL)
    assert _status(res, "Abstract <= 500") == "PASS"
    assert _status(res, "Cover + >= 3") == "PASS"
    assert _status(res, "Sheet 'BLUFOR DSM'") == "PASS"
    assert _status(res, "No placeholders") == "FAIL"  # it is a draft until the team rewrites it
