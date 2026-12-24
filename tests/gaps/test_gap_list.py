"""One test per row of the team's gap list of 24 December (D-055), plus: everything is off by default."""

from __future__ import annotations

from functools import cache
from types import SimpleNamespace

import pytest

from sim.analytics.scoring import load_config, score_metrics
from sim.core.catalog import get_catalog, get_design, get_scenario, get_variants
from sim.core.contracts import RunMetrics, RunSpec, Side
from sim.core.engine import Engine, _scale_red, build_world
from sim.core.schemas import ModelParams
from sim.domains.gaps.common import PORT_FACTORS, BuiltUp

SID, STD = "oland_official", "official_standard"
FIX = (("esm_silent_factor", 0.0), ("red_support_own_company", 1.0))
BLACKOUT = (("lr_jam_intensity", 1.0), ("jam_comms_effect", 0.9))


@cache
def battle(design: str = "layered_v1", params: tuple = (), *, coa: str = STD, variant: str = "baseline", seed: int = 1000,
           hours: float | None = None, scale: float = 1.0, plan: tuple = ()):
    w = build_world(RunSpec(design_id=design, coa_id=coa, variant=variant, seed=seed, scenario_id=SID, force_scale=scale, duration_h=hours,
                            param_overrides={**dict(params), "task_measures": True}, coa_overrides=dict(plan), keep_events=False))
    e = Engine(w)
    e.run_until(w.t_end)
    r = e.finish()
    return SimpleNamespace(world=w, m=r.metrics, x=r.metrics.extra, hash=r.event_hash)


# ---------------------------------------------------------------- ground rules
@pytest.mark.parametrize(("design", "coa", "variant", "seed", "digest"), [
    ("layered_v1", STD, "baseline", 1000, "92ee9c45800c2c5459dffd866e4479b80d86ad68b44e4e61da1578e36498634e"),
    ("layered_v1", "official_night_combined", "combined_threat", 1000, "606c934b4e8632d7c2709b7ac97116bae03156f919cc076b731f34a67dbc88f5"),
    ("autonomy_max", STD, "geran_surge", 1001, "49e368b8cd54a17fdc5c71c8c312c4fe37c192280cd7b17f70e359abfc7a5b2d"),
])
def test_switched_off_the_same_seed_gives_the_battle_of_23_december(design, coa, variant, seed, digest):
    """Event-log hashes recorded at commit 5300d29, before any of this was added. Measuring changes nothing either."""
    assert battle(design, coa=coa, variant=variant, seed=seed).hash == digest


def test_every_new_switch_is_off_by_default_and_recorded_as_an_assumption():
    w = build_world(RunSpec(design_id="layered_v1", coa_id=STD, seed=1, scenario_id=SID))
    assert not any(s.name.startswith("gaps.") for s in w.systems)
    off = {"autonomy_town_buffer_m": -1.0, "red_strength_mult": 1.0, "esm_silent_factor": 1.0}
    new = ("autonomy_town_buffer_m", "owa_damage_per_hit", "sof_teams", "red_strength_mult", "red_hq_loss_delay_min", "red_radio_silence",
           "lr_jam_intensity", "cyber_order_delay_min", "cyber_port_cut", "blue_flight_denial", "red_jet_denial", "uuv_port_damage",
           "uuv_mine_intensity", "civ_present", "civ_pid_quality", "esm_silent_factor", "red_support_own_company")
    table = {r["param"]: r for r in ModelParams.assumption_table()}
    for n in new:
        assert table[n]["default"] == off.get(n, 0.0)
        assert table[n]["assumption"] and table[n]["rationale"]
    assert all(v.excursion for v in get_variants().values() if set(v.overrides) & set(new))


# ---------------------------------------------------------------- fix first
def test_the_autonomous_area_contains_five_towns_and_the_cutout_removes_them():
    from sim.c2.autonomy import RoeContext

    sc = get_scenario(SID)
    before, after = RoeContext(sc), RoeContext(sc, 500.0)
    assert len(after.towns.areas) == 5
    for _, pts, r in after.towns.areas:
        x, y = pts[0]
        assert before.in_zone(x, y) and not after.in_zone(x, y)
        assert not after.in_zone(x + r + 400.0, y) and after.in_zone(x + r + 600.0, y)


