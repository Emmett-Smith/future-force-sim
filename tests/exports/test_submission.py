"""Submission exports (Wave 4 B1-B2): DSM workbook laid out like the official template, CONOPS deck
(4 slides, 16:9) and DP numbering consistent across the DSM, the Slide 2 markers and Slide 3."""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import pytest

openpyxl = pytest.importorskip("openpyxl")
pptx = pytest.importorskip("pptx")

from sim.exports.dsm_xlsx import (  # noqa: E402
    DSM_COLUMNS,
    DSM_FIRST_ROW,
    DSM_HEADER_ROW,
    DSM_SHEET,
    INDEX_COLUMNS,
    INDEX_ROWS,
    INDEX_SHEET,
    LISTS_SHEET,
    SHEET_ORDER,
)
from sim.exports.model import BANNED, WHO_CHOICES, build_submission  # noqa: E402
from sim.exports.submission import export_submission  # noqa: E402

DESIGN = "hybrid_resilient"
SCEN = "oland_official"
DATE = dt.date(2026, 12, 20)


@pytest.fixture(scope="module")
def exported(tmp_path_factory) -> dict:
    out = tmp_path_factory.mktemp("subm")
    man = export_submission(DESIGN, SCEN, team="Test Team", out_root=out, date=DATE, png=True)
    return man


@pytest.fixture(scope="module")
def wb(exported):
    return openpyxl.load_workbook(exported["files"]["dsm"])


def _dsm_rows(ws) -> list[list]:
    rows = []
    r = DSM_FIRST_ROW
    while ws.cell(r, 2).value not in (None, ""):
        rows.append([ws.cell(r, j).value for j in range(1, len(DSM_COLUMNS) + 1)])
        r += 1
    return rows


def _official_names(scn) -> list[str]:
    names = [p.name for p in scn.named_positions] + [o.name for o in scn.objectives] + \
        [p.name for p in scn.phase_lines] + [r.name for r in scn.routes] + [s.name for s in scn.sectors] + \
        [b.name for b in scn.bridges]
    return sorted(set(names), key=len, reverse=True)


def _strip_official(text: str, names: list[str]) -> str:
    text = " ".join(text.replace("\v", " ").split())
    for n in names:
        text = text.replace(n, "")
        text = text.replace(n.split(" (")[0] if n.startswith("BP ") else n, "")
    return text


# --------------------------------------------------------------------------------------
# B1: workbook
# --------------------------------------------------------------------------------------


def test_file_names(exported):
    assert Path(exported["files"]["dsm"]).name == "TestTeam_DSM_20261220.xlsx"
    assert Path(exported["files"]["pptx"]).name == "TestTeam_CONOPS_20261220.pptx"


def test_sheets_and_columns_match_template(wb):
    assert wb.sheetnames == SHEET_ORDER
    assert wb.sheetnames[1:] == ["BLUFOR DSM", "Slide 3 Index", "Lists"]
    ws = wb[DSM_SHEET]
    assert [c.value for c in ws[DSM_HEADER_ROW]][: len(DSM_COLUMNS)] == [
        "Element", "DP #", "Decision point", "If", "And", "Then", "Who decides", "Fallback", "Delays / Rules"]
    ix = wb[INDEX_SHEET]
    assert [c.value for c in ix[DSM_HEADER_ROW]][:4] == INDEX_COLUMNS
    lists = wb[LISTS_SHEET]
    assert lists["A1"].value == "Who decides"
    assert [lists.cell(r, 1).value for r in (2, 3, 4)] == ["Human", "Human on the loop", "Autonomy"]
    assert lists["E1"].value == "Elements (edit to match Slide 1)"


