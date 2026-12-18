"""Integration with the real engine (skipped if sim.core.engine is unavailable)."""

import pytest

engine = pytest.importorskip("sim.core.engine")
from sim.core.contracts import EventType, Fidelity, RunSpec  # noqa: E402


def _run(seed=1, fid=Fidelity.AGGREGATE):
    spec = RunSpec(design_id="baseline_balanced", coa_id="frontal_central", seed=seed, fidelity=fid, duration_h=10)
    return engine.run(spec, providers=["sim.red"], strict=False)


def test_red_crosses_pl_alpha_after_h_hour_and_is_deterministic():
    r = _run()
    t = r.metrics.phase_lines_crossed.get("PL_ALPHA")
    assert t is not None and 6 * 3600 - 3600 <= t <= 6 * 3600 + 3 * 3600  # H = 6 h (recon may lead)
    texts = [e.data.get("text", "") for e in r.events if e.type is EventType.NOTE]
    assert any("H-hour" in s for s in texts)
    assert sum(1 for e in r.events if e.type is EventType.UNIT_CULMINATED and e.actor == "RED_FORCE") <= 1
    assert _run().event_hash == r.event_hash
