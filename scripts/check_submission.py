"""Check a submission folder against the official requirements (docs/submission_checklist.json).

Usage:
    .venv/bin/python scripts/check_submission.py exports/hybrid_resilient [--json out.json] [--strict]

What it checks (plain language). It looks recursively in the folder for the four required parts
(abstract, thesis, CONOPS slides + DSM workbook, video) and tests what a script can test:

- Abstract: word count of the abstract text only (between the ABSTRACT START / END markers when present,
  otherwise the whole file) against the 500-word limit.
- Thesis: page count from a PDF (pdfinfo) when there is one; otherwise an estimate from the words of body
  prose (~275 words per double-spaced page) plus tables and figures. Only a PDF gives an exact count.
- CONOPS: the .pptx has a cover + at least three slides, 16:9 (python-pptx), no embedded video/audio; a PDF
  export exists; file names follow [TeamName]_CONOPS_[date] / [TeamName]_DSM_[date].xlsx.
- DSM workbook (openpyxl): the "BLUFOR DSM" sheet exists (plus "Slide 3 Index" and "Lists"), 8-14 decisions,
  rows 1-3 are the required decisions, every "Who decides" is Human / Human on the loop / Autonomy, and every
  row has If, Then and a Fallback.
- Video (ffprobe, if installed): MP4, <= 180 s, >= 1280 x 720, 16:9, has an audio track.
- Team ID, AI Use Disclosure, and leftover placeholders / DRAFT markers in the deliverables.
- Everything a script cannot judge (eligibility, fonts and margins, citations, conduct) is listed as MANUAL.

Statuses: PASS, FAIL (a requirement is not met or a part is missing), WARN (cannot be confirmed
automatically, or an estimate near a limit), MANUAL (a person must check). Exit code 1 if any FAIL.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CHECKLIST = ROOT / "docs" / "submission_checklist.json"


@dataclass
class Result:
    req: str
    check: str
    status: str  # PASS | FAIL | WARN | MANUAL
    detail: str
    source: str = ""


def count_words(text: str) -> int:
    """Whitespace-separated tokens that contain a letter or digit, after removing Markdown markup.
    The same rule as scripts/draft_thesis.py (and close to a word processor's count)."""
    t = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"[#*_>|]", " ", t)
    return sum(1 for tok in t.split() if re.search(r"[A-Za-z0-9]", tok))


def read_text(p: Path) -> str:
    """Plain text of a .md/.txt/.docx/.pptx/.xlsx file ('' if it cannot be read)."""
    suf = p.suffix.lower()
    try:
        if suf in (".md", ".txt"):
            return p.read_text(encoding="utf-8", errors="replace")
        if suf == ".docx":
            with zipfile.ZipFile(p) as z:
                xml = z.read("word/document.xml").decode("utf-8", "replace")
            xml = re.sub(r"</w:p>", "\n", xml)
            return re.sub(r"<[^>]+>", "", xml)
        if suf == ".pptx":
            from pptx import Presentation

            out = []
            for slide in Presentation(str(p)).slides:
                for sh in slide.shapes:
                    if sh.has_text_frame:
                        out.append(sh.text_frame.text)
                    if getattr(sh, "has_table", False) and sh.has_table:
                        out += [c.text for row in sh.table.rows for c in row.cells]
            return "\n".join(out)
        if suf == ".xlsx":
            import openpyxl

            wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
            out = []
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    out += [str(c) for c in row if c is not None]
            return "\n".join(out)
        if suf == ".pdf" and shutil.which("pdftotext"):
            return subprocess.run(["pdftotext", "-layout", str(p), "-"], capture_output=True, text=True,
                                  timeout=60).stdout
    except Exception as exc:  # noqa: BLE001 - report, do not crash the checklist
        return f"<<unreadable: {exc}>>"
    return ""


def find(folder: Path, globs: list[str]) -> list[Path]:
    out: set[Path] = set()
    for g in globs:
        out |= {p for p in folder.rglob(g) if p.is_file() and not p.name.startswith((".", "~$"))}
    return sorted(out)


# ------------------------------------------------------------------------------------------------
# Individual checks
# ------------------------------------------------------------------------------------------------


