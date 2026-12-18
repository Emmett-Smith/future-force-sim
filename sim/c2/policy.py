"""Blue perception picture and Blue decision policy (option selection rules).

Blue perception (what decision-point triggers and rules may "know")
--------------------------------------------------------------------
* Red positions come only from **Blue tracks** that are not stale (age <= ``track_timeout_s``),
  never from ground truth. A track carries the target's classification, so its combat power
  (count x combat value) is used as the perceived strength.
* **Red main axis** = the Red avenue of approach (scenario land routes) carrying the most
  perceived Red maneuver combat power, attributing each track to its nearest route.
* **Phase line crossed** = tracked Red maneuver power on the Camp Oland side of the line, as a
  fraction of the Red battalion's initial maneuver power (known from intelligence on the OOB).
* **ISR coverage** of a sector = fraction of sample points (1 km grid) inside the reliable
  footprint (50% of nominal range) of at least one alive, connected Blue ground-looking sensor,
  or inside an active Blue space-ISR pass zone.
* Own-force facts (Blue strength, comms connectivity, CP status) are known directly; Red
  strength assumes accurate battle-damage assessment (ground truth) - an optimistic simplification.

Policy: options are checked in the order listed; the first option whose ``when`` rule matches
is chosen, otherwise ``default_option``. Rule keys (all keys in a rule must hold):
``red_axis`` / ``red_axis_in``, ``blue_strength_below`` / ``blue_strength_above`` (+ ``units``),
``comms_connected_below`` / ``comms_connected_above``, ``red_strength_below``,
``isr_coverage_below`` (+ ``sector``), ``c2_node_lost``, ``time_after_h`` / ``time_before_h``,
``any`` (list of rules, OR) and ``not`` (rule).
"""

from __future__ import annotations

from typing import Any

import numpy as np

from sim.c2._util import (
    dist_to_polyline_many,
    points_in_polygon,
    scenario_spec,
    sector_polygon,
    side_of_polyline_many,
)
from sim.c2.runtime import C2_CONSTANTS
from sim.core.contracts import Category, EffectKind, EntityStatus, SensorKind, Side

GROUND_SENSORS = (SensorKind.VISUAL, SensorKind.EO_IR, SensorKind.GMTI_RADAR, SensorKind.ACOUSTIC,
                  SensorKind.SPACE_EO, SensorKind.SPACE_SAR)
MODIFIER_KEYS = {"units", "sector"}
CONDITION_KEYS = {"red_axis", "red_axis_in", "blue_strength_below", "blue_strength_above", "comms_connected_below",
                  "comms_connected_above", "red_strength_below", "isr_coverage_below", "c2_node_lost",
                  "time_after_h", "time_before_h", "any", "not"}
RULE_KEYS = CONDITION_KEYS | MODIFIER_KEYS


