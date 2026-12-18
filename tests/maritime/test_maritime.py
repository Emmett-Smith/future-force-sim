"""Maritime domain: catalog, water-only movement, mines/MCM vs port throughput, one-way USVs, determinism."""

import math

import pytest

import sim.domains.maritime.systems as mar
from sim.core.builder import make_entity
from sim.core.catalog import platform_runtime
from sim.core.contracts import (
    AutonomyLevel,
    Domain,
    EffectKind,
    EffectZone,
    EntityStatus,
    LostLinkBehavior,
    Mission,
    MissionKind,
    MobilityClass,
    RunSpec,
    Side,
)
from sim.core.engine import Engine, build_world, run
from sim.core.schemas import load_catalog, load_design, numeric_leaves

IDS = ["blue_usv_patrol", "blue_usv_attack", "blue_uuv_mcm", "blue_patrol_boat", "blue_coastal_asm",
       "blue_harbor_sensor"]
SEA = (Domain.SEA, Domain.SUBSURFACE)
PROVIDERS = ["sim.fidelity", "sim.domains.maritime", "sim.red"]
HARBOR = (4300.0, 18000.0)  # PB_HARBOR centre


def _design():
    cat = load_catalog()
    d = load_design("baseline_balanced")  # keep only elements whose platforms exist in the catalog
    return d.model_copy(update={"elements": [el for el in d.elements if el.platform in cat]})


def _spec(**kw):
    base = dict(design_id="baseline_balanced", coa_id="littoral_supported", seed=3)
    base.update(kw)
    return RunSpec(**base)


def _tiny():
    w = build_world(_spec(), design=_design(), providers=["sim.domains.maritime"])
    w.entities.clear()
    w.units.clear()
    w.invalidate()
    return w


def _add(w, pid, side, xy, count=1, eid=None, mission=None, tags=()):
    rt = platform_runtime(w.catalog[pid])
    eid = eid or f"{pid}-{len(w.entities)}"
    e = make_entity(w, eid=eid, name=pid, side=side, rt=rt, unit_id=eid, xy=xy, count=count,
                    level=AutonomyLevel.HUMAN_ON_THE_LOOP if not rt.crewed else AutonomyLevel.HUMAN_DIRECTED,
                    lost_link=LostLinkBehavior.HOLD, mission=mission, status=EntityStatus.ACTIVE,
                    tags=set(tags) | set(w.catalog[pid].tags), core_state={"spread_m": 200, "unit_initial": count})
    w.add_entity(e)
    return e


def _mines(intensity=1.0):
    return EffectZone(id="test.mines", kind=EffectKind.SEA_MINES, owner=Side.RED, affects=Side.BLUE,
                      intensity=intensity, center=HARBOR, radius_m=1500.0)


# ---- catalog -------------------------------------------------------------------------------
def test_catalog_validates_and_is_provenanced():
    cat = load_catalog()
    for pid in IDS:
        p = cat[pid]
        assert p.side == "blue" and p.combat_value <= 0.1
        assert p.provenance.default is not None and p.provenance.default.notional
        for path, _ in numeric_leaves(p):
            assert p.provenance.lookup(path) is not None, (pid, path)
        if p.domain in SEA:
            assert p.mobility_class in (MobilityClass.SURFACE_VESSEL, MobilityClass.SUBSURFACE, MobilityClass.STATIC)
        for wpn in p.weapons:
            assert wpn.pk.get("surface_vessel", 0.0) > 0.0  # every Blue maritime weapon can hit boats
    assert "mcm" in cat["blue_uuv_mcm"].tags and "one_way_attack" in cat["blue_usv_attack"].tags


# ---- scenario-level invariants + determinism ---------------------------------------------------
def test_vessels_stay_on_water_and_throughput_bounded():
    w = build_world(_spec(), design=_design(), providers=PROVIDERS)
    assert w.blackboard["maritime.behavior_installed"] is True
    eng = Engine(w)
    series = []
    while w.t < 9 * 3600:
        eng.step()
        for e in w.alive():
            if e.platform.domain in SEA:
                assert w.terrain.is_water(e.pos.x, e.pos.y), (e.id, e.pos)
        f = w.blackboard["maritime.port_throughput"]
        assert 0.0 <= f <= 1.0
        series.append(f)
    assert series[0] == 1.0  # nothing near the port before H-hour
    assert min(series) < 1.0  # committed Red craft reach the port approach (littoral_supported)
    blue_sea = [e for e in w.entities.values() if e.side is Side.BLUE and e.platform.id == "blue_uuv_mcm"]
    assert blue_sea and blue_sea[0].scratch("maritime.behavior").get("mode") == "patrol"


