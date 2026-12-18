"""Space domain tests: SATCOM availability, ISR passes (EO vs SAR), alt-PNT flag, PNT zone,
catalog/params provenance, determinism and one engine integration run."""

from __future__ import annotations

import types

import pytest

from sim.core.contracts import EffectKind, Entity, EventType, Health, Mobility, Position, Side
from sim.core.effects import EffectRegistry
from sim.core.events import EventBus
from sim.core.rng import RngTree
from sim.core.schemas import ModelParams, load_catalog
from sim.domains.space import provide_systems
from sim.domains.space.common import load_params
from sim.domains.space.isr import SpaceISRSystem
from sim.domains.space.pnt import PNTSystem
from sim.domains.space.satcom import SatcomSystem

CAT = load_catalog()


class FakeWorld:
    def __init__(self, seed=0, services=(), night=False, ceiling=2000.0, coa=None, **params):
        self.t, self.dt = 0.0, 60.0
        self.params = ModelParams(**params)
        self.rng = RngTree(seed)
        self.bus = EventBus(clock=lambda: self.t)
        self.effects = EffectRegistry(self)
        self.entities: dict[str, Entity] = {}
        self.tracks = {Side.BLUE: {}, Side.RED: {}}
        self.blackboard: dict = {}
        self.env = types.SimpleNamespace(is_night=night, ceiling_m=ceiling, precip="none")
        self.metrics = self.terrain = self.scenario = self.design = None
        self.coa = coa
        for pid in services:
            self.add(pid, Side.BLUE, pid, 1, (14500, 16600))

    def add(self, eid, side, pid, n, xy, moving=False):
        p = CAT[pid].to_runtime()
        mob = Mobility(p.mobility_class, p.speed_road_mps, p.speed_xc_mps, moving=moving)
        self.entities[eid] = Entity(id=eid, name=eid, side=side, platform=p, unit_id=eid,
                                    pos=Position(*xy), health=Health(count=n, initial=n), mobility=mob)

    def alive(self, side=None):
        return [e for _, e in sorted(self.entities.items()) if e.alive and (side is None or e.side is side)]

    def emit(self, type, **kw):
        return self.bus.emit(type, **kw)

    def run(self, systems, hours):
        for s in systems:
            s.setup(self)
        for _ in range(int(hours * 3600 / self.dt)):
            self.effects.update()
            for s in systems:
                s.step(self, self.dt)
            self.t += self.dt


def _uptime(world, hours):
    s = SatcomSystem()
    world.run([s], hours)
    return s.n_up / s.n_ticks


def test_satcom_long_run_availability_matches_param():
    assert abs(_uptime(FakeWorld(seed=3), 3000) - 0.95) < 0.015
    assert abs(_uptime(FakeWorld(seed=4, satcom_availability=0.75), 3000) - 0.75) < 0.03


def test_pleo_raises_availability_and_lowers_latency():
    w0, w1 = FakeWorld(seed=5, satcom_availability=0.8), FakeWorld(seed=5, satcom_availability=0.8,
                                                                   services=["blue_pleo_satcom"])
    a0, a1 = _uptime(w0, 2000), _uptime(w1, 2000)
    assert a1 > a0 + 0.08 and a1 == pytest.approx(1 - 0.2 * 0.3, abs=0.02)
    assert w1.blackboard["space.satcom_latency_s"] < w0.blackboard["space.satcom_latency_s"]
    assert isinstance(w0.blackboard["space.satcom_available"], bool)


def test_isr_pass_frequency_matches_revisit():
    w = FakeWorld(seed=1, space_isr_revisit_h=2.0, services=["blue_space_isr_service"])
    isr = SpaceISRSystem()
    w.run([isr], 400)
    st = {s.key: s.stats["passes"] for s in isr.streams}
    assert st["blue_baseline"] == pytest.approx(200, abs=2)
    assert st["blue_service"] == pytest.approx(200, abs=2)  # combined Blue revisit halves
    assert st["red"] == pytest.approx(100, abs=2)  # coarser Red revisit