class Perception:
    """Static geometry + per-tick cached Blue picture."""

    def __init__(self, world: Any):
        self.spec = spec = scenario_spec(world)
        self.routes = [(r.id, r.points) for r in getattr(spec, "routes", []) if r.kind != "sea"]
        camp = spec.objective(spec.camp_objective).pos if spec is not None else (0.0, 0.0)
        self.camp = (float(camp[0]), float(camp[1]))
        self._grids: dict[str, np.ndarray] = {}
        self._pic_t: float | None = None
        self._pic: dict[str, Any] = {}
        self._cov: dict[str, tuple[float, float]] = {}
        red_man = [e for e in world.entities.values() if e.side is Side.RED and e.category is Category.MANEUVER]
        self.red_initial_power = sum(e.health.initial * e.platform.combat_value for e in red_man) or 1.0
        self.unit_initial: dict[str, float] = {}
        for e in world.entities.values():
            if e.side is Side.BLUE:
                self.unit_initial[e.unit_id] = self.unit_initial.get(e.unit_id, 0.0) + e.health.initial * max(e.platform.combat_value, 1e-3)

    # ---- Red picture from Blue tracks --------------------------------------------------
    def picture(self, world: Any) -> dict[str, Any]:
        if self._pic_t == world.t:
            return self._pic
        tracks = world.tracks.get(Side.BLUE, {}) if isinstance(world.tracks, dict) else {}
        timeout = float(world.params.track_timeout_s)
        xs, ys, pw, man = [], [], [], []
        for tid in sorted(tracks):
            tr = tracks[tid]
            e = world.entities.get(tid)
            if e is None or not e.alive or world.t - tr.t_last > timeout:
                continue
            xs.append(tr.x)
            ys.append(tr.y)
            pw.append(e.combat_power)
            man.append(e.category is Category.MANEUVER)
        self._pic = {"x": np.array(xs, dtype=float), "y": np.array(ys, dtype=float), "p": np.array(pw, dtype=float),
                     "man": np.array(man, dtype=bool)}
        self._pic_t = world.t
        return self._pic

    def axis_of(self, x: np.ndarray, y: np.ndarray, p: np.ndarray) -> str | None:
        if len(x) == 0 or not self.routes:
            return None
        D = np.stack([dist_to_polyline_many(x, y, pts) for _, pts in self.routes])  # routes x tracks
        nearest = np.argmin(D, axis=0)
        power = np.bincount(nearest, weights=p, minlength=len(self.routes))
        return self.routes[int(np.argmax(power))][0] if power.max() > 0 else None

    def red_axis(self, world: Any) -> str | None:
        pic = self.picture(world)
        m = pic["man"]
        return self.axis_of(pic["x"][m], pic["y"][m], pic["p"][m])

    def crossed(self, world: Any, pl_id: str) -> tuple[float, str | None]:
        """(perceived Red maneuver power fraction beyond the phase line, axis of those tracks)."""
        pl = next((p for p in self.spec.phase_lines if p.id == pl_id), None)
        pic = self.picture(world)
        m = pic["man"]
        if pl is None or not m.any():
            return 0.0, None
        x, y, pw = pic["x"][m], pic["y"][m], pic["p"][m]
        camp_side = side_of_polyline_many(np.array([self.camp[0]]), np.array([self.camp[1]]), pl.points)[0]
        beyond = side_of_polyline_many(x, y, pl.points) == camp_side
        frac = float(pw[beyond].sum()) / self.red_initial_power
        return frac, self.axis_of(x[beyond], y[beyond], pw[beyond])

    def power_in_sector(self, world: Any, sector: str, west_of_x: float | None = None) -> tuple[float, str | None]:
        poly = sector_polygon(self.spec, sector)
        pic = self.picture(world)
        m = pic["man"].copy()
        if poly is None or not m.any():
            return 0.0, None
        m &= points_in_polygon(pic["x"], pic["y"], poly)
        if west_of_x is not None:
            m &= pic["x"] <= west_of_x
        return float(pic["p"][m].sum()), self.axis_of(pic["x"][m], pic["y"][m], pic["p"][m])

    # ---- ISR coverage -----------------------------------------------------------------
    def _grid(self, sector: str | None) -> np.ndarray:
        key = sector or "_AO"
        if key not in self._grids:
            step = C2_CONSTANTS.isr_grid_m
            if sector:
                poly = sector_polygon(self.spec, sector) or []
            else:
                w, h = self.spec.extent.width_m, self.spec.extent.height_m
                poly = [(0, 0), (w, 0), (w, h), (0, h)]
            if not poly:
                self._grids[key] = np.zeros((0, 2))
                return self._grids[key]
            xs = [p[0] for p in poly]
            ys = [p[1] for p in poly]
            gx, gy = np.meshgrid(np.arange(min(xs) + step / 2, max(xs), step), np.arange(min(ys) + step / 2, max(ys), step))
            gx, gy = gx.ravel(), gy.ravel()
            inside = points_in_polygon(gx, gy, poly)
            self._grids[key] = np.stack([gx[inside], gy[inside]], axis=1)
        return self._grids[key]

    def coverage(self, world: Any, sector: str | None) -> float:
        key = sector or "_AO"
        cached = self._cov.get(key)
        if cached and world.t - cached[0] < C2_CONSTANTS.coverage_cache_s - 1e-6:
            return cached[1]
        G = self._grid(sector)
        if len(G) == 0:
            return 1.0
        env = getattr(world, "env", None)
        vis = min(1.0, float(getattr(env, "visibility_km", 99.0)) / float(world.params.visibility_ref_km))
        night = bool(getattr(env, "is_night", False))
        sx, sy, sr = [], [], []
        for eid in sorted(world.entities):
            e = world.entities[eid]
            if e.side is not Side.BLUE or not e.alive or not e.sensors:
                continue
            if e.status in (EntityStatus.GROUNDED, EntityStatus.RTB, EntityStatus.DESTROYED, EntityStatus.RESERVE):
                continue
            if e.comms is not None and not e.comms.connected:
                continue
            r = 0.0
            for s in e.sensors:
                sp = s.spec
                if not s.active or sp.kind not in GROUND_SENSORS or sp.kind in (SensorKind.SPACE_EO, SensorKind.SPACE_SAR):
                    continue
                if sp.detects and "land" not in sp.detects:
                    continue
                f = 1.0
                if sp.kind in (SensorKind.VISUAL, SensorKind.EO_IR):
                    f *= vis
                if night and sp.kind is SensorKind.VISUAL:
                    f *= float(world.params.night_visual_mult)
                elif night and sp.kind is SensorKind.EO_IR:
                    f *= float(world.params.night_eoir_mult)
                r = max(r, sp.range_m * C2_CONSTANTS.isr_footprint_frac * f)
            if r > 0:
                sx.append(e.pos.x)
                sy.append(e.pos.y)
                sr.append(r)
        covered = np.zeros(len(G), dtype=bool)
        if sx:
            S = np.array([sx, sy, sr]).T
            for k in range(0, len(S), 64):
                blk = S[k:k + 64]
                d2 = (G[:, 0:1] - blk[:, 0][None, :]) ** 2 + (G[:, 1:2] - blk[:, 1][None, :]) ** 2
                covered |= np.any(d2 <= (blk[:, 2][None, :]) ** 2, axis=1)
        try:
            for z in world.effects.zones(EffectKind.SPACE_ISR_PASS, world.t):
                if z.affects is Side.BLUE and z.active(world.t):
                    if z.center is None:
                        covered[:] = True
                    else:
                        covered |= (G[:, 0] - z.center[0]) ** 2 + (G[:, 1] - z.center[1]) ** 2 <= z.radius_m ** 2
        except Exception:  # noqa: BLE001
            pass
        val = float(covered.mean())
        self._cov[key] = (world.t, val)
        return val

    # ---- own force / Red BDA -----------------------------------------------------------
    def blue_strength(self, world: Any, units: list[str] | None) -> float:
        cur = ini = 0.0
        for e in world.entities.values():
            if e.side is not Side.BLUE:
                continue
            if units and e.unit_id not in units:
                continue
            if not units and e.category is not Category.MANEUVER:
                continue
            w = max(e.platform.combat_value, 1e-3)
            cur += (e.health.count if e.alive else 0) * w
            ini += e.health.initial * w
        return cur / ini if ini > 0 else 1.0

    def red_strength(self, world: Any) -> float:
        cur = sum(e.health.count * e.platform.combat_value for e in world.entities.values()
                  if e.side is Side.RED and e.category is Category.MANEUVER and e.alive)
        return cur / self.red_initial_power


