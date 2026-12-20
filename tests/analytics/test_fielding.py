"""Five-year fieldability (SRC_FF_SCENARIO_PACKAGE p. 3) as a hard design constraint."""

from pathlib import Path

import pytest
import yaml

from sim.analytics import optimizer as opt
from sim.core.design_tools import FIELDING_STATUSES, load_fielding, validate_design
from sim.core.schemas import DESIGN_DIR, PLATFORM_DIR, SOURCES_FILE, load_catalog, load_design, load_scenario

RED_FILES = {"red.yaml", "red_official.yaml"}


def _blue_platform_ids() -> set[str]:
    ids = set()
    for f in sorted(PLATFORM_DIR.glob("*.yaml")):
        if f.name in RED_FILES or f.name.startswith("red"):
            continue
        raw = yaml.safe_load(f.read_text()) or []
        plats = raw.get("platforms", []) if isinstance(raw, dict) else raw
        for p in plats:
            if p.get("side", "any") != "red":
                ids.add(p["id"])
    return ids


@pytest.fixture(scope="module")
def fielding():
    return load_fielding()


@pytest.fixture(scope="module")
def catalog():
    return load_catalog()


@pytest.fixture(scope="module")
def scenario():
    return load_scenario()


def test_every_blue_platform_has_a_status(fielding):
    missing = sorted(_blue_platform_ids() - set(fielding))
    assert not missing, f"Blue platforms missing from data/fielding.yaml: {missing}"


def test_register_entries_are_well_formed(fielding):
    sources = {s["id"]: s for s in yaml.safe_load(SOURCES_FILE.read_text())["sources"]}
    for pid, rec in fielding.items():
        assert rec["status"] in FIELDING_STATUSES, pid
        assert rec.get("rationale"), f"{pid}: rationale required"
        has_src, has_asm = bool(rec.get("source")), rec.get("assumption") is True
        assert has_src != has_asm, f"{pid}: exactly one of source / assumption: true"
        if has_src:
            assert rec["source"] in sources, f"{pid}: unknown source {rec['source']}"
            assert sources[rec["source"]].get("verified") is True, f"{pid}: source not verified"


def _design_files() -> list[Path]:
    return sorted(DESIGN_DIR.glob("*.yaml"))


@pytest.mark.parametrize("path", _design_files(), ids=lambda p: p.stem)
def test_sample_designs_are_fieldable(path, catalog, scenario):
    errors, _ = validate_design(load_design(path), catalog, scenario)
    bad = [e for e in errors if "five years" in e]
    assert not bad, bad


def test_beyond_5yr_is_error_missing_is_warning(catalog, scenario, fielding):
    d = load_design(DESIGN_DIR / "baseline_balanced.yaml")
    pid = d.elements[0].platform
    reg = {k: dict(v) for k, v in fielding.items()}
    reg[pid]["status"] = "beyond_5yr"
    errors, _ = validate_design(d, catalog, scenario, fielding=reg)
    assert any(pid in e and "five years" in e for e in errors)
    del reg[pid]
    errors, warnings = validate_design(d, catalog, scenario, fielding=reg)
    assert not any("five years" in e for e in errors)
    assert sum(pid in w and "fieldability status" in w for w in warnings) == 1  # once per platform
    reg[pid] = {"status": "near_term", "contested": True, "rationale": "x", "assumption": True}
    _, warnings = validate_design(d, catalog, scenario, fielding=reg)
    assert any(pid in w and "contested" in w for w in warnings)


def test_optimizer_menu_never_proposes_beyond_5yr(catalog, fielding):
    menu = opt.build_menu(catalog, 1.5e9)
    assert menu
    assert all(fielding[m["platform"]]["status"] != "beyond_5yr" for m in menu)
    # property: whichever platforms are marked beyond_5yr, none reach the menu
    for item in list(menu):
        reg = {k: dict(v) for k, v in fielding.items()}
        reg[item["platform"]]["status"] = "beyond_5yr"
        assert item["platform"] not in {m["platform"] for m in opt.build_menu(catalog, 1.5e9, fielding=reg)}
    # unlisted platforms are not proposed while a register exists
    reg = {k: v for k, v in fielding.items() if k != menu[0]["platform"]}
    assert menu[0]["platform"] not in {m["platform"] for m in opt.build_menu(catalog, 1.5e9, fielding=reg)}


@pytest.mark.parametrize("level", ["hitl", "hotl"])
def test_optimizer_genome_keeps_designs_valid(catalog, scenario, level):
    """Lowering autonomy below AUTONOMOUS must not leave an illegal lost-link autonomous engagement
    (the bug behind validate_design errors in results/summary/optimizer_designs/*.yaml)."""
    for path in _design_files():
        d = load_design(path)
        menu = opt.build_menu(catalog, 1.5e9)
        params = {f"a{i}": level for i in range(len(d.elements))}
        cand = opt.apply_genome(d, params, menu=menu, catalog=catalog, scenario=scenario, new_id="cand")
        errors, _ = validate_design(cand, catalog, scenario)
        assert not [e for e in errors if "lost-link" in e or "five years" in e], (path.stem, errors)
