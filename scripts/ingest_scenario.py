#!/usr/bin/env python
"""Scenario Package ingest helper (Wave 3 P0). Walk-through: docs/SCENARIO_INGEST_CHECKLIST.md.

Subcommands
  render   PDF map pages -> PNG (pdftoppm, 150 dpi) in scenario/official/maps/
  extract  PDF -> text transcript beside each PDF (pdftotext -layout)
  grid     overlay a km grid on a rendered map page using the scenario's pixel->metre transform,
           so the team can read coordinates off the image
  check    validate a scenario + its Red OOB/COAs: schema, every item has provenance
           (source with page note, or assumption/notional with rationale), Red platforms exist,
           named positions/routes/objectives referenced by the OOB/COAs exist, points inside extent
  assumptions  print the Markdown table of every assumption: true entry (for ASSUMPTIONS.md)

Examples
  python scripts/ingest_scenario.py render --pdf scenario/official/Future_Force_Challenge_Scenario_Package.pdf --pages 8-22
  python scripts/ingest_scenario.py grid --page scenario/official/maps/p-10.png --x0 380 --y0 822 --mpp 86
  python scripts/ingest_scenario.py check oland_official
  python scripts/ingest_scenario.py assumptions oland_official
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PROV_LISTS = ("objectives", "named_positions", "routes", "roads", "bridges", "phase_lines", "sectors")
PROV_SCALARS = ("start_time", "georef", "extent", "terrain", "weather", "roe", "blue_constraints", "scoring_refs",
                "duration_h", "landcover_classes")


def _need(tool: str) -> str:
    p = shutil.which(tool)
    if not p:
        sys.exit(f"{tool} not found (install poppler: brew install poppler)")
    return p


def cmd_render(a: argparse.Namespace) -> int:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    first, _, last = a.pages.partition("-")
    subprocess.run([_need("pdftoppm"), "-r", str(a.dpi), "-f", first, "-l", last or first, "-png", a.pdf,
                    str(out / "p")], check=True)
    print(f"rendered pages {a.pages} of {a.pdf} -> {out}/p-NN.png")
    return 0


def cmd_extract(a: argparse.Namespace) -> int:
    for pdf in a.pdfs:
        txt = Path(pdf).with_suffix(".txt")
        subprocess.run([_need("pdftotext"), "-layout", pdf, str(txt)], check=True)
        print(f"{pdf} -> {txt}")
    return 0


def cmd_grid(a: argparse.Namespace) -> int:
    from PIL import Image, ImageDraw

    im = Image.open(a.page).convert("RGB")
    d = ImageDraw.Draw(im)
    step_px = a.step_km * 1000.0 / a.mpp
    k = 0
    while a.x0 + k * step_px < im.width:
        x = a.x0 + k * step_px
        d.line([(x, 0), (x, im.height)], fill=(255, 255, 0), width=1)
        d.text((x + 2, 2), f"{k * a.step_km:g}", fill=(255, 255, 0))
        k += 1
    k = 0
    while a.y0 - k * step_px > 0:
        y = a.y0 - k * step_px
        d.line([(0, y), (im.width, y)], fill=(0, 255, 255), width=1)
        d.text((2, y - 12), f"{k * a.step_km:g}", fill=(0, 255, 255))
        k += 1
    out = a.out or str(Path(a.page).with_name(Path(a.page).stem + "_grid.png"))
    im.save(out)
    print(f"grid ({a.step_km} km; x = (px - {a.x0}) * {a.mpp}, y = ({a.y0} - py) * {a.mpp}) -> {out}")
    return 0


def _has_prov(prov: dict[str, Any], key: str) -> bool:
    if key in prov:
        return True
    parts = key.split(".")
    return any(".".join(parts[:i]) in prov for i in range(1, len(parts)))


def check(scenario_id: str) -> list[str]:
    from sim.core.catalog import get_scenario, load_catalog_tolerant, scenario_path
    from sim.core.schemas import load_coas, load_red_oob

    errs: list[str] = []
    sc = get_scenario(scenario_id)
    prov = sc.provenance
    for lst in PROV_LISTS:
        for item in getattr(sc, lst):
            if not _has_prov(prov, f"{lst}.{item.id}"):
                errs.append(f"scenario: {lst}.{item.id} has no provenance entry")
    for k in PROV_SCALARS:
        if not _has_prov(prov, k):
            errs.append(f"scenario: {k} has no provenance entry")
    W, H = sc.extent.width_m, sc.extent.height_m

    def inside(tag: str, pts: Any) -> None:
        for x, y in pts:
            if not (0 <= x <= W and 0 <= y <= H):
                errs.append(f"scenario: {tag} point ({x}, {y}) outside the extent")

    for o in sc.objectives:
        inside(f"objective {o.id}", [o.pos])
    for p in sc.named_positions:
        inside(f"position {p.id}", [p.pos])
    for r in sc.routes:
        inside(f"route {r.id}", r.points)
    if abs(sum(o.weight for o in sc.objectives) - 1.0) > 1e-6:
        errs.append(f"scenario: objective weights sum to {sum(o.weight for o in sc.objectives):.3f}, expected 1")
    pos_ids = {p.id for p in sc.named_positions}
    route_ids = {r.id for r in sc.routes}
    obj_ids = {o.id for o in sc.objectives} | set(sc.objective_aliases)
    oob = load_red_oob(sc)
    cat, _ = load_catalog_tolerant()
    for u in oob.units:
        if u.platform not in cat:
            errs.append(f"oob: unit {u.id} platform {u.platform!r} not in data/platforms")
        if u.start.named and u.start.named not in pos_ids:
            errs.append(f"oob: unit {u.id} start {u.start.named!r} is not a named position")
    unit_ids = {u.id for u in oob.units}
    for c in load_coas(sc).values():
        for rid in [c.main_axis, *c.force_split]:
            if rid not in route_ids:
                errs.append(f"coa {c.id}: route {rid!r} not in scenario routes")
        for oid in c.objective_priority:
            if oid not in obj_ids:
                errs.append(f"coa {c.id}: objective {oid!r} unknown")
        for uid, g in c.assignments.items():
            if uid not in unit_ids:
                errs.append(f"coa {c.id}: assignment for unknown unit {uid!r}")
            if g != "reserve" and g not in route_ids:
                errs.append(f"coa {c.id}: assignment group {g!r} is not a route or 'reserve'")
    if sc.standard_coa not in load_coas(sc):
        errs.append(f"scenario: standard_coa {sc.standard_coa!r} not in COA file")
    _ = scenario_path  # noqa: F841 (kept for callers that want the file path)
    return errs


def assumptions(scenario_id: str) -> list[tuple[str, str, str]]:
    from sim.core.catalog import get_scenario
    from sim.core.schemas import load_red_oob

    sc = get_scenario(scenario_id)
    rows = [(f"{sc.id}:{k}", p.rationale or "", p.source or "") for k, p in sc.provenance.items()
            if p.assumption or p.notional]
    oob = load_red_oob(sc)
    rows += [(f"{oob.id}:{k}", p.rationale or "", p.source or "") for k, p in oob.provenance.items()
             if p.assumption or p.notional]
    return rows


def cmd_check(a: argparse.Namespace) -> int:
    errs = check(a.scenario)
    for e in errs:
        print("ERROR", e)
    print(f"{a.scenario}: {'OK' if not errs else f'{len(errs)} problem(s)'}")
    return 1 if errs else 0


def cmd_assumptions(a: argparse.Namespace) -> int:
    print("| ID | Assumption (rationale) | Inferred from |\n|---|---|---|")
    for i, (k, r, s) in enumerate(assumptions(a.scenario), 1):
        print(f"| A-SCN-{i:02d} `{k}` | {r} | {s or '-'} |")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("render")
    r.add_argument("--pdf", required=True)
    r.add_argument("--pages", required=True, help="e.g. 8-22")
    r.add_argument("--dpi", type=int, default=150)
    r.add_argument("--out", default=str(ROOT / "scenario/official/maps"))
    r.set_defaults(fn=cmd_render)
    e = sp.add_parser("extract")
    e.add_argument("pdfs", nargs="+")
    e.set_defaults(fn=cmd_extract)
    g = sp.add_parser("grid")
    g.add_argument("--page", required=True)
    g.add_argument("--x0", type=float, required=True, help="pixel column of x = 0")
    g.add_argument("--y0", type=float, required=True, help="pixel row of y = 0")
    g.add_argument("--mpp", type=float, required=True, help="metres per pixel")
    g.add_argument("--step-km", type=float, default=5.0)
    g.add_argument("--out", default=None)
    g.set_defaults(fn=cmd_grid)
    c = sp.add_parser("check")
    c.add_argument("scenario", nargs="?", default="oland_official")
    c.set_defaults(fn=cmd_check)
    s = sp.add_parser("assumptions")
    s.add_argument("scenario", nargs="?", default="oland_official")
    s.set_defaults(fn=cmd_assumptions)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