def rule_matches(rule: dict[str, Any], world: Any, perc: Perception, detail: dict[str, Any]) -> bool:
    """Evaluate a ``when`` rule (all condition keys must hold; unknown keys never match)."""
    if not rule:
        return False
    rt = getattr(world, "c2", None)
    for k, v in rule.items():
        if k in MODIFIER_KEYS:
            continue
        if k not in CONDITION_KEYS:
            return False
        if k in ("red_axis", "red_axis_in"):
            axis = detail.get("axis") or perc.red_axis(world)
            ok = axis == v if k == "red_axis" else axis in (v or [])
        elif k == "blue_strength_below":
            ok = perc.blue_strength(world, rule.get("units")) < float(v)
        elif k == "blue_strength_above":
            ok = perc.blue_strength(world, rule.get("units")) > float(v)
        elif k == "comms_connected_below":
            ok = (rt.connected_frac if rt else 1.0) < float(v)
        elif k == "comms_connected_above":
            ok = (rt.connected_frac if rt else 1.0) > float(v)
        elif k == "red_strength_below":
            ok = perc.red_strength(world) < float(v)
        elif k == "isr_coverage_below":
            ok = perc.coverage(world, rule.get("sector")) < float(v)
        elif k == "c2_node_lost":
            ok = not (rt and rt.node_available(str(v)))
        elif k == "time_after_h":
            ok = world.t >= float(v) * 3600
        elif k == "time_before_h":
            ok = world.t < float(v) * 3600
        elif k == "any":
            ok = any(rule_matches(r, world, perc, detail) for r in (v or []))
        elif k == "not":
            ok = not rule_matches(v, world, perc, detail)
        else:  # pragma: no cover
            ok = False
        if not ok:
            return False
    return any(k in CONDITION_KEYS for k in rule)


def choose_option(dp: Any, world: Any, perc: Perception, detail: dict[str, Any]) -> tuple[Any, str]:
    """Blue policy: first option whose ``when`` rule matches, else the default option."""
    for opt in dp.options:
        if opt.when and rule_matches(opt.when, world, perc, detail):
            return opt, "rule"
    return next(o for o in dp.options if o.id == dp.default_option), "default"
