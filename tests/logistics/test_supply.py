"""Logistics supply (logistics.supply): fuel burn / exhaustion, resupply sources, rates, directionality."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
import yaml

from sim.core.contracts import EventType, ModChannel, RunSpec, Side
from sim.core.engine import Engine, build_world
from sim.core.movement import MovementSystem, set_path
from sim.domains.logistics.supply import (
    FUEL_RANGE_KM,
    SUPPLY_POINT_RADIUS_M,
    SUPPLY_POINT_RATE_PER_H,
    fuel_limited,
    resuppliable,
)

FAR = (19000.0, 23000.0)  # > SUPPLY_POINT_RADIUS_M from Camp (15000, 17000) and Port (6000, 18000)
CAMP = (15000.0, 17000.0)


def _sys(w):
    s = next(s for s in w.systems if s.name == "logistics.supply")
    s.setup(w)
    return s


def _advance(w, sys, hours):
    for _ in range(int(round(hours * 3600.0 / w.dt))):
        w.tick += 1
        w.modifiers.new_tick()
        sys.step(w, w.dt)


def _empty(e):
    for ws in e.weapons:
        if ws.spec.ammo > 0:
            ws.ammo = 0.0


def _frac(e):
    ws = next(ws for ws in e.weapons if ws.spec.ammo > 0)
    return ws.ammo / ws.spec.ammo


def test_classification(make_world, add_entity):
    w = make_world()
    tank = add_entity(w, "T", "blue_mbt", FAR)
    inf = add_entity(w, "I", "blue_inf_squad", FAR)
    truck = add_entity(w, "K", "blue_supply_truck", FAR)
    uas = add_entity(w, "A", "blue_uas_g4_male", FAR)
    owa = add_entity(w, "O", "blue_usv_attack", (5000, 18000))
    _sys(w)
    assert fuel_limited(tank) and math.isclose(tank.logistics.fuel_use_per_km, 1 / FUEL_RANGE_KM[tank.mobility.mclass])
    assert not fuel_limited(inf) and not fuel_limited(truck) and not fuel_limited(uas)
    assert resuppliable(tank) and not resuppliable(uas) and not resuppliable(owa)


def test_fuel_exhaustion_stops_movement(make_world, add_entity):
    w = make_world()
    tank = add_entity(w, "T", "blue_mbt", FAR)
    sup = _sys(w)
    mv = MovementSystem()
    tank.logistics.fuel = 0.001  # ~0.4 km left
    set_path(tank, [(FAR[0] + 20000.0, FAR[1])])
    x0 = tank.pos.x
    _advance(w, sup, 0.1)  # odometer baseline
    for _ in range(30):  # 30 min of driving with bookkeeping every 5 min
        w.tick += 1
        w.modifiers.new_tick()
        mv.step(w, w.dt)
        sup.step(w, w.dt)
    assert tank.logistics.fuel == 0.0
    assert w.modifiers.factor(ModChannel.SPEED, tank) == 0.0
    x_stop = tank.pos.x
    assert x_stop - x0 < 6000.0  # moved at most one bookkeeping interval past empty
    for _ in range(20):
        w.tick += 1
        w.modifiers.new_tick()
        mv.step(w, w.dt)
        sup.step(w, w.dt)
    assert tank.pos.x == x_stop  # no fuel -> no movement
    ev = [e for e in w.bus.events if e.type is EventType.SUPPLY_EXHAUSTED and e.actor == "T"]
    assert len(ev) == 1 and ev[0].data["what"] == "fuel"
    assert w.metrics.extra["logistics.blue_units_out_of_fuel"] == 1.0


def test_supply_point_rate_and_control(make_world, add_entity):
    w = make_world()
    near = add_entity(w, "N", "blue_spg_155", (CAMP[0] + 0.8 * SUPPLY_POINT_RADIUS_M, CAMP[1]), count=4)
    far = add_entity(w, "F", "blue_spg_155", FAR, count=4)
    sup = _sys(w)
    _empty(near), _empty(far)
    _advance(w, sup, 2.0)
    assert _frac(far) == 0.0
    assert _frac(near) == pytest.approx(2.0 * SUPPLY_POINT_RATE_PER_H, rel=0.05)
    assert w.metrics.extra["logistics.blue_rounds_resupplied"] == pytest.approx(
        _frac(near) * 4 * near.weapons[0].spec.ammo, rel=1e-6)
    # Red seizes the camp: the supply point stops working
    _empty(near)
    for o in w.scenario.objectives:
        w.objective_control[o.id] = Side.RED
    _advance(w, sup, 1.0)
    assert _frac(near) == 0.0


def test_vehicle_rate_split_and_mult_monotonic(make_world, add_entity):
    fracs = []
    for mult in (0.5, 1.0, 1.5):
        w = make_world(resupply_rate_mult=mult)
        a = add_entity(w, "A", "blue_spg_155", FAR, count=4)
        b = add_entity(w, "B", "blue_spg_155", (FAR[0] + 300, FAR[1]), count=4)
        add_entity(w, "K", "blue_supply_truck", (FAR[0] + 100, FAR[1]), count=4)
        sup = _sys(w)
        _empty(a), _empty(b)
        _advance(w, sup, 1.0)
        fracs.append(_frac(a))
        assert _frac(a) == pytest.approx(_frac(b))
        # 4 trucks x 0.25 platform basic loads / h, shared over the 8 howitzers they serve
        assert _frac(a) == pytest.approx(mult * 0.25 * 4 / 8, rel=0.05)
    assert fracs[0] < fracs[1] < fracs[2]


def test_vehicle_throughput_same_for_aggregate_and_split_entities(make_world, add_entity):
    """4 trucks as one entity (AGGREGATE) or four 1-truck entities (ENTITY) deliver the same."""
    res = []
    for split in (False, True):
        w = make_world()
        guns = [add_entity(w, f"G{i}", "blue_spg_155", (FAR[0] + 50 * i, FAR[1]), count=1) for i in range(3)]
        if split:
            for i in range(4):
                add_entity(w, f"K{i}", "blue_supply_truck", (FAR[0] + 10 * i, FAR[1] + 50), count=1)
        else:
            add_entity(w, "K", "blue_supply_truck", (FAR[0], FAR[1] + 50), count=4)
        sup = _sys(w)
        for g in guns:
            _empty(g)
        _advance(w, sup, 1.0)
        res.append([_frac(g) for g in guns])
    assert res[0] == pytest.approx(res[1]) and res[0][0] == pytest.approx(0.25 * 4 / 3, rel=0.05)


def test_full_load_never_exceeded_and_air_skipped(make_world, add_entity):
    w = make_world(resupply_rate_mult=1.5)
    a = add_entity(w, "A", "blue_spg_155", CAMP, count=2)
    uas = add_entity(w, "U", "blue_uas_g4_male", CAMP)
    add_entity(w, "K", "blue_supply_truck", CAMP, count=4)
    sup = _sys(w)
    _empty(a), _empty(uas)
    _advance(w, sup, 12.0)
    assert _frac(a) == pytest.approx(1.0)
    assert _frac(uas) == 0.0  # aircraft rearm through their sortie turnaround, not here
    assert any(e.type is EventType.RESUPPLIED and e.actor == "A" for e in w.bus.events)


REAR = [10000.0, 12000.0]  # > 7 km from Camp and Port: no supply-point resupply


def _design(with_trucks: bool) -> dict:
    """skeleton_minimal with its howitzer battery moved to a rear firing point out of supply-point
    reach, optionally with a supply-truck group co-located."""
    d = yaml.safe_load((Path(__file__).parents[2] / "data/designs/skeleton_minimal.yaml").read_text())["design"]
    for el in d["elements"]:
        if el["id"] == "ARTY_1":
            el["position"] = {"xy": REAR, "spread_m": 300}
    if with_trucks:
        d["elements"].append({"id": "LOG_FWD", "platform": "blue_supply_truck", "quantity": 4, "mission": "sustain",
                              "position": {"xy": REAR, "spread_m": 200}, "parent": "CP_MAIN_NODE"})
    return d


def test_directional_resupply_assets_near_firing_unit():
    """Same seed: the battery with co-located supply trucks ends with more ammunition on hand and has
    fired at least as many rounds as the one without (which never receives a round)."""
    out = {}
    for flag in (False, True):
        w = build_world(RunSpec(design_id="skeleton_minimal", coa_id="frontal_central", seed=3),
                        design=_design(flag), providers=["sim.fidelity", "sim.domains.logistics"])
        eng = Engine(w)
        eng.run_until(w.t_end)
        r = eng.finish()
        a = w.entities["ARTY_1"]
        fired = sum(e.data["shots"] for e in r.events if e.type is EventType.ENGAGED and e.actor == "ARTY_1")
        on_hand = sum(ws.ammo * a.health.count for ws in a.weapons if ws.spec.ammo > 0)
        out[flag] = (fired, on_hand, r.metrics.extra["logistics.blue_rounds_resupplied"])
    assert out[True][2] > 0.0
    assert out[True][1] > out[False][1]
    assert out[True][0] >= out[False][0] > 0
