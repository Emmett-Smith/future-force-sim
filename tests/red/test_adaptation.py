"""Red in-run adaptation (NEXT_STEPS P1 realism item 9) and suppression-aware break-points
(item 5), against the Red fake world."""

from __future__ import annotations

from sim.core.contracts import EntityStatus, EventType, MissionKind
from sim.red import provide_systems
from sim.red.fakes import COAS, culm_events, make_world, run

COA = "frontal_central"
H = COAS[COA].h_hour_h * 3600


def replans(w):
    return [e for e in w.events if e.type is EventType.NOTE and e.data.get("kind") == "red_replan"]


def elements(w, kind):
    return [v for v in w.blackboard["red.elements"].values() if v["kind"] == kind]


def block_main(w, after_s=H + 600):
    """Hook: an obstacle stops every main-effort element (land-domain block flag)."""
    def hook(w):
        if w.t >= after_s:
            for v in w.blackboard["red.elements"].values():
                if v["group"] == COAS[COA].main_axis:
                    for m in v["members"]:
                        w.entities[m].state.setdefault("land", {})["blocked_until"] = 1e12
    return hook


def test_stalled_main_effort_replans_once_and_shifts_axis():
    w = make_world(COA, red_adapt_stall_min=60.0)
    sys_ = provide_systems(w)
    run(w, sys_, H + 6 * 3600, hook=block_main(w))
    notes = replans(w)
    assert len(notes) == 1
    n = notes[0]
    assert n.data["trigger"] == "stall" and n.data["from_axis"] == "AA_CENTRAL"
    # blocked ~10 min after H; the stall clock needs 60 min without 500 m of progress
    assert H + 3600 <= n.t <= H + 3 * 3600
    # supporting attack on AA_NORTH kept moving: it is the deepest axis -> new main effort
    assert n.data["to_axis"] == "AA_NORTH"
    st = w.blackboard["red.state"]
    assert st["adapted"] and st["main_axis"] == "AA_NORTH" and st["reserve_committed"] == "AA_NORTH"
    sysm = sys_[0]
    kinds = {el.group: el.kind for el in sysm.elements if el.group in ("AA_CENTRAL", "AA_NORTH")}
    assert kinds == {"AA_CENTRAL": "support", "AA_NORTH": "main"}
    res = [m for v in elements(w, "reserve") for m in v["members"]]
    assert res and all(w.entities[m].status is not EntityStatus.RESERVE for m in res)
    # EW / UAS escalation reaches the supporting-asset missions
    boost = w.params.red_adapt_intensity_boost
    ew = [e for e in w.entities.values() if e.mission is not None and e.mission.kind is MissionKind.EW_SUPPORT
          and "ew_intensity" in e.mission.params]
    assert ew and all(abs(e.mission.params["ew_intensity"] - min(1.0, COAS[COA].ew_intensity + boost)) < 1e-9 for e in ew)


def test_flag_off_reproduces_scripted_coa():
    coa = COAS[COA].model_copy(update={"adapt_on_stall": False})
    w = make_world(COA, coa=coa)
    sys_ = provide_systems(w)
    run(w, sys_, H + 6 * 3600, hook=block_main(w))
    assert not replans(w)
    assert w.blackboard["red.state"]["main_axis"] == "AA_CENTRAL"


def test_strength_trigger_above_breakpoint():
    # pinned to the pre-D-044 break-points the scenario numbers below were written for
    w = make_world(COA, red_unit_breakpoint=0.5, red_force_breakpoint=0.55)
    sys_ = provide_systems(w)

    def attrit(w):
        if w.t >= H + 1800 and not w.blackboard.get("_hit"):
            w.blackboard["_hit"] = True
            for v in w.blackboard["red.elements"].values():
                for m in v["members"]:
                    e = w.entities[m]
                    e.health.count = max(1, round(e.health.count * 0.62))

    run(w, sys_, H + 2 * 3600, hook=attrit)
    notes = replans(w)
    assert len(notes) == 1 and notes[0].data["trigger"] == "strength"
    assert 0.55 <= notes[0].data["strength"] < 0.55 + w.params.red_adapt_strength_margin
    assert not culm_events(w, "RED_FORCE")


def test_unopposed_attack_never_replans():
    """Invariant: marching and consolidating on objectives is progress, never a stall."""
    w = make_world(COA)
    sys_ = provide_systems(w)
    run(w, sys_, 20 * 3600)
    assert not replans(w)


def test_suppression_breaks_a_bleeding_company_but_not_a_fresh_one():
    def setup(weight):
        w = make_world(COA, red_culm_suppression_weight=weight, red_adapt_strength_margin=0.0,
                       red_unit_breakpoint=0.5, red_force_breakpoint=0.55)  # pre-D-044 break-points
        sys_ = provide_systems(w)
        run(w, sys_, H + 600)
        return w, sys_

    for weight, expect in ((0.3, True), (0.0, False)):
        w, sys_ = setup(weight)
        el = next(el for el in sys_[0].elements if el.kind == "main" and el.initial_count >= 5)
        ms = [w.entities[m] for m in el.members]
        tot = sum(e.health.count for e in ms)
        # lose 40 % of the company (strength 0.6 > breakpoint 0.5) and be heavily suppressed
        need = round(tot * 0.4)
        for e in ms:
            k = min(need, e.health.count - 1 if e is ms[-1] else e.health.count)
            e.health.count -= k
            need -= k
        for e in ms:
            e.health.suppression = 0.9
        run(w, sys_, H + 720)
        hit = [c for c in culm_events(w) if c.actor == el.id]
        assert bool(hit) is expect, (weight, hit)
        if expect:
            assert hit[0].data["strength"] >= 0.5 > hit[0].data["effective"]
    # a fresh (no losses), fully suppressed company does not break while weight < 0.5
    w, sys_ = setup(0.3)
    el = next(el for el in sys_[0].elements if el.kind == "main")
    for m in el.members:
        w.entities[m].health.suppression = 1.0
    run(w, sys_, H + 720)
    assert not [c for c in culm_events(w) if c.actor == el.id]


def test_adaptation_deterministic():
    def once():
        w = make_world(COA)
        sys_ = provide_systems(w)
        run(w, sys_, H + 5 * 3600, hook=block_main(w))
        return [(e.type, e.t, e.actor, str(sorted(e.data.items()))) for e in w.events]

    assert once() == once()
