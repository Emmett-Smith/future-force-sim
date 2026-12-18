"""Land domain: catalog, DEFEND/withdraw, counterattack, indirect fires (density, ROE), obstacles,
urban-defender modifier, determinism."""

import math

import numpy as np
import pytest
import yaml

from sim.core.contracts import (
    EntityStatus,
    EventType,
    Fidelity,
    Mission,
    MissionKind,
    RunSpec,
    Side,
    Track,
    WeaponKind,
)
from sim.core.engine import Engine, build_world, run
from sim.core.schemas import load_catalog
from sim.domains.land import urban_defender
from sim.domains.land.behavior import LandBehaviorSystem
from sim.domains.land.fires import IndirectFiresSystem
from sim.domains.land.obstacles import ObstacleSystem

PROV = ["sim.fidelity", "sim.domains.land"]
LAND_IDS = ["blue_ifv", "blue_mbt", "blue_inf_squad", "blue_atgm_team", "blue_spg_155", "blue_rocket_launcher",
            "blue_mortar_120", "blue_engineer_squad", "blue_obstacle_system", "blue_ugv_isr_small", "blue_ugv_armed_medium"]


def world(design="skeleton_minimal", **kw):
    w = build_world(RunSpec(design_id=design, coa_id="frontal_central", seed=kw.pop("seed", 1), **kw), providers=PROV)
    Engine(w)  # runs every system's setup()
    return w


def set_t(w, t):
    w.tick = math.ceil(t / w.dt - 1e-9)


def park(e, xy):
    e.pos.x, e.pos.y = xy
    if e.mobility is not None:
        e.mobility.path, e.mobility.path_idx, e.mobility.moving = [], 0, False


def track(w, side, tg, sensor, t_last=None):
    w.tracks[side][tg.id] = Track(target_id=tg.id, observer_side=side, x=tg.pos.x, y=tg.pos.y, t_first=0.0,
                                  t_last=w.t if t_last is None else t_last, quality=1.0, sensor_entity=sensor, t_shared=0.0)


# ---- catalog ---------------------------------------------------------------------------
def test_catalog_complete_cited_and_scaled():
    cat = load_catalog()
    srcs = {s["id"]: s for s in yaml.safe_load(open("data/sources.yaml"))["sources"]}
    for pid in LAND_IDS + ["blue_ugv_obstacle"]:
        p = cat[pid]
        assert p.domain.value == "land" and p.provenance.default is not None, pid
        for f in list(p.provenance.fields.values()) + [p.provenance.default]:
            if f.source:
                assert srcs[f.source]["verified"] is True, (pid, f.source)
        if not p.crewed:
            assert p.crew == 0 and p.autonomy_levels
    assert cat["blue_ifv"].combat_value == 1.0 and cat["blue_mbt"].combat_value == cat["red_mbt"].combat_value
    assert all(w.kind is WeaponKind.INDIRECT and w.lethal_radius_m > 0
               for pid in ("blue_spg_155", "blue_mortar_120", "blue_rocket_launcher") for w in cat[pid].weapons)


# ---- DEFEND / withdraw / counterattack ----------------------------------------------------
def test_defend_posture_grows_then_breakpoint_withdrawal():
    w = world()
    beh = next(s for s in w.systems if isinstance(s, LandBehaviorSystem))
    assert w.blackboard["land.behavior_installed"]
    e = w.entities["MECH_C1"]
    park(e, e.mission.target_xy)
    rate = w.dt / (w.params.prepare_time_h * 3600)
    for k in range(1, 6):
        beh.step(w, w.dt)
        assert e.status is EntityStatus.DEFENDING and e.posture_prepared == pytest.approx(k * rate)
    e.health.count = 1  # 1/6 < blue_unit_breakpoint
    beh.step(w, w.dt)
    assert e.mission.kind is MissionKind.WITHDRAW and e.status is EntityStatus.WITHDRAWING
    assert e.mobility.moving and e.posture_prepared == 0.0
    assert any(ev.type is EventType.NOTE and ev.data.get("kind") == "withdraw" for ev in w.bus.events)


