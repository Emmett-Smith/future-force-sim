"""Geran-2 / Shahed-136 swarm excursion (D-052): waves, bookkeeping, and off by default."""

from __future__ import annotations

import pytest

from sim.core.contracts import RunSpec
from sim.core.engine import Engine, build_world
from sim.domains.air.swarm import load_targets, radar_horizon_m, split_wave


def _run(variant: str, hours: float, design: str = "autonomy_max", **ov):
    w = build_world(RunSpec(design_id=design, coa_id="official_standard", variant=variant, seed=1000,
                            scenario_id="oland_official", fidelity="aggregate", param_overrides=ov))
    eng = Engine(w)
    eng.run_until(hours * 3600.0)
    return w


def test_off_by_default():
    w = _run("baseline", 0.1)
    assert not any(s.name == "air.swarm" for s in w.systems)
    assert "air.swarm_reserved" not in w.blackboard
    assert not any(k.startswith("owa.") for k in w.metrics.extra)


def test_split_wave_keeps_every_drone():
    for n in range(1, 31):
        assert sum(split_wave(n, [0.5, 0.2, 0.2, 0.1])) == n
    assert split_wave(20, [0.5, 0.2, 0.2, 0.1]) == [10, 4, 4, 2]


def test_radar_horizon_grows_with_height():
    assert radar_horizon_m(100.0, 1.0) == pytest.approx(52_850, rel=0.01)
    assert radar_horizon_m(60.0, 0.5) < radar_horizon_m(100.0, 0.5) < radar_horizon_m(1000.0, 0.5)


def test_waves_account_for_every_drone_and_dollar():
    w = _run("geran_surge", 6.0)
    x = {k[4:]: v for k, v in w.metrics.extra.items() if k.startswith("owa.")}
    assert x["waves"] == 4 and x["launched"] == 100  # 30 + 30 + 30 + 10
    assert x["intercepted"] + x["leakers"] == 100
    assert x["hits"] <= x["leakers"]
    assert x["hits"] == sum(v for k, v in x.items() if k.startswith("hits_"))
    assert x["shots"] == sum(v for k, v in x.items() if k.startswith("shots_"))
    assert x["intercepted"] == sum(v for k, v in x.items() if k.startswith("kills_"))
    assert x["red_cost_usd"] == pytest.approx(100 * w.params.owa_unit_cost_usd)
    assert x["interceptor_cost_usd"] > x["red_cost_usd"]


def test_no_air_defence_means_no_intercepts():
    w = _run("geran_swarm", 3.5, pk_mult=0.0)
    assert w.metrics.extra["owa.launched"] == 25
    assert w.metrics.extra["owa.leakers"] == 25


def test_targets_resolve_for_the_official_scenario():
    w = build_world(RunSpec(design_id="autonomy_max", coa_id="official_standard", variant="baseline", seed=1,
                            scenario_id="oland_official", fidelity="aggregate"))
    t = load_targets(w.scenario)
    assert {s["id"] for s in t} == {"port", "fuel", "power", "comms"}
    assert sum(s["weight"] for s in t) == pytest.approx(1.0)


def test_costly_missiles_wait_when_told_to():
    asis, held = _run("geran_swarm", 4.0), _run("geran_swarm", 4.0, owa_costly_hold_km=5.0)
    assert held.metrics.extra["owa.shots_sam"] < asis.metrics.extra["owa.shots_sam"]
    assert held.metrics.extra["owa.interceptor_cost_usd"] < asis.metrics.extra["owa.interceptor_cost_usd"]


def test_low_cost_interceptor_launcher_is_optional():
    from pathlib import Path

    from sim.core.catalog import get_catalog
    from sim.core.contracts import WeaponKind

    p = get_catalog()["blue_cuas_interceptor_drone"]
    w = next(w for w in p.weapons if w.kind is WeaponKind.C_UAS_KINETIC)
    assert w.cost_per_shot_usd == 15000
    designs = Path(__file__).resolve().parents[2] / "data" / "designs"
    users = {f.stem for f in designs.rglob("*.yaml") if "blue_cuas_interceptor_drone" in f.read_text()}
    assert users == {"layered_v1"}  # the published final design; the earlier ones still have none
    from sim.analytics.optimizer import build_menu

    assert all(m["platform"] != p.id for m in build_menu(get_catalog(), 1.5e9))
