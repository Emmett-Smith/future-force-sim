"""Submission exports (Wave 4 B1-B2): the official BLUFOR Decision Support Matrix workbook and the
CONOPS slides (cover + Slides 1-3, 16:9 .pptx plus PNG renders), generated from a force design
on the official scenario.

* ``sim.exports.model``  - builds one ``SubmissionModel`` (element groups, DSM rows, DP markers,
  phases) from ``catalog.get_design(id, scenario)``; every text uses the scenario's official
  names (never the notional geography that some design names still carry).
* ``sim.exports.dsm_xlsx`` - writes ``<Team>_DSM_<YYYYMMDD>.xlsx`` laid out like the official
  template (Instructions, "BLUFOR DSM", "Slide 3 Index", "Lists").
* ``sim.exports.conops`` - builds the four slides once as a list of drawing primitives and
  renders them twice: native python-pptx shapes and a matplotlib PNG (2x, 2560 x 1440 px).
* ``sim.exports.submission.export_submission`` - one call that writes everything.

Everything is a DRAFT for the team to review: the text is derived mechanically from the
simulator's decision points, and rows the design does not contain are marked
"PROPOSED - team to confirm".
"""

from sim.exports.model import SubmissionModel, build_submission

__all__ = ["SubmissionModel", "build_submission"]
