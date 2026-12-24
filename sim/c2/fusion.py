"""Track sharing / kill-chain latency (``c2.fusion``, Phase.FUSION).

Plain-language model
--------------------
A Blue detection is first known only to the sensor that made it. It reaches the rest of the
force when it has travelled to the command network and been processed:

    t_shared = t_report + latency(sensor -> root CP) + c2_processing_s

``t_report`` is the detection time, or the moment the sensor regained its link if it was cut
off when it detected the target (tracks from disconnected sensors stay local until then).
Operator workload (A-C2-31..33): if the sensor is an uncrewed system supervised by a human
operator (human-directed, HITL or HOTL) the processing term becomes
``c2_processing_s x supervision_load`` -- an overloaded operator pool notices, classifies and
reports what its drones see more slowly (``world.c2.supervision_load``, see ``autonomy.py``).
Crewed and autonomous sensors are unaffected.
The engine lets another shooter use the track once ``t >= t_shared + its decision latency``;
the ROE check (``autonomy.roe_check``) additionally requires a shooter that relies on a shared
track to be connected and adds the root->shooter latency, so the full chain is
sensor -> C2 -> shooter. TRACK_SHARED is emitted on the first tick at which the track is
available (data ``latency_s`` = t_shared - t_report).

Red side (simplified, documented): Red tracks are shared after a fixed 120 s, x2 if the Red HQ
is lost, and not at all while the Red sensor's own link is jammed below the loss threshold.
Position updates of an already-shared track are assumed to flow continuously.
"""

from __future__ import annotations

from typing import Any

from sim.c2.runtime import C2_CONSTANTS, C2Runtime
from sim.core.contracts import AutonomyLevel, EventType, Phase, Side

_SUPERVISED_LEVELS = (AutonomyLevel.HUMAN_DIRECTED, AutonomyLevel.HUMAN_IN_THE_LOOP, AutonomyLevel.HUMAN_ON_THE_LOOP)


class FusionSystem:
    name = "c2.fusion"
    phase = Phase.FUSION

    def __init__(self, runtime: C2Runtime):
        self.rt = runtime
        self._pending: dict[tuple[str, str], float] = {}  # (side, target) -> t_report
        self._emitted: set[tuple[str, str, float]] = set()

    def setup(self, world: Any) -> None:
        self._lat: list[float] = []

    def step(self, world: Any, dt: float) -> None:
        t = world.t
        p = world.params
        for side in (Side.BLUE, Side.RED):
            tracks = world.tracks.get(side, {}) if isinstance(world.tracks, dict) else {}
            for tid in sorted(tracks):
                tr = tracks[tid]
                key = (side.value, tid)
                if tr.t_shared is None:
                    sensor = world.entities.get(tr.sensor_entity)
                    if side is Side.BLUE:
                        ok, lat, t0 = self._blue_report(world, sensor, tr)
                        if not ok:
                            continue
                        tr.t_shared = t0 + lat + float(p.c2_processing_s) * self._operator_factor(sensor)
                    else:
                        if sensor is not None and sensor.comms is not None and not sensor.comms.connected:
                            continue
                        lat = C2_CONSTANTS.red_share_latency_s * float(self.rt.red_c2_factor)
                        t0 = tr.t_first
                        if world.blackboard.get("red.radio_silence"):  # A-EW-16/17
                            lat += float(p.red_silence_share_delay_s)
                        tr.t_shared = t0 + lat
                    self._pending[key] = t0
                if key in self._pending and t >= tr.t_shared - 1e-9:
                    t0 = self._pending.pop(key)
                    sig = (side.value, tid, round(tr.t_shared, 3))
                    if sig in self._emitted:
                        continue
                    self._emitted.add(sig)
                    latency = tr.t_shared - t0
                    if side is Side.BLUE:
                        self._lat.append(latency)
                        self.rt.bump("tracks_shared")
                    world.emit(EventType.TRACK_SHARED, side=side, actor=tr.sensor_entity, target=tid,
                               latency_s=latency, t_shared=tr.t_shared)
        if self._lat:
            from sim.c2._util import run_metrics

            m = run_metrics(world)
            if m is not None:
                m.extra["c2.mean_track_share_latency_s"] = sum(self._lat) / len(self._lat)
                m.extra["c2.tracks_shared"] = len(self._lat)

    def _operator_factor(self, sensor: Any) -> float:
        """Supervision-load factor on processing time for operator-supervised uncrewed sensors."""
        load = float(getattr(self.rt, "supervision_load", 1.0))
        if load <= 1.0 or sensor is None or sensor.crewed or sensor.autonomy is None:
            return 1.0
        return load if sensor.autonomy.level in _SUPERVISED_LEVELS else 1.0

    def _blue_report(self, world: Any, sensor: Any, tr: Any) -> tuple[bool, float, float]:
        """(can report now, sensor->root latency, report time)."""
        if sensor is None:
            return False, 0.0, 0.0
        if sensor.comms is None:  # no comms component modelled => organic reporting via parent
            return True, float(world.params.comms_hop_latency_s), tr.t_first
        if not sensor.comms.connected:
            return False, 0.0, 0.0
        since = self.rt.connected_since.get(sensor.id, tr.t_first)
        t0 = max(tr.t_first, since)
        return True, float(sensor.comms.latency_s), t0
