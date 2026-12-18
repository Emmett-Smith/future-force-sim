"""Contract smoke tests: shared schemas load and validate the scenario/variant/COA files."""

from sim.core.contracts import CYCLE2_WEIGHTS, Event, EventType, RunSpec, Side, event_log_hash
from sim.core.schemas import ModelParams, load_coas, load_red_oob, load_scenario, load_variants, make_params


def test_cycle2_weights_exact():
    assert CYCLE2_WEIGHTS == {
        "mission_accomplishment": 0.50,
        "human_risk_survivability": 0.15,
        "resource_efficiency": 0.10,
        "speed_responsiveness": 0.10,
        "resilience": 0.10,
        "force_efficiency_scalability": 0.05,
    }
    assert abs(sum(CYCLE2_WEIGHTS.values()) - 1.0) < 1e-12


def test_scenario_loads():
    s = load_scenario()
    assert s.camp_objective in {o.id for o in s.objectives}
    assert abs(sum(o.weight for o in s.objectives) - 1.0) < 1e-9
    assert s.standard_coa in load_coas(s)
    assert len(load_red_oob(s).units) > 0


def test_variants_and_params():
    v = load_variants()
    assert {"baseline", "attrition_heavy", "sensor_dominant", "ew_contested", "conservative_autonomy"} <= set(v)
    for var in v.values():
        make_params(var)
    rows = ModelParams.assumption_table()
    ids = [r["assumption"] for r in rows]
    assert len(ids) == len(set(ids)), "assumption ids must be unique"
    for r in rows:
        lo, hi = r["bounds"]
        assert lo <= r["default"] <= hi, r["param"]


def test_event_canonical_json_stable():
    e = Event(t=1.23456, type=EventType.DETECTED, side=Side.BLUE, actor="a", target="b",
              data={"x": 1.00001, "y": 2, "sensor": "eo_ir", "quality": 0.5}, seq=1)
    assert '"x":1.0' in e.to_json() and '"t":1.235' in e.to_json()
    h1 = event_log_hash([e])
    h2 = event_log_hash([e])
    assert h1 == h2


def test_runspec_key_stable():
    a = RunSpec(design_id="d", coa_id="c", seed=3)
    b = RunSpec(design_id="d", coa_id="c", seed=3, record_frames=True)
    assert a.key() == b.key()
    assert a.key() != RunSpec(design_id="d", coa_id="c", seed=4).key()
