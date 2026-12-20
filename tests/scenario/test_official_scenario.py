"""Official Scenario Package ingestion: provenance coverage, attack-axis geometry, smoke run."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
OFFICIAL = ROOT / "scenario" / "oland_official.yaml"
pytestmark = pytest.mark.skipif(not OFFICIAL.exists(), reason="official scenario not ingested")


def _ingest():
    spec = importlib.util.spec_from_file_location("ingest_scenario", ROOT / "scripts" / "ingest_scenario.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_ingest_check_clean():
    assert _ingest().check("oland_official") == []


def test_every_assumption_listed_in_assumptions_md():
    rows = _ingest().assumptions("oland_official")
    text = (ROOT / "ASSUMPTIONS.md").read_text()
    missing = [k for k, _, _ in rows if f"`{k}`" not in text]
    assert not missing, f"not in ASSUMPTIONS.md (run scripts/ingest_scenario.py assumptions): {missing}"


def test_southward_axis_geometry():
    from sim.core.catalog import get_scenario

    sc = get_scenario("oland_official")
    assert sc.advance_dir() == (0.0, -1.0)
    flet = next(p for p in sc.phase_lines if p.id == "PL_ALPHA").points
    assert sc.penetration_of(30000, 23134) == pytest.approx(0.0)
    assert sc.penetration_of(30000, 13134) == pytest.approx(10000.0)
    assert sc.crossed_phase_line(flet, 30000, 20000)
    assert not sc.crossed_phase_line(flet, 30000, 30000)


def test_notional_axis_unchanged():
    from sim.core.catalog import get_scenario

    sc = get_scenario("oland_notional")
    assert sc.penetration_of(40000.0, 1.0) == float(sc.red_start_line_x) - 40000.0
    pl = sc.phase_lines[0].points
    assert sc.crossed_phase_line(pl, pl[0][0] - 1, 100) and not sc.crossed_phase_line(pl, pl[0][0] + 1, 100)


def test_standard_coa_task_organisation():
    from sim.core.catalog import get_scenario
    from sim.core.schemas import load_coas
    from sim.red.coa import Pool, plan_allocation

    sc = get_scenario("oland_official")
    coa = load_coas(sc)["official_standard"]
    pools = [Pool(u, "armor" if "TK" in u or "PLOW" in u else "maneuver", (0.0, 0.0), ((u, n),))
             for u, n in [("R_ME_IFV", 11), ("R_ME_TK", 1), ("R_ME_PLOW", 1), ("R_SE1_IFV", 11), ("R_SE1_TK", 1),
                          ("R_SE1_PLOW", 1), ("R_SE2_IFV", 11), ("R_SE2_TK", 5), ("R_SE2_PLOW", 2)]]
    plan = plan_allocation(coa, pools, {})
    by_group = {}
    for p in plan.pulls:
        by_group.setdefault(p.group, set()).add(p.unit_id)
    assert by_group["AA_SOUTH"] == {"R_ME_IFV", "R_ME_TK", "R_ME_PLOW"}
    assert by_group["AA_NORTH"] == {"R_SE1_IFV", "R_SE1_TK", "R_SE1_PLOW"}
    assert by_group["reserve"] == {"R_SE2_IFV", "R_SE2_TK", "R_SE2_PLOW"}


def test_official_smoke_run():
    from sim.core import engine
    from sim.core.contracts import RunSpec

    res = engine.run(RunSpec(design_id="hybrid_resilient", coa_id="official_standard", seed=1,
                             scenario_id="oland_official", keep_events=False, duration_h=12))
    m = res.metrics
    assert set(m.objective_final) == {"OBJ_CAMP", "OBJ_PORT", "OBJ_AIRPORT", "OBJ_CROSSINGS", "OBJ_POWER"}
    assert 0.0 <= m.red_penetration_frac <= 1.0


def test_scenario_switch(monkeypatch):
    from sim.core.scenario_select import default_scenario_id

    monkeypatch.delenv("FF_SCENARIO", raising=False)
    assert default_scenario_id() == "oland_notional"
    monkeypatch.setenv("FF_SCENARIO", "official")
    assert default_scenario_id() == "oland_official"