def _one_pass(night, ceiling, mode):
    w = FakeWorld(seed=2, night=night, ceiling=ceiling, services=["blue_space_isr_service"], pd_mult=1.4)
    w.add("RCO1", Side.RED, "red_ifv", 10, (46800, 29000))
    w.add("RRCN", Side.RED, "red_recon_vehicle", 1, (40000, 20000), moving=True)
    w.add("RTRUCK", Side.RED, "red_logistics_truck", 1, (47000, 22000))  # small + static: not eligible
    isr = SpaceISRSystem()
    isr.setup(w)
    s = next(s for s in isr.streams if s.side is Side.BLUE and mode in s.modes)
    s.modes = (mode,)
    isr._pass(w, s)
    w.t = 3600.0
    isr._deliver(w)
    return w, s.stats["detections"]


def test_eo_blocked_at_night_and_low_ceiling_sar_not():
    for night, ceiling in ((True, 2000.0), (False, 300.0)):
        w, n = _one_pass(night, ceiling, "eo")
        assert n == 0 and not w.tracks[Side.BLUE]
        w, n = _one_pass(night, ceiling, "sar")
        assert n > 0
        assert "RTRUCK" not in w.tracks[Side.BLUE]
        tr = next(iter(w.tracks[Side.BLUE].values()))
        assert tr.t_shared == 3600.0 and tr.t_first == 0.0 and 0.4 <= tr.quality <= 0.6
        det = [e for e in w.bus.events if e.type is EventType.DETECTED]
        assert det and all(e.data["sensor"] == "space_sar" for e in det)


def test_alt_pnt_flag_and_coa_pnt_zone():
    coa = types.SimpleNamespace(ew_intensity=1.0, h_hour_h=6.0, prep_fires_h=2.0)
    w = FakeWorld(services=["blue_alt_pnt"], coa=coa)
    w.run([PNTSystem()], 5)
    assert w.blackboard["space.alt_pnt"] is True
    assert w.blackboard["space.alt_pnt_residual"] == pytest.approx(0.3)
    assert w.effects.intensity(EffectKind.PNT_DEGRADED, 0, 0, Side.BLUE, w.t) == pytest.approx(0.6)
    w2 = FakeWorld(coa=types.SimpleNamespace(ew_intensity=0.5, h_hour_h=6.0, prep_fires_h=1.0))
    w2.run([PNTSystem()], 8)
    assert w2.blackboard["space.alt_pnt"] is False and not w2.effects.zones(EffectKind.PNT_DEGRADED)


def test_no_pnt_modifiers_registered():
    """cyber-ew owns the GNSS PK/SPEED modifiers (they include PNT_DEGRADED): no double counting."""
    import inspect

    import sim.domains.space as pkg
    for mod in ("isr", "pnt", "satcom", "common"):
        assert "modifiers.register" not in inspect.getsource(getattr(pkg, mod))


def test_determinism_same_seed_same_log():
    def log(seed):
        w = FakeWorld(seed=seed, satcom_availability=0.8, services=["blue_space_isr_service"])
        w.add("RCO1", Side.RED, "red_ifv", 10, (46800, 29000))
        w.run(provide_systems(w), 30)
        return [ev.to_json() for ev in w.bus.events]
    assert log(7) == log(7) and log(7) != log(8)


def test_catalog_and_params_provenance():
    for pid in ("blue_space_isr_service", "blue_pleo_satcom", "blue_alt_pnt"):
        p = CAT[pid]
        assert p.domain.value == "space" and p.target_class.value == "none" and p.mobility_class.value == "static"
        assert not p.crewed and p.provenance.default.notional
    assert {"isr", "pnt", "satcom"} <= set(load_params())


@pytest.mark.slow
def test_engine_integration_services_add_space_tracks():
    from sim.core.contracts import RunSpec
    from sim.core.engine import run
    from sim.core.schemas import load_design

    d = load_design("skeleton_minimal").model_dump()
    d["elements"].append({"id": "SP_ISR", "platform": "blue_space_isr_service", "quantity": 1,
                          "mission": "c2", "position": {"named": "CP_MAIN"}})
    r = run(RunSpec(design_id=d["id"], coa_id="frontal_central", seed=1, duration_h=12), design=d)
    space_det = [e for e in r.events if e.type is EventType.DETECTED and str(e.data["sensor"]).startswith("space")]
    assert space_det and r.metrics.extra["space.isr_blue_service"]["passes"] >= 4
