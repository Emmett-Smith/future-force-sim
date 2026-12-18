"""Adaptive Red search: finds a known toy minimum, deterministic, COAs always validate."""

from __future__ import annotations

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from sim.core.schemas import RedCOA
from sim.red.adaptive import coa_from_genome, genome_from_coa, search_worst_coa, seeded, select_coa_bandit
from sim.red.fakes import COAS

BASE = [COAS[k] for k in sorted(COAS)]


def toy(coa: RedCOA) -> float:
    """Known minimum 0 at main=AA_SOUTH, hasty, H=9 h, EW=0.9."""
    return ((coa.h_hour_h - 9.0) ** 2 / 10.0 + (coa.ew_intensity - 0.9) ** 2
            + 2.0 * (coa.main_axis != "AA_SOUTH") + 0.5 * (coa.attack_type != "hasty"))


def test_search_finds_toy_minimum_and_is_deterministic():
    a = search_worst_coa(toy, BASE, budget=300, seed=7)
    assert a.evaluations <= 300
    assert a.coa.main_axis == "AA_SOUTH" and a.coa.attack_type == "hasty"
    assert a.score < 0.05
    assert a.score <= min(toy(c) for c in BASE)
    b = search_worst_coa(toy, BASE, budget=300, seed=7)
    assert a.coa == b.coa and [h["score"] for h in a.history] == [h["score"] for h in b.history]
    # history best-so-far is monotone non-increasing
    bests = [h["best"] for h in a.history]
    assert all(x >= y for x, y in zip(bests, bests[1:]))


def test_generated_coas_validate():
    seen = []
    search_worst_coa(lambda c: seen.append(c) or 0.0, BASE, budget=60, seed=1)
    for c in seen:
        RedCOA.model_validate(c.model_dump())
        assert c.force_split[c.main_axis] == max(c.force_split.values())
        assert c.feint is None or c.feint.route != c.main_axis


@settings(max_examples=60, deadline=None)
@given(st.integers(0, 10_000))
def test_repair_always_valid(seed):
    rng = np.random.default_rng(seed)
    g = genome_from_coa(BASE[seed % len(BASE)])
    g["weights"] = {r: float(rng.uniform(0, 1)) for r in ("AA_NORTH", "AA_CENTRAL", "AA_SOUTH") if rng.random() < 0.8}
    g["reserve_fraction"] = float(rng.uniform(-0.2, 0.9))
    g["h_hour_h"] = float(rng.uniform(-5, 30))
    g["feint"] = {"route": "AA_NORTH", "fraction": float(rng.uniform(0, 0.6)), "t_offset_h": -3.0}
    c = coa_from_genome(g, "x")
    assert 0.5 <= sum(c.force_split.values()) <= 1.0001


def test_bandit_prefers_worst_for_blue():
    means = {c.id: (0.3 if c.id == "drone_swarm_led" else 0.6) for c in BASE}

    def noisy(coa, seed):
        return means[coa.id] + np.random.default_rng(seed).normal(0, 0.05)

    r = select_coa_bandit(seeded(noisy, 100), BASE, budget=80, seed=3)
    assert r.coa.id == "drone_swarm_led"
    assert sum(r.counts.values()) == 80
    assert r.counts["drone_swarm_led"] == max(r.counts.values())