def test_rows_required_first_and_valid(wb):
    ws = wb[DSM_SHEET]
    rows = _dsm_rows(ws)
    assert 8 <= len(rows) <= 14
    assert [r[1] for r in rows] == list(range(1, len(rows) + 1))
    assert rows[0][2].startswith("Commence Phase")
    assert rows[1][2] == "Commit the reserve"
    assert rows[2][2].startswith("Withdraw")
    elements = {wb[LISTS_SHEET].cell(r, 5).value for r in range(2, 14)} - {None}
    for r in rows:
        assert r[0] in elements, r[0]
        assert r[6] in WHO_CHOICES
        assert all(r[j] for j in (3, 4, 5, 7, 8)), r  # If/And/Then/Fallback/Rules filled
    # input cells are yellow
    assert ws.cell(DSM_FIRST_ROW, 4).fill.fgColor.rgb.endswith("FFF9DB")


def test_dropdowns_reference_lists(wb):
    ws = wb[DSM_SHEET]
    dvs = {str(dv.sqref): dv.formula1 for dv in ws.data_validations.dataValidation}
    assert any(k.startswith("A") and "Lists!$E$2" in v for k, v in dvs.items())
    assert any(k.startswith("G") and "Lists!$A$2:$A$4" in v for k, v in dvs.items())


def test_index_formulas_reference_dsm(wb):
    ix = wb[INDEX_SHEET]
    for i in range(INDEX_ROWS):
        r = DSM_FIRST_ROW + i
        a, b, c, d = (ix.cell(r, j).value for j in range(1, 5))
        assert f"'BLUFOR DSM'!B{r}" in a
        assert f"'BLUFOR DSM'!C{r}" in b
        assert f"'BLUFOR DSM'!G{r}" in c
        assert "Required" in d and f"A{r}" in d
        assert ix.cell(r, 1).fill.fgColor.rgb.endswith("F5F3EF")  # grey calculated cell


def test_no_notional_geography(wb, exported):
    from sim.core.catalog import get_scenario

    names = _official_names(get_scenario(SCEN))
    texts = []
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            texts += [str(v) for v in row if isinstance(v, str)]
    prs = pptx.Presentation(exported["files"]["pptx"])
    for s in prs.slides:
        for sh in s.shapes:
            if sh.has_text_frame:
                texts.append(sh.text_frame.text)
        texts.append(s.notes_slide.notes_text_frame.text)
    bad = [t for t in texts if BANNED.search(_strip_official(t, names))]
    assert not bad, bad[:3]


# --------------------------------------------------------------------------------------
# B2: slides
# --------------------------------------------------------------------------------------


def test_pptx_four_slides_16x9(exported):
    prs = pptx.Presentation(exported["files"]["pptx"])
    assert len(prs.slides) == 4
    assert abs(prs.slide_width / prs.slide_height - 16 / 9) < 1e-3
    titles = []
    for s in prs.slides:
        txt = [sh.text_frame.text for sh in s.shapes if sh.has_text_frame]
        titles.append(txt[0])
    assert titles == ["Cover sheet", "Slide 1 · Force design", "Slide 2 · Concept of operations",
                      "Slide 3 · Decision support"]
    alltext = " ".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    assert "DRAFT — generated from the simulator; team must review" in alltext


def test_pngs_2x(exported):
    from PIL import Image

    assert len(exported["files"]["pngs"]) == 4
    for p in exported["files"]["pngs"]:
        with Image.open(p) as im:
            assert im.size[0] >= 2559 and im.size[1] >= 1439