def test_no_autonomous_shot_inside_a_town():
    p = (("autonomy_town_buffer_m", 500.0), *FIX)
    for seed in (1000, 1001):
        x = battle("layered_v1+swarm_fwd", p, coa="official_se1_main", seed=seed).x
        assert x["roe.autonomous_shots"] > 0
        assert x["roe.autonomous_shots_in_town"] == 0
    # and directly: the same shooter and target, with the target moved into Lerum
    from sim.c2.autonomy import town_blocks

    w = build_world(RunSpec(design_id="layered_v1", coa_id=STD, seed=1, scenario_id=SID, param_overrides=dict(p)))
    Engine(w).step()
    robots, tank = w.entities["UGV_ARMED_C"], w.entities["R_ME_TK"]
    assert not town_blocks(w, robots, tank)
    tank.pos.x, tank.pos.y = 48000.0, 14800.0
    assert town_blocks(w, robots, tank)
    assert not town_blocks(w, w.entities["UGV_ARMED_N"], tank)  # human on the loop: a person decides


def test_tightened_release_leaves_no_shot_without_a_veto():
    d = get_design("layered_v1+tighten", SID)
    acts = [a for dp in d.decision_points for o in dp.options for a in o.actions if a.kind == "set_autonomy"]
    assert acts and all(a.params["level"] == "human_on_the_loop" and a.params["lost_link"] == "hold" for a in acts)
    base = [battle(params=BLACKOUT, seed=s, hours=16.0).x["roe.no_veto_shots"] for s in (1000, 1001)]
    tight = [battle("layered_v1+tighten", BLACKOUT, seed=s, hours=16.0).x["roe.no_veto_shots"] for s in (1000, 1001)]
    assert sum(base) > 0 and sum(tight) == 0


def test_interceptor_saving_needs_both_cheap_rounds_and_the_hold_fire_rule():
    hold = (("owa_costly_hold_km", 5.0),)
    cost = {}
    for d, name in (("layered_v1", "cheap"), ("layered_v1+coyote", "coyote")):
        for p in ((), hold):
            x = battle(d, p, variant="geran_surge", hours=9.0).x
            cost[name, bool(p)] = x["owa.interceptor_cost_usd"]
            if name == "cheap":
                assert x["owa.launched"] == 100 and x["owa.leakers"] == 0
    assert cost["cheap", True] < 0.5 * min(cost["cheap", False], cost["coyote", False])
    assert cost["cheap", True] < 0.7 * cost["coyote", True]


def test_swarms_stay_in_the_camp_on_the_package_plan_but_launch_from_a_forward_position():
    assert battle().x.get("el.launched.SWARM", 0.0) == 0.0
    x = battle("layered_v1+swarm_fwd").x
    assert x["el.launched.SWARM"] > 0 and "el.kills.SWARM" in x


# ---------------------------------------------------------------- close next
def test_more_drone_hits_never_raise_the_score():
    from sim.domains.air.swarm import SwarmSystem, load_targets

    sc, cfg = get_scenario(SID), load_config(profile="eval_framework_2026")
    last = 101.0
    for hits in range(0, 21, 2):
        world = SimpleNamespace(params=SimpleNamespace(owa_damage_per_hit=0.1, owa_port_dependence=0.3), blackboard={},
                                metrics=SimpleNamespace(extra={}))
        s = SwarmSystem()
        s.targets = load_targets(sc)
        s.st = {f"hits_{t['id']}": float(hits) for t in s.targets}
        s._damage(world)
        m = RunMetrics(port_throughput_frac=world.blackboard[PORT_FACTORS]["drones"], extra=dict(world.metrics.extra))
        total = score_metrics(m, None, sc, config=cfg, profile="eval_framework_2026").total
        assert total < last
        last = total
    leaky = (("owa_damage_per_hit", 0.1), ("pk_mult", 0.0))
    x = battle("autonomy_max", leaky, variant="geran_swarm", hours=6.0)
    assert x.x["owa.hits"] > 0 and x.x["civil.infrastructure_damage_frac"] > 0 and x.m.port_throughput_frac < 0.9


