"""BLUFOR Decision Support Matrix workbook, laid out like the official template.

Template (scenario/official/Future_Force_Challenge_Decision_Support_Matrix_BLUFOR_Template.pdf):

1. Instructions  - "What this is" / "How to fill it in" / "Legend" (brown section bars).
2. "BLUFOR DSM"  - title, guidance line, header row (Element, DP #, Decision point, If, And, Then,
   Who decides, Fallback, Delays / Rules) on dark fill, 15 yellow input rows; rows 1-3 are the
   required decisions. Data validation: Element from Lists!E, Who decides from Lists!A.
3. "Slide 3 Index" - grey calculated cells built by formulas from "BLUFOR DSM" (DP #, decision
   point, who decides, Required flag) for 14 lines.
4. "Lists"        - Who decides (column A) and the Element list (column E, yellow) matching the
   CONOPS Slide 1 element names; column F shows each element's colour on the slides.
"""

from __future__ import annotations

import math
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from sim.exports.model import DRAFT_NOTE, WHO_CHOICES, SubmissionModel

DSM_SHEET = "BLUFOR DSM"
INDEX_SHEET = "Slide 3 Index"
LISTS_SHEET = "Lists"
INSTR_SHEET = "Instructions"
SHEET_ORDER = [INSTR_SHEET, DSM_SHEET, INDEX_SHEET, LISTS_SHEET]
DSM_COLUMNS = ["Element", "DP #", "Decision point", "If", "And", "Then", "Who decides", "Fallback", "Delays / Rules"]
INDEX_COLUMNS = ["DP #", "Decision point", "Who decides (as on the slide)", "Required"]
DSM_HEADER_ROW = 4
DSM_FIRST_ROW = 5
DSM_ROWS = 15  # input rows in the template (3 required + 12)
INDEX_ROWS = 14  # lines on CONOPS Slide 3
ELEMENT_ROWS = 12

YELLOW = PatternFill("solid", fgColor="FFF9DB")
GREY = PatternFill("solid", fgColor="F5F3EF")
DARK = PatternFill("solid", fgColor="1F1F1F")
BROWN = PatternFill("solid", fgColor="946E24")
EDGE = Side(style="thin", color="E0D5C0")
BOX = Border(left=EDGE, right=EDGE, top=EDGE, bottom=EDGE)
F_BODY = Font(name="Arial", size=9, color="1C1C1C")
F_BOLD = Font(name="Arial", size=9, bold=True, color="1C1C1C")
F_HEAD = Font(name="Arial", size=9, bold=True, color="FFFFFF")
F_TITLE = Font(name="Times New Roman", size=16, bold=True, color="1C1C1C")
F_SUB = Font(name="Arial", size=9, color="8A8A8A")
F_NOTE = Font(name="Arial", size=8, italic=True, color="8A8A8A")
F_PROPOSED = Font(name="Arial", size=9, color="7A4E00")
WRAP = Alignment(wrap_text=True, vertical="top")
WRAP_C = Alignment(wrap_text=True, vertical="top", horizontal="center")

INSTRUCTIONS: list[tuple[str, str, str]] = [
    ("section", "What this is", ""),
    ("row", "Purpose", "Your team uses this matrix to show how your force design decides and acts as a system in the "
     "scenario. It uses the same If / And / Then format as the REDFOR matrix, so BLUFOR and REDFOR decisions can be "
     "compared and, later, modeled in simulation."),
    ("row", "What you fill in", "\"BLUFOR DSM\" is the one required sheet. It answers the questions on CONOPS Slide 3 "
     "and takes a few hours to fill in. The simulation team will translate your matrix into simulation effects using "
     "this matrix and the force capabilities you provide, so you do not need to supply simulation numbers."),
    ("row", "What goes on the slide", "The \"Slide 3 Index\" sheet lists each decision by DP #, decision point, and who "
     "decides, and flags the required decisions. Use it as the source for the decision index on CONOPS Slide 3. This "
     "workbook is submitted with your slides as [TeamName]_DSM_[date].xlsx."),
    ("section", "How to fill it in", ""),
    ("row", "1. List your elements", "Edit the Element list on the \"Lists\" sheet (column E) so it matches the names "
     "and colors on CONOPS Slide 1."),
    ("row", "2. One row per decision", "A decision is a moment where the force chooses between actions. Include the "
     "three required decisions (Commence Phase [#], Commit the reserve, Withdraw), then add your own. Aim for 8 to 14 "
     "decisions so the index fits on CONOPS Slide 3. If it is not a choice, it is not a decision point. Number rows 1, "
     "2, 3 and use the same numbers as the markers on CONOPS Slide 2."),
    ("row", "3. Write If / And / Then", "IF = the first observable condition. AND = the second condition that must also "
     "be true (write N/A if none). THEN = what the force does, by element. Use conditions the commander or the system "
     "can actually observe: a detection, a time, a strength level, a position. etc."),
    ("row", "4. Say who decides", "Pick Human, Human on the loop, or Autonomy. Add a fallback for when the trigger is "
     "unclear or the response fails (for example lost comms)."),
    ("row", "5. Add delays and limits", "Use \"Delays / Rules\" for time to act, cooldowns, magazine or sortie limits, "
     "and range or probability rules. Plain sentences are fine."),
    ("row", "Keep it simple", "Do not model every action. Give the decisions that change how the force fights. Short "
     "plain sentences are better than long ones. One trigger idea per If and per And."),
    ("section", "Legend", ""),
    ("yellow", "Yellow cell", "Input. Edit these."),
    ("grey", "Grey cell", "Calculated from other sheets. Do not type here."),
    ("italic", "Grey italic text", "Example row. Overwrite it with your own decision."),
]

