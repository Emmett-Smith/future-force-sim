"""Fidelity resolver tests: detection math, Pk_eff, attrition expectations, ensemble params."""

import math

import numpy as np
import pytest

from sim.core.builder import make_entity
from sim.core.catalog import platform_runtime
from sim.core.contracts import AutonomyLevel, EntityStatus, Fidelity, LostLinkBehavior, RunSpec, Side, Track
from sim.core.engine import build_world
from sim.fidelity import aggregate, entity, resolver_for
from sim.fidelity.ensemble import params_for


def world(fid=Fidelity.AGGREGATE, **params):
    w = build_world(RunSpec(design_id="skeleton_minimal", coa_id="frontal_central", seed=11, fidelity=fid,
                            param_overrides=params), providers=[])
    w.entities.clear()
    w.units.clear()
    w.invalidate()
    return w


def add(w, pid, side, xy, count=1, eid=None):
    rt = platform_runtime(w.catalog[pid])
    eid = eid or f"{pid}-{len(w.entities)}"
    e = make_entity(w, eid=eid, name=pid, side=side, rt=rt, unit_id=eid, xy=xy, count=count,
                    level=AutonomyLevel.HUMAN_DIRECTED, lost_link=LostLinkBehavior.HOLD, mission=None,
                    status=EntityStatus.ACTIVE, core_state={"spread_m": 400, "unit_initial": count})
    w.add_entity(e)
    return e


def test_resolver_selection():
    assert resolver_for(Fidelity.AGGREGATE) is aggregate and resolver_for(Fidelity.ENTITY) is entity


def test_detection_decreases_with_range_and_matches_matrix():
    w = world(concealment_mult=0.0)  # uniform concealment along the line
    obs = add(w, "blue_ifv", Side.BLUE, (20000, 18000), count=1)
    spec = obs.platform.sensors[0]
    ps = []
    for d in (200, 1000, 2000, 3000, 3900, 6000):
        tg = add(w, "red_ifv", Side.RED, (20000 + d, 18000))
        ps.append(aggregate.detect_probability(w, obs, spec, tg, 60.0))
    assert all(a >= b for a, b in zip(ps, ps[1:])) and ps[0] > 0.5 and ps[-1] == 0.0


def test_detection_modifiers_directional():
    w = world()
    obs = add(w, "blue_ifv", Side.BLUE, (20000, 18000))
    tg = add(w, "red_ifv", Side.RED, (22500, 18000))
    spec = obs.platform.sensors[0]
    base = aggregate.detect_probability(w, obs, spec, tg, 60.0)
    tg.mobility.moving = True
    assert aggregate.detect_probability(w, obs, spec, tg, 60.0) > base
    tg.mobility.moving = False
    w.env.visibility_km = 1.0
    w.env.is_night = True
    assert aggregate.detect_probability(w, obs, spec, tg, 60.0) < base
    # larger observing unit sees more
    w.env.visibility_km, w.env.is_night = 10.0, False
    obs.health.count = 9
    assert aggregate.detect_probability(w, obs, spec, tg, 60.0) > base


def test_air_radar_ignores_low_and_ground_targets():
    w = world()
    ad = add(w, "red_shorad", Side.RED, (30000, 18000))
    radar = next(s for s in ad.platform.sensors if s.kind.value == "air_radar")
    uas = add(w, "blue_uas_g2_isr", Side.BLUE, (32000, 18000))
    ifv = add(w, "blue_ifv", Side.BLUE, (31000, 18000))
    assert aggregate.detect_probability(w, ad, radar, uas, 60.0) > 0.5
    assert aggregate.detect_probability(w, ad, radar, ifv, 60.0) == 0.0
    uas.pos.z = 5.0
    assert aggregate.detect_probability(w, ad, radar, uas, 60.0) == 0.0


