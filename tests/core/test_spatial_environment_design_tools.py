"""SpatialIndex, EnvironmentSystem and design_tools (sim-core terrain/API agent)."""

from types import SimpleNamespace

import numpy as np
import pytest

from sim.core.contracts import (
    AutonomyLevel,
    Category,
    Domain,
    Entity,
    EventType,
    Health,
    MobilityClass,
    PlatformRuntime,
    Position,
    Side,
    TargetClass,
)
from sim.core.design_tools import scale_design, summarize_design, validate_design
from sim.core.environment import EnvironmentSystem, env_at
from sim.core.schemas import ForceDesign, PlatformSpec, load_scenario
from sim.core.spatial import SpatialIndex


@pytest.fixture(scope="module")
def spec():
    return load_scenario()


# ---- spatial -------------------------------------------------------------------------
def _ent(i, x, y, side):
    plat = PlatformRuntime(
        id="p", name="p", domain=Domain.LAND, category=Category.MANEUVER, target_class=TargetClass.LIGHT_ARMOR,
        mobility_class=MobilityClass.TRACKED, crewed=True, crew=3, dismounts=0, speed_road_mps=10,
        speed_xc_mps=5, cruise_alt_m=0, endurance_h=None, turnaround_h=0, signature=1, combat_value=1,
        unit_cost_usd=1, sensors=(), weapons=(), comms_range_m=1, satcom=False, mesh_relay=False,
        gnss_dependent=False, autonomy_levels=(AutonomyLevel.HUMAN_DIRECTED,), reliability_mtbf_h=None)
    return Entity(id=f"e{i:04d}", name="e", side=side, platform=plat, unit_id="u", pos=Position(x, y),
                  health=Health(count=1, initial=1))


def test_spatial_matches_brute_force_sorted():
    rng = np.random.default_rng(0)
    ents = [_ent(i, *rng.uniform(0, 40000, 2), Side.BLUE if i % 2 else Side.RED) for i in range(400)]
    ents[5].health.count = 0  # dead entities are excluded
    idx = SpatialIndex(1500)
    idx.rebuild(rng.permutation(ents).tolist())
    assert len(idx) == 399
    for _ in range(50):
        x, y, r = *rng.uniform(0, 40000, 2), rng.uniform(100, 12000)
        for side in (None, Side.BLUE):
            got = [e.id for e in idx.near(x, y, r, side)]
            exp = sorted(e.id for e in ents if e.alive and (side is None or e.side is side)
                         and (e.pos.x - x) ** 2 + (e.pos.y - y) ** 2 <= r * r)
            assert got == exp
    assert len(idx.near(0, 0, 1e6)) == 399


# ---- environment -----------------------------------------------------------------------
def test_daylight_18_nov_57N(spec):
    def up(h, m=0):
        return env_at(spec, (h * 60 + m) * 60).sun_elev_deg > 0

    assert not up(7, 0) and up(8, 0) and up(12) and up(15, 0) and not up(15, 45)
    assert env_at(spec, 6 * 3600).is_night and env_at(spec, 17 * 3600).is_night
    assert not env_at(spec, 15.5 * 3600).is_night  # civil twilight is not night
    assert env_at(spec, 36 * 3600).sun_elev_deg > 0  # second day 12:00 (t = 36 h)


def test_weather_step_function_and_events(spec):
    assert env_at(spec, 2.9 * 3600).precip == "light" and env_at(spec, 3 * 3600).precip == "fog"
    assert env_at(spec, 13 * 3600).visibility_km == 10

    events = []
    world = SimpleNamespace(t=0.0, scenario=spec, env=None,
                            emit=lambda type, **kw: events.append((type, kw)))
    sysm = EnvironmentSystem()
    sysm.setup(world)
    for k in range(0, 36 * 60, 10):
        world.t = k * 60.0
        sysm.step(world, 600.0)
    assert world.env.t == world.t
    assert all(t is EventType.WEATHER and "state" in kw for t, kw in events)
    assert events[0][1]["reason"] == "initial" and 6 <= len(events) <= 30
    nights = [kw["state"]["is_night"] for _, kw in events]
    assert True in nights and False in nights


# ---- design tools ----------------------------------------------------------------------
PROV = {"default": {"notional": True, "rationale": "test"}}


