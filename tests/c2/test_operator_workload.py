"""Operator span of control (NEXT_STEPS P1 realism item 3, A-C2-31..33): a finite operator pool
(a fraction of the surviving CP crew) supervises HITL/HOTL uncrewed systems; beyond capacity the
decision latency of those systems and the sharing of their sensor reports slow down."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from sim.c2.autonomy import AutonomySystem, operator_load_modifier
from sim.c2.fusion import FusionSystem
from sim.c2.runtime import C2Runtime
from sim.c2.testing import FakeWorld, entity, platform, weapon
from sim.core.contracts import AutonomyLevel, Category, EntityStatus, EventType, Side, WeaponKind
from sim.core.schemas import ModelParams

HITL, HOTL, AUTO = AutonomyLevel.HUMAN_IN_THE_LOOP, AutonomyLevel.HUMAN_ON_THE_LOOP, AutonomyLevel.AUTONOMOUS


def setup_world(crew: int = 40, **params) -> tuple[FakeWorld, C2Runtime, AutonomySystem]:
    w = FakeWorld(params=ModelParams(**params))
    cp_plat = dataclasses.replace(platform("cp", category=Category.C2, crewed=True), crew=crew)
    cp = w.add_entity(entity("CP", Side.BLUE, (5000, 5000), cp_plat))
    cp.health.personnel = crew
    rt = C2Runtime()
    rt.node_status = {"CP": {"kind": "main_cp", "alive": True, "denied": False},
                      "RELAY": {"kind": "relay", "alive": True, "denied": False}}
    w.c2 = rt
    return w, rt, AutonomySystem(rt)


def add_uxs(w: FakeWorld, n: int, level: AutonomyLevel, *, tags: tuple = (), armed: bool = False,
            status: EntityStatus | None = None, prefix: str = "U") -> list:
    plat = platform("uxs", weapons=(weapon(WeaponKind.ATGM),) if armed else ())
    if tags:
        plat = dataclasses.replace(plat, tags=tags)
    out = []
    for _ in range(n):
        e = w.add_entity(entity(f"{prefix}{len(w.entities):04d}", Side.BLUE, (6000, 5000), plat, level=level))
        if status is not None:
            e.status = status
        out.append(e)
    return out


def test_capacity_from_cp_crew_and_weights():
    w, rt, sysm = setup_world()  # 0.25 x 40 crew = 10 operators x 4 = capacity 40
    add_uxs(w, 30, HITL)
    sysm._supervision_load(w)
    assert rt.supervision_capacity == pytest.approx(40.0) and rt.supervision_load == 1.0
    add_uxs(w, 50, HITL)  # 80 HITL -> x2
    sysm._supervision_load(w)
    assert rt.supervision_load == pytest.approx(2.0)
    add_uxs(w, 80, HOTL)  # +80 x 0.5 = 40 -> 120 / 40 = x3
    add_uxs(w, 500, AUTO)  # autonomous systems need no operator
    sysm._supervision_load(w)
    assert rt.supervision_demand == pytest.approx(120.0) and rt.supervision_load == pytest.approx(3.0)


def test_magazine_munitions_reserve_and_services_not_supervised():
    w, rt, sysm = setup_world()
    add_uxs(w, 100, HITL, tags=("consumable", "loitering_munition"))
    add_uxs(w, 100, HOTL, tags=("service",))
    add_uxs(w, 100, HITL, status=EntityStatus.RESERVE)
    add_uxs(w, 100, HOTL, status=EntityStatus.GROUNDED)
    sysm._supervision_load(w)
    assert rt.supervision_demand == 0.0 and rt.supervision_load == 1.0


def test_cp_casualties_shrink_the_operator_pool():
    w, rt, sysm = setup_world()
    add_uxs(w, 40, HITL)
    sysm._supervision_load(w)
    assert rt.supervision_load == 1.0
    w.entities["CP"].health.personnel = 20
    sysm._supervision_load(w)
    assert rt.supervision_load == pytest.approx(2.0)
    rt.node_status["CP"]["denied"] = True  # cyber-denied CP: no operators at all
    sysm._supervision_load(w)
    assert rt.supervision_load == 3.0


def test_modifier_applies_by_autonomy_level():
    w, rt, sysm = setup_world()
    hitl = add_uxs(w, 80, HITL, armed=True)[0]
    hotl = add_uxs(w, 1, HOTL, armed=True)[0]
    auto = add_uxs(w, 1, AUTO, armed=True)[0]
    crewed = w.add_entity(entity("CREW", Side.BLUE, (6000, 5000), platform("ifv", crewed=True)))
    sysm._supervision_load(w)
    sup = rt.supervision_load
    assert sup > 1.0
    rt.operator_load = 1.0
    assert operator_load_modifier(w, hitl) == pytest.approx(sup)
    rt.operator_load = 5.0  # approval queue worse than span of control: the larger one applies
    assert operator_load_modifier(w, hitl) == 5.0
    assert operator_load_modifier(w, hotl) == pytest.approx(sup)
    assert operator_load_modifier(w, auto) == 1.0
    assert operator_load_modifier(w, crewed) == 1.0


def test_overload_note_emitted_once():
    w, rt, sysm = setup_world()
    add_uxs(w, 100, HITL)
    for _ in range(3):
        sysm._supervision_load(w)
    notes = [e for e in w.bus.events if e.type is EventType.NOTE and e.data.get("kind") == "operator_overload"]
    assert len(notes) == 1 and notes[0].data["load"] == pytest.approx(2.5)


def test_supervised_sensor_reports_processed_slower():
    w, rt, sysm = setup_world()
    sensors = add_uxs(w, 100, HOTL)  # 50 HITL-equivalent / 40 -> 1.25
    sysm._supervision_load(w)
    fus = FusionSystem(rt)
    assert fus._operator_factor(sensors[0]) == pytest.approx(1.25)
    auto = add_uxs(w, 1, AUTO)[0]
    crewed = w.add_entity(entity("CREW", Side.BLUE, (6000, 5000), platform("ifv", crewed=True)))
    assert fus._operator_factor(auto) == 1.0 and fus._operator_factor(crewed) == 1.0


def test_load_monotone_property():
    """Invariant: load >= 1; never decreases with more supervised systems; never increases with
    a larger span of control, a larger crew fraction, or more crew."""
    rng = np.random.default_rng(5)
    for _ in range(25):
        n_hitl, n_hotl = int(rng.integers(0, 120)), int(rng.integers(0, 200))
        per_op = float(rng.uniform(2, 12))
        frac = float(rng.uniform(0.1, 0.5))
        crew = int(rng.integers(4, 60))

        def load(n_hitl=n_hitl, n_hotl=n_hotl, per_op=per_op, frac=frac, crew=crew):
            w, rt, sysm = setup_world(crew=crew, uxs_per_operator=per_op, operator_crew_frac=frac)
            add_uxs(w, n_hitl, HITL)
            add_uxs(w, n_hotl, HOTL)
            sysm._supervision_load(w)
            return rt.supervision_load

        base = load()
        assert base >= 1.0
        assert load(n_hitl=n_hitl + 10) >= base - 1e-12
        assert load(n_hotl=n_hotl + 10) >= base - 1e-12
        assert load(per_op=per_op * 1.5) <= base + 1e-12
        assert load(frac=min(0.5, frac * 1.5)) <= base + 1e-12
        assert load(crew=crew + 10) <= base + 1e-12


def test_disabled_when_span_is_zero():
    w, rt, sysm = setup_world(uxs_per_operator=0.0)
    add_uxs(w, 500, HITL)
    sysm._supervision_load(w)
    assert rt.supervision_load == 1.0


def test_engine_large_uncrewed_force_overloads_operators():
    """End to end: the same design with 10x the supervised uncrewed systems overloads the pool."""
    from sim.core.contracts import Fidelity, RunSpec
    from sim.core.engine import run
    from sim.core.schemas import load_catalog, load_design

    cat = load_catalog()
    d = load_design("hybrid_resilient")

    def scaled(k: int):
        els = []
        for el in d.elements:
            p = cat[el.platform]
            sup = (not p.crewed and "consumable" not in p.tags and "service" not in p.tags
                   and p.domain.value not in ("space", "cyber"))
            els.append(el.model_copy(update={"quantity": el.quantity * k}) if sup else el)
        return d.model_copy(update={"id": f"{d.id}_x{k}", "elements": els})

    out = {}
    for k in (1, 10):
        r = run(RunSpec(design_id=d.id, coa_id="frontal_central", seed=1, duration_h=1.0, fidelity=Fidelity.AGGREGATE,
                        keep_events=True), design=scaled(k))
        out[k] = (r.metrics.extra.get("c2.supervision_load_max", 1.0),
                  [e for e in r.events if e.type is EventType.NOTE and e.data.get("kind") == "operator_overload"])
    assert out[10][0] > max(1.0, out[1][0])
    assert len(out[10][1]) == 1
