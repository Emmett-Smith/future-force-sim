"""Space ISR pass layer (``space.isr``).

Plain language: satellites image the whole AO at intervals ("passes"). Each pass is one look:

* Pass streams (each: seeded random phase, then one pass every revisit +/- jitter):
    Blue baseline (national/commercial access): EO, revisit T = ModelParams.space_isr_revisit_h.
    Blue service (only if blue_space_isr_service is bought): SAR, revisit T * service_revisit_mult
        -> with the baseline stream the combined Blue revisit halves (T/2) and SAR is added.
    Red national assets: alternating EO/SAR, revisit T * red_revisit_mult (coarser).
* EO needs daylight, cloud base >= eo_min_ceiling_m and no fog/moderate/heavy precipitation.
  SAR works at night and through cloud.
* Eligible targets: enemy land vehicle formations (units with >= min_formation_platforms alive
  vehicles, or any moving vehicle) and surface vessels. One roll per formation (unit):
      P(detect) = pd_mode * pd_mult * concealment(land cover) * (1 - prepared_pd_reduction * prepared)
* A detection becomes a report after a downlink + processing delay (uniform latency range per
  stream, e.g. 15-30 min for purchased tasking). Blue reports also wait for Blue SATCOM
  reach-back. When the report arrives the side's track is created/updated at the *image*
  position (+ ~250 m error) with quality 0.5-0.55, ``t_first`` = image time, ``t_last`` =
  ``t_shared`` = arrival time (core drops tracks ``track_timeout_s`` after ``t_last``, so the
  report time is used; staleness is carried by the low quality). A new track emits DETECTED
  (sensor ``space_sar``/``space_eo``) and TRACK_SHARED (latency_s = image-to-report delay).
  Reports older than the side's current track are ignored.
* Each pass is a theatre-wide SPACE_ISR_PASS zone (owner = affects = beneficiary side) for
  ``pass_duration_min`` (replay); detections are rolled at the first tick of the pass.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from sim.core.contracts import (
    Domain,
    EffectKind,
    EffectZone,
    Entity,
    EventType,
    MobilityClass,
    Phase,
    Side,
    TargetClass,
    Track,
)

from .common import (
    ISR_SERVICE_ID,
    SPACE_ACTOR,
    ServiceProbe,
    clamp01,
    env_state,
    param,
    publish_metric,
    rng_stream,
    space_param,
)

EO_BLOCKING_PRECIP = frozenset({"fog", "moderate", "heavy"})
VEHICLE_MCLASSES = frozenset({MobilityClass.WHEELED, MobilityClass.TRACKED, MobilityClass.SURFACE_VESSEL})


@dataclass
class PassStream:
    key: str  # "blue_baseline" | "blue_service" | "red"
    side: Side  # beneficiary (observer) side
    modes: tuple[str, ...]
    revisit_s: float
    latency_s: tuple[float, float]
    rng: np.random.Generator
    next_t: float = 0.0
    k: int = 0
    _phase: float = 0.0
    stats: dict[str, int] = field(default_factory=lambda: {"passes": 0, "usable": 0, "detections": 0})

    def schedule_next(self, jitter: float) -> None:
        """t_k = phase + k * T + U(-j, j) * T  (phase ~ U(0, T) drawn once)."""
        if self.k == 0:
            self._phase = float(self.rng.uniform(0.0, self.revisit_s))
        self.next_t = self._phase + self.k * self.revisit_s + float(self.rng.uniform(-jitter, jitter)) * self.revisit_s


def eo_usable(world: Any) -> tuple[bool, str]:
    is_night, ceiling, precip = env_state(world)
    if is_night:
        return False, "night"
    if ceiling < float(space_param(world, "isr", "eo_min_ceiling_m")):
        return False, "low_ceiling"
    if precip in EO_BLOCKING_PRECIP:
        return False, precip
    return True, ""


def _imageable(e: Entity, sea: bool) -> bool:
    if not e.alive:
        return False
    p = e.platform
    if p.domain is Domain.LAND:
        return p.target_class not in (TargetClass.PERSONNEL, TargetClass.NONE)
    return sea and p.domain is Domain.SEA


def _moving(e: Entity) -> bool:
    return bool(e.mobility is not None and e.mobility.moving and e.platform.mobility_class in VEHICLE_MCLASSES)


class SpaceISRSystem:
    name = "space.isr"
    phase = Phase.SENSING

    def __init__(self) -> None:
        self.service = ServiceProbe(ISR_SERVICE_ID)
        self.streams: list[PassStream] = []
        self._pending: list[tuple[float, int, dict[str, Any]]] = []
        self._seq = 0

    def setup(self, world: Any) -> None:
        T = 3600.0 * param(world, "space_isr_revisit_h", 2.0)
        g = "isr"
        sp = lambda k: space_param(world, g, k)  # noqa: E731
        cfg = [("blue_baseline", Side.BLUE, sp("modes_blue_baseline"), T, sp("latency_baseline_min"))]
        if self.service.active(world):
            cfg.append(("blue_service", Side.BLUE, sp("modes_blue_service"), T * float(sp("service_revisit_mult")),
                        sp("latency_service_min")))
        cfg.append(("red", Side.RED, sp("modes_red"), T * float(sp("red_revisit_mult")), sp("latency_red_min")))
        jit = float(sp("phase_jitter_frac"))
        for key, side, modes, rev, lat in cfg:
            s = PassStream(key, side, tuple(modes), rev, (60.0 * lat[0], 60.0 * lat[1]), rng_stream(world, "isr", key))
            s.schedule_next(jit)
            self.streams.append(s)
        self._jitter = jit

    # ---- per tick -----------------------------------------------------------------------
    def step(self, world: Any, dt: float) -> None:
        for s in self.streams:
            while s.next_t <= world.t:
                self._pass(world, s)
                s.k += 1
                s.schedule_next(self._jitter)
        self._deliver(world)

    def _actor(self, world: Any, s: PassStream) -> str:
        if s.key == "blue_service":
            return self.service.actor(world) or SPACE_ACTOR
        return SPACE_ACTOR

    def _pass(self, world: Any, s: PassStream) -> None:
        mode = s.modes[s.k % len(s.modes)]
        usable, reason = eo_usable(world) if mode == "eo" else (True, "")
        latency = float(s.rng.uniform(*s.latency_s))  # always drawn: stream use independent of state
        pass_id = f"space.isr.{s.key}.{mode}.{s.k}"
        dur = 60.0 * float(space_param(world, "isr", "pass_duration_min"))
        n_det = 0
        if usable:
            n_det = self._detect(world, s, mode, latency, pass_id)
        s.stats["passes"] += 1
        s.stats["usable"] += int(usable)
        s.stats["detections"] += n_det
        world.effects.add(EffectZone(
            id=pass_id, kind=EffectKind.SPACE_ISR_PASS, owner=s.side, affects=s.side, intensity=1.0,
            t_start=world.t, t_end=world.t + dur, source_entity=None,
            data={"mode": mode, "stream": s.key, "usable": usable, "reason": reason, "detections": n_det},
        ))
        world.emit(EventType.NOTE, side=s.side, actor=self._actor(world, s), pass_id=pass_id, mode=mode,
                   usable=usable, detections=n_det,
                   text=f"{s.side.value} space {mode.upper()} pass ({s.key}): "
                        + (f"{n_det} vehicles imaged, report in {latency / 60:.0f} min" if usable else f"blocked ({reason})"))
        publish_metric(world, f"isr_{s.key}", dict(s.stats))

    def _detect(self, world: Any, s: PassStream, mode: str, latency: float, pass_id: str) -> int:
        sea = bool(space_param(world, "isr", "detect_sea_surface"))
        min_n = float(space_param(world, "isr", "min_formation_platforms"))
        pd_mode = float(space_param(world, "isr", f"pd_{mode}")) * param(world, "pd_mult", 1.0)
        prep_red = float(space_param(world, "isr", "prepared_pd_reduction"))
        sigma = float(space_param(world, "isr", "loc_error_m"))
        q = float(space_param(world, "isr", f"quality_{mode}"))
        cmult = param(world, "concealment_mult", 1.0)
        terrain = getattr(world, "terrain", None)
        groups: dict[str, list[Entity]] = {}
        for e in world.alive(s.side.enemy):
            if _imageable(e, sea):
                groups.setdefault(e.unit_id, []).append(e)
        n = 0
        for unit_id in sorted(groups):
            members = sorted(groups[unit_id], key=lambda e: e.id)
            size = sum(e.health.count for e in members)
            if not (any(_moving(e) or e.platform.domain is Domain.SEA for e in members) or size >= min_n):
                continue
            conceal = prep = 0.0
            for e in members:
                c = terrain.concealment_at(e.pos.x, e.pos.y) if terrain is not None else 1.0
                conceal += e.health.count * clamp01(1.0 - (1.0 - c) * cmult)
                prep += e.health.count * min(1.0, e.posture_prepared)
            pd = clamp01(pd_mode * (conceal / size) * (1.0 - prep_red * prep / size))
            if s.rng.random() >= pd:
                continue
            for e in members:
                ex, ey = s.rng.normal(0.0, sigma, 2)
                self._seq += 1
                heapq.heappush(self._pending, (world.t + latency, self._seq, {
                    "side": s.side, "target": e.id, "x": e.pos.x + float(ex), "y": e.pos.y + float(ey),
                    "q": q, "t_image": world.t, "sensor": f"space_{mode}", "actor": self._actor(world, s),
                    "pass": pass_id,
                }))
                n += 1
        return n

    def _deliver(self, world: Any) -> None:
        needs_satcom = bool(space_param(world, "isr", "blue_delivery_needs_satcom"))
        held: list[tuple[float, int, dict[str, Any]]] = []
        while self._pending and self._pending[0][0] <= world.t:
            item = heapq.heappop(self._pending)
            r = item[2]
            if r["side"] is Side.BLUE and needs_satcom and not world.blackboard.get("space.satcom_available", True):
                held.append(item)  # reach-back down: deliver when SATCOM returns
                continue
            self._apply(world, r)
        for item in held:
            heapq.heappush(self._pending, item)

    def _apply(self, world: Any, r: dict[str, Any]) -> None:
        tgt = world.entities.get(r["target"])
        if tgt is None or not tgt.alive:
            return
        side, t = r["side"], world.t
        tracks = world.tracks.setdefault(side, {})
        tr = tracks.get(r["target"])
        latency = t - r["t_image"]
        if tr is None:
            tracks[r["target"]] = Track(target_id=r["target"], observer_side=side, x=r["x"], y=r["y"],
                                        t_first=r["t_image"], t_last=t, quality=r["q"],
                                        sensor_entity=r["actor"], t_shared=t)
            world.emit(EventType.DETECTED, side=side, actor=r["actor"], target=r["target"], sensor=r["sensor"],
                       x=r["x"], y=r["y"], quality=r["q"], t_image=r["t_image"], latency_s=latency, pass_id=r["pass"])
            world.emit(EventType.TRACK_SHARED, side=side, actor=r["actor"], target=r["target"], latency_s=latency,
                       sensor=r["sensor"])
            publish_metric(world, f"isr_new_tracks_{side.value}",
                           world.blackboard.get(f"space.isr_new_tracks_{side.value}", 0) + 1)
        elif tr.t_last < r["t_image"]:
            tr.x, tr.y, tr.quality, tr.t_last, tr.sensor_entity = r["x"], r["y"], r["q"], t, r["actor"]
            if tr.t_shared is None:
                tr.t_shared = t
                world.emit(EventType.TRACK_SHARED, side=side, actor=r["actor"], target=r["target"],
                           latency_s=latency, sensor=r["sensor"])
