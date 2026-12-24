"""Build the submission files of our final design, ``layered_v1``, into exports/layered_v1/submission.

    FF_SCENARIO=official python scripts/build_layered_v1.py [--date 2026-12-23]

Same generator as scripts/export_submission.py, plus the parts of the concept that are orders rather than
simulator decision points: DP 8 (consolidate, no automatic counterattack), DP 9 (no indirect fire into built-up
areas without clearance), DP 10 (missiles hold fire against one-way drones), and the support company the
simulator does not count. The slides, their images and the workbook come from one model, so they always match.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SUPPORT_PEOPLE, TOTAL_PEOPLE, TOTAL_COST_M = 190, 590, 700


def final_model(date: dt.date):
    from sim.exports.model import DSMRow, build_submission

    m = build_submission("layered_v1", "oland_official", date=date)
    by_no = {r.dp_no: r for r in m.rows}
    if len(m.rows) != 8:
        raise SystemExit(f"expected 8 generated decisions, got {len(m.rows)}")
    r8 = by_no[8]
    r8.name = "Commence Phase 3 (consolidate)"
    r8.then = ("The force consolidates on its battle positions and keeps striking REDFOR by fire up to the border. "
               "The mechanized company counterattacks only to retake a position REDFOR has seized.")
    r8.rules = ("PROPOSED - team to confirm. We simulated the alternative: an automatic counterattack once REDFOR fell to "
                "50, 30 or 20% strength tied on the official Red plans but raised Blue casualties from 5 to between 9 and 18 "
                "per battle on 40 random plans.")
    r8.arrows, r8.proposed, r8.sim_dp = [], True, None
    m.rows.append(DSMRow(
        dp_no=9, element=next(g.name for g in m.groups if g.key == "strike"),
        name="Clear indirect fire into a built-up area",
        if_="A REDFOR target is inside Oland City or another built-up area.",
        and_="The target is positively identified and the collateral-damage estimate is acceptable.",
        then="Mortars, rockets or loitering munitions may engage that one target. Otherwise infantry and armed robots engage it by direct fire.",
        who="Human", fallback="No clearance, no fire: indirect fire stays outside built-up areas.",
        rules="PROPOSED - team to confirm. Enforced in the simulator, this removed all Blue indirect fire into the city with no measurable change in score.",
        required=False, proposed=True, sim_dp=None, marker_xy=(30500.0, 6500.0)))
    m.rows.append(DSMRow(
        dp_no=10, element=next(g.name for g in m.groups if g.key == "air_defense"),
        name="Hold missiles against one-way attack drones",
        if_="A one-way attack drone group is inbound to the Camp, the Port or a fuel, power or comms site.",
        and_="The group is still more than 5 km from its target.",
        then="Low-cost interceptor drones and RF teams engage first. Medium-range missiles hold fire.",
        who="Autonomy", fallback="Missiles fire at once if the cheaper layers are out of rounds or the group is inside 5 km.",
        rules="PROPOSED - team to confirm. Standing fire-control rule. In the simulator it cut interceptor spending per 100-drone attack from about $56M to $19M, with no drone reaching its target.",
        required=False, proposed=True, sim_dp=None, marker_xy=(21500.0, 4500.0)))
    who = m.stats["who"]
    who["Human"] += 1
    who["Autonomy"] += 1
    m.stats["decisions"] = len(m.rows)
    m.stats["proposed"] = sum(r.proposed for r in m.rows)
    m.one_line = ("Area defense of Camp Oland: 833 uncrewed systems and munitions break up the attack in depth; armed robots hold "
                  "the three obstacle sites, infantry hold Oland City and Oland Airport (K1), and one mechanized company waits in reserve.")
    p2, p3 = m.phases[1], m.phases[2]
    p2.summary = ("Robots hold the obstacle sites; infantry hold Oland City and the airport (K1); obstacles close the main axis "
                  "(DP 7). No indirect fire into built-up areas (DP 9); missiles hold against one-way drones (DP 10).")
    p3.name = "Consolidate"
    p3.summary = ("The force consolidates and keeps striking REDFOR by fire up to the border. The mechanized company "
                  "counterattacks only to retake a lost position (DP 8).")
    return m


def _swap(slide, old: str, new: str) -> None:
    n = 0
    for sh in slide.shapes:
        for p in getattr(sh, "paras", []):
            if old in p.text:
                p.text, n = p.text.replace(old, new), n + 1
    if not n:
        raise SystemExit(f"text not found on slide: {old!r}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--date", default="2026-12-23")
    ap.add_argument("--out", type=Path, default=ROOT / "exports" / "layered_v1" / "submission")
    a = ap.parse_args(argv)
    from sim.exports.conops import _money, concept_slide, cover_slide, decision_slide, force_slide, render_map
    from sim.exports.dsm_xlsx import write_dsm
    from sim.exports.slides import render_png, write_pptx
    from sim.exports.submission import MAP_SIZE_IN, SLIDE_NAMES

    m = final_model(dt.date.fromisoformat(a.date))
    a.out.mkdir(parents=True, exist_ok=True)
    write_dsm(m, a.out)
    map_png = render_map(m, a.out / "slide2_map.png", *MAP_SIZE_IN, dpi=200)
    slides = [cover_slide(m), force_slide(m), concept_slide(m, map_png), decision_slide(m)]
    st = m.stats
    _swap(slides[0], f"about {st['personnel']} crew and staff (catalog crews)",
          f"about {TOTAL_PEOPLE}, incl. a ~{SUPPORT_PEOPLE} support company")
    _swap(slides[0], f"{_money(st['cost_usd'])} of {_money(st['budget_cap_usd'])} cap (notional catalog costs)",
          f"about ${TOTAL_COST_M} M (notional class costs)")
    _swap(slides[1], f"about {st['personnel']} people: who is in the force, how it is organized, and who commands what.",
          f"about {TOTAL_PEOPLE} people, including a support company of about {SUPPORT_PEOPLE} not drawn below.")
    write_pptx(slides, a.out / f"{m.conops_basename}.pptx")
    pngs = [render_png(s, a.out / f"{m.conops_basename}_slide{i}_{n}.png", dpi=144).name
            for i, (s, n) in enumerate(zip(slides, SLIDE_NAMES, strict=True))]
    (a.out / "submission_manifest.json").write_text(json.dumps({
        "design_id": m.design_id, "design_title": m.design_title, "scenario_id": m.scenario_id, "date": m.date.isoformat(),
        "note": "DRAFT, not submitted", "files": {"dsm": m.dsm_filename, "pptx": f"{m.conops_basename}.pptx", "pngs": pngs},
        "decisions": [{"dp_no": r.dp_no, "name": r.name, "who": r.who, "proposed": r.proposed} for r in m.rows],
        "stats": st, "people_with_support_company": TOTAL_PEOPLE, "cost_musd_with_support_company": TOTAL_COST_M}, indent=2) + "\n")
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