DSM_WIDTHS = [18, 6, 22, 32, 30, 44, 13, 34, 40]


def _lines(text: str, width_chars: float) -> int:
    if not text:
        return 1
    n = 0
    for para in str(text).split("\n"):
        n += max(1, math.ceil(len(para) / max(1.0, width_chars)))
    return n


def _instructions(ws, model: SubmissionModel) -> None:
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 110
    ws["A1"] = "BLUFOR Decision Support Matrix (DSM) Template"
    ws["A1"].font = F_TITLE
    ws["A2"] = "Future Force: The Autonomous Warfare Challenge"
    ws["A2"].font = F_SUB
    ws["A3"] = (f"{DRAFT_NOTE}. Design: {model.design_title} ({model.design_id}); scenario: {model.scenario_name}; "
                f"team: {model.team}; generated {model.date.isoformat()}.")
    ws["A3"].font = F_NOTE
    r = 4
    for kind, label, text in INSTRUCTIONS:
        a, b = ws.cell(r, 1, label), ws.cell(r, 2, text or None)
        if kind == "section":
            for cell in (a, b):
                cell.fill = BROWN
                cell.font = F_HEAD
        else:
            a.font = F_BOLD if kind == "row" else F_BODY
            b.font = F_BODY
            b.alignment = WRAP
            a.alignment = WRAP
            if kind == "yellow":
                a.fill = YELLOW
                a.border = BOX
            elif kind == "grey":
                a.fill = GREY
                a.border = BOX
            elif kind == "italic":
                a.font = Font(name="Arial", size=9, italic=True, color="8A8A8A")
            ws.row_dimensions[r].height = max(14, 12.5 * _lines(text, 120) + 4)
        r += 1


