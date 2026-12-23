"""Engine entry points (PLAN section 2.2).

    result = run(spec, design=None, on_frame=None, providers=None)        # -> RunResult
    world = build_world(spec, design=None, providers=None); eng = Engine(world); eng.run_until(t)

Tick loop (``Engine.step``), for the tick covering ``[t, t + dt)``:
  1. new modifier cache; 2. scheduled callbacks with time < t + dt, in (time, seq) order;
  3. every system in (phase, name) order; 4. ``t <- (tick + 1) x dt``; 5. replay frame if due.

Event order guarantees: ``ScenarioStart`` is the first event (emitted before entities are built)
and ``ScenarioEnd`` the last (``Engine.finish``). The run is a pure function of the RunSpec
(+ design / catalog / scenario files): same seed -> byte-identical event log hash.

Resilience excursions (``ModelParams``): ``excursion_blue_cp_loss_h >= 0`` destroys the Blue main CP
(C2 node of kind ``main_cp``, else the first C2 node) at that hour; ``excursion_isr_loss_frac`` removes
that fraction (rounded half up) of every Blue ISR unit at Red H-hour.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from sim.core.builder import build_entities, round_half_up
from sim.core.catalog import catalog_errors, get_catalog, get_coas, get_design, get_red_oob, get_scenario
from sim.core.contracts import Category, EventType, Fidelity, Phase, RunResult, RunSpec, Side
from sim.core.frames import make_frame
from sim.core.metrics import MetricsCollector
from sim.core.registry import collect_systems
from sim.core.schemas import ForceDesign
from sim.core.world import World
from sim.fidelity.ensemble import apply_coa_overrides, params_for

_DIRTY_PHASES = (Phase.MOVEMENT, Phase.DAMAGE, Phase.LOGISTICS)


def _with_red_ew_excursion(oob: Any, params: Any, coa: Any = None) -> Any:
    """A-EW-11 (excursion red_ew): add n Red jammers to an OOB that has no EW element. They start
    with the battalion HQ, or with the COA's main effort when they are held for it (A-EW-15)."""
    n = int(round(float(getattr(params, "red_ew_jammers", 0.0))))
    if n <= 0 or any(u.role == "ew" for u in oob.units):
        return oob
    from sim.core.schemas import PositionRef, RedUnit

    hq = next((u for u in oob.units if u.role == "hq"), None)
    start = hq.start if hq else oob.units[0].start
    if float(getattr(params, "red_ew_hold", 0.0)) > 0.0 and coa is not None:
        lead = next((u for u in oob.units if u.role in ("maneuver", "armor")
                     and coa.assignments.get(u.id) == coa.main_axis), None)
        start = PositionRef(named=lead.start.named) if lead and lead.start.named else start
    unit = RedUnit(id="R_EW_EXC", name=f"EW excursion: {n} jammers (assumption, not in the package)",
                   platform="red_ew_vehicle", quantity=n, role="ew", echelon="platoon",
                   parent=hq.id if hq else None, start=PositionRef.model_validate(start.model_dump()), enabler=True,
                   notes="A-EW-11 excursion")
    return oob.model_copy(update={"units": [*oob.units, unit]})


def _refuse_enablers(oob: Any, coa: Any) -> Any:
    """Drop the enabler units this plan's higher headquarters refused (``enabler_arrivals_h`` = None)."""
    arr = dict(getattr(coa, "enabler_arrivals_h", None) or {})
    if not arr:
        return oob
    ids = {u.id for u in oob.units if u.enabler}
    unknown = set(arr) - ids - {"all"}
    if unknown:
        raise KeyError(f"enabler_arrivals_h: not enabler units of {oob.id}: {sorted(unknown)}")
    keep = [u for u in oob.units if not (u.enabler and arr.get(u.id, arr.get("all", 0.0)) is None)]
    return oob if len(keep) == len(oob.units) else oob.model_copy(update={"units": keep})


def build_world(spec: RunSpec, design: ForceDesign | dict | None = None, providers: list[str] | None = None,
                *, strict: bool = True, catalog: dict[str, Any] | None = None) -> World:
    """Build a ready-to-run world. ``strict=False`` skips unknown platform ids / invalid catalog
    files with a ``Note`` event instead of raising; ``catalog`` overrides the YAML catalog."""
    scenario = get_scenario(spec.scenario_id)
    params = params_for(spec)
    coas = get_coas(scenario)
    if spec.coa_id not in coas:
        raise KeyError(f"unknown Red COA {spec.coa_id!r}; known: {sorted(coas)}")
    coa = apply_coa_overrides(coas[spec.coa_id], spec.coa_overrides)
    oob = _with_red_ew_excursion(_refuse_enablers(get_red_oob(scenario), coa), params, coa)
    if design is None:
        design = get_design(spec.design_id, spec.scenario_id)
    elif isinstance(design, dict):
        design = ForceDesign.model_validate(design.get("design", design))
    notes: list[str] = []
    if catalog is None:
        catalog = get_catalog(strict=strict)
        if not strict:
            notes += [f"catalog file skipped: {e}" for e in catalog_errors()]
    fid = Fidelity(spec.fidelity)
    dt = spec.dt_s or (params.entity_dt_s if fid is Fidelity.ENTITY else params.aggregate_dt_s)
    t_end = float(spec.duration_h if spec.duration_h is not None else scenario.duration_h) * 3600.0
    world = World(spec=spec, params=params, scenario=scenario, design=design, coa=coa, oob=oob,
                  catalog=catalog, dt=dt, t_end=t_end)
    world.metrics = MetricsCollector(world)
    world.emit(EventType.SCENARIO_START, scenario=scenario.id, design=design.id, coa=coa.id, variant=spec.variant,
               seed=spec.seed, fidelity=fid.value, dt_s=dt, duration_s=t_end, force_scale=spec.force_scale,
               tag=spec.tag)
    notes += build_entities(world, design, oob, strict=strict)
    for n in notes:
        world.emit(EventType.NOTE, text=n)
    world.systems = collect_systems(world, providers)
    _schedule_excursions(world)
    return world


