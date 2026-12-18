"""Cyber attacks on C2 nodes, catalog validity, determinism."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from sim.core.contracts import Category, EffectKind, EventType, Mission, MissionKind, Side
from sim.core.schemas import CatalogFile, numeric_leaves
from sim.domains.cyber_ew import CyberSystem, provide_systems
from sim.domains.cyber_ew.cyber import MODES, cyber_defense, draw_mode

ROOT = Path(__file__).resolve().parents[2]


def _world(h, n_def=0, seed=1, nodes=6, blue_off=False, **params):
    w = h.World(seed=seed, coa=h.coa(cyber_intensity=1.0), **params)
    w.add(h.entity("rcy", Side.RED, h.platform("red_cyber_team", Category.CYBER),
                   mission=Mission(MissionKind.EW_SUPPORT, params={"cyber_intensity": 1.0})))
    for i in range(nodes):
        w.add(h.entity(f"cp{i}", Side.BLUE, h.platform("blue_cp", Category.C2)))
    if n_def:
        w.add(h.entity("dct", Side.BLUE, h.platform("blue_cyber_team", Category.CYBER, tags=("cyber_defense",)),
                       count=n_def))
    if blue_off:
        w.add(h.entity("bof", Side.BLUE, h.platform("off", Category.CYBER, tags=("offensive_cyber",))))
        w.add(h.entity("rhq", Side.RED, h.platform("red_hq", Category.C2)))
    return w


def test_defense_formula_and_cap(h):
    assert cyber_defense(_world(h, 0), Side.BLUE) == 0.0
    assert cyber_defense(_world(h, 1), Side.BLUE) == pytest.approx(0.3)
    assert cyber_defense(_world(h, 2), Side.BLUE) == pytest.approx(0.51)
    assert cyber_defense(_world(h, 10), Side.BLUE) == pytest.approx(0.8)


def test_success_rate_decreases_with_defense_teams(h):
    rates = []
    for n_def in (0, 1, 2, 4):
        att = succ = 0
        for seed in (1, 2, 3):
            w = _world(h, n_def, seed=seed, cyber_attempt_rate_per_h=20.0)
            w.run([CyberSystem()], n=300)
            st = w.blackboard["cyber_ew.stats"]
            att += st["cyber_attempts"]["red"]
            succ += st["cyber_successes"]["red"]
        assert att > 1000
        rates.append(succ / att)
        expected = 0.25 * (1 - min(0.8, 1 - 0.7**n_def))
        assert rates[-1] == pytest.approx(expected, abs=0.035)
    assert rates == sorted(rates, reverse=True) and rates[0] > rates[-1]


def test_effects_modes_durations_and_expiry(h):
    w = _world(h, 0, cyber_attempt_rate_per_h=20.0)
    sys = CyberSystem()
    w.run([sys], n=30)
    zones = w.effects.zones(EffectKind.CYBER_C2)
    assert zones
    for z in zones:
        assert z.data["mode"] in {"delay", "degrade", "deny"} and z.affects is Side.BLUE
        assert 1800 <= z.t_end - z.t_start <= 7200
        assert w.blackboard["cyber_ew.c2_effects"][z.data["node"]] == z.data["mode"]
    assert any(ev.type is EventType.NOTE and "mode" in ev.data for ev in w.bus.events)
    w.entities["rcy"].health.count = 0  # attacker gone -> effects expire, none new
    w.run([sys], n=130)
    assert not w.effects.zones(EffectKind.CYBER_C2)
    s = [ev for ev in w.bus.events if ev.type is EventType.EFFECT_STARTED]
    e = [ev for ev in w.bus.events if ev.type is EventType.EFFECT_ENDED]
    assert len(s) == len(e)


def test_mode_mix():
    n = 10000
    counts = {m: 0 for m, _ in MODES}
    for k in range(n):
        counts[draw_mode((k + 0.5) / n)] += 1
    for m, p in MODES:
        assert counts[m] / n == pytest.approx(p, abs=1e-3)


def test_blue_offensive_cyber_degrades_red_c2(h):
    w = _world(h, 0, nodes=0, blue_off=True, cyber_attempt_rate_per_h=50.0)
    sys, seen = CyberSystem(), []
    for _ in range(60):
        w.run([sys])
        seen.append(w.blackboard["cyber_ew.red_c2_degraded"])
    assert min(seen) < 1.0 and set(seen) <= {1.0, 0.8, 0.6, 0.3}
    assert w.blackboard["cyber_ew.stats"]["cyber_attempts"]["blue"] > 0
    w2 = _world(h, 0, nodes=0, cyber_attempt_rate_per_h=50.0)  # no offensive team -> no Blue attacks
    w2.add(h.entity("rhq", Side.RED, h.platform("red_hq", Category.C2)))
    w2.run([CyberSystem()], n=60)
    assert w2.blackboard["cyber_ew.stats"]["cyber_attempts"]["blue"] == 0


def test_determinism_same_seed_same_log(h):
    def run(seed):
        w = _world(h, 1, seed=seed, cyber_attempt_rate_per_h=5.0)
        w.add(h.red_jammer(x=100))
        systems = provide_systems(w)
        w.run(systems, n=200)
        return w.bus.hexdigest()

    assert run(7) == run(7)
    assert run(7) != run(8)


def test_catalog_validates_with_provenance():
    raw = yaml.safe_load(open(ROOT / "data/platforms/cyber_ew.yaml"))
    cat = CatalogFile.model_validate(raw)
    ids = {p.id for p in cat.platforms}
    assert {"blue_ew_team", "blue_ew_uas_pod", "blue_cyber_team", "blue_esm_sensor"} <= ids
    for p in cat.platforms:
        p.to_runtime()
        for path, _ in numeric_leaves(p):
            prov = p.provenance.lookup(path)
            assert prov is not None and (prov.source or (prov.notional and prov.rationale)), (p.id, path)