def _cat():
    mk = lambda **kw: PlatformSpec(provenance=PROV, **kw)  # noqa: E731
    return {
        "ifv": mk(id="ifv", name="IFV", side="blue", domain="land", category="maneuver", target_class="light_armor",
                  mobility_class="tracked", crewed=True, crew=3, dismounts=6, unit_cost_usd=4e6,
                  weapons=[{"id": "gun", "kind": "direct_fire", "range_m": 2000}]),
        "lm": mk(id="lm", name="LM", side="blue", domain="air", category="strike", target_class="air_small",
                 mobility_class="uas", crewed=False, unit_cost_usd=1e5,
                 autonomy_levels=["human_in_the_loop", "human_on_the_loop", "autonomous_within_constraints"],
                 default_autonomy="human_on_the_loop", weapons=[{"id": "wh", "kind": "loitering", "range_m": 30000}]),
        "cp": mk(id="cp", name="CP", side="blue", domain="land", category="c2", target_class="structure",
                 mobility_class="wheeled", crewed=True, crew=20, unit_cost_usd=5e6),
        "red_x": mk(id="red_x", name="R", side="red", domain="land", category="maneuver", target_class="light_armor",
                    mobility_class="tracked", crewed=True, crew=3, unit_cost_usd=1),
    }


def _design(**over):
    d = {
        "id": "t1", "name": "T",
        "c2_nodes": [{"id": "MAIN", "name": "Main", "kind": "main_cp", "position": {"named": "CP_MAIN"},
                      "platform": "cp", "redundancy": 2}],
        "elements": [
            {"id": "A", "platform": "ifv", "quantity": 10, "mission": "defend", "position": {"named": "BP_C1"},
             "parent": "MAIN"},
            {"id": "B", "platform": "ifv", "quantity": 3, "mission": "defend", "position": {"xy": [7000, 18000]}},
            {"id": "L", "platform": "lm", "quantity": 40, "mission": "strike", "position": {"sector": "EA_EAST"},
             "autonomy": "autonomous_within_constraints"},
            {"id": "R", "platform": "ifv", "quantity": 4, "mission": "reserve", "position": {"named": "BP_C3"},
             "reserve": True},
        ],
        "decision_points": [{"id": "DP1", "name": "x", "authority": "CO", "default_option": "go",
                             "trigger": {"kind": "phase_line_crossed", "params": {"phase_line": "PL_BRAVO"}},
                             "options": [{"id": "go", "name": "go", "actions": [
                                 {"kind": "commit_reserve", "params": {"elements": ["R"], "to": "BP_C2"}}]}]}],
    }
    d.update(over)
    return ForceDesign.model_validate(d)


def test_summarize(spec):
    s = summarize_design(_design(), _cat(), spec)
    assert s.cost_usd == pytest.approx(17 * 4e6 + 40 * 1e5 + 2 * 5e6)
    assert s.personnel == 17 * 9 + 2 * 20
    assert s.personnel_forward == (10 + 4) * 9 + 2 * 20  # B at x=7000 is not forward
    assert (s.crewed_platforms, s.uncrewed_platforms, s.n_platforms) == (19, 40, 59)
    assert s.within_budget and 0 < s.uncrewed_fraction < 1


def test_scale_design():
    d = _design()
    up, down = scale_design(d, 1.25), scale_design(d, 0.75)
    assert [e.quantity for e in up.elements] == [13, 4, 50, 5]
    assert [e.quantity for e in down.elements] == [8, 2, 30, 3]
    assert [e.quantity for e in d.elements] == [10, 3, 40, 4]  # original untouched
    assert all(e.quantity >= 1 for e in scale_design(d, 0.01).elements)


def test_validate(spec):
    errors, warnings = validate_design(_design(), _cat(), spec)
    assert errors == [] and warnings == []
    bad = _design(elements=[
        {"id": "A", "platform": "nope", "quantity": 1, "mission": "defend", "position": {"named": "BP_X"}},
        {"id": "B", "platform": "ifv", "quantity": 1, "mission": "defend", "position": {"sector": "MOON"},
         "parent": "GHOST", "autonomy": "autonomous_within_constraints"},
        {"id": "C", "platform": "red_x", "quantity": 0, "mission": "defend", "position": {"xy": [99999, 0]}},
    ])
    errors, warnings = validate_design(bad, _cat(), spec)
    text = "\n".join(errors)
    for needle in ("unknown platform 'nope'", "unknown named position 'BP_X'", "unknown sector 'MOON'",
                   "parent 'GHOST'", "not supported by ifv", "Red platform", "outside the scenario extent",
                   "unknown element 'R'"):
        assert needle in text, needle
    assert any("quantity 0" in w for w in warnings)
    roe = spec.model_copy(deep=True)
    roe.roe.lethal_autonomy_max = AutonomyLevel.HUMAN_ON_THE_LOOP
    errors, _ = validate_design(_design(), _cat(), roe)
    assert any("lethal_autonomy_max" in e for e in errors)