def check_abstract(folder: Path, fc: dict[str, Any]) -> list[Result]:
    files = find(folder, fc["globs"])
    if not files:
        return [Result(fc["requirement"], "Abstract present", "FAIL", "no abstract file (*abstract*.md/.txt/.docx)")]
    p = files[0]
    text = read_text(p)
    a, b = fc.get("body_markers", ["", ""])
    if a and a in text and b in text:
        body, how = text.split(a, 1)[1].split(b, 1)[0], "text between the ABSTRACT START/END markers"
    else:
        body, how = text, "whole file (no markers: headers and notes are counted too)"
    n = count_words(body)
    st = "PASS" if n <= fc["max_words"] else "FAIL"
    return [Result(fc["requirement"], "Abstract present", "PASS", rel(p)),
            Result(fc["requirement"], "Abstract <= 500 words", st, f"{n} words ({how})")]


def pdf_pages(p: Path) -> int | None:
    if shutil.which("pdfinfo"):
        out = subprocess.run(["pdfinfo", str(p)], capture_output=True, text=True, timeout=60).stdout
        m = re.search(r"^Pages:\s+(\d+)", out, flags=re.M)
        if m:
            return int(m.group(1))
    data = p.read_bytes()
    n = len(re.findall(rb"/Type\s*/Page[^s]", data))
    return n or None


def check_thesis(folder: Path, fc: dict[str, Any]) -> list[Result]:
    files = find(folder, fc["globs"])
    if not files:
        return [Result(fc["requirement"], "Thesis present", "FAIL", "no thesis file (*thesis*.pdf/.docx/.md)")]
    pdfs = [p for p in files if p.suffix.lower() == ".pdf"]
    res = [Result(fc["requirement"], "Thesis present", "PASS", ", ".join(rel(p) for p in files))]
    lo, hi = fc["min_pages"], fc["max_pages"]
    if pdfs:
        n = pdf_pages(pdfs[0])
        if n is None:
            res.append(Result(fc["requirement"], "Thesis 5-10 pages", "WARN", f"could not count pages of {rel(pdfs[0])}"))
        else:
            st = "PASS" if lo <= n <= hi else "WARN"
            res.append(Result(fc["requirement"], "Thesis 5-10 pages", st,
                              f"{n} PDF pages (references are excluded from the limit: subtract them yourself)"))
        return res
    p = files[0]
    text = read_text(p)
    if "<!-- THESIS BODY START -->" in text:
        sys.path.insert(0, str(ROOT / "scripts"))
        from draft_thesis import prose_words  # same rule the draft generator uses

        words = prose_words(text)
        body = text.split("<!-- THESIS BODY START -->", 1)[1].split("<!-- THESIS BODY END -->", 1)[0]
    else:
        body = re.split(r"(?im)^#+\s*references", text)[0]
        words = count_words(body)
    n_tab = len(re.findall(r"(?m)^\*Table \d", body))
    n_fig = len(re.findall(r"(?m)^!\[", body))
    est = words / fc["words_per_page_estimate"]
    lo_e, hi_e = est + 0.3 * (n_tab + n_fig), est + 0.6 * (n_tab + n_fig)
    if hi_e < lo or lo_e > hi:
        st = "FAIL"
    elif lo_e < lo or hi_e > hi:
        st = "WARN"
    else:
        st = "WARN"  # an estimate is never a PASS: export a PDF
    res.append(Result(fc["requirement"], "Thesis 5-10 pages", st,
                      f"estimate {lo_e:.1f}-{hi_e:.1f} pages ({words} prose words, {n_tab} tables, {n_fig} figures) "
                      f"from {p.suffix}; export a PDF for an exact count"))
    return res