def test_pk_eff_stale_prepared_and_suppression():
    w = world()
    sh = add(w, "blue_ifv", Side.BLUE, (20000, 18000))
    tg = add(w, "red_ifv", Side.RED, (21000, 18000))
    atgm = sh.platform.weapons[1]
    cover = w.terrain.cover_pk_at(tg.pos.x, tg.pos.y)
    stale = aggregate.pk_eff(w, sh, atgm, tg)
    assert stale == pytest.approx(0.65 * cover * w.params.unobserved_fire_mult)
    w.tracks[Side.BLUE][tg.id] = Track(tg.id, Side.BLUE, tg.pos.x, tg.pos.y, 0.0, 0.0, 1.0, sh.id)
    cur = aggregate.pk_eff(w, sh, atgm, tg)
    assert cur == pytest.approx(0.65 * cover)
    tg.posture_prepared = 1.0
    w.modifiers.new_tick()
    assert aggregate.pk_eff(w, sh, atgm, tg) == pytest.approx(cur * w.params.prepared_defense_mult)
    sh.health.suppression = 1.0
    w.modifiers.new_tick()
    assert aggregate.pk_eff(w, sh, atgm, tg) == pytest.approx(cur * w.params.prepared_defense_mult * 0.5)


def test_aggregate_aimed_fire_expectation():
    w = world()
    sh = add(w, "blue_ifv", Side.BLUE, (20000, 18000), count=10)
    tg = add(w, "red_ifv", Side.RED, (21000, 18000), count=10)
    w.tracks[Side.BLUE][tg.id] = Track(tg.id, Side.BLUE, tg.pos.x, tg.pos.y, 0.0, 0.0, 1.0, sh.id)
    atgm = sh.platform.weapons[1]
    pk = aggregate.pk_eff(w, sh, atgm, tg)
    kills = [aggregate.resolve_fire(w, sh, atgm, tg, 5) for _ in range(4000)]
    expect = 10 * (1 - math.exp(-5 * pk / 10))
    assert np.mean(kills) == pytest.approx(expect, rel=0.05)
    assert max(kills) <= 10


def test_area_fire_expectation_matches_between_fidelities():
    wa, we = world(), world(Fidelity.ENTITY)
    out = {}
    for w, mod in ((wa, aggregate), (we, entity)):
        sh = add(w, "blue_spg_155", Side.BLUE, (10000, 18000))
        n = 10 if mod is aggregate else 1
        tg = add(w, "red_ifv", Side.RED, (20000, 18000), count=n)
        tg.state["core"]["unit_initial"] = 10
        w.tracks[Side.BLUE][tg.id] = Track(tg.id, Side.BLUE, tg.pos.x, tg.pos.y, 0.0, 0.0, 1.0, sh.id)
        how = sh.platform.weapons[0]
        rounds = 6 if mod is aggregate else 1  # same rounds per target platform... per unit footprint
        out[mod.__name__] = np.mean([mod.resolve_area_fire(w, sh, how, tg, rounds) for _ in range(6000)])
    # aggregate: 6 rounds on a 10-platform unit; entity: 1 round on one of its platforms (~6/10 per platform)
    per_round_agg = out["sim.fidelity.aggregate"] / 6
    per_round_ent = out["sim.fidelity.entity"]
    assert per_round_ent == pytest.approx(per_round_agg, rel=0.25)


def test_entity_fire_needs_line_of_sight():
    w = world(Fidelity.ENTITY)
    sh = add(w, "blue_ifv", Side.BLUE, (20000, 18000))
    tg = add(w, "red_ifv", Side.RED, (21000, 18000))
    w._los = type("Blocked", (), {"visible_pos": staticmethod(lambda a, b, m=2.0: False)})()
    assert all(entity.resolve_fire(w, sh, sh.platform.weapons[1], tg, 10) == 0 for _ in range(50))
    assert entity.detect_probability(w, sh, sh.platform.sensors[0], tg, 10.0) == 0.0


def test_params_for_variants():
    p = params_for(RunSpec(design_id="d", coa_id="c", variant="sensor_dominant", param_overrides={"pk_mult": 1.2}))
    assert p.pd_mult == 1.3 and p.pk_mult == 1.2
    with pytest.raises(KeyError):
        params_for(RunSpec(design_id="d", coa_id="c", param_overrides={"bogus": 1}))
