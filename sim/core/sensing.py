"""Generic sensing system (Phase.SENSING, name ``core.sensing``).

Each tick, for each side:

1. Track maintenance: a track not re-detected for ``track_timeout_s`` is dropped (``TrackLost``);
   tracks on destroyed targets are dropped silently (the ``Destroyed`` event covers them).
2. Every active sensor whose scan time has come contributes one observer row with
   ``looks`` = number of scan instants (every ``scan_interval_s``) inside this tick.
3. Candidate targets are all alive enemy entities in detectable domains; the observer x target
   detection-probability matrix is computed vectorised with the fidelity model
   (``sim.fidelity.aggregate.detect_matrix``; equations there). Pairs outside a sensor's
   effective range get probability 0, so the matrix acts as the spatial filter.
4. One uniform draw per (sensor, target, tick) from ``world.rng.hash_uniform("sense", ...)``;
   a draw below P is a detection. In ENTITY mode a detection also needs terrain line of sight
   (checked lazily, only for would-be detections). The first successful observer (in entity
   order) updates the side's track on that target: position, ``t_last``, quality (= P of that
   look, floored at 0.3) and ``sensor_entity``. A new track emits ``Detected``.
5. Default track sharing: if no C2 package installed fusion for the side
   (``blackboard["c2.fusion_installed"]`` for Blue, ``["red.fusion_installed"]`` for Red), each new
   track reaches the network ``comms_hop_latency_s + c2_processing_s`` after first detection
   (scheduled event; sets ``track.t_shared`` and emits ``TrackShared``).
"""

from __future__ import annotations

from typing import Any

import numpy as np

from sim.core.contracts import EntityStatus, EventType, Fidelity, Phase, Side, TargetClass, Track
from sim.fidelity.aggregate import DOMAIN_BIT, LOS_KINDS, ObsRows, TgtCols, detect_matrix

_NO_SENSE = (EntityStatus.DESTROYED, EntityStatus.GROUNDED)


def _share(world: Any, side: Side, target_id: str, trk: Track, t_share: float) -> None:
    cur = world.tracks[side].get(target_id)
    if cur is trk and trk.t_shared is None:
        trk.t_shared = t_share
        world.emit(EventType.TRACK_SHARED, side=side, actor=trk.sensor_entity, target=target_id,
                   latency_s=t_share - trk.t_first)


class SensingSystem:
    name = "core.sensing"
    phase = Phase.SENSING

    def __init__(self) -> None:
        self.default_fusion = {Side.BLUE: True, Side.RED: True}
        self._static: dict[Side, tuple] = {}

    def setup(self, world: Any) -> None:
        bb = world.blackboard
        self.default_fusion = {Side.BLUE: not bb.get("c2.fusion_installed"),
                               Side.RED: not bb.get("red.fusion_installed")}

    def step(self, world: Any, dt: float) -> None:
        t = world.t
        ents = world.entities
        timeout = float(world.params.track_timeout_s)
        alive = world.alive()
        for side in (Side.BLUE, Side.RED):
            tracks = world.tracks[side]
            if tracks:
                drop = []
                for tid, trk in tracks.items():
                    tg = ents.get(tid)
                    if tg is None or not tg.alive:
                        drop.append((tid, False))
                    elif t - trk.t_last > timeout:
                        drop.append((tid, True))
                for tid, lost in drop:
                    trk = tracks.pop(tid)
                    if lost:
                        world.emit(EventType.TRACK_LOST, side=side, actor=trk.sensor_entity, target=tid,
                                   age_s=t - trk.t_last)
            rows: list[tuple[Any, Any, float]] = []
            sidx: list[int] = []
            t_hi = t + dt - 1e-9
            for e in alive:
                if e.side is not side or not e.sensors or e.status in _NO_SENSE:
                    continue
                for i, s in enumerate(e.sensors):
                    if not s.active:
                        continue
                    if s.next_scan_t < t:
                        s.next_scan_t = t
                    n = 0
                    iv = s.spec.scan_interval_s
                    while s.next_scan_t < t_hi:
                        n += 1
                        s.next_scan_t += iv
                    if n:
                        rows.append((e, s.spec, float(n)))
                        sidx.append(i)
            if not rows:
                continue
            enemy = side.enemy
            tg = [e for e in alive if e.side is enemy and DOMAIN_BIT[e.platform.domain]
                  and e.platform.target_class is not TargetClass.NONE]
            if not tg:
                continue
            obs = ObsRows(world, rows, sidx)
            ids = tuple(e.id for e in tg)
            hit = self._static.get(side)
            if hit is None or hit[0] != ids:
                hit = (ids, TgtCols.static_cols(world, tg))
                self._static[side] = hit
            tgt = TgtCols(world, tg, hit[1])
            _p, P = detect_matrix(world, obs, tgt)
            U = world.rng.hash_uniform("sense", obs.keys[:, None], tgt.keys[None, :], world.tick)
            succ = U < P
            cols = np.nonzero(succ.any(axis=0))[0]
            if not len(cols):
                continue
            ent_mode = world.fidelity is Fidelity.ENTITY
            q_exp = float(world.params.track_quality_window_s) / dt if dt > 0 else 1.0  # A-DET-09
            for c in cols.tolist():
                target = tg[c]
                for r in np.nonzero(succ[:, c])[0].tolist():
                    o = obs.ents[r]
                    if ent_mode and obs.specs[r].kind in LOS_KINDS and not world.los(o.pos, target.pos):
                        continue
                    pq = float(P[r, c])
                    if q_exp != 1.0:  # quality = P(detected within the quality window), tick-independent
                        pq = 1.0 - (1.0 - pq) ** q_exp
                    self._detect(world, side, o, obs.specs[r], target, pq)
                    break

    def _detect(self, world: Any, side: Side, obs: Any, spec: Any, target: Any, P: float) -> None:
        t = world.t
        tracks = world.tracks[side]
        q = max(0.3, min(1.0, P))
        trk = tracks.get(target.id)
        if trk is None:
            trk = Track(target_id=target.id, observer_side=side, x=target.pos.x, y=target.pos.y,
                        t_first=t, t_last=t, quality=q, sensor_entity=obs.id)
            tracks[target.id] = trk
            world.emit(EventType.DETECTED, side=side, actor=obs.id, target=target.id, sensor=spec.kind.value,
                       x=target.pos.x, y=target.pos.y, quality=q, unit=target.unit_id)
            if self.default_fusion.get(side):
                p = world.params
                ts = t + float(p.comms_hop_latency_s) + float(p.c2_processing_s)
                world.schedule(ts, _share, side, target.id, trk, ts)
        else:
            trk.x, trk.y, trk.t_last, trk.quality, trk.sensor_entity = target.pos.x, target.pos.y, t, q, obs.id