def test_deterministic_same_seed():
    a = run(_spec(duration_h=8), design=_design(), providers=PROVIDERS)
    b = run(_spec(duration_h=8), design=_design(), providers=PROVIDERS)
    assert a.event_hash == b.event_hash
    assert a.metrics.port_throughput_frac == b.metrics.port_throughput_frac


# ---- mines, MCM, port throughput -----------------------------------------------------------------
def test_mines_reduce_throughput_and_mcm_restores(monkeypatch):
    monkeypatch.setitem(mar.PARAMS["mcm_sweep_km2_per_h"], "value", 30.0)  # fast clearance for the test
    w = _tiny()
    _add(w, "blue_uuv_mcm", Side.BLUE, (HARBOR[0] + 300, HARBOR[1]), count=2, eid="MCM",
         mission=Mission(kind=MissionKind.PATROL, target_xy=HARBOR))
    w.effects.add(_mines(1.0))
    eng = Engine(w)
    eng.step()
    f0 = w.blackboard["maritime.port_throughput"]
    assert f0 < 0.5  # full-intensity mines (partly swept in the first tick)
    while w.t < 4 * 3600 and w.effects.zones(EffectKind.SEA_MINES):
        eng.step()
    assert not w.effects.zones(EffectKind.SEA_MINES)
    eng.step()
    assert w.blackboard["maritime.port_throughput"] == 1.0
    assert w.metrics.extra["maritime.mine_zones_cleared"] == 1


def test_without_mcm_mines_persist():
    w = _tiny()
    w.effects.add(_mines(0.5))
    eng = Engine(w)
    while w.t < 2 * 3600:
        eng.step()
    assert w.effects.zones(EffectKind.SEA_MINES)[0].intensity == 0.5
    assert w.blackboard["maritime.port_throughput"] == pytest.approx(1.0 - 0.8 * 0.5)


def test_minelayer_creates_zone_after_lay_time():
    w = _tiny()
    mis = Mission(kind=MissionKind.OBSTACLE, target_xy=HARBOR, area_id="PB_HARBOR", radius_m=1500.0,
                  params={"effect": "sea_mines", "intensity": 0.6})
    _add(w, "red_minelayer", Side.RED, HARBOR, eid="RMINE", mission=mis)
    eng = Engine(w)
    lay = mar.PARAMS["mine_lay_time_s"]["value"]
    while w.t < lay - w.dt:
        eng.step()
    assert not w.effects.zones(EffectKind.SEA_MINES)
    eng.step()
    eng.step()
    (z,) = w.effects.zones(EffectKind.SEA_MINES)
    assert z.intensity == 0.6 and z.owner is Side.RED and z.affects is Side.BLUE and z.source_entity is None


def test_red_craft_near_port_reduce_throughput_and_red_control_zeroes_it():
    w = _tiny()
    port = next(o for o in w.scenario.objectives if o.kind == "port")
    _add(w, "red_fac", Side.RED, HARBOR, count=2, eid="RNAV")
    eng = Engine(w)
    eng.step()
    assert w.blackboard["maritime.port_throughput"] == pytest.approx(1.0 - 2 * 0.15)
    w.objective_control[port.id] = Side.RED
    eng.step()
    assert w.blackboard["maritime.port_throughput"] == 0.0


def test_one_way_usv_expends_platform_per_shot():
    w = _tiny()
    e = _add(w, "blue_usv_attack", Side.BLUE, HARBOR, count=3, eid="USVA")
    eng = Engine(w)
    e.weapons[0].expended = 1.0
    eng.step()
    assert e.health.count == 2
    eng.step()
    assert e.health.count == 2  # no new shots, no new losses


def test_patrol_waypoints_inside_box_and_on_water():
    w = _tiny()
    e = _add(w, "blue_patrol_boat", Side.BLUE, HARBOR, eid="BOAT",
             mission=Mission(kind=MissionKind.PATROL, target_xy=HARBOR))
    eng = Engine(w)
    while w.t < 3 * 3600:
        eng.step()
        assert w.terrain.is_water(e.pos.x, e.pos.y)
        if e.mobility.dest is not None:
            assert math.dist(e.mobility.dest, HARBOR) <= 1500.0 + 1e-6
    assert e.mobility.distance_m > 1000.0  # it actually patrols
