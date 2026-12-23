"""A-EW-15: the Red EW excursions hold jammers silent until the preparatory fires (D-051)."""

from __future__ import annotations

import math

import pytest

from sim.core.contracts import RunSpec
from sim.core.engine import Engine, build_world
from sim.domains.cyber_ew.common import jam_radius


def _run(until_h: float, **overrides):
    w = build_world(RunSpec(design_id="hybrid_resilient", coa_id="official_standard", variant="red_ew", seed=1000,
                            scenario_id="oland_official", fidelity="aggregate", param_overrides=overrides))
    j = next(e for e in w.entities.values() if "EW_EXC" in e.id)
    start, first_on, dist_on = (j.pos.x, j.pos.y), None, None
    eng, moved_before_prep = Engine(w), False
    prep_t = (w.coa.h_hour_h - w.coa.prep_fires_h) * 3600.0
    while w.t < until_h * 3600.0:
        eng.step()
        if w.t <= prep_t and (j.pos.x, j.pos.y) != start:
            moved_before_prep = True
        if first_on is None and j.id in w.blackboard["cyber_ew.active_jammers"]:
            first_on = w.t
            lead = w.blackboard["red.state"]["lead_xy"]
            dist_on = math.hypot(j.pos.x - lead[0], j.pos.y - lead[1])
    return w, j, prep_t, first_on, dist_on, moved_before_prep


def test_jammers_silent_and_still_until_prep_fires_then_jam_near_the_lead():
    _, j, prep_t, first_on, dist_on, moved = _run(9.0)
    assert not moved
    assert first_on is not None and first_on >= prep_t
    assert dist_on <= jam_radius(j) + 1000.0  # one tick of movement


def test_without_the_hold_jammers_radiate_from_the_start():
    *_, first_on, _, moved = _run(0.5, red_ew_hold=0.0)
    assert moved and first_on == pytest.approx(60.0, abs=60.0)