def _dsm(ws, model: SubmissionModel) -> None:
    for i, w in enumerate(DSM_WIDTHS, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws["A1"] = "BLUFOR Decision Support Matrix · Decision Support Matrix (required)"
    ws["A1"].font = Font(name="Times New Roman", size=13, bold=True)
    ws["A2"] = ("One row per decision. Yellow cells are inputs. Rows 1 to 3 are the required decisions: fill them in. "
                "The grey italic row is an example: overwrite it. Use the DP # as the marker number on CONOPS Slide 2.")
    ws["A2"].font = F_SUB
    ws["A3"] = (f"{DRAFT_NOTE}. Rows marked PROPOSED are not in the design's simulator decision points; "
                "'Simulator DP' gives the source decision point for every other row.")
    ws["A3"].font = F_NOTE
    for j, h in enumerate(DSM_COLUMNS, 1):
        c = ws.cell(DSM_HEADER_ROW, j, h)
        c.fill = DARK
        c.font = F_HEAD
        c.alignment = Alignment(vertical="center")
    rows = list(model.rows)
    for i in range(DSM_ROWS):
        r = DSM_FIRST_ROW + i
        vals: list = [None] * len(DSM_COLUMNS)
        row = rows[i] if i < len(rows) else None
        if row is not None:
            vals = [row.element, row.dp_no, row.name, row.if_, row.and_, row.then, row.who, row.fallback, row.rules]
        for j, v in enumerate(vals, 1):
            c = ws.cell(r, j, v)
            c.fill = YELLOW
            c.border = BOX
            c.font = F_PROPOSED if (row is not None and row.proposed and j == 9) else F_BODY
            c.alignment = WRAP_C if j == 2 else WRAP
        if row is not None:
            n = max(_lines(str(v or ""), DSM_WIDTHS[j] * 1.15) for j, v in enumerate(vals))
            ws.row_dimensions[r].height = max(42, 12.0 * n + 6)
        else:
            ws.row_dimensions[r].height = 22
    last = DSM_FIRST_ROW + DSM_ROWS - 1
    dv_el = DataValidation(type="list", formula1=f"{LISTS_SHEET}!$E$2:$E${1 + ELEMENT_ROWS}", allow_blank=True)
    dv_who = DataValidation(type="list", formula1=f"{LISTS_SHEET}!$A$2:$A${1 + len(WHO_CHOICES)}", allow_blank=True)
    dv_el.add(f"A{DSM_FIRST_ROW}:A{last}")
    dv_who.add(f"G{DSM_FIRST_ROW}:G{last}")
    ws.add_data_validation(dv_el)
    ws.add_data_validation(dv_who)
    ws.freeze_panes = f"A{DSM_FIRST_ROW}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def _index(ws) -> None:
    for col, w in zip("ABCD", (8, 44, 28, 14)):
        ws.column_dimensions[col].width = w
    ws["A1"] = "Slide 3 Index · source for the decision index on CONOPS Slide 3"
    ws["A1"].font = Font(name="Times New Roman", size=13, bold=True)
    ws["A2"] = ("Built from the BLUFOR DSM sheet. Do not type here. Copy the DP #, decision point, and who decides onto "
                "Slide 3, which holds up to 14 lines. Required decisions are flagged.")
    ws["A2"].font = F_SUB
    for j, h in enumerate(INDEX_COLUMNS, 1):
        c = ws.cell(DSM_HEADER_ROW, j, h)
        c.fill = DARK
        c.font = F_HEAD
    src = f"'{DSM_SHEET}'"
    for i in range(INDEX_ROWS):
        r = DSM_FIRST_ROW + i
        f = [f'=IF({src}!B{r}="","",{src}!B{r})',
             f'=IF({src}!C{r}="","",{src}!C{r})',
             f'=IF({src}!G{r}="","",{src}!G{r})',
             f'=IF(AND(ISNUMBER(A{r}),A{r}<=3),"Required","")']
        for j, v in enumerate(f, 1):
            c = ws.cell(r, j, v)
            c.fill = GREY
            c.border = BOX
            c.font = F_BODY
            c.alignment = Alignment(vertical="top", horizontal="right" if j == 1 else "left")
        ws.row_dimensions[r].height = 22


def _lists(ws, model: SubmissionModel) -> None:
    for col, w in zip("ABCDEF", (22, 14, 14, 4, 46, 18)):
        ws.column_dimensions[col].width = w
    for col in "ABCDE":
        ws[f"{col}1"].fill = DARK
    ws["A1"] = "Who decides"
    ws["E1"] = "Elements (edit to match Slide 1)"
    ws["F1"] = "Colour on slides"
    ws["F1"].fill = DARK
    for cell in (ws["A1"], ws["E1"], ws["F1"]):
        cell.font = F_HEAD
    for i, w in enumerate(WHO_CHOICES, 2):
        ws.cell(i, 1, w).font = F_BODY
    names = model.element_names
    for i in range(ELEMENT_ROWS):
        r = 2 + i
        c = ws.cell(r, 5, names[i] if i < len(names) else None)
        c.fill = YELLOW
        c.border = BOX
        c.font = F_BODY
        if i < len(model.groups):
            sw = ws.cell(r, 6)
            sw.fill = PatternFill("solid", fgColor=model.groups[i].color.lstrip("#").upper())
            sw.border = BOX
    note_row = 2 + ELEMENT_ROWS + 2
    ws.cell(note_row, 1, "Yellow cells in column E are editable. Column A feeds the Who decides dropdown.").font = F_NOTE
    ws.cell(note_row + 1, 1, "Column F shows the colour each element uses on CONOPS Slides 1 and 2 (generated).").font = F_NOTE


def write_dsm(model: SubmissionModel, out_dir: str | Path) -> Path:
    """Write ``<Team>_DSM_<YYYYMMDD>.xlsx`` into ``out_dir``; returns the path."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws0 = wb.active
    ws0.title = INSTR_SHEET
    _instructions(ws0, model)
    _dsm(wb.create_sheet(DSM_SHEET), model)
    _index(wb.create_sheet(INDEX_SHEET))
    _lists(wb.create_sheet(LISTS_SHEET), model)
    wb.calculation.fullCalcOnLoad = True
    wb.active = 1
    path = out / model.dsm_filename
    wb.save(path)
    return path
