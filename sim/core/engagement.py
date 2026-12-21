"""Generic engagement system (Phase.ENGAGEMENT, name ``core.engagement``).

Who may fire: every alive entity with weapons whose kind is not claimed by a domain package
(``world.claimed_kinds``), that is ready (``t >= next_ready_t``), has ammunition, a positive
rate, and engagement authority (crewed platforms always; uncrewed ones need
``autonomy.can_engage``, which the C2 package maintains from ROE / link state).

What it may fire at: a track of its side whose target is alive and inside
``[min_range_m, range_m]`` (slant range to the track position) with ``pk[target_class] > 0``,
and that is *available* to it:

* its own unit's fresh detection (``track.sensor_entity`` in the same unit and detected within
  ``track_current_s``) -- immediately; or
* a shared track (``t_shared`` set) once ``t >= t_shared + world.decision_latency(shooter)``.

If ``blackboard["c2.roe_check"]`` is a callable ``(world, shooter, weapon_spec, target) -> bool``
it must approve the target. In ENTITY mode direct-fire kinds also need line of sight. The best
target maximises ``pk x (0.2 + combat_value) x track quality`` (up to 5 candidates are tried).

How much it fires per tick:
* AGGREGATE: expected shots ``E = shots_per_hour x dt / 3600 x count``; fires ``floor(E)`` plus one
  more with probability ``E - floor(E)``.
* ENTITY: one shot interval at a time: ``max(1, floor(rate x dt / 3600))`` shots, then the weapon
  is not ready again until ``shots x 3600 / rate`` seconds later.
Shots are capped by ammunition (rounds per platform x count). INDIRECT weapons are resolved as
area fire, everything else as aimed fire (``world.resolver``). Each engagement emits ``Engaged``
(with ``latency_s = t - track.t_first`` on the first engagement of a track), adds munition cost
to the metrics and queues damage.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from sim.core.contracts import EntityStatus, EventType, Fidelity, Phase, Side, TargetClass, WeaponKind
from sim.fidelity.aggregate import LOS_WEAPON_KINDS, pk_eff

CLASSES = list(TargetClass)
CLASS_INDEX = {c: i for i, c in enumerate(CLASSES)}
_SKIP = (EntityStatus.DESTROYED, EntityStatus.GROUNDED)
_pk_rows: dict[int, tuple[Any, np.ndarray]] = {}


def pk_row(spec: Any) -> np.ndarray:
    hit = _pk_rows.get(id(spec))
    if hit is not None and hit[0] is spec:
        return hit[1]
    row = np.array([float(spec.pk.get(c.value, 0.0)) for c in CLASSES])
    _pk_rows[id(spec)] = (spec, row)
    return row


def mark_engaged(world: Any, shooter: Any, track: Any) -> float | None:
    """Record that ``shooter`` engaged ``track``; returns sensor-to-shooter latency on the
    track's first engagement (domain systems resolving claimed kinds should call this and put the
    value in their ``Engaged`` event as ``latency_s``)."""
    if track is None:
        return None
    track.engaged_by.add(shooter.id)
    if track.t_first_engaged is None:
        track.t_first_engaged = world.t
        # Sensor-to-shooter latency (D-042): measured from first detection, but not from before the Red
        # attack starts (H-hour). Otherwise a Red unit seen in its assembly area hours before it moves
        # scores as a multi-hour "latency" although nothing could or should have engaged it yet.
        t0 = float(track.t_first)
        coa = getattr(world, "coa", None)
        if coa is not None and getattr(shooter, "side", None) is not None and shooter.side.value == "blue":
            t0 = max(t0, float(getattr(coa, "h_hour_h", 0.0)) * 3600.0)
        return max(0.0, world.t - t0)
    return None


class EngagementSystem:
    name = "core.engagement"
    phase = Phase.ENGAGEMENT

    def setup(self, world: Any) -> None:
        pass

    def step(self, world: Any, dt: float) -> None:
        t = world.t
        ents = world.entities
        claimed = world.claimed_kinds
        roe = world.blackboard.get("c2.roe_check")
        roe = roe if callable(roe) else None
        ent_mode = world.fidelity is Fidelity.ENTITY
        cur_s = float(world.params.track_current_s)
        require = bool(world.params.require_track_to_engage)
        for side in (Side.BLUE, Side.RED):
            tracks = world.tracks[side]
            if not tracks:
                continue
            T = []
            for trk in tracks.values():
                tg = ents.get(trk.target_id)
                if tg is not None and tg.alive:
                    T.append((trk, tg))
            if not T:
                continue
            rows = []
            for e in world.alive(side):
                if not e.weapons or e.status in _SKIP:
                    continue
                if not e.platform.crewed and e.autonomy is not None and not e.autonomy.can_engage:
                    continue
                for ws in e.weapons:
                    sp = ws.spec
                    if sp.kind in claimed or ws.ammo <= 0 or sp.shots_per_hour <= 0 or t < ws.next_ready_t:
                        continue
                    rows.append((e, ws))
            if not rows:
                continue
            nT, nR = len(T), len(rows)
            codes: dict[str, int] = {}
            tx = np.fromiter((trk.x for trk, _ in T), float, nT)
            ty = np.fromiter((trk.y for trk, _ in T), float, nT)
            tz = np.fromiter((tg.pos.z for _, tg in T), float, nT)
            tcls = np.fromiter((CLASS_INDEX[tg.platform.target_class] for _, tg in T), np.int64, nT)
            tval = np.fromiter(((0.2 + tg.platform.combat_value) * trk.quality for trk, tg in T), float, nT)
            tsh = np.fromiter((trk.t_shared if trk.t_shared is not None else math.inf for trk, _ in T), float, nT)
            fresh = np.fromiter(((t - trk.t_last) <= cur_s for trk, _ in T), bool, nT)
            tunit = np.fromiter((codes.setdefault(ents[trk.sensor_entity].unit_id if trk.sensor_entity in ents
                                                  else "?" + trk.sensor_entity, len(codes)) for trk, _ in T),
                                np.int64, nT)
            lat_cache: dict[str, float] = {}
            sx = np.fromiter((e.pos.x for e, _ in rows), float, nR)
            sy = np.fromiter((e.pos.y for e, _ in rows), float, nR)
            sz = np.fromiter((e.pos.z for e, _ in rows), float, nR)
            rmax = np.fromiter((ws.spec.range_m for _, ws in rows), float, nR)
            rmin = np.fromiter((ws.spec.min_range_m for _, ws in rows), float, nR)
            sunit = np.fromiter((codes.get(e.unit_id, -1) for e, _ in rows), np.int64, nR)
            lat = np.fromiter((lat_cache[e.id] if e.id in lat_cache else
                               lat_cache.setdefault(e.id, world.decision_latency(e)) for e, _ in rows), float, nR)
            PK = np.stack([pk_row(ws.spec) for _, ws in rows])[:, tcls]
            d2 = (sx[:, None] - tx[None, :]) ** 2 + (sy[:, None] - ty[None, :]) ** 2 + (sz[:, None] - tz[None, :]) ** 2
            ok = (d2 <= (rmax * rmax)[:, None]) & (d2 >= (rmin * rmin)[:, None]) & (PK > 0.0)
            if require:
                own = (sunit[:, None] == tunit[None, :]) & fresh[None, :]
                ok &= own | ((tsh[None, :] + lat[:, None]) <= t + 1e-9)
            if not ok.any():
                continue
            score = np.where(ok, PK * tval[None, :], 0.0)
            for r in np.nonzero(ok.any(axis=1))[0].tolist():
                e, ws = rows[r]
                srow = score[r]
                for c in np.argsort(-srow, kind="stable")[:5].tolist():
                    if srow[c] <= 0.0:
                        break
                    trk, tg = T[c]
                    if not tg.alive:
                        continue
                    if roe is not None and not roe(world, e, ws.spec, tg):
                        continue
                    if ent_mode and ws.spec.kind in LOS_WEAPON_KINDS and not world.los(e.pos, tg.pos):
                        continue
                    self.fire(world, e, ws, trk, tg, math.sqrt(float(d2[r, c])), dt, ent_mode)
                    break

    def fire(self, world: Any, e: Any, ws: Any, trk: Any, tg: Any, rng_m: float, dt: float, ent_mode: bool) -> int:
        sp = ws.spec
        rate = sp.shots_per_hour
        cnt = max(1, e.health.count)
        if ent_mode:
            shots = max(1, int(rate * dt / 3600.0 * cnt))
            ws.next_ready_t = world.t + shots * 3600.0 / (rate * cnt)
        else:
            expct = rate * dt / 3600.0 * cnt
            shots = int(expct)
            frac = expct - shots
            if frac > 0.0 and world.rng.stream("fire", e.id).random() < frac:
                shots += 1
        if math.isfinite(ws.ammo):
            shots = min(shots, int(ws.ammo * cnt + 1e-9))
        if shots <= 0:
            return 0
        if math.isfinite(ws.ammo):
            ws.ammo = max(0.0, ws.ammo - shots / cnt)
        ws.expended += shots
        res = world.resolver
        if sp.kind is WeaponKind.INDIRECT:
            kills = res.resolve_area_fire(world, e, sp, tg, shots)
        else:
            kills = res.resolve_fire(world, e, sp, tg, shots)
        data: dict[str, Any] = {"weapon": sp.id, "kind": sp.kind.value, "range_m": rng_m, "shots": shots,
                                "pk": pk_eff(world, e, sp, tg), "kills": kills}
        latency = mark_engaged(world, e, trk)
        if latency is not None:
            data["latency_s"] = latency
        if world.metrics is not None:
            world.metrics.add_munitions(e.side, shots * sp.cost_per_shot_usd)
        world.emit(EventType.ENGAGED, side=e.side, actor=e.id, target=tg.id, **data)
        world.record_engagement(e, tg.id, sp.kind)
        if kills > 0:
            world.queue_damage(tg.id, kills, actor=e.id, cause=sp.id)
        return kills