def check_conops(folder: Path, fc: dict[str, Any], placeholder_team: str = "TeamName") -> list[Result]:
    req = fc["requirement"]
    files = find(folder, fc["globs"])
    pdfs = find(folder, fc["pdf_globs"])
    if not files and not pdfs:
        return [Result(req, "CONOPS slides present", "FAIL", "no *_CONOPS_*.pptx or .pdf")]
    res: list[Result] = [Result(req, "CONOPS slides present", "PASS", ", ".join(rel(p) for p in files + pdfs))]
    if files:
        from pptx import Presentation

        p = files[0]
        prs = Presentation(str(p))
        n = len(prs.slides)
        res.append(Result(req, "Cover + >= 3 content slides", "PASS" if n >= fc["min_slides"] else "FAIL",
                          f"{n} slides (cover + {max(0, n - 1)} content)"))
        ar = prs.slide_width / prs.slide_height
        res.append(Result("R-CON-02", "16:9 slides", "PASS" if abs(ar - fc["aspect"]) <= fc["aspect_tol"] else "FAIL",
                          f"{prs.slide_width / 914400:.2f} x {prs.slide_height / 914400:.2f} in (ratio {ar:.3f})"))
        with zipfile.ZipFile(p) as z:
            media = [nm for nm in z.namelist() if re.search(r"ppt/media/.*\.(mp4|mov|avi|wmv|m4v|mp3|wav|m4a)$", nm, re.I)]
            anim = sum(1 for nm in z.namelist() if nm.startswith("ppt/slides/slide") and nm.endswith(".xml")
                       and b"<p:timing" in z.read(nm))
        res.append(Result("R-CON-02", "No embedded media / animations", "PASS" if not media and not anim else "WARN",
                          f"{len(media)} embedded media files, {anim} slides with animation timing"))
    res.append(Result("R-CON-02", "CONOPS exported as PDF", "PASS" if pdfs else "FAIL",
                      rel(pdfs[0]) if pdfs else "no *_CONOPS_*.pdf (CONOPS Shell p. 7: 16:9 slides exported as PDF)"))
    rx = re.compile(fc["name_regex"])
    for p in files + pdfs:
        m = rx.match(p.name)
        if not m:
            res.append(Result("R-CON-03", f"File name {p.name}", "FAIL", "expected [TeamName]_CONOPS_[date]"))
        elif m.group("team") == placeholder_team:
            res.append(Result("R-CON-03", f"File name {p.name}", "WARN", "team name is still the placeholder 'TeamName'"))
        else:
            res.append(Result("R-CON-03", f"File name {p.name}", "PASS", f"team {m.group('team')}, date {m.group('date')}"))
    return res


def check_dsm(folder: Path, fc: dict[str, Any], placeholder_team: str = "TeamName") -> list[Result]:
    req = fc["requirement"]
    files = find(folder, fc["globs"])
    if not files:
        return [Result(req, "DSM workbook present", "FAIL", "no *_DSM_*.xlsx")]
    import openpyxl

    p = files[0]
    res = [Result(req, "DSM workbook present", "PASS", rel(p))]
    m = re.match(fc["name_regex"], p.name)
    if not m:
        res.append(Result("R-CON-03", f"File name {p.name}", "FAIL", "expected [TeamName]_DSM_[date].xlsx"))
    else:
        res.append(Result("R-CON-03", f"File name {p.name}", "WARN" if m.group("team") == placeholder_team else "PASS",
                          "team name is still the placeholder 'TeamName'" if m.group("team") == placeholder_team
                          else f"team {m.group('team')}, date {m.group('date')}"))
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    names = wb.sheetnames
    for sh in fc["required_sheets"]:
        res.append(Result("R-DSM-01", f"Sheet '{sh}'", "PASS" if sh in names else "FAIL", f"sheets: {names}"))
    for sh in fc["expected_sheets"] + ["Lists"]:
        res.append(Result("R-DSM-01", f"Sheet '{sh}'", "PASS" if sh in names else "WARN",
                          "present" if sh in names else "missing (template has it)"))
    if "BLUFOR DSM" not in names:
        return res
    header: list[str] | None = None
    rows: list[dict[str, str]] = []
    for row in wb["BLUFOR DSM"].iter_rows(values_only=True):
        cells = ["" if c is None else str(c).strip() for c in row]
        if header is None:
            if "DP #" in cells and "If" in cells:
                header = cells
            continue
        rec = dict(zip(header, cells, strict=False))
        if re.fullmatch(r"\d+(\.0)?", rec.get("DP #", "")):
            rows.append(rec)
    n = len(rows)
    res.append(Result("R-DSM-02", "8-14 decisions", "PASS" if fc["min_decisions"] <= n <= fc["max_decisions"] else "WARN",
                      f"{n} decision rows"))
    first3 = [r.get("Decision point", "") for r in rows[:3]]
    ok = all(any(first3[i].lower().startswith(k.lower()) for i in range(len(first3))) for k in fc["required_decisions"])
    order_ok = len(first3) == 3 and all(first3[i].lower().startswith(k.lower())
                                        for i, k in enumerate(fc["required_decisions"]))
    res.append(Result("R-DSM-02", "Required decisions in rows 1-3", "PASS" if order_ok else ("WARN" if ok else "FAIL"),
                      "; ".join(first3) or "none"))
    bad_who = [r.get("DP #") for r in rows if r.get("Who decides", "") not in fc["who_values"]]
    res.append(Result("R-DSM-03", "Who decides = Human / Human on the loop / Autonomy",
                      "PASS" if not bad_who else "FAIL", f"invalid in DP {bad_who}" if bad_who else "all valid"))
    missing = [r.get("DP #") for r in rows if not (r.get("If") and r.get("Then") and r.get("Fallback"))]
    res.append(Result("R-DSM-03", "Every row has If, Then and Fallback", "PASS" if not missing else "FAIL",
                      f"incomplete DP {missing}" if missing else "complete"))
    return res