def test_each_capability_loss_takes_away_what_it_names():
    p0 = battle(hours=6.1).world
    blue = {k: e.health.count for k, e in p0.entities.items() if e.side is Side.BLUE}
    w = battle(params=(("excursion_relay_loss_frac", 1.0),), hours=6.1).world
    assert not any(e.alive for e in w.entities.values() if e.side is Side.BLUE and ("c2:relay" in e.tags or "c2:aerostat" in e.tags))
    assert w.entities["C2_MAIN"].alive
    w = battle(params=(("excursion_interceptor_loss_frac", 1.0),), hours=6.1).world
    assert not any(w.entities[k].alive for k in ("MRAD", "opt_add_7", "opt_add_9")) and w.entities["CUAS_RF"].alive
    w = battle(params=(("excursion_strike_loss_frac", 0.5),), hours=6.1).world
    assert abs(w.entities["LM_S"].health.count - blue["LM_S"] / 2) <= 1
    r = battle(params=(("excursion_space_loss", True),), hours=6.1)
    assert not r.world.entities["SPACE_ISR"].alive and not r.world.blackboard["space.satcom_available"]


def test_three_quarter_force_still_holds_the_camp_and_the_port():
    r = battle(scale=0.75)
    assert r.m.objective_final["OBJ_CAMP"] == r.m.objective_final["OBJ_PORT"] == "blue"
    assert r.m.blue_force_cost_usd < 0.9 * battle().m.blue_force_cost_usd


def test_raiders_do_damage_and_a_security_unit_limits_it():
    p = (("sof_teams", 4.0), *FIX)
    tasks = {}
    for d in ("layered_v1", "layered_v1+security"):
        runs = [battle(d, p, seed=s, hours=12.0) for s in (1000, 1001, 1002)]
        tasks[d] = sum(r.x["sof.tasks_port"] + r.x["sof.tasks_airport"] for r in runs)
        assert all(r.m.objective_final["OBJ_PORT"] == "blue" for r in runs)  # raiders never seize ground
    assert tasks["layered_v1"] > tasks["layered_v1+security"]


@pytest.mark.parametrize("mult", [1.25, 1.5, 2.0])
def test_red_strength_scales_every_role(mult):
    from sim.core.catalog import get_red_oob

    oob = get_red_oob(get_scenario(SID))
    big = _scale_red(oob, mult)
    for role in {u.role for u in oob.units}:
        a, b = (sum(u.quantity for u in o.units if u.role == role) for o in (oob, big))
        assert abs(b - a * mult) <= 0.5
    assert _scale_red(oob, 1.0) is oob


def test_stricter_identification_means_fewer_errors():
    runs = {}
    for q in (0.0, 0.9):
        runs[q] = [battle(params=(("civ_present", 1.0), ("civ_pid_quality", q), *FIX), coa="official_se1_main", seed=s).x for s in (1, 2, 3)]
    assert sum(x["civil.id_errors"] for x in runs[0.9]) < sum(x["civil.id_errors"] for x in runs[0.0])
    for x in runs[0.0]:
        assert 0.0 <= x["civil.harm_index"] < 1.0 and x["civil.incidents"] == x["civil.id_errors"] + x["civil.area_fire"]


def test_civilian_harm_lowers_the_score_and_the_worse_of_two_harms_counts():
    sc, cfg = get_scenario(SID), load_config(profile="eval_framework_2026")

    def total(**x):
        return score_metrics(RunMetrics(extra={k.replace("_X_", "."): v for k, v in x.items()}), None, sc, config=cfg, profile="eval_framework_2026").total

    assert total() > total(civil_X_harm_index=0.3) > total(civil_X_harm_index=0.6)
    assert total(civil_X_harm_index=0.1, civil_X_infrastructure_damage_frac=0.6) == total(civil_X_harm_index=0.6)