def test_dp_numbers_consistent(wb, exported):
    rows = _dsm_rows(wb[DSM_SHEET])
    dsm = [(r[1], r[2], r[6]) for r in rows]
    # Slide 2 markers (manifest + speaker notes)
    assert exported["markers"] == [d[0] for d in dsm]
    prs = pptx.Presentation(exported["files"]["pptx"])
    notes2 = prs.slides[2].notes_slide.notes_text_frame.text
    got = [(int(n), name.strip(), who) for n, name, who in re.findall(r"(\d+) = (.+?) \[(.+?)\]", notes2)]
    assert got == dsm
    # Slide 3 index: every DP number, name and who-decides appears on the slide in order
    s3 = [sh.text_frame.text for sh in prs.slides[3].shapes if sh.has_text_frame]
    from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE

    nums = [int(sh.text_frame.text) for sh in prs.slides[3].shapes
            if sh.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and sh.auto_shape_type == MSO_SHAPE.OVAL
            and sh.text_frame.text.isdigit()]
    assert nums == [d[0] for d in dsm]
    flat = " ".join(s3).replace("\n", " ").replace("\v", " ")
    for _n, name, who in dsm:
        assert " ".join(name.split()) in " ".join(flat.split())
        assert who in s3
    # same data in the manifest
    man = json.loads((Path(exported["files"]["dsm"]).parent / "submission_manifest.json").read_text())
    assert [(r["dp_no"], r["name"], r["who"]) for r in man["rows"]] == dsm


def test_slide1_elements_match_lists(wb, exported):
    lists = [wb[LISTS_SHEET].cell(r, 5).value for r in range(2, 14)]
    names = [e["name"] for e in exported["elements"]]
    assert lists[: len(names)] == names
    prs = pptx.Presentation(exported["files"]["pptx"])
    s1 = " ".join(sh.text_frame.text for sh in prs.slides[1].shapes if sh.has_text_frame)
    for n in names:
        if n.startswith("Enablers"):
            n = "Enablers"
        assert n in s1


# --------------------------------------------------------------------------------------
# Invariants over every design
# --------------------------------------------------------------------------------------


def _design_ids() -> list[str]:
    root = Path(__file__).resolve().parents[2] / "data" / "designs"
    return sorted(p.stem for p in root.glob("*.yaml") if not p.stem.startswith("_"))


@pytest.mark.parametrize("design_id", _design_ids())
def test_model_invariants_all_designs(design_id):
    m = build_submission(design_id, SCEN, date=DATE)
    assert 8 <= len(m.rows) <= 14
    assert [r.dp_no for r in m.rows] == list(range(1, len(m.rows) + 1))
    assert [r.required for r in m.rows[:3]] == [True, True, True]
    assert not any(r.required for r in m.rows[3:])
    assert m.rows[0].name.startswith("Commence Phase")
    assert m.rows[1].name == "Commit the reserve"
    assert m.rows[2].name.startswith("Withdraw")
    names = set(m.element_names)
    for r in m.rows:
        assert r.who in WHO_CHOICES
        assert r.element in names
        assert r.proposed == (r.sim_dp is None)
        assert ("PROPOSED" in r.rules) == r.proposed
    sim_dps = [r.sim_dp for r in m.rows if r.sim_dp]
    assert len(sim_dps) == len(set(sim_dps))
    # every design decision point appears exactly once unless the 14-row cap cut it
    if len(m.rows) < 14:
        assert set(sim_dps) == {dp.id for dp in m.design.decision_points}


def test_who_decides_mapping():
    m = build_submission("autonomy_max", SCEN, date=DATE)
    by_dp = {r.sim_dp: r.who for r in m.rows if r.sim_dp}
    assert by_dp["DP2"] == "Human on the loop"  # "JFN Commander (pre-delegated)"
    assert by_dp["DP3"] == "Autonomy"  # "Autonomous ISR manager (pre-delegated)"
    assert by_dp["DP1"] == "Human"  # "JFN Commander (Main CP)"


def test_slide_personnel_matches_the_design_total():
    """Slide 1 used to leave out dismounted infantry (520 on the slide, 754 in the thesis)."""
    from sim.analytics.optimizer import design_cost_personnel
    from sim.core.catalog import get_catalog, get_design
    from sim.exports.model import build_submission

    for d in ("hybrid_resilient", "autonomy_max"):
        sub = build_submission(d, scenario_id="oland_official")
        assert sub.stats["personnel"] == design_cost_personnel(get_design(d, "oland_official"), get_catalog())[1]
