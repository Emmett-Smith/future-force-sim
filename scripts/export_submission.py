"""Write the submission exports (DSM workbook + CONOPS slides) for one design.

Usage:
    .venv/bin/python scripts/export_submission.py --design hybrid_resilient [--scenario official]
        [--team "TeamName"] [--out exports] [--date 2026-12-20] [--no-png]

Outputs go to exports/<design>/submission/ (see sim/exports/submission.py). Everything is a
DRAFT generated from the simulator; the team must review it before submitting.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENARIOS = {"official": "oland_official", "notional": "oland_notional"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--design", required=True, help="design id, e.g. hybrid_resilient")
    ap.add_argument("--scenario", default="official", help="official | notional | <scenario id> (default official)")
    ap.add_argument("--team", default="TeamName", help="team name used in file names and on the slides")
    ap.add_argument("--out", default=str(ROOT / "exports"), help="output root (default exports/)")
    ap.add_argument("--date", default=None, help="submission date YYYY-MM-DD (default today)")
    ap.add_argument("--no-png", action="store_true", help="skip the slide PNG renders")
    a = ap.parse_args(argv)

    from sim.exports.submission import export_submission

    date = dt.date.fromisoformat(a.date) if a.date else None
    man = export_submission(a.design, SCENARIOS.get(a.scenario, a.scenario), team=a.team, out_root=a.out,
                            date=date, png=not a.no_png)
    print(f"Design {man['design_id']} on {man['scenario_id']}: {len(man['rows'])} decisions "
          f"({sum(r['proposed'] for r in man['rows'])} proposed)")
    for k in ("dsm", "pptx", "map"):
        print(f"  {k:5s} {man['files'][k]}")
    for p in man["files"]["pngs"]:
        print(f"  png   {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
