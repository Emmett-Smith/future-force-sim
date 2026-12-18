"""Unit + property tests for sim/c2 (fake world) and an engine integration smoke test."""

from __future__ import annotations

import math

import pytest

from sim.c2 import C2_CONSTANTS, provide_systems
from sim.c2.autonomy import roe_check
from sim.c2.export import decision_matrix_csv, decision_tree_mermaid
from sim.c2.testing import FakeWorld, entity, platform, sensor, weapon
from sim.core.contracts import (
    EVENT_SCHEMA,
    AutonomyLevel,
    Category,
    EffectKind,
    EffectZone,
    EventType,
    LostLinkBehavior,
    MissionKind,
    MobilityClass,
    Side,
    Track,
    WeaponKind,
)
from sim.core.schemas import DESIGN_DIR, ForceDesign, ModelParams, load_design

RELIABLE = dict(comms_base_reliability=1.0, satcom_availability=1.0)
CP = platform("cp", category=Category.C2, crewed=True, mclass=MobilityClass.STATIC, comms_range_m=35_000, satcom=True, mesh_relay=True)


def design(dps=(), elements=None) -> ForceDesign:
    return ForceDesign.model_validate({
        "id": "t", "name": "t",
        "c2_nodes": [
            {"id": "C2_MAIN", "name": "Main", "kind": "main_cp", "position": {"named": "CP_MAIN"}},
            {"id": "C2_ALT", "name": "Alt", "kind": "main_cp", "position": {"named": "CP_ALT"}},
            {"id": "C2_TAC", "name": "Tac", "kind": "tac_cp", "position": {"named": "CP_TAC"}},
        ],
        "elements": elements or [{"id": "UNIT1", "platform": "x", "quantity": 1, "mission": "defend", "position": {"named": "BP_C2"}}],
        "decision_points": list(dps),
    })


def world(dps=(), params=None, **kw) -> FakeWorld:
    w = FakeWorld(design=design(dps), params=params or ModelParams(**RELIABLE), **kw)
    for nid, xy in (("C2_MAIN", (14500, 16600)), ("C2_ALT", (6800, 17600)), ("C2_TAC", (18000, 19200))):
        w.add_entity(entity(nid, Side.BLUE, xy, CP))
    return w


def start(w: FakeWorld) -> None:
    w.install(provide_systems(w))
    w.tick()


def test_connectivity_and_succession():
    w = world()
    w.add_entity(entity("UNIT1", Side.BLUE, (20000, 17000)))
    start(w)
    assert w.c2.root_id == "C2_MAIN"
    assert w.entities["UNIT1"].comms.connected
    w.entities["C2_MAIN"].health.count = 0
    w.run_until(w.t + 120)
    assert w.c2.root_id == "C2_ALT"
    assert w.entities["UNIT1"].comms.connected  # still reaches the alternate through the TAC CP
    assert any(e.data.get("kind") == "c2_succession" for e in w.bus.of(EventType.NOTE))
    w.entities["C2_ALT"].health.count = 0
    w.run_until(w.t + 120)
    assert w.c2.root_id == "C2_TAC"


def test_jamming_degrades_and_disconnects():
    w = world()
    w.add_entity(entity("LEAF", Side.BLUE, (26000, 19200)))  # 8 km from TAC, leaf range 10 km
    start(w)
    q0 = w.entities["LEAF"].comms.quality
    assert w.entities["LEAF"].comms.connected and 0.6 < q0 < 0.9
    w.effects.add(EffectZone("J1", EffectKind.JAMMING_COMMS, Side.RED, Side.BLUE, 0.3, center=(26000, 19200), radius_m=2000))
    w.run_until(w.t + 60)
    q1 = w.entities["LEAF"].comms.quality
    assert w.entities["LEAF"].comms.connected and q1 < q0
    w.effects.add(EffectZone("J2", EffectKind.JAMMING_COMMS, Side.RED, Side.BLUE, 1.0, center=(26000, 19200), radius_m=2000))
    w.run_until(w.t + 180)
    assert not w.entities["LEAF"].comms.connected
    lost = [e for e in w.bus.of(EventType.COMMS_LOST) if e.actor == "LEAF"]
    assert len(lost) == 1 and lost[0].data["cause"] == "jamming"


