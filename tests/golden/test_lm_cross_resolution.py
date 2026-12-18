"""Golden cross-resolution check on Blue loitering munitions (PROMPT §5.2, DECISIONS D-004).

"One engine, two resolutions": AGGREGATE and ENTITY must agree *directionally* on the effect
of Blue loitering munitions (LMs). Arms (paired seeds, standard COA ``frontal_central``):

* ``baseline_balanced`` as designed, vs the same design with every element that carries a
  LOITERING weapon removed (decision points that reference removed elements are dropped).

Assertions, in BOTH modes: removing Blue LMs lowers the mean Cycle 2 total score and lowers
the mean number of Red platforms destroyed. Plus a volume check: mean Blue LM launches in
ENTITY mode are within a factor ``LAUNCH_FACTOR`` of AGGREGATE.

Why 2.5x: ENTITY legitimately loses some LM engagements -- each Red platform must be detected
on its own (no sqrt(n) unit signature) with terrain line of sight, and a per-platform track
accepts one in-flight LM where a unit track accepts ``count``. With track quality tick-invariant
the measured ratio is ~1.5x (49 vs 33 launches, seeds 100-103). Before that fix it was 3.5-6x
and ENTITY showed no LM benefit at all.

Root cause (fixed in wave 2, A-DET-09 ``track_quality_window_s``; DECISIONS D-026): ``SensingSystem._detect`` set track quality ``q = max(0.3, min(1, P))`` from the
*per-tick* detection probability, so 10 s ENTITY ticks (vs 60 s AGGREGATE) yield q ~0.3-0.4 and
most tracks fail the PID gate (``pid_min_quality`` 0.5) in ``c2.autonomy.roe_check``. Fix: the
quality probability is ``1 - (1 - P) ** (track_quality_window_s / dt)``, i.e. quality over a fixed
60 s window (identity in AGGREGATE, so aggregate results are unchanged).

Marked slow (~4-6 min on 8 cores: 8 ENTITY runs). Seeds: FFS_GOLDEN_N (default 8) aggregate,
max(3, N // 2) entity -- the same convention as test_directional.py.
"""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pytest

from sim.core.contracts import Fidelity, RunSpec, WeaponKind

N = int(os.environ.get("FFS_GOLDEN_N", "8"))
N_ENT = max(3, N // 2)
DESIGN = "baseline_balanced"
LAUNCH_FACTOR = 2.5
pytestmark = pytest.mark.slow



def _one(args):
    spec, design = args
    from sim.analytics.scoring import score_run
    from sim.core.engine import run
    r = run(spec, design=design)
    x = r.metrics.extra
    return {"fid": spec.fidelity.value, "lm": design.id == DESIGN, "seed": spec.seed,
            "total": score_run(r, design).total, "red_lost": r.metrics.red_platforms_lost,
            "launched": x.get("air.lm_launched_blue", 0), "kills": x.get("air.lm_kills_blue", 0)}


def _batch(specs_designs):
    # Avoid oversubscription under pytest-xdist: share the cores between xdist workers.
    n_xdist = int(os.environ.get("PYTEST_XDIST_WORKER_COUNT", "1") or 1)
    workers = max(1, (os.cpu_count() or 2) // n_xdist)
    with ProcessPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(_one, specs_designs))


def _strip_lm(d):
    from sim.core.schemas import load_catalog
    catalog = load_catalog()
    elems = [e for e in d.elements if not any(w.kind is WeaponKind.LOITERING for w in catalog[e.platform].weapons)]
    ids = {e.id for e in elems}
    assert len(elems) < len(d.elements), "design has no LM elements -- test would be vacuous"
    return d.model_copy(update={"id": d.id + "_nolm", "elements": elems, "decision_points": [
        dp for dp in d.decision_points
        if all(all(x in ids for x in a.params.get("elements", [])) for o in dp.options for a in o.actions)]})


@pytest.fixture(scope="module")
def arms():
    from sim.core.schemas import load_design
    full = load_design(DESIGN)
    nolm = _strip_lm(full)
    jobs = [(RunSpec(design_id=d.id, coa_id="frontal_central", seed=100 + i, fidelity=fid, keep_events=False), d)
            for fid, n in ((Fidelity.ENTITY, N_ENT), (Fidelity.AGGREGATE, N)) for d in (full, nolm) for i in range(n)]
    rows = _batch(jobs)
    out = {}
    for r in rows:
        out.setdefault((r["fid"], r["lm"]), []).append(r)
    return out


def _m(arms, fid, lm, key):
    return float(np.mean([r[key] for r in arms[(fid.value, lm)]]))


def _check_direction(arms, fid):
    tot = (_m(arms, fid, True, "total"), _m(arms, fid, False, "total"))
    lost = (_m(arms, fid, True, "red_lost"), _m(arms, fid, False, "red_lost"))
    assert _m(arms, fid, True, "launched") > 0, "Blue launched no LMs: arm is vacuous"
    assert tot[0] > tot[1], f"{fid.value}: removing Blue LMs did not lower Blue score (with, without) = {tot}"
    assert lost[0] > lost[1], f"{fid.value}: removing Blue LMs did not spare Red platforms (with, without) = {lost}"


def test_removing_blue_lm_hurts_blue_aggregate(arms):
    _check_direction(arms, Fidelity.AGGREGATE)


def test_removing_blue_lm_hurts_blue_entity(arms):
    _check_direction(arms, Fidelity.ENTITY)


def test_entity_lm_launches_within_factor_of_aggregate(arms):
    agg = _m(arms, Fidelity.AGGREGATE, True, "launched")
    ent = _m(arms, Fidelity.ENTITY, True, "launched")
    assert ent > 0 and agg / ent <= LAUNCH_FACTOR, (agg, ent)
    assert ent / max(agg, 1e-9) <= LAUNCH_FACTOR, (agg, ent)
