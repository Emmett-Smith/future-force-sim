"""Red COA allocation + behaviour tests against the fake world (tests/red/conftest.py)."""

from __future__ import annotations

import pytest

from sim.core.contracts import EntityStatus, Fidelity, MissionKind, Side, Track
from sim.red import provide_systems
from sim.red.fakes import COAS, OOB, culm_events, make_world, run

MANEUVER = {u.id: u.quantity for u in OOB.units if u.role in ("maneuver", "armor")}


def _install(w):
    return provide_systems(w)


@pytest.mark.parametrize("fid", [Fidelity.AGGREGATE, Fidelity.ENTITY])
@pytest.mark.parametrize("coa_id", sorted(COAS))
def test_allocation_conserves_counts(fid, coa_id):
    w = make_world(coa_id, fid)
    before_cost = sum(e.health.count * e.platform.unit_cost_usd for e in w.entities.values())
    before_pers = sum(e.health.personnel for e in w.entities.values())
    _install(w)
    els = w.blackboard["red.elements"]
    for uid, q in MANEUVER.items():
        assert sum(w.entities[m].health.count for el in els.values() if el["unit"] == uid for m in el["members"]) == q
        assert sum(e.health.count for e in w.entities.values() if e.unit_id == uid) == q
    assert sum(e.health.count * e.platform.unit_cost_usd for e in w.entities.values()) == before_cost
    assert sum(e.health.personnel for e in w.entities.values()) == before_pers
    # quotas follow the COA shares and add up to the maneuver total
    alloc = w.blackboard["red.allocation"]
    assert sum(g["quota"] for g in alloc["groups"]) == sum(MANEUVER.values())


def test_allocation_same_in_both_fidelities_and_deterministic():
    def summary(fid):
        w = make_world("frontal_central", fid)
        _install(w)
        return sorted((k, v["group"], v["n"]) for k, v in w.blackboard["red.elements"].items())

    a = summary(Fidelity.AGGREGATE)
    assert a == summary(Fidelity.AGGREGATE) == summary(Fidelity.ENTITY)
    groups = {}
    for _, g, n in a:
        groups[g] = groups.get(g, 0) + n
    assert groups == {"AA_CENTRAL": 24, "AA_NORTH": 8, "reserve": 8}
    w = make_world("frontal_central", Fidelity.AGGREGATE)
    _install(w)
    assert "RTK" in w.blackboard["red.elements"]  # tanks lead the main effort intact
    assert w.blackboard["red.elements"]["RTK"]["group"] == "AA_CENTRAL"
    assert any(k.endswith("-a") for k in w.blackboard["red.elements"])  # a split occurred


def test_h_hour_respected_and_march():
    w = make_world("frontal_central")
    sys_ = _install(w)
    h = COAS["frontal_central"].h_hour_h * 3600
    x0 = {k: e.pos.x for k, e in w.entities.items() if e.unit_id in MANEUVER}
    run(w, sys_, h - 60)
    for k, x in x0.items():
        assert w.entities[k].pos.x == x, "maneuver moved before H-hour"
    run(w, sys_, h + 3 * 3600)
    moved = [k for k in x0 if w.entities[k].pos.x < x0[k] - 5000]
    assert moved, "no maneuver element advanced after H-hour"
    # unopposed: main effort crosses PL ALPHA (x=40000) within 3 h of H-hour
    assert min(w.entities[k].pos.x for k in x0) < 40000
    # reserve stays in reserve until committed
    els = w.blackboard["red.elements"]
    st = w.blackboard["red.state"]
    if st["reserve_committed"] is None:
        for el in els.values():
            if el["kind"] == "reserve":
                assert all(w.entities[m].status is EntityStatus.RESERVE for m in el["members"])


def test_feint_departs_before_h_hour():
    w = make_world("feint_north_main_south")
    sys_ = _install(w)
    coa = COAS["feint_north_main_south"]
    feint = [k for k, v in w.blackboard["red.elements"].items() if v["kind"] == "feint"]
    assert feint
    m = w.blackboard["red.elements"][feint[0]]["members"][0]
    x0 = w.entities[m].pos.x
    run(w, sys_, (coa.h_hour_h - 0.5) * 3600)
    assert w.entities[m].pos.x < x0 - 1000