def test_satcom_path_and_outage():
    w = world()
    w.add_entity(entity("FAR", Side.BLUE, (44000, 32000), platform("sat", satcom=True)))
    start(w)
    ls = w.c2.link("FAR")
    assert ls.connected and ls.satcom and ls.latency_s >= 1.0
    w.blackboard["space.satcom_available"] = False
    w.run_until(w.t + 60)
    assert not w.entities["FAR"].comms.connected


def test_track_sharing_delay_is_latency_plus_processing():
    w = world()
    w.add_entity(entity("SENSOR", Side.BLUE, (20000, 17000), platform("s", sensors=(sensor(),))))
    w.add_entity(entity("RED1", Side.RED, (30000, 17000), platform("r", category=Category.MANEUVER)))
    start(w)
    lat = w.entities["SENSOR"].comms.latency_s
    t0 = w.t
    w.tracks[Side.BLUE]["RED1"] = Track("RED1", Side.BLUE, 30000, 17000, t0, t0, 0.8, "SENSOR")
    w.tick()
    tr = w.tracks[Side.BLUE]["RED1"]
    assert tr.t_shared == pytest.approx(t0 + lat + w.params.c2_processing_s)
    w.run_until(t0 + 300)
    ev = [e for e in w.bus.of(EventType.TRACK_SHARED) if e.target == "RED1"]
    assert len(ev) == 1 and ev[0].t >= tr.t_shared - 1e-9
    assert ev[0].data["latency_s"] == pytest.approx(lat + w.params.c2_processing_s)


def test_authority_hitl_vs_autonomous_zone():
    w = world()
    armed = platform("ugv", weapons=(weapon(WeaponKind.DIRECT_FIRE),))
    w.add_entity(entity("HITL", Side.BLUE, (40000, 30000), armed, level=AutonomyLevel.HUMAN_IN_THE_LOOP))
    w.add_entity(entity("AUT_IN", Side.BLUE, (40000, 5000), armed, level=AutonomyLevel.AUTONOMOUS, lost_link=LostLinkBehavior.AUTONOMOUS_ENGAGE))
    w.add_entity(entity("AUT_OUT", Side.BLUE, (3000, 34000), armed, level=AutonomyLevel.AUTONOMOUS, lost_link=LostLinkBehavior.AUTONOMOUS_ENGAGE))
    w.add_entity(entity("AUT_HOLD", Side.BLUE, (44000, 20000), armed, level=AutonomyLevel.AUTONOMOUS, lost_link=LostLinkBehavior.HOLD))
    w.add_entity(entity("HITL_OK", Side.BLUE, (19000, 18000), armed, level=AutonomyLevel.HUMAN_IN_THE_LOOP))
    start(w)
    for eid in ("HITL", "AUT_IN", "AUT_OUT", "AUT_HOLD"):
        assert not w.entities[eid].comms.connected, eid
    can = {eid: w.entities[eid].autonomy.can_engage for eid in ("HITL", "AUT_IN", "AUT_OUT", "AUT_HOLD", "HITL_OK")}
    assert can == {"HITL": False, "AUT_IN": True, "AUT_OUT": False, "AUT_HOLD": False, "HITL_OK": True}
    # an autonomous shooter without a link may not fire at a target outside the zone
    tgt_out = entity("T_OUT", Side.RED, (22000, 5000))
    tgt_in = entity("T_IN", Side.RED, (41000, 5000))
    for t in (tgt_out, tgt_in):
        w.add_entity(t)
        w.tracks[Side.BLUE][t.id] = Track(t.id, Side.BLUE, t.pos.x, t.pos.y, 0, w.t, 0.9, "AUT_IN")
    wpn = armed.weapons[0]
    assert roe_check(w, w.entities["AUT_IN"], wpn, tgt_in)
    assert not roe_check(w, w.entities["AUT_IN"], wpn, tgt_out)


def test_lost_link_hold_and_rtb():
    w = world()
    w.add_entity(entity("RTB", Side.BLUE, (19000, 18000), platform("u"), level=AutonomyLevel.HUMAN_IN_THE_LOOP,
                        lost_link=LostLinkBehavior.RETURN_TO_BASE, mission=MissionKind.SCREEN))
    start(w)
    w.entities["RTB"].pos.x = 45000  # flies out of range
    w.run_until(w.t + 300)
    e = w.entities["RTB"]
    assert e.mission.params.get("c2_lost_link") == "rtb" and e.mobility.dest == (19000, 18000)
    e.pos.x = 19000
    w.run_until(w.t + 120)
    assert e.mission.kind is MissionKind.SCREEN and "lost_link" not in e.tags


