"""Golden directional scenarios (PROMPT §7): catch inverted logic. Each compares paired-seed means.

Marked slow: run with `make test` (all) or `pytest tests/golden -m slow`.
"""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pytest

from sim.core.contracts import Category, Fidelity, RunSpec

N = int(os.environ.get("FFS_GOLDEN_N", "8"))
pytestmark = pytest.mark.slow


def _one(args):
    spec, design = args
    from sim.analytics.scoring import score_run
    from sim.core.engine import run
    r = run(spec, design=design)
    sc = score_run(r, design)
    m = r.metrics
    return {"total": sc.total, "mission": sc.criteria["mission_accomplishment"].score,
            "cas": m.blue_personnel_cas, "uptime": m.comms_uptime_frac,
            "red_lost": m.red_platforms_lost, "pen": m.red_penetration_frac}


def _batch(specs_designs):
    # Avoid oversubscription under pytest-xdist: share the cores between xdist workers.
    n_xdist = int(os.environ.get("PYTEST_XDIST_WORKER_COUNT", "1") or 1)
    workers = max(1, (os.cpu_count() or 2) // n_xdist)
    with ProcessPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(_one, specs_designs))


def _arm(design_id, *, design=None, n=N, fidelity=Fidelity.AGGREGATE, coa="frontal_central", **kw):
    from sim.core.schemas import load_design
    d = design or load_design(design_id)
    return [(RunSpec(design_id=d.id, coa_id=coa, seed=100 + i, fidelity=fidelity, keep_events=False, **kw), d)
            for i in range(n)]


def _mean(rows, key):
    return float(np.mean([r[key] for r in rows]))


def _strip_isr(design_id):
    from sim.core.schemas import load_catalog, load_design
    catalog = load_catalog()
    d = load_design(design_id)
    elems = [e for e in d.elements if catalog[e.platform].category not in (Category.ISR, Category.RECON)
             and not any(s.kind.value in ("space_sar", "space_eo") for s in catalog[e.platform].sensors)
             and e.platform != "blue_space_isr_service"]
    return d.model_copy(update={"id": d.id + "_noisr", "elements": elems, "decision_points": [
        dp for dp in d.decision_points if all(
            all(x in {e.id for e in elems} for x in a.params.get("elements", [])) for o in dp.options for a in o.actions)]})


def test_isr_helps_blue():
    with_isr = _batch(_arm("baseline_balanced"))
    without = _batch(_arm("baseline_balanced", design=_strip_isr("baseline_balanced")))
    assert _mean(with_isr, "total") > _mean(without, "total"), (_mean(with_isr, "total"), _mean(without, "total"))


def test_more_red_uas_does_not_help_blue():
    base = _batch(_arm("baseline_balanced"))
    more = _batch(_arm("baseline_balanced", param_overrides={"red_uas_mult": 2.0}))
    assert _mean(more, "total") <= _mean(base, "total") + 0.5


def test_smaller_blue_force_does_not_do_better():
    full = _batch(_arm("baseline_balanced"))
    small = _batch(_arm("baseline_balanced", force_scale=0.6))
    assert _mean(small, "mission") <= _mean(full, "mission") + 0.5


def test_heavier_ew_degrades_blue_network():
    light = _batch(_arm("autonomy_max", param_overrides={"ew_intensity_mult": 0.5}))
    heavy = _batch(_arm("autonomy_max", param_overrides={"ew_intensity_mult": 2.0}))
    assert _mean(heavy, "uptime") < _mean(light, "uptime")
    assert _mean(heavy, "total") <= _mean(light, "total") + 0.5


def test_prepared_defense_protects_defender():
    strong = _batch(_arm("legacy_heavy", param_overrides={"prepared_defense_mult": 0.3}))
    none = _batch(_arm("legacy_heavy", param_overrides={"prepared_defense_mult": 1.0}))
    assert _mean(strong, "cas") < _mean(none, "cas")


def test_conservative_autonomy_hurts_autonomy_heavy_design_more():
    def delta(d):
        b = _batch(_arm(d))
        c = _batch(_arm(d, variant="conservative_autonomy"))
        return _mean(c, "total") - _mean(b, "total")
    assert delta("autonomy_max") < delta("legacy_heavy")


def test_entity_mode_agrees_on_isr_direction():
    n = max(3, N // 2)
    with_isr = _batch(_arm("baseline_balanced", n=n, fidelity=Fidelity.ENTITY))
    without = _batch(_arm("baseline_balanced", design=_strip_isr("baseline_balanced"), n=n, fidelity=Fidelity.ENTITY))
    assert _mean(with_isr, "total") > _mean(without, "total")