def test_reserve_waits_then_counterattacks_to_red_track():
    w = world()
    beh = next(s for s in w.systems if isinstance(s, LandBehaviorSystem))
    r = w.entities["MECH_RES"]
    x0 = (r.pos.x, r.pos.y)
    beh.step(w, w.dt)
    assert r.status is EntityStatus.RESERVE and (r.pos.x, r.pos.y) == x0 and not r.mobility.moving
    obj = w.position_xy("BP_C1")
    red = w.entities["RCO1"]
    park(red, (obj[0] + 1500, obj[1]))
    track(w, Side.BLUE, red, "MECH_C1")
    r.mission, r.status = Mission(MissionKind.COUNTERATTACK, target_xy=obj, issued_t=w.t), EntityStatus.ACTIVE
    park(r, obj)
    beh.step(w, w.dt)
    assert r.mobility.moving and math.dist(r.mobility.dest, (red.pos.x, red.pos.y)) < 1.0


# ---- indirect fires -----------------------------------------------------------------------
def fires_setup(w):
    fs = next(s for s in w.systems if isinstance(s, IndirectFiresSystem))
    a = w.entities["ARTY_1"]
    park(a, a.mission.target_xy)
    a.status = EntityStatus.ACTIVE
    return fs, a


def test_fires_prefers_and_kills_more_against_denser_targets():
    w = world()
    fs, a = fires_setup(w)
    assert w.claimed_kinds[WeaponKind.INDIRECT] == "sim.domains.land"
    dense, sparse = w.entities["RCO1"], w.entities["RCO2"]
    dense.state["core"]["spread_m"], sparse.state["core"]["spread_m"] = 150.0, 1200.0
    for e, dy in ((dense, 0), (sparse, 2000)):
        park(e, (a.pos.x + 9000, a.pos.y + dy))
        track(w, Side.BLUE, e, "ARTY_1")
    fs.step(w, w.dt)
    shots = [ev for ev in w.bus.events if ev.type is EventType.ENGAGED and ev.actor == "ARTY_1"]
    assert shots and shots[-1].target == dense.id and shots[-1].data["shots"] > 0
    # expected kills: denser and bigger formations lose more (resolver, mean of many draws)
    ws = a.weapons[0]
    mean = {}
    for tg, spread, n in ((dense, 150.0, 10), (sparse, 1200.0, 10), (dense, 150.0, 4)):
        tg.state["core"]["spread_m"], tg.health.count = spread, n
        mean[(tg.id, n)] = np.mean([w.resolver.resolve_area_fire(w, a, ws.spec, tg, 20) for _ in range(300)])
    assert mean[(dense.id, 10)] > mean[(sparse.id, 10)] and mean[(dense.id, 10)] > mean[(dense.id, 4)]


def test_fires_respect_blue_roe_but_red_has_none():
    w = world()
    fs, a = fires_setup(w)
    tg = w.entities["RCO1"]
    lc = w.terrain.landcover
    code = next(c.code for c in w.scenario.landcover_classes if c.id == "urban")
    urban = [w.terrain.center_of(r, c) for r, c in zip(*np.nonzero(lc == code))]
    xy = next(p for p in urban if 8000 < math.dist(p, (a.pos.x, a.pos.y)) < 25000)
    park(tg, xy)
    track(w, Side.BLUE, tg, "ARTY_1")
    fs.step(w, w.dt)
    assert not any(ev.type is EventType.ENGAGED and ev.actor == "ARTY_1" for ev in w.bus.events)
    # Red artillery fires on a Blue unit in the town once the prep-fires window is open
    set_t(w, fs.red_fire_t + 60.0)
    ra = w.entities["RART"]
    park(ra, (xy[0] + 10000, xy[1]))
    ra.mission = Mission(MissionKind.STRIKE, target_xy=xy, issued_t=w.t)
    b = w.entities["INF_C1"]
    park(b, xy)
    track(w, Side.RED, b, "RART")
    fs.step(w, w.dt)
    assert any(ev.type is EventType.ENGAGED and ev.actor == "RART" for ev in w.bus.events)