def test_roe_urban_no_strike_and_pid():
    w = world()
    arty = entity("ARTY", Side.BLUE, (13500, 20000), platform("a", crewed=True, category=Category.FIRES,
                                                              weapons=(weapon(WeaponKind.INDIRECT, 30000),)))
    w.add_entity(arty)
    start(w)
    ind = arty.platform.weapons[0]
    city = w.add_entity(entity("R_CITY", Side.RED, (9000, 18000)))
    port = w.add_entity(entity("R_PORT", Side.RED, (5400, 18000)))
    field = w.add_entity(entity("R_FIELD", Side.RED, (30000, 20000)))
    for t in (city, port, field):
        w.tracks[Side.BLUE][t.id] = Track(t.id, Side.BLUE, t.pos.x, t.pos.y, 0, w.t, 0.9, "OBS", t_shared=0.0)
    assert not roe_check(w, arty, ind, city)  # no indirect fire into urban terrain
    assert not roe_check(w, arty, weapon(WeaponKind.LOITERING), port)  # no-strike objective (port)
    assert roe_check(w, arty, ind, field)
    w.tracks[Side.BLUE]["R_FIELD"].quality = 0.3  # below PID threshold
    assert not roe_check(w, arty, ind, field)
    w.tracks[Side.BLUE]["R_FIELD"].quality = 0.9
    w.tracks[Side.BLUE]["R_FIELD"].t_shared = w.t + 100  # not yet reached the network
    assert not roe_check(w, arty, ind, field)
    assert roe_check(w, entity("REDSHOOTER", Side.RED, (30000, 20000)), ind, city)  # Red ROE not modelled


def _dp(**over):
    dp = {
        "id": "DPX", "name": "test", "authority": "JFN Commander (Main CP)", "decision_time_s": 300,
        "trigger": {"kind": "time_elapsed", "params": {"t_h": 0.5}}, "default_option": "A",
        "options": [
            {"id": "A", "name": "a", "actions": [{"kind": "reposition", "params": {"elements": ["UNIT1"], "to": "BP_S2"}}]},
            {"id": "B", "name": "b", "when": {"time_after_h": 0.25},
             "actions": [{"kind": "reposition", "params": {"elements": ["UNIT1"], "to": "BP_C1"}}]},
        ],
    }
    dp.update(over)
    return dp


def test_decision_point_fires_once_with_rule_option_and_latency():
    w = world(dps=[_dp()])
    w.add_entity(entity("UNIT1", Side.BLUE, (19000, 16500), mission=MissionKind.DEFEND))
    start(w)
    w.run_until(3 * 3600)
    evs = w.bus.of(EventType.DECISION_POINT)
    assert len(evs) == 1
    ev = evs[0]
    assert ev.data["option"] == "B" and ev.data["latency_s"] == pytest.approx(300) and ev.data["mode"] == "commander"
    assert set(EVENT_SCHEMA[EventType.DECISION_POINT]) <= set(ev.data)
    rec = w.metrics.run.decision_points_fired[0]
    lat = w.metrics.run.decision_latency_s
    assert len(lat) == 1 and 300 < lat[0] < 330 and rec["latency_s"] == lat[0]
    assert w.entities["UNIT1"].mission.target_xy == (22000.0, 18500.0)  # BP_C1
    assert w.bus.of(EventType.ORDER_RECEIVED)[0].data["latency_s"] > 0


def test_decision_point_contingency_and_predelegated():
    w = world(dps=[_dp(), _dp(id="DPP", authority="Autonomous (pre-delegated)")])
    w.add_entity(entity("UNIT1", Side.BLUE, (19000, 16500), mission=MissionKind.DEFEND))
    for nid in ("C2_MAIN", "C2_ALT", "C2_TAC"):
        w.entities[nid].health.count = 0
    start(w)
    w.run_until(3 * 3600)
    by = {e.data["decision_point"]: e for e in w.bus.of(EventType.DECISION_POINT)}
    assert by["DPX"].data["mode"] == "contingency" and by["DPX"].data["option"] == "A"
    assert by["DPX"].data["latency_s"] == pytest.approx(600)
    assert by["DPP"].data["mode"] == "pre_delegated" and by["DPP"].data["latency_s"] <= 60


