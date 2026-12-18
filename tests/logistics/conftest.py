"""Shared helpers for logistics tests: a real (small) world with only the logistics provider."""

from __future__ import annotations

import pytest

from sim.core.builder import make_entity
from sim.core.contracts import AutonomyLevel, EntityStatus, LostLinkBehavior, RunSpec, Side
from sim.core.engine import build_world


def _world(seed: int = 1, providers: tuple[str, ...] = ("sim.domains.logistics",), **overrides):
    spec = RunSpec(design_id="skeleton_minimal", coa_id="frontal_central", seed=seed, duration_h=36,
                   param_overrides=dict(overrides))
    return build_world(spec, providers=list(providers))


def _add(w, eid: str, pid: str, xy, *, count: int = 1, side: Side = Side.BLUE):
    rt = w.catalog[pid].to_runtime()
    e = make_entity(w, eid=eid, name=eid, side=side, rt=rt, unit_id=eid, xy=xy, count=count,
                    level=AutonomyLevel.HUMAN_DIRECTED, lost_link=LostLinkBehavior.RETURN_TO_BASE,
                    mission=None, status=EntityStatus.ACTIVE)
    w.add_entity(e)
    return e


@pytest.fixture
def make_world():
    return _world


@pytest.fixture
def add_entity():
    return _add