# ---- obstacles ----------------------------------------------------------------------------
def test_obstacle_emplaced_then_delays_and_attrits_crossing_red():
    w = world("baseline_balanced")
    obs = next(s for s in w.systems if isinstance(s, ObstacleSystem))
    eng = w.entities["ENG"]
    site = w.position_xy("OBS_C")
    park(eng, site)
    obs.step(w, w.dt)
    assert "OBS_C" not in obs.sites  # still emplacing
    set_t(w, w.t + 3.0 * 3600 + 60)
    obs.step(w, w.dt)
    assert obs.sites["OBS_C"]["intensity"] == pytest.approx(1.0) and eng.mission.kind is MissionKind.MOVE
    red = w.entities["RCO1"]
    park(red, site)
    red.mobility.path, red.mobility.path_idx, red.mobility.moving = [site, (site[0] - 5000, site[1])], 1, True
    obs.step(w, w.dt)
    st = red.state["land"]
    assert st["blocked_until"] == pytest.approx(w.t + w.params.obstacle_delay_s) and not red.mobility.moving
    obs.step(w, w.dt)  # no double application
    assert sum(1 for ev in w.bus.events if ev.data.get("kind") == "obstacle_crossing") == 1
    # an already-emplaced site is not re-entered when C2 re-issues the order
    beh = next(s for s in w.systems if isinstance(s, LandBehaviorSystem))
    eng.mission = Mission(MissionKind.OBSTACLE, target_xy=site, area_id="OBS_C", issued_t=w.t)
    beh.step(w, w.dt)
    assert eng.mission.kind is MissionKind.MOVE and not eng.mobility.moving
    # lane open after the first unit passes: followers are held for LANE_FRAC of the delay
    set_t(w, st["blocked_until"] + 1)
    obs.step(w, w.dt)
    nxt = w.entities["RCO2"]
    park(nxt, site)
    obs.step(w, w.dt)
    assert nxt.state["land"]["blocked_until"] - w.t == pytest.approx(0.25 * w.params.obstacle_delay_s)


# ---- urban defender + determinism -----------------------------------------------------------
def test_urban_defender_replaces_not_stacks_cover():
    w = world()
    e = w.entities["INF_C1"]
    park(e, w.position_xy("BP_CITY"))
    e.status = EntityStatus.DEFENDING
    c = w.terrain.cover_pk_at(e.pos.x, e.pos.y)
    assert w.terrain.landcover_at(e.pos.x, e.pos.y) == "urban"
    w.params = w.params.model_copy(update={"urban_defender_mult": 0.3})
    assert c * urban_defender(w, e) == pytest.approx(min(c, 0.3))
    w.params = w.params.model_copy(update={"urban_defender_mult": 0.9})
    assert urban_defender(w, e) == 1.0
    e.status = EntityStatus.MOVING
    assert urban_defender(w, e) == 1.0


@pytest.mark.parametrize("fid,hours", [(Fidelity.AGGREGATE, 12), (Fidelity.ENTITY, 2)])
def test_determinism_with_land_package(fid, hours):
    s = RunSpec(design_id="skeleton_minimal", coa_id="frontal_central", seed=3, duration_h=hours, fidelity=fid)
    a, b = run(s, providers=PROV), run(s, providers=PROV)
    assert a.event_hash == b.event_hash
    if fid is Fidelity.AGGREGATE:
        assert any(ev.type is EventType.ENGAGED and ev.data.get("resolver") == "land.fires" for ev in a.events)