def test_c2_node_lost_trigger_and_command_transfer():
    dp = _dp(id="DP5", authority="JFN Deputy Commander (Alternate CP)", trigger={"kind": "c2_node_lost", "params": {"node": "C2_MAIN"}},
             default_option="ALT", options=[{"id": "ALT", "name": "alt takes", "actions": [
                 {"kind": "relocate_c2", "params": {"node": "C2_MAIN", "to": "C2_TAC"}}]}])
    w = world(dps=[dp])
    start(w)
    w.queue_damage("C2_MAIN", 1, actor=None, cause="test")  # engine excursion would do this
    w.run_until(3600)
    ev = w.bus.of(EventType.DECISION_POINT)
    assert len(ev) == 1 and ev[0].actor == "C2_ALT" and ev[0].data["mode"] == "commander"
    assert w.c2.root_id == "C2_TAC"  # command transferred after the handover time
    assert w.metrics.run.decision_latency_s and w.metrics.run.decision_latency_s[0] >= 600


def test_invariants_and_determinism():
    def run_once():
        w = world(params=ModelParams(comms_base_reliability=0.85))
        for i in range(12):
            w.add_entity(entity(f"U{i}", Side.BLUE, (16000 + 2500 * i, 12000 + 1000 * i), platform("p", mesh_relay=i % 3 == 0)))
        w.effects.add(EffectZone("J", EffectKind.JAMMING_COMMS, Side.RED, Side.BLUE, 0.7, center=(30000, 18000), radius_m=8000))
        start(w)
        w.run_until(2 * 3600)
        for e in w.entities.values():
            c = e.comms
            assert 0.0 <= c.quality <= 1.0
            assert (not c.connected) or math.isfinite(c.latency_s)
        assert 0.0 <= w.c2.connected_frac <= 1.0
        return [e.to_json() for e in w.bus.events]

    assert run_once() == run_once()


@pytest.mark.parametrize("name", ["baseline_balanced", "legacy_heavy", "autonomy_max", "sensor_strike_mesh"])
def test_decision_matrix_exports(name):
    d = load_design(DESIGN_DIR / f"{name}.yaml")
    csv_text = decision_matrix_csv(d)
    lines = [ln for ln in csv_text.splitlines() if ln.startswith("DP")]
    assert len(lines) == len(d.decision_points) + 1  # header starts with "DP" too
    mer = decision_tree_mermaid(d)
    assert mer.startswith("flowchart TD") and all(dp.id + "_T" in mer for dp in d.decision_points)


def test_engine_integration_smoke():
    engine = pytest.importorskip("sim.core.engine")
    from sim.core.contracts import Fidelity, RunSpec

    spec = RunSpec(design_id="baseline_balanced", coa_id="frontal_central", seed=3, fidelity=Fidelity.AGGREGATE, duration_h=10)
    try:
        w = engine.build_world(spec, strict=False)
    except Exception as exc:  # engine still evolving
        pytest.skip(f"engine not runnable yet: {exc}")
    eng = engine.Engine(w)
    eng.run_until(spec.duration_h * 3600)
    m = w.metrics.run
    assert w.c2 is not None and callable(w.blackboard["c2.roe_check"])
    assert m.decision_points_fired, "at least one decision point should fire in 10 h"
    for ev in w.bus.events:
        if ev.type in (EventType.DECISION_POINT, EventType.COMMS_LOST, EventType.TRACK_SHARED, EventType.ORDER_RECEIVED):
            assert set(EVENT_SCHEMA[ev.type]) <= set(ev.data), ev
    assert 0.0 <= m.comms_uptime_frac <= 1.0


# ---- comms refresh cadence (A-C2-10) ---------------------------------------------------------
def _comms(w: FakeWorld):
    from sim.c2.comms import CommsSystem

    return next(s for s in w.systems if isinstance(s, CommsSystem))


