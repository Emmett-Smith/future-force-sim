"""One call that writes the whole submission package for a design.

``export_submission(design_id, scenario_id="oland_official", team="TeamName", out_root="exports")``
writes into ``<out_root>/<design_id>/submission/``:

* ``<Team>_DSM_<YYYYMMDD>.xlsx``                       - the BLUFOR Decision Support Matrix
* ``<Team>_CONOPS_<YYYYMMDD>.pptx``                    - cover + Slides 1-3, 16:9
* ``<Team>_CONOPS_<YYYYMMDD>_slide<N>_<name>.png``     - 2x PNG of each slide (2560 x 1440 px)
* ``slide2_map.png``                                   - the concept map alone (300 dpi)
* ``submission_manifest.json``                         - rows, markers, phases, files (used by tests)
"""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import Any

from sim.exports.conops import concept_slide, cover_slide, decision_slide, force_slide, render_map
from sim.exports.dsm_xlsx import write_dsm
from sim.exports.model import DRAFT_NOTE, SubmissionModel, build_submission
from sim.exports.slides import render_png, write_pptx

SLIDE_NAMES = ["cover", "force_design", "concept", "decision_index"]
MAP_SIZE_IN = (8.45, 4.70)


def export_submission(design_id: str, scenario_id: str = "oland_official", team: str = "TeamName",
                      out_root: str | Path = "exports", date: _dt.date | None = None,
                      png: bool = True) -> dict[str, Any]:
    """Build the model and write the DSM workbook, the CONOPS deck and the slide PNGs."""
    m: SubmissionModel = build_submission(design_id, scenario_id, team=team, date=date)
    out = Path(out_root) / design_id / "submission"
    out.mkdir(parents=True, exist_ok=True)
    dsm = write_dsm(m, out)
    map_png = render_map(m, out / "slide2_map.png", *MAP_SIZE_IN, dpi=300)
    slides = [cover_slide(m), force_slide(m), concept_slide(m, map_png), decision_slide(m)]
    pptx = write_pptx(slides, out / f"{m.conops_basename}.pptx")
    pngs = []
    if png:
        for i, (sl, nm) in enumerate(zip(slides, SLIDE_NAMES)):
            pngs.append(str(render_png(sl, out / f"{m.conops_basename}_slide{i}_{nm}.png", dpi=192)))
    manifest = {
        "design_id": m.design_id, "design_title": m.design_title, "scenario_id": m.scenario_id, "team": m.team,
        "date": m.date.isoformat(), "note": DRAFT_NOTE,
        "files": {"dsm": str(dsm), "pptx": str(pptx), "map": str(map_png), "pngs": pngs},
        "elements": [{"name": g.name, "color": g.color, "units": [u.id for u in g.units]} for g in m.groups],
        "rows": [{"dp_no": r.dp_no, "name": r.name, "element": r.element, "who": r.who, "required": r.required,
                  "proposed": r.proposed, "sim_dp": r.sim_dp, "marker_xy_m": list(r.marker_xy)} for r in m.rows],
        "markers": [r.dp_no for r in m.rows],
        "phases": [{"no": p.no, "name": p.name, "start": p.start} for p in m.phases],
        "stats": m.stats,
    }
    on_disk = dict(manifest, files={"dsm": Path(dsm).name, "pptx": Path(pptx).name, "map": Path(map_png).name,
                                    "pngs": [Path(p).name for p in pngs]})
    (out / "submission_manifest.json").write_text(json.dumps(on_disk, indent=2, default=str))
    return manifest
