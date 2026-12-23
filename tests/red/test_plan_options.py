"""Team gap list, 23 Dec (D-053): plan settings on the official scenario. Defaults change nothing."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

from sim.core.catalog import get_coas, get_red_oob, get_scenario
from sim.core.contracts import EventType, MissionKind, RunSpec, Side
from sim.core.engine import Engine, build_world, run
from sim.core.schemas import RedCOA
from sim.red.adaptive import BOUNDS, coa_from_genome, genome_from_coa, search_worst_coa

SID = "oland_official"
SCEN = get_scenario(SID)
COAS = get_coas(SCEN)
STD = COAS["official_standard"]
ME = ("R_ME_IFV", "R_ME_TK", "R_ME_PLOW")
SE1 = ("R_SE1_IFV", "R_SE1_TK", "R_SE1_PLOW")
SE2 = ("R_SE2_IFV", "R_SE2_TK", "R_SE2_PLOW")


def _go(hours: float, coa=None, coa_id="official_standard", variant="baseline", params=None, design="hybrid_resilient", watch=None):
    w = build_world(RunSpec(design_id=design, coa_id=coa_id, variant=variant, seed=1000, scenario_id=SID,
                            coa_overrides=coa or {}, param_overrides=params or {}))
    eng = Engine(w)
    while w.t < hours * 3600.0:
        eng.step()
        if watch:
            watch(w)
    return w


def _assign(**kw):
    return {u: kw[c] for c, us in (("me", ME), ("se1", SE1), ("se2", SE2)) for u in us}


# ---- the search ------------------------------------------------------------------------------------------


def test_search_can_start_at_night_and_keeps_the_task_organisation():
    assert BOUNDS["h_hour_h"] == (2.0, 24.0)
    seen: list[RedCOA] = []
    r = search_worst_coa(lambda c: seen.append(c) or abs(c.h_hour_h - 21.0), [STD], budget=120, seed=3)
    assert r.coa.h_hour_h > 16.0  # dark from about 15:15 on 18 November
    units = set(STD.assignments)
    for c in seen:
        assert set(c.assignments) == units
        assert c.main_axis in c.assignments.values()
        assert all(g in ("reserve", "feint") or g in {x.id for x in SCEN.routes} for g in c.assignments.values())
        assert "feint" not in c.assignments.values() or c.feint is not None
        for us in (ME, SE1, SE2):  # a company moves as one
            assert len({c.assignments[u] for u in us}) == 1


def test_genome_round_trip_keeps_plan_settings():
    c = STD.model_copy(update={"helo_delay_h": 2.0, "enabler_arrivals_h": {"R_E1_KA52": None}, "reserve_route": "AA_NORTH"})
    d = coa_from_genome(genome_from_coa(c), "x")
    for k in ("assignments", "helo_delay_h", "enabler_arrivals_h", "reserve_route", "adapt_on_stall"):
        assert getattr(d, k) == getattr(c, k)


# ---- main effort, reserve, feint ----------------------------------------------------------------------------


def test_airport_main_effort_sends_each_company_down_its_route():
    coa = {"main_axis": "AA_NORTH", "force_split": {"AA_NORTH": 0.4, "AA_SOUTH": 0.3}, "reserve_fraction": 0.3,
           "assignments": _assign(me="AA_NORTH", se1="AA_SOUTH", se2="reserve")}
    w = _go(6.5, coa)
    el = {v["unit"]: v for v in w.blackboard["red.elements"].values()}
    assert all(el[u]["route"] == "AA_NORTH" for u in ME)
    assert all(el[u]["route"] == "AA_SOUTH" for u in SE1)


@pytest.mark.parametrize("route", [None, "AA_NORTH"])
def test_reserve_leaves_on_cue_on_the_planned_route(route):
    w = _go(8.1, {"commit_reserve_on": "time:7.5", "reserve_route": route, "adapt_on_stall": False, "breakpoint": 0.05})
    ev = [e for e in w.bus.events if e.type is EventType.NOTE and "reserve committed" in str(e.data.get("text"))]
    assert len(ev) == 1 and ev[0].t == pytest.approx(7.5 * 3600, abs=120)
    if route:
        assert ev[0].data["route"] == route


def test_feint_company_stops_short_while_the_main_effort_goes_on():
    # early H-hour: later on, Blue's deep fires break this company in its assembly area before it can leave
    coa = {"h_hour_h": 1.5, "prep_fires_h": 0.5,
           "feint": {"route": "AA_NORTH", "fraction": 0.3, "t_offset_h": -1.0}, "force_split": {"AA_SOUTH": 0.6},
           "assignments": _assign(me="AA_SOUTH", se1="feint", se2="reserve")}
    launched: list[float] = []

    def watch(w):
        if not launched and any("feint launched" in str(e.data.get("text")) for e in w.bus.events[-50:]):
            launched.append(w.t)

    w = _go(4.0, coa, watch=watch)
    assert launched and launched[0] < 1.5 * 3600
    el = {v["unit"]: v for v in w.blackboard["red.elements"].values()}
    assert all(el[u]["group"] == "feint" for u in SE1) and all(el[u]["group"] == "AA_SOUTH" for u in ME)
    camp = SCEN.objective("OBJ_AIRPORT").pos
    for e in w.entities.values():
        if e.unit_id in SE1:
            assert np.hypot(e.pos.x - camp[0], e.pos.y - camp[1]) > 1200  # never on the airport


def test_feint_assignment_needs_a_feint():
    with pytest.raises(ValueError, match="no feint"):
        _go(0.1, {"assignments": _assign(me="AA_SOUTH", se1="feint", se2="reserve")})


# ---- enablers and helicopters ----------------------------------------------------------------------------------


def _enabler_actions(w):
    ids = {e.id for e in w.entities.values() if e.side is Side.RED and "enabler" in e.tags}
    return [e for e in w.bus.events if e.actor in ids and e.type in (EventType.ENGAGED, EventType.LAUNCHED)]


def test_no_enabler_approved_means_no_enabler_acts():
    w = _go(10.0, {"enabler_arrivals_h": {"all": None}})
    enablers = {u.id for u in get_red_oob(SCEN).units if u.enabler}
    assert enablers and not any(e.unit_id in enablers for e in w.entities.values())
    assert not _enabler_actions(w)


def test_late_enablers_wait_then_act():
    w = _go(12.0, {"enabler_arrivals_h": {"all": 7.0}})
    acts = _enabler_actions(w)
    assert acts and min(e.t for e in acts) >= 7.0 * 3600


def test_all_approved_from_the_start_is_todays_result():
    a, b = (run(RunSpec(design_id="hybrid_resilient", coa_id="official_standard", seed=1000, scenario_id=SID, duration_h=9.0,
                        coa_overrides=o)) for o in ({}, {"enabler_arrivals_h": {"all": 0.0}, "helo_axis": "AA_SOUTH", "helo_delay_h": 0.0}))
    assert a.event_hash == b.event_hash


def test_unknown_enabler_is_an_error():
    with pytest.raises(KeyError, match="R_ME_IFV"):
        _go(0.1, {"enabler_arrivals_h": {"R_ME_IFV": None}})


def test_helicopters_hold_until_their_hour_and_can_support_the_other_route():
    axes: set[str] = set()

    def watch(w):
        for e in w.entities.values():
            if e.unit_id == "R_E1_KA52" and e.mission and e.mission.kind is MissionKind.STRIKE:
                assert w.t >= 8.0 * 3600
                axes.add(e.mission.area_id)

    w = _go(9.0, {"helo_delay_h": 2.0, "helo_axis": "AA_NORTH", "breakpoint": 0.05}, watch=watch)
    assert axes == {"AA_NORTH"}
    helos = {e.id for e in w.entities.values() if e.unit_id == "R_E1_KA52"}
    assert not any(e.t < 8.0 * 3600 for e in w.bus.events if e.type is EventType.ENGAGED and e.actor in helos)


# ---- combined night attack ---------------------------------------------------------------------------------------


def test_combined_night_attack_has_all_three_threats_in_the_same_hours():
    from sim.analytics.montecarlo import resolve_coas

    assert COAS["official_night_combined"].excursion
    assert "official_night_combined" not in resolve_coas("all", SCEN)
    assert len(resolve_coas("all", SCEN)) == 8
    hours = {"jam": set(), "swarm": set(), "ground": set()}

    def watch(w):
        h = int(w.t // 3600)
        if any("EW_EXC" in i for i in w.blackboard.get("cyber_ew.active_jammers", [])):
            hours["jam"].add(h)
        if w.blackboard.get("air.swarms"):
            hours["swarm"].add(h)
        if w.t >= 20 * 3600 and not w.blackboard["red.state"]["force_culminated"]:
            hours["ground"].add(h)

    w = _go(22.0, coa_id="official_night_combined", variant="combined_threat", watch=watch)
    assert w.env.is_night
    assert hours["jam"] & hours["swarm"] & hours["ground"]


# ---- the sweep ------------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def sweep():
    p = Path(__file__).resolve().parents[2] / "scripts" / "scenario_sweep.py"
    spec = importlib.util.spec_from_file_location("scenario_sweep", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_sweep_draws_valid_plans_that_cover_every_factor(sweep):
    scen = sweep.draw(200, 53)
    assert sweep.draw(200, 53) == scen  # repeatable
    assert sweep.draw(200, 54) != scen
    for f in scen:
        c = RedCOA.model_validate({**STD.model_dump(), **f["coa"]})
        assert c.main_axis in c.assignments.values()
    n = len(scen)
    assert {f["main"] for f in scen} == set(sweep.MAIN)
    assert 0.4 < sum(f["night_start"] for f in scen) / n < 0.8
    assert 0.2 < sum(f["feint"] for f in scen) / n < 0.3
    assert {f["jammers"] for f in scen} == {0, 1, 2, 3}
    assert all(f["swarm_size"] == 0 or 20 <= f["swarm_size"] <= 30 for f in scen)
    for k in sweep.ENABLERS:
        assert {f[f"en_{k}"] for f in scen} == {"on_time", "late", "refused"}


def test_no_company_is_sent_through_blues_defence(sweep):
    """D-054: the first sweep sent the eastern company to the airport by way of the city."""
    from sim.red.adaptive import _company

    plans = [f["coa"] for f in sweep.draw(200, 53)]
    seen: list[RedCOA] = []
    search_worst_coa(lambda c: seen.append(c) or 0.0, [c for c in COAS.values() if not c.excursion], budget=150, seed=5, reach=sweep.REACH)
    plans += [c.model_dump() for c in seen if c.id.startswith("adaptive")]
    for c in plans:
        for u, g in c["assignments"].items():
            route = c["feint"]["route"] if g == "feint" else (c["main_axis"] if g == "reserve" else g)
            assert route in sweep.REACH[_company(u)], (u, g, c["main_axis"])
        assert c["main_axis"] in c["assignments"].values()
    # and the marches themselves: nobody is south of the front line outside the corridor of its own route
    for main in sweep.MAIN:
        f = next(f for f in sweep.draw(200, 53) if f["main"] == main and not f["feint"])
        routes = {r.id: r for r in SCEN.routes}

        def watch(w, routes=routes, main=main):
            for v in w.blackboard["red.elements"].values():
                for m in v["members"]:
                    e = w.entities.get(m)
                    if e and e.alive and v["route"] and e.pos.y < 20000 and not w.blackboard["red.state"]["force_culminated"]:
                        pts = np.array(routes[v["route"]].points)
                        a, b = pts[:-1], pts[1:]
                        q = np.array([e.pos.x, e.pos.y])
                        t = np.clip(((q - a) * (b - a)).sum(1) / ((b - a) ** 2).sum(1), 0, 1)
                        assert np.hypot(*(q - (a + t[:, None] * (b - a))).T).min() < 4000, (main, v["unit"], v["route"], e.pos)

        _go(f["start_h"] + 1.5, f["coa"], params=f["params"], design="autonomy_max", watch=watch)


def test_sweep_scenarios_run(sweep):
    for f in sweep.draw(4, 7):
        r = run(RunSpec(design_id="autonomy_max", coa_id="official_standard", seed=1, scenario_id=SID, duration_h=8.0,
                        coa_overrides=f["coa"], param_overrides=f["params"]))
        assert r.metrics.duration_s == pytest.approx(8 * 3600)