def check_video(folder: Path, fc: dict[str, Any]) -> list[Result]:
    req = fc["requirement"]
    files = find(folder, fc["globs"])
    if not files:
        return [Result(req, "Video present (MP4)", "FAIL", "no .mp4 in the folder (Briefing video mode, NEXT_STEPS B4)")]
    p = files[0]
    res = [Result(req, "Video present (MP4)", "PASS", rel(p))]
    if not shutil.which("ffprobe"):
        return res + [Result("R-VID-02", "Video duration / resolution", "WARN", "ffprobe not installed: check by hand")]
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height",
                          "-of", "json", str(p)], capture_output=True, text=True, timeout=60)
    try:
        info = json.loads(out.stdout or "{}")
    except json.JSONDecodeError:
        return res + [Result("R-VID-02", "Video readable", "FAIL", out.stderr.strip()[:200])]
    dur = float(info.get("format", {}).get("duration", "nan"))
    vids = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    auds = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    res.append(Result("R-VID-01", "Video <= 3 min", "PASS" if dur <= fc["max_seconds"] else "FAIL", f"{dur:.1f} s"))
    if vids:
        w, h = int(vids[0].get("width", 0)), int(vids[0].get("height", 0))
        res.append(Result("R-VID-02", "Video >= 1280 x 720", "PASS" if w >= fc["min_width"] and h >= fc["min_height"]
                          else "FAIL", f"{w} x {h}"))
        ar = w / h if h else 0
        res.append(Result("R-VID-02", "Video landscape 16:9", "PASS" if abs(ar - fc["aspect"]) <= fc["aspect_tol"]
                          else "FAIL", f"ratio {ar:.3f}"))
    else:
        res.append(Result("R-VID-02", "Video stream", "FAIL", "no video stream"))
    res.append(Result("R-VID-02", "Audio track (English narration)", "PASS" if auds else "FAIL",
                      f"{len(auds)} audio stream(s); narration language and clarity: check by ear"))
    if p.suffix.lower() != ".mp4":
        res.append(Result("R-VID-02", "MP4 container", "FAIL", p.name))
    return res


def deliverables(folder: Path, cl: dict[str, Any]) -> list[Path]:
    fcs = cl["file_checks"]
    out: list[Path] = []
    for k in ("abstract", "thesis", "conops", "dsm"):
        out += find(folder, fcs[k]["globs"])
    out += find(folder, fcs["conops"]["pdf_globs"])
    return sorted(set(out))