def _schedule_excursions(world: World) -> None:
    p = world.params
    if p.excursion_blue_cp_loss_h >= 0:
        nodes = [e for e in world.entities.values() if e.side is Side.BLUE and "c2_node" in e.tags]
        main = [e for e in nodes if "c2:main_cp" in e.tags] or nodes
        if main:
            world.schedule(p.excursion_blue_cp_loss_h * 3600.0, _kill_node, main[0].id)
    if p.excursion_isr_loss_frac > 0:
        h = float(getattr(world.coa, "h_hour_h", 0.0) or 0.0) * 3600.0
        world.schedule(h, _isr_loss, float(p.excursion_isr_loss_frac))


def _kill_node(world: World, eid: str) -> None:
    e = world.entities.get(eid)
    if e is not None and e.alive:
        world.queue_damage(eid, e.health.count, actor=None, cause="excursion:cp_loss")


def _isr_loss(world: World, frac: float) -> None:
    for ents in world.units.values():
        isr = [e for e in ents if e.side is Side.BLUE and e.platform.category is Category.ISR and e.alive]
        k = round_half_up(frac * sum(e.health.count for e in isr))
        for e in isr:
            if k <= 0:
                break
            n = min(k, e.health.count)
            world.queue_damage(e.id, n, actor=None, cause="excursion:isr_loss")
            k -= n


class Engine:
    def __init__(self, world: World, on_frame: Callable[[dict], None] | None = None):
        self.world = world
        world.engine = self
        self.systems = list(world.systems)
        self.on_frame = on_frame
        self.record = bool(world.spec.record_frames)
        self.frames: list[dict[str, Any]] = []
        self.frame_dt = max(float(world.spec.frame_interval_s or world.dt), world.dt)
        world.collect_engagements = self.record or on_frame is not None
        self.next_frame_t = 0.0
        self.result: RunResult | None = None
        self._t0 = time.perf_counter()
        for s in self.systems:
            s.setup(world)
        self._frame_if_due()

    def _frame_if_due(self) -> None:
        if not self.world.collect_engagements:
            return
        w = self.world
        if w.t >= self.next_frame_t - 1e-9:
            f = make_frame(w)
            if self.record:
                self.frames.append(f)
            if self.on_frame is not None:
                self.on_frame(f)
            while self.next_frame_t <= w.t + 1e-9:
                self.next_frame_t += self.frame_dt

    def step(self) -> None:
        w = self.world
        w.modifiers.new_tick()
        w.invalidate()
        w.scheduler.run_due(w.t + w.dt, w)
        dt = w.dt
        for s in self.systems:
            s.step(w, dt)
            if s.phase in _DIRTY_PHASES:
                w.invalidate()
        w.tick += 1
        self._frame_if_due()

    def run_until(self, t: float) -> None:
        w = self.world
        while w.t < t - 1e-9:
            self.step()

    def finish(self, reason: str = "time_limit") -> RunResult:
        if self.result is not None:
            return self.result
        w = self.world
        metrics = w.metrics.finalize(w)
        w.emit(EventType.SCENARIO_END, reason=reason, n_ticks=w.tick)
        self.result = RunResult(spec=w.spec, metrics=metrics, event_hash=w.bus.hexdigest(),
                                events=list(w.bus.events) if w.spec.keep_events else [],
                                frames=self.frames, wall_time_s=time.perf_counter() - self._t0, n_ticks=w.tick)
        return self.result


def run(spec: RunSpec, *, design: ForceDesign | dict | None = None, on_frame: Callable[[dict], None] | None = None,
        providers: list[str] | None = None, strict: bool = True) -> RunResult:
    t0 = time.perf_counter()
    world = build_world(spec, design=design, providers=providers, strict=strict)
    eng = Engine(world, on_frame=on_frame)
    eng.run_until(world.t_end)
    res = eng.finish()
    res.wall_time_s = time.perf_counter() - t0
    return res
