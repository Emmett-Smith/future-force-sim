"""Sample designs: schema-valid, canonical platform ids, within budget/personnel caps (assumed costs
until the catalogs land; real catalog costs once every referenced platform exists)."""

from __future__ import annotations

import pytest

from sim.core.schemas import DESIGN_DIR, load_catalog, load_design, load_scenario

SAMPLES = ["baseline_balanced", "legacy_heavy", "autonomy_max", "sensor_strike_mesh"]

# Notional design-time cost/personnel assumptions (USD per platform, crew counted if crewed),
# mirrored in each design's description. Replaced by catalog values once available.
ASSUMED: dict[str, tuple[float, int]] = {
    "blue_ifv": (4.5e6, 9), "blue_mbt": (10e6, 4), "blue_inf_squad": (0.5e6, 9), "blue_atgm_team": (0.4e6, 3),
    "blue_spg_155": (8e6, 5), "blue_rocket_launcher": (6e6, 3), "blue_mortar_120": (1.5e6, 4),
    "blue_engineer_squad": (1e6, 9), "blue_obstacle_system": (2e6, 2), "blue_ugv_isr_small": (0.15e6, 0),
    "blue_ugv_armed_medium": (1.5e6, 0), "blue_uas_g1_quad": (0.02e6, 0), "blue_uas_g2_isr": (0.25e6, 0),
    "blue_uas_g3_isr": (2e6, 0), "blue_uas_g4_male": (20e6, 0), "blue_lm_small": (0.07e6, 0),
    "blue_lm_large": (0.15e6, 0), "blue_attack_helo": (35e6, 2), "blue_cuas_kinetic": (3e6, 3),
    "blue_cuas_rf": (0.5e6, 2), "blue_shorad": (12e6, 4), "blue_mrad": (25e6, 4), "blue_uas_swarm": (1.5e6, 0),
    "blue_usv_patrol": (2e6, 0), "blue_usv_attack": (0.6e6, 0), "blue_uuv_mcm": (3e6, 0),
    "blue_patrol_boat": (10e6, 6), "blue_coastal_asm": (12e6, 3), "blue_harbor_sensor": (1e6, 0),
    "blue_space_isr_service": (15e6, 0), "blue_pleo_satcom": (0.05e6, 0), "blue_alt_pnt": (2e6, 0),
    "blue_ew_team": (6e6, 4), "blue_ew_uas_pod": (3.5e6, 0), "blue_cyber_team": (3e6, 10),
    "blue_cyber_effects_team": (2.5e6, 6), "blue_esm_sensor": (0.4e6, 0),
    "blue_cp_main": (30e6, 40), "blue_cp_tac": (9e6, 12), "blue_relay_node": (0.4e6, 0),
    "blue_relay_aerostat": (6e6, 0), "blue_supply_truck": (0.3e6, 2), "blue_ugv_resupply": (0.5e6, 0),
    "blue_charging_station": (0.4e6, 0),
}


def _items(design):
    for e in design.elements:
        yield e.platform, e.quantity
    for n in design.c2_nodes:
        if n.platform:
            yield n.platform, 1


def totals(design, catalog=None) -> tuple[float, int]:
    cost, pers = 0.0, 0
    for pid, q in _items(design):
        if catalog and pid in catalog:
            p = catalog[pid]
            cost += p.unit_cost_usd * q
            pers += (p.crew + p.dismounts) * q if p.crewed else 0
        else:
            c, n = ASSUMED[pid]
            cost += c * q
            pers += n * q
    return cost, pers


@pytest.fixture(scope="module")
def scenario():
    return load_scenario()


@pytest.mark.parametrize("name", SAMPLES)
def test_design_schema_and_refs(name, scenario):
    d = load_design(DESIGN_DIR / f"{name}.yaml")
    assert d.id == name
    assert 4 <= len(d.decision_points) <= 6
    assert d.concept and d.description
    kinds = [n.kind for n in d.c2_nodes]
    assert kinds.count("main_cp") >= 2 and "tac_cp" in kinds and "relay" in kinds
    assert any(e.reserve for e in d.elements), "each design needs a reserve"
    for pid, _ in _items(d):
        assert pid in ASSUMED, f"{name}: non-canonical platform id {pid}"
    from sim.c2.validate import validate_design_c2

    errors, _warnings = validate_design_c2(d, scenario)
    assert not errors, errors


@pytest.mark.parametrize("name", SAMPLES)
def test_design_budget_assumed(name, scenario):
    d = load_design(DESIGN_DIR / f"{name}.yaml")
    cost, pers = totals(d)
    assert cost <= scenario.blue_constraints["budget_cap_usd"], f"{name}: {cost / 1e9:.2f}B over cap"
    assert pers <= scenario.blue_constraints["personnel_cap"], f"{name}: {pers} personnel"
    if name == "baseline_balanced":
        assert 0.8e9 <= cost <= 1.1e9


@pytest.mark.parametrize("name", SAMPLES)
def test_design_against_catalog(name, scenario):
    d = load_design(DESIGN_DIR / f"{name}.yaml")
    try:
        catalog = load_catalog()
    except Exception as exc:  # another agent's catalog file may be mid-edit
        pytest.skip(f"catalog not loadable yet: {exc}")
    missing = sorted({pid for pid, _ in _items(d) if pid not in catalog})
    if missing:
        pytest.skip(f"{name}: platform ids not yet in data/platforms/*.yaml: {missing}")
    cost, pers = totals(d, catalog)
    assert cost <= scenario.blue_constraints["budget_cap_usd"], f"{name}: catalog cost {cost / 1e9:.2f}B over cap"
    assert pers <= scenario.blue_constraints["personnel_cap"]


if __name__ == "__main__":  # quick budget table: python tests/c2/test_designs.py
    for n in SAMPLES:
        try:
            dd = load_design(DESIGN_DIR / f"{n}.yaml")
        except Exception as exc:  # noqa: BLE001
            print(n, "ERR", exc)
            continue
        c, p = totals(dd)
        print(f"{n:22s} cost {c / 1e9:5.3f}B personnel {p:5d} elements {len(dd.elements)}")


def test_sample_designs_pass_api_validation():
    """API/Force-Builder validator must accept every shipped design (C2 nodes are valid targets of
    relocate_c2 handovers and emcon actions)."""
    from sim.core.catalog import get_catalog, get_design, get_scenario
    from sim.core.design_tools import validate_design

    cat, sc = get_catalog(), get_scenario()
    for did in ["baseline_balanced", "autonomy_max", "legacy_heavy", "sensor_strike_mesh", "hybrid_resilient"]:
        errors, _ = validate_design(get_design(did), cat, sc)
        assert errors == [], (did, errors)