def check_text_items(folder: Path, cl: dict[str, Any]) -> list[Result]:
    files = deliverables(folder, cl)
    texts = {p: read_text(p) for p in files}
    res: list[Result] = []
    # Team ID (Research Challenge ID) on every file
    idpat = re.compile(r"(?i)(research challenge id|team id)\s*[:\-]\s*(\S[^\n]*)")
    no_id, unreadable = [], []
    for p, t in texts.items():
        if not t.strip() or t.startswith("<<unreadable"):
            unreadable.append(p.name)
            continue
        m = idpat.search(t)
        if not m or "[" in m.group(2) or "assigned" in m.group(2).lower():
            no_id.append(p.name)
    detail = ("no filled-in 'Research Challenge ID:' / 'Team ID:' in " + ", ".join(no_id)) if no_id else \
        f"found in {len(texts) - len(unreadable)} files"
    if unreadable:
        detail += "; could not read text of " + ", ".join(unreadable) + " (check by eye)"
    res.append(Result("R-REG-02", "Team ID on all submitted materials",
                      "FAIL" if no_id else ("WARN" if unreadable else "PASS"), detail))
    # AI Use Disclosure in the written submission
    written = [p for p in files if re.search(r"(?i)thesis", p.name)]
    ai_ok, ai_detail = False, "no thesis file"
    for p in written:
        t = texts[p]
        m = re.search(r"(?is)AI Use Disclosure[^\n]*\n(.*?)(\n#+ |\Z)", t)
        if m:
            body = m.group(1).strip()
            if body and "[[" not in body:
                ai_ok, ai_detail = True, f"section in {p.name}"
            else:
                ai_detail = f"section in {p.name} is still a placeholder"
        else:
            ai_detail = f"no 'AI Use Disclosure' section in {p.name}"
    res.append(Result("R-INT-02", "AI Use Disclosure written", "PASS" if ai_ok else "FAIL", ai_detail))
    # leftover placeholders / draft markers
    pats = cl["file_checks"]["placeholders"]["patterns"]
    hits = []
    for p, t in texts.items():
        found = [q for q in pats if q in t]
        if found:
            hits.append(f"{p.name}: {', '.join(found)}")
    res.append(Result("R-SUB-01", "No placeholders or DRAFT markers left", "FAIL" if hits else "PASS",
                      "; ".join(hits) if hits else "clean"))
    return res


def manual_items(cl: dict[str, Any]) -> list[Result]:
    out = []
    for r in cl["requirements"]:
        if r.get("check") == "manual" or (r.get("cycle0") and not r.get("check")):
            out.append(Result(r["id"], r["item"], "MANUAL", r["requirement"],
                              f"{r['source']} p. {r['page']}" + (f"; {r['also']}" if r.get("also") else "")))
    return out


def rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(ROOT))
    except ValueError:
        return str(p)


def run(folder: Path, cl: dict[str, Any]) -> list[Result]:
    fcs = cl["file_checks"]
    src = {r["id"]: f"{r['source']} p. {r['page']}" for r in cl["requirements"]}
    res: list[Result] = []
    res += check_abstract(folder, fcs["abstract"])
    res += check_thesis(folder, fcs["thesis"])
    res += check_conops(folder, fcs["conops"])
    res += check_dsm(folder, fcs["dsm"])
    res += check_video(folder, fcs["video"])
    res += check_text_items(folder, cl)
    for r in res:
        r.source = r.source or src.get(r.req, "")
    return res + manual_items(cl)


def print_table(res: list[Result], folder: Path) -> None:
    w_req, w_chk = 10, 46
    print(f"Submission check: {rel(folder)}  (requirements: {rel(CHECKLIST)})\n")
    print(f"{'STATUS':<7} {'REQ':<{w_req}} {'CHECK':<{w_chk}} DETAIL")
    print("-" * 120)
    order = {"FAIL": 0, "WARN": 1, "PASS": 2, "MANUAL": 3}
    for r in sorted(res, key=lambda r: (order[r.status], r.req)):
        det = r.detail if len(r.detail) <= 150 else r.detail[:147] + "..."
        print(f"{r.status:<7} {r.req:<{w_req}} {r.check[:w_chk]:<{w_chk}} {det}" + (f"  [{r.source}]" if r.source else ""))
    counts = {k: sum(1 for r in res if r.status == k) for k in order}
    print("-" * 120)
    print("  ".join(f"{k} {v}" for k, v in counts.items()))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", help="e.g. exports/hybrid_resilient")
    ap.add_argument("--checklist", default=str(CHECKLIST))
    ap.add_argument("--json", default=None, help="also write the results as JSON to this path")
    ap.add_argument("--strict", action="store_true", help="exit 1 on WARN as well as FAIL")
    a = ap.parse_args(argv)
    folder = Path(a.folder).resolve()
    if not folder.is_dir():
        print(f"not a folder: {folder}", file=sys.stderr)
        return 2
    cl = json.loads(Path(a.checklist).read_text(encoding="utf-8"))
    res = run(folder, cl)
    print_table(res, folder)
    if a.json:
        Path(a.json).write_text(json.dumps([asdict(r) for r in res], indent=1), encoding="utf-8")
    bad = {"FAIL", "WARN"} if a.strict else {"FAIL"}
    return 1 if any(r.status in bad for r in res) else 0


if __name__ == "__main__":
    raise SystemExit(main())
