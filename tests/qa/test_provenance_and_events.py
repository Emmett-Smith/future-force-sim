"""QA: provenance of every catalog parameter, event-schema conformance and state invariants."""

from __future__ import annotations

import pytest

from sim.core.contracts import EVENT_SCHEMA, Domain, EventType, Fidelity, RunSpec
from sim.core.schemas import load_catalog, load_scenario, load_sources, numeric_leaves


def test_every_catalog_number_is_cited_or_notional():
    cat = load_catalog()
    sources = load_sources()
    problems = []
    for pid, spec in cat.items():
        for path, _ in numeric_leaves(spec):
            prov = spec.provenance.lookup(path)
            if prov is None:
                problems.append(f"{pid}.{path}: no provenance")
            elif prov.source:
                src = sources.get(prov.source)
                if src is None:
                    problems.append(f"{pid}.{path}: unknown source {prov.source}")
                elif not src.verified:
                    problems.append(f"{pid}.{path}: cites unverified source {prov.source}")
    assert not problems, "\n".join(problems[:30])


def test_scenario_provenance_flags_present():
    s = load_scenario()
    assert s.notional
    for key in ("terrain", "objectives", "weather", "roe", "blue_constraints", "scoring_refs"):
        assert key in s.provenance


@pytest.fixture(scope="module")
def entity_run():
    from sim.core.engine import run
    return run(RunSpec(design_id="baseline_balanced", coa_id="frontal_central", seed=11,
                       fidelity=Fidelity.ENTITY, duration_h=14, record_frames=True, frame_interval_s=600))


def test_event_data_matches_schema(entity_run):
    bad = []
    for e in entity_run.events:
        for k in EVENT_SCHEMA[e.type]:
            if k not in e.data:
                bad.append((e.type.value, k))
    assert not bad, sorted(set(bad))[:20]
    assert entity_run.events[0].type is EventType.SCENARIO_START
    assert entity_run.events[-1].type is EventType.SCENARIO_END


def test_casualties_monotonic_and_nonnegative(entity_run):
    remaining: dict[str, int] = {}
    for e in entity_run.events:
        if e.type in (EventType.DAMAGED, EventType.DESTROYED) and e.target:
            rem = int(e.data.get("remaining", 0)) if e.type is EventType.DAMAGED else 0
            assert rem >= 0
            assert e.data["killed"] >= 0
            if e.target in remaining:
                assert rem <= remaining[e.target], f"{e.target} count increased"
            remaining[e.target] = rem
    m = entity_run.metrics
    assert m.blue_personnel_cas >= 0 and m.red_platforms_lost >= 0
    assert 0.0 <= m.red_penetration_frac <= 1.0


def test_land_units_never_on_water(entity_run):
    from sim.core.terrain import TerrainGrid
    terrain = TerrainGrid.from_scenario(load_scenario())
    wet = []
    for fr in entity_run.frames:
        for ent in fr["entities"]:
            if ent["domain"] == Domain.LAND.value and ent["mobility_class"] not in ("static",):
                if terrain.is_water(ent["x"], ent["y"]):
                    wet.append((fr["t"], ent["id"]))
    # bridges are road cells; tolerate nothing else
    assert not wet, wet[:10]


def test_cost_totals_consistent():
    from sim.core.design_tools import summarize_design
    from sim.core.engine import run
    from sim.core.schemas import load_design
    cat = load_catalog()
    s = load_scenario()
    for d in ("baseline_balanced", "legacy_heavy"):
        design = load_design(d)
        summ = summarize_design(design, cat, s)
        r = run(RunSpec(design_id=d, coa_id="frontal_central", seed=1, duration_h=0.5, keep_events=False))
        assert r.metrics.blue_force_cost_usd == pytest.approx(summ.cost_usd, rel=0.02), d


def test_determinism_all_designs_aggregate():
    from sim.core.engine import run
    from sim.core.schemas import list_designs
    for d in [x for x in list_designs() if not x.startswith("user_")][:5]:
        a = run(RunSpec(design_id=d, coa_id="frontal_central", seed=5, duration_h=10, keep_events=False))
        b = run(RunSpec(design_id=d, coa_id="frontal_central", seed=5, duration_h=10, keep_events=False))
        assert a.event_hash == b.event_hash, d