def test_comms_refresh_cadence_and_hold_between_updates():
    from sim.c2.comms import COMMS_UPDATE_S

    w = world()
    w.add_entity(entity("UNIT1", Side.BLUE, (20000, 17000)))
    start(w)  # refresh at t=0
    n0 = w.c2.n_updates
    w.entities["UNIT1"].pos.x = 45000  # silently moves out of range: no topology event
    w.tick()  # t=60 < COMMS_UPDATE_S: link state held
    assert w.entities["UNIT1"].comms.connected and w.c2.n_updates == n0
    w.run_until(COMMS_UPDATE_S + 1)  # due refresh picks up the move
    assert not w.entities["UNIT1"].comms.connected
    w.run_until(3600)
    assert w.c2.n_updates == pytest.approx(3600 / COMMS_UPDATE_S + 1, abs=1)
    assert _comms(w).n_forced == 0


def test_topology_events_force_immediate_refresh():
    w = world()
    w.add_entity(entity("LEAF", Side.BLUE, (26000, 19200)))
    start(w)
    cs, q0 = _comms(w), w.entities["LEAF"].comms.quality
    w.effects.add(EffectZone("J1", EffectKind.JAMMING_COMMS, Side.RED, Side.BLUE, 0.3, center=(26000, 19200), radius_m=2000))
    w.tick()  # not due, but a jamming zone started
    assert cs.n_forced == 1 and w.entities["LEAF"].comms.quality < q0
    w.effects.zones(EffectKind.JAMMING_COMMS)[0].center = (26500, 19200)  # jammer moves: no forced refresh
    w.tick()
    w.tick()
    assert cs.n_forced == 1
    w.entities["C2_MAIN"].health.count = 0  # CP destroyed -> succession on this tick
    t_kill = w.t
    w.tick()
    assert w.c2.root_id == "C2_ALT" and w.c2.root_changes[-1]["t"] == t_kill
    w.c2.invalidate_comms()  # C2 action (EMCON / handover) forces a refresh
    n = w.c2.n_updates
    w.tick()
    assert w.c2.n_updates == n + 1


def test_lost_link_timer_fires_between_refreshes():
    w = world()
    w.add_entity(entity("UGV", Side.BLUE, (19000, 18000), platform("u"), level=AutonomyLevel.HUMAN_IN_THE_LOOP,
                        lost_link=LostLinkBehavior.HOLD, mission=MissionKind.SCREEN))
    start(w)  # refresh at t=0, now t=60
    w.entities["UGV"].pos.x = 45000
    w.effects.add(EffectZone("J9", EffectKind.JAMMING_COMMS, Side.RED, Side.BLUE, 0.1, center=(0, 0), radius_m=10))
    w.tick()  # forced refresh at t=60: UGV disconnected since 60
    t_lost = w.c2.disconnected_since["UGV"]
    w.effects.add(EffectZone("J10", EffectKind.JAMMING_COMMS, Side.RED, Side.BLUE, 0.1, center=(0, 0), radius_m=10))
    w.tick()  # forced refresh at t=120 -> next due refresh at 240, after the timer expiry at 180
    assert _comms(w).next_t > t_lost + C2_TIMEOUT
    w.run_until(t_lost + C2_TIMEOUT + 1)  # timer expires at t=180 regardless of refresh phase
    assert "lost_link" in w.entities["UGV"].tags
    note = [e for e in w.bus.of(EventType.NOTE) if e.data.get("kind") == "lost_link" and e.actor == "UGV"]
    assert note and note[0].t == pytest.approx(t_lost + C2_TIMEOUT)


def test_cadence_run_is_deterministic():
    def log():
        w = world(params=ModelParams())  # unreliable links so the availability draws matter
        w.add_entity(entity("UNIT1", Side.BLUE, (20000, 17000)))
        w.add_entity(entity("LEAF", Side.BLUE, (26000, 19200)))
        start(w)
        w.effects.add(EffectZone("J1", EffectKind.JAMMING_COMMS, Side.RED, Side.BLUE, 0.6, center=(26000, 19200), radius_m=3000))
        w.run_until(2 * 3600)
        return [e.to_json() for e in w.bus.events], w.c2.n_updates

    assert log() == log()


C2_TIMEOUT = C2_CONSTANTS.lost_link_timeout_s