def test_force_culmination_emitted_once_and_withdraws():
    w = make_world("frontal_central")
    sys_ = _install(w)
    h = COAS["frontal_central"].h_hour_h * 3600

    def attrit(w):
        if w.t >= h + 1800 and not w.blackboard.get("_hit"):
            w.blackboard["_hit"] = True
            for e in w.entities.values():
                if e.unit_id in MANEUVER:
                    e.health.count = max(1, int(e.health.count * 0.4))

    run(w, sys_, h + 4 * 3600, hook=attrit)
    force = culm_events(w, "RED_FORCE")
    assert len(force) == 1 and force[0].side is Side.RED
    assert force[0].data["strength"] < 0.55
    statuses = {w.entities[m].status for v in w.blackboard["red.elements"].values() for m in v["members"]}
    assert statuses <= {EntityStatus.CULMINATED, EntityStatus.WITHDRAWING}
    # company-level culmination events too, once per element
    comp = [e for e in culm_events(w) if e.actor != "RED_FORCE"]
    assert len(comp) == len({e.actor for e in comp})


def test_go_to_ground_on_losses_and_approach_on_contact():
    w = make_world("frontal_central")
    sys_ = _install(w)
    h = COAS["frontal_central"].h_hour_h * 3600
    w.tracks[Side.RED]["B1"] = Track("B1", Side.RED, 36000.0, 18000.0, 0.0, 0.0, 0.9, "x")
    run(w, sys_, h + 600)
    rtk = w.entities["RTK"]
    rtk.health.count -= 1
    run(w, sys_, h + 720)
    assert rtk.status is EntityStatus.HALTED and rtk.state["red"]["hold"] == "ground"
    run(w, sys_, h + 3600)
    assert rtk.state["red"]["formation"] in ("approach", "assault")


def test_reserve_committed_on_main_axis_success():
    w = make_world("frontal_central")
    sys_ = _install(w)
    run(w, sys_, 20 * 3600)
    st = w.blackboard["red.state"]
    assert st["reserve_committed"] in ("AA_CENTRAL", "AA_NORTH")  # deepest attacking axis
    res = [m for v in w.blackboard["red.elements"].values() if v["kind"] == "reserve" for m in v["members"]]
    assert res and all(w.entities[m].status is not EntityStatus.RESERVE for m in res)
    notes = [e for e in w.events if e.data.get("text", "").startswith("Red reserve committed")]
    assert len(notes) == 1


def test_supporting_missions():
    w = make_world("littoral_supported")
    sys_ = _install(w)
    h = COAS["littoral_supported"].h_hour_h * 3600
    run(w, sys_, h + 120)
    kinds = {e.unit_id: e.mission.kind for e in w.entities.values() if e.mission is not None}
    assert kinds["RART"] is MissionKind.STRIKE and kinds["RLM"] is MissionKind.STRIKE
    assert kinds["REW"] is MissionKind.EW_SUPPORT and kinds["RCYB"] is MissionKind.EW_SUPPORT
    assert kinds["RUAS"] is MissionKind.SCREEN and kinds["RHELO"] is MissionKind.STRIKE
    assert kinds["RMINE"] is MissionKind.OBSTACLE and kinds["RNAV"] is MissionKind.ATTACK
    assert w.entities["REW"].mission.params["ew_intensity"] == COAS["littoral_supported"].ew_intensity
    assert w.entities["RCYB"].mission.params["cyber_intensity"] == COAS["littoral_supported"].cyber_intensity


def test_maritime_partial_commit_splits():
    w = make_world("frontal_central")  # maritime_intensity 0.3 -> 1 of 3 FAC, 2 of 6 USV
    sys_ = _install(w)
    run(w, sys_, 60)
    assert w.entities["RNAV-a"].health.count == 1 and w.entities["RNAV-b"].health.count == 2
    assert w.entities["RUSV-a"].health.count == 2 and w.entities["RUSV-b"].health.count == 4
    assert w.entities["RNAV-b"].status is EntityStatus.RESERVE


def test_reserve_time_rule():
    coa = COAS["frontal_central"].model_copy(update={"commit_reserve_on": "time:7.5"})
    w = make_world(coa=coa)
    sys_ = _install(w)
    run(w, sys_, 7.4 * 3600)
    assert w.blackboard["red.state"]["reserve_committed"] is None
    run(w, sys_, 7.6 * 3600)
    assert w.blackboard["red.state"]["reserve_committed"] is not None