def test_support_company_matches_the_draft_and_can_be_hit():
    base, big = get_design("layered_v1", SID), get_design("layered_v1+support_co", SID)
    cat = get_catalog()
    extra = big.elements[len(base.elements):]
    assert sum(e.quantity * cat[e.platform].crew for e in extra) == 190
    assert sum(e.quantity for e in extra) == 70
    assert sum(e.quantity * cat[e.platform].unit_cost_usd for e in extra) == 35_000_000
    r = battle("layered_v1+support_co", (("excursion_interceptor_loss_frac", 1.0), ("esm_silent_factor", 1.0)))
    assert r.m.blue_force_cost_usd - battle().m.blue_force_cost_usd == pytest.approx(35e6)
    sup = [e for e in r.world.entities.values() if e.unit_id.startswith("X_SUP")]
    assert sum(e.health.personnel_initial for e in sup) == 190
    assert all(e.platform.target_class.value == "soft_vehicle" for e in sup)
    w = r.world
    w.queue_damage(sup[0].id, 2, actor=None, cause="test")
    before = sup[0].health.personnel
    next(s for s in w.systems if s.name == "core.damage").step(w, 60.0)
    assert sup[0].health.personnel < before


def test_every_key_task_has_a_number():
    x = battle(params=FIX).x
    for k in ("kt1.first_command_post_seen_h", "kt1.maneuver_seen_by_h_hour", "kt2.sighting_to_shot_min", "kt2.losses_over_10km_from_port",
              "kt3.cross_cued", "kt3.decided_as_planned", "kt4.sites_held", "kt4.port_throughput", "kt5.built_up_share"):
        assert isinstance(x[k], float), k


# ---------------------------------------------------------------- add if time allows
def test_losing_the_headquarters_delays_red():
    late = (("red_hq_loss_delay_min", 60.0), *FIX)
    alive = battle(params=(("excursion_red_hq_loss_h", 999.0), *late), hours=9.0)
    lost = battle(params=(("excursion_red_hq_loss_h", 6.0), *late), hours=9.0)
    assert alive.world.entities["R_HQ"].alive and not lost.world.entities["R_HQ"].alive
    assert lost.m.phase_lines_crossed["PL_ALPHA"] >= alive.m.phase_lines_crossed["PL_ALPHA"] + 2700


def test_maximum_cyber_differs_from_none():
    real = (("cyber_order_delay_min", 15.0), ("cyber_port_cut", 0.5), ("cyber_success_prob", 0.5))
    none = battle(params=real, plan=(("cyber_intensity", 0.0),))
    full = battle(params=real, plan=(("cyber_intensity", 1.0),))
    assert none.x["cyber.order_delay_h"] == none.x["cyber.port_attack_h"] == 0
    assert full.x["cyber.order_delay_h"] > 0 and full.x["cyber.port_attack_h"] > 0
    assert full.m.port_throughput_frac < none.m.port_throughput_frac


def test_air_strikes_fall_as_the_enemy_denies_more_flights():
    def kills_and_launches(f):
        r = [battle(params=(("blue_flight_denial", f),), seed=s, hours=8.0) for s in (1000, 1001, 1002)]
        return sum(q.x["air.lm_launched_blue"] for q in r)

    a, b, c = (kills_and_launches(f) for f in (0.0, 0.3, 0.8))
    assert a > b > c
    j = battle(params=(("red_jet_denial", 0.5),), hours=8.0)
    assert j.x["air.red_jet_strikes_stopped"] > 0


def test_decoys_and_lasers():
    from sim.core.contracts import EffectKind

    w = battle("layered_v1+decoys", hours=1.0).world
    robots = w.entities["UGV_ARMED_N"]
    assert w.effects.intensity(EffectKind.DECOY, robots.pos.x, robots.pos.y, Side.RED, w.t) > 0
    a, b = (battle(f"layered_v1{e}", (("owa_costly_hold_km", 5.0),), variant="geran_surge", hours=9.0) for e in ("", "+lasers"))
    assert b.hash != a.hash and b.hash == _again("layered_v1+lasers")  # same seed, with and without, and repeatable
    from sim.domains.gaps.systems import laser_weather_factor

    laser = b.world.entities["X_LASER_PORT"]
    clear, fog = (SimpleNamespace(env=SimpleNamespace(visibility_km=v, precip=p)) for v, p in ((10.0, "none"), (2.0, "fog")))
    spec = laser.weapons[0].spec
    assert laser_weather_factor(clear, laser, spec) == 1.0 and laser_weather_factor(fog, laser, spec) == pytest.approx(0.2)


def _again(design: str) -> str:
    battle.cache_clear()
    return battle(design, (("owa_costly_hold_km", 5.0),), variant="geran_surge", hours=9.0).hash


