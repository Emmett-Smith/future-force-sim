"""A-AUT-01/02 apply to Blue uncrewed systems only; A-AUT-04/05 to Red uncrewed systems only."""

from __future__ import annotations

import pytest

from sim.core.builder import make_entity
from sim.core.contracts import AutonomyLevel, EntityStatus, LostLinkBehavior, ModChannel, RunSpec, Side
from sim.core.engine import build_world
from sim.core.schemas import ModelParams


def _ent(w, eid, pid, side, level=AutonomyLevel.HUMAN_ON_THE_LOOP):
    rt = w.catalog[pid].to_runtime()
    e = make_entity(w, eid=eid, name=eid, side=side, rt=rt, unit_id=eid, xy=(15000, 17000), count=1,
                    level=level, lost_link=LostLinkBehavior.RETURN_TO_BASE, mission=None, status=EntityStatus.ACTIVE)
    w.add_entity(e)
    return e


@pytest.mark.parametrize("blue_first", [True, False])
def test_autonomy_multipliers_split_by_side(blue_first):
    ov = dict(autonomy_pd_mult=0.7, autonomy_pk_mult=0.6, red_autonomy_pd_mult=1.1, red_autonomy_pk_mult=0.9)
    w = build_world(RunSpec(design_id="skeleton_minimal", coa_id="frontal_central", seed=1, param_overrides=ov),
                    providers=[])
    order = [("B", "blue_ugv_armed_medium", Side.BLUE), ("R", "red_uas_isr", Side.RED)]
    for eid, pid, side in (order if blue_first else order[::-1]):
        _ent(w, eid, pid, side)
    crewed = _ent(w, "C", "blue_ifv", Side.BLUE, level=AutonomyLevel.HUMAN_DIRECTED)
    b, r = w.entities["B"], w.entities["R"]
    reg = w.modifiers
    assert reg.breakdown(ModChannel.DETECT_SENSOR, b)["core.autonomy_pd"] == pytest.approx(0.7)
    assert reg.breakdown(ModChannel.DETECT_SENSOR, r)["core.autonomy_pd"] == pytest.approx(1.1)
    assert reg.breakdown(ModChannel.DETECT_SENSOR, crewed)["core.autonomy_pd"] == 1.0
    wb, wr = b.weapons[0].spec, None
    assert reg.breakdown(ModChannel.PK_SHOOTER, b, wb)["core.autonomy_pk"] == pytest.approx(0.6)
    r.weapons = b.weapons  # give the Red UAS a weapon spec for the Pk check
    wr = r.weapons[0].spec
    assert reg.breakdown(ModChannel.PK_SHOOTER, r, wr)["core.autonomy_pk"] == pytest.approx(0.9)
    # human-directed uncrewed shooters are not affected by the Pk multiplier
    b.autonomy.level = AutonomyLevel.HUMAN_DIRECTED
    assert reg.breakdown(ModChannel.PK_SHOOTER, b, wb)["core.autonomy_pk"] == 1.0


def test_new_params_registered_with_assumption_ids():
    rows = {r["param"]: r for r in ModelParams.assumption_table()}
    for name, aid in (("red_autonomy_pd_mult", "A-AUT-04"), ("red_autonomy_pk_mult", "A-AUT-05"),
                      ("uxs_default_mtbf_h", "A-AUT-06")):
        assert rows[name]["assumption"] == aid and rows[name]["notional"] and rows[name]["rationale"]
        lo, hi = rows[name]["bounds"]
        assert lo <= rows[name]["default"] <= hi
    for name in ("autonomy_pd_mult", "autonomy_pk_mult", "uxs_reliability_mult"):
        assert "Blue" in rows[name]["description"]
