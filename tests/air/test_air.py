"""Air domain tests: catalog, sortie availability, weather grounding, loitering munitions,
C-UAS terminal defence, determinism and the no-early-culmination invariant."""

import math

import pytest

from sim.core.contracts import (
    EntityStatus,
    EventType,
    Mission,
    MissionKind,
    ModChannel,
    RunSpec,
    Side,
    Track,
    WeaponKind,
)
from sim.core.engine import Engine, build_world, run
from sim.core.schemas import load_catalog, load_sources, make_params, numeric_leaves
from sim.domains.air.loitering import LoiteringSystem
from sim.domains.air.sortie import AirBehaviorSystem, airborne_fraction, on_station_fraction

AIR_IDS = ["blue_uas_g1_quad", "blue_uas_g2_isr", "blue_uas_g3_isr", "blue_uas_g4_male", "blue_lm_small",
           "blue_lm_large", "blue_attack_helo", "blue_cuas_kinetic", "blue_cuas_rf", "blue_shorad", "blue_mrad",
           "blue_uas_swarm"]
PROV = ["sim.fidelity", "sim.domains.air"]


def _design(*elements):
    base = [{"id": "IFV", "platform": "blue_ifv", "quantity": 10, "mission": "defend",
             "position": {"named": "BP_C1"}, "parent": "CP"}]
    return {"id": "air_test", "name": "air test", "elements": base + list(elements),
            "c2_nodes": [{"id": "CP", "name": "CP", "kind": "main_cp", "position": {"named": "CP_MAIN"}}]}


def _world(*elements, seed=1):
    w = build_world(RunSpec(design_id="air_test", coa_id="frontal_central", seed=seed),
                    design=_design(*elements), providers=PROV)
    Engine(w)  # runs System.setup
    return w


def _sys(world, cls):
    return next(s for s in world.systems if isinstance(s, cls))


def _track(world, side, tg):
    world.tracks[side][tg.id] = Track(target_id=tg.id, observer_side=side, x=tg.pos.x, y=tg.pos.y, t_first=0.0,
                                      t_last=world.t, quality=1.0, sensor_entity="ext", t_shared=-1e6)


def _place(e, x, y):
    e.pos.x, e.pos.y = x, y
    if e.mobility is not None:
        e.mobility.moving = False


def test_catalog_complete_and_provenance():
    cat, src = load_catalog(), load_sources()
    for pid in AIR_IDS:
        p = cat[pid]
        for path, _ in numeric_leaves(p):
            pv = p.provenance.lookup(path)
            assert pv is not None, (pid, path)
            if pv.source:
                assert src[pv.source].verified, (pid, path)
    for pid in ("blue_lm_small", "blue_lm_large", "blue_uas_swarm"):
        w = cat[pid].weapons[0]
        assert w.kind is WeaponKind.LOITERING and w.ammo == 1 and cat[pid].combat_value == 0
    assert cat["blue_uas_g1_quad"].weather_limits["wind_mps"] > 0
    assert cat["blue_attack_helo"].crewed and cat["blue_attack_helo"].crew == 2
    assert all(cat[p].weapons[0].pk.get("air_small", 0) > 0 for p in ("blue_cuas_kinetic", "blue_cuas_rf", "blue_shorad"))


def test_airborne_availability_formula():
    cat = load_catalog()
    p = make_params()
    g2 = cat["blue_uas_g2_isr"].to_runtime()
    assert airborne_fraction(g2, p) == pytest.approx(g2.endurance_h / (g2.endurance_h + g2.turnaround_h))
    assert on_station_fraction(g2, p, 0.0) == pytest.approx(airborne_fraction(g2, p))
    assert on_station_fraction(g2, p, 30000.0) < airborne_fraction(g2, p)
    slow = make_params(overrides={"battery_turnaround_mult": 2.0})
    quad = cat["blue_uas_g1_quad"].to_runtime()
    assert airborne_fraction(quad, slow) < airborne_fraction(quad, p)
    helo = cat["blue_attack_helo"].to_runtime()  # crewed: battery multiplier does not apply
    assert airborne_fraction(helo, slow) == pytest.approx(airborne_fraction(helo, p))


def test_wind_grounds_small_uas_and_recovers():
    w = _world({"id": "QUAD", "platform": "blue_uas_g1_quad", "quantity": 12, "mission": "screen",
                "position": {"named": "BP_C1"}, "area": "CENTRAL", "parent": "CP"})
    beh = _sys(w, AirBehaviorSystem)
    q = w.units["QUAD"][0]
    w.env.wind_mps = 5.0
    beh.step(w, w.dt)
    assert q.status is not EntityStatus.GROUNDED and q.state["air"]["avail"] > 0
    w.env.wind_mps = 20.0
    beh.step(w, w.dt)
    assert q.status is EntityStatus.GROUNDED and q.pos.z == 0.0
    assert w.modifiers.factor(ModChannel.DETECT_SENSOR, q, q.sensors[0].spec) == 0.0
    assert any(e.type is EventType.NOTE and "grounded" in e.data["text"] for e in w.bus.events)
    w.env.wind_mps = 5.0
    beh.step(w, w.dt)
    assert q.status is not EntityStatus.GROUNDED