def test_underwater_drones_and_long_range_jamming_are_optional_and_do_something():
    assert "uuv.reached_port" not in battle().x
    r = battle(params=(("uuv_port_damage", 0.25), ("uuv_mine_intensity", 0.5)))
    assert r.x["uuv.mines_laid"] == 1.0 and r.m.port_throughput_frac < battle().m.port_throughput_frac
    j = battle(params=BLACKOUT, hours=16.0)
    assert j.m.comms_uptime_frac < 0.7 < battle(hours=16.0).m.comms_uptime_frac


def test_radio_silence_hides_the_headquarters_until_the_attack():
    seen, quiet = battle(params=FIX), battle(params=(("red_radio_silence", 1.0), *FIX))
    assert seen.x["kt1.c2_seen_by_h_hour"] > quiet.x["kt1.c2_seen_by_h_hour"]
    assert quiet.world.blackboard["red.radio_silence"] is False  # broken at H-hour


# ---------------------------------------------------------------- the two model errors found on the way
def test_passive_sensors_see_only_transmitters_when_corrected():
    from sim.fidelity.aggregate import detect_probability

    for f, sees in ((1.0, True), (0.0, False)):
        w = build_world(RunSpec(design_id="layered_v1", coa_id=STD, seed=1, scenario_id=SID, param_overrides={"esm_silent_factor": f}))
        esm = w.entities["ESM"]
        tank, hq = w.entities["R_SE1_TK"], w.entities["R_HQ"]
        for e in (tank, hq):
            e.pos.x, e.pos.y = esm.pos.x + 3000.0, esm.pos.y
        spec = next(s.spec for s in esm.sensors if s.spec.kind.value == "esm")
        assert (detect_probability(w, esm, spec, tank, 60.0) > 0) is sees
        assert detect_probability(w, esm, spec, hq, 60.0) > 0


def test_red_headquarters_stays_home_when_corrected():
    old, new = battle(hours=0.7), battle(params=(("red_support_own_company", 1.0),), hours=0.7)
    home = next(p.pos for p in get_scenario(SID).named_positions if p.id == "AA_RED_HQ")
    assert abs(old.world.entities["R_HQ"].pos.y - home[1]) > 5000
    assert abs(new.world.entities["R_HQ"].pos.y - home[1]) < 1000


def test_design_edits_do_not_touch_the_design():
    a = get_design("layered_v1", SID)
    before = a.model_dump_json()
    b = get_design("layered_v1+no_swarm+security", SID)
    assert b.id == "layered_v1+no_swarm+security" and not any(e.platform == "blue_uas_swarm" for e in b.elements)
    assert get_design("layered_v1", SID).model_dump_json() == before
    c = get_design("layered_v1+robots_to_inf", SID)
    assert not any(e.platform == "blue_ugv_armed_medium" for e in c.elements)
    assert sum(e.quantity for e in c.elements if e.id.startswith("X_INF")) == 8
    with pytest.raises(KeyError):
        get_design("layered_v1+typo", SID)


def test_built_up_areas_cover_the_city_and_the_towns():
    b = BuiltUp(get_scenario(SID))
    assert b.name_at(30000.0, 6000.0) == "urban_oland" and b.name_at(48000.0, 14800.0) == "urban_lerum"
    assert b.name_at(60000.0, 45000.0) is None


def test_random_weights_reproduce_our_score_with_our_weights():
    import importlib.util
    from pathlib import Path

    import numpy as np
    import pandas as pd

    from sim.analytics.scoring import flatten_breakdown

    spec = importlib.util.spec_from_file_location("score_weights", Path(__file__).resolve().parents[2] / "scripts" / "score_weights.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rows = []
    for name, cas in (("good", 5), ("bad", 90)):
        m = RunMetrics(blue_personnel_cas=cas, blue_force_cost_usd=7e8)
        rows.append({"design_id": name, **flatten_breakdown(score_metrics(m, None, get_scenario(SID), profile="eval_framework_2026"))})
    df = pd.DataFrame(rows)
    t = mod.rank_under_random_weights(df, n=200).set_index("design")
    assert np.allclose(t["score_with_our_weights"], df.set_index("design_id")["total"].loc[t.index], atol=0.01)
    assert t.loc["good", "ranked_first"] == 1.0