def _blue_lm_world(seed=1):
    w = _world({"id": "LM_L", "platform": "blue_lm_large", "quantity": 10, "mission": "strike",
                "position": {"named": "LS_CAMP"}, "area": "EA_EAST", "parent": "CP"}, seed=seed)
    lm = w.units["LM_L"][0]
    tg = next(e for e in w.entities.values() if e.side is Side.RED and e.platform.id == "red_ifv")
    _place(lm, 30000.0, 18000.0)
    _place(tg, 40000.0, 18000.0)
    return w, lm, tg


def test_lm_single_use_rate_limited_with_flight_time():
    w, lm, tg = _blue_lm_world()
    sysl = _sys(w, LoiteringSystem)
    n0 = lm.health.count
    for k in range(60):  # one hour of 60 s ticks
        w.tick = k
        _track(w, Side.BLUE, tg)
        sysl.step(w, w.dt)
    launched = n0 - lm.health.count
    assert 1 <= launched <= 16  # element launch rate 8/h (+ random remainder)
    assert lm.state["air"]["expended"] == launched
    launches = [e for e in w.bus.events if e.type is EventType.LAUNCHED and e.actor == lm.id]
    hits = [e for e in w.bus.events if e.type is EventType.ENGAGED and e.actor == lm.id]
    assert len(launches) == launched and hits
    assert min(h.t for h in hits) >= min(x.t for x in launches) + 10000.0 / lm.platform.speed_xc_mps - w.dt


def test_lm_needs_current_track_and_range():
    w, lm, tg = _blue_lm_world()
    sysl = _sys(w, LoiteringSystem)
    _track(w, Side.BLUE, tg)
    w.tracks[Side.BLUE][tg.id].t_last = -1e6  # stale track
    for k in range(60):
        w.tick = k
        sysl.step(w, w.dt)
    assert lm.health.count == lm.health.initial
    _place(tg, 30000.0 + 45000.0, 18000.0)  # beyond 40 km reach
    for k in range(60, 120):
        w.tick = k
        _track(w, Side.BLUE, tg)
        sysl.step(w, w.dt)
    assert lm.health.count == lm.health.initial


def _red_lm_kills(with_cuas, seed):
    extra = [{"id": "CK", "platform": "blue_cuas_kinetic", "quantity": 2, "mission": "air_defense",
              "position": {"named": "BP_C1"}, "parent": "CP"},
             {"id": "CR", "platform": "blue_cuas_rf", "quantity": 2, "mission": "air_defense",
              "position": {"named": "BP_C1"}, "parent": "CP"}] if with_cuas else []
    w = _world(*extra, seed=seed)
    sysl = _sys(w, LoiteringSystem)
    tg = w.units["IFV"][0]
    lm = next(e for e in w.entities.values() if e.side is Side.RED and e.platform.id == "red_lm")
    _place(tg, 30000.0, 18000.0)
    _place(lm, 40000.0, 18000.0)
    for uid in ("CK", "CR"):
        for e in w.units.get(uid, ()):
            _place(e, 30500.0, 18000.0)
    lm.status = EntityStatus.ACTIVE
    lm.mission = Mission(kind=MissionKind.STRIKE, params={"launch_rate_per_h": 30.0})
    for k in range(120):
        w.tick = k
        _track(w, Side.RED, tg)
        sysl.step(w, w.dt)
    return sum(e.data["kills"] for e in w.bus.events
               if e.type is EventType.ENGAGED and e.actor == lm.id and e.data.get("kind") == "loitering")


def test_cuas_reduces_red_lm_effectiveness():
    without = sum(_red_lm_kills(False, s) for s in (1, 2, 3))
    with_c = sum(_red_lm_kills(True, s) for s in (1, 2, 3))
    assert without > 0 and with_c < 0.6 * without


@pytest.fixture(scope="module")
def short_runs():
    s = RunSpec(design_id="sensor_strike_mesh", coa_id="frontal_central", seed=1, duration_h=8)
    return run(s), run(s)


def test_determinism_and_no_preh_culmination(short_runs):
    a, b = short_runs
    assert a.event_hash == b.event_hash
    culm = a.metrics.red_culminated_t
    assert culm is None or culm > 6 * 3600.0  # H-hour of frontal_central
    assert a.metrics.extra.get("air.lm_launched_blue", 0) > 0


def test_lm_stock_invariants(short_runs):
    a, _ = short_runs
    launched = {}
    for e in a.events:
        if e.type is EventType.LAUNCHED:
            launched[e.actor] = launched.get(e.actor, 0) + 1
    lm_eng = [e for e in a.events if e.type is EventType.ENGAGED and e.data.get("kind") == "loitering"]
    assert launched and lm_eng
    # every arrival happened after a launch of the same stock, never more arrivals than launches
    per = {}
    for e in lm_eng:
        per[e.actor] = per.get(e.actor, 0) + 1
    assert all(per[k] <= launched.get(k, 0) for k in per)
    assert all(math.isfinite(e.data["range_m"]) for e in lm_eng)
