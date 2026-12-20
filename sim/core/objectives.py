"""Objective control, phase lines and Red penetration (Phase.OBJECTIVES, ``core.objectives``).

Evaluated every ``max(dt, 60 s)``:

* **Control.** Land combat power (``count x combat_value x (1 - 0.5 suppression)``) of each side's
  alive LAND entities within the objective radius. A Blue-held objective is seized by Red when
  ``Red > 0`` and ``Red >= seize_ratio x Blue`` holds continuously for ``seize_time_s``; Blue retakes
  it symmetrically. Every change emits ``ObjectiveStatus`` (all objectives start Blue-held).
* **Phase lines.** A phase line is crossed (once, ``PhaseLineCrossed``) when any alive Red
  maneuver / armor / recon entity is west of it (x < PL x at the entity's y, PLs being
  north-south polylines).
* **Penetration** = max over those entities of ``red_start_line_x - x`` (>= 0); as a fraction of
  the distance from the start line to Camp Oland.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from sim.core.contracts import Domain, EventType, Phase, Side
from sim.core.default_behavior import red_advancing

SAMPLE_S = 60.0


def land_power(world: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(x, y, side_code, power) of alive land entities (side 0 = Blue, 1 = Red)."""
    ents = [e for e in world.alive() if e.platform.domain is Domain.LAND and e.side is not Side.NEUTRAL]
    n = len(ents)
    x = np.fromiter((e.pos.x for e in ents), float, n)
    y = np.fromiter((e.pos.y for e in ents), float, n)
    s = np.fromiter((0 if e.side is Side.BLUE else 1 for e in ents), np.int64, n)
    p = np.fromiter((e.combat_power for e in ents), float, n)
    return x, y, s, p


class ObjectivesSystem:
    name = "core.objectives"
    phase = Phase.OBJECTIVES

    def setup(self, world: Any) -> None:
        sc = world.scenario
        self.interval = max(world.dt, SAMPLE_S)
        self.next_t = 0.0
        self.objs = list(sc.objectives)
        world.objective_control = {o.id: Side.BLUE for o in self.objs}
        self.timer: dict[str, float | None] = {o.id: None for o in self.objs}
        self.pls = []
        for pl in sorted(sc.phase_lines, key=lambda p: p.order):
            pts = sorted(pl.points, key=lambda p: p[1])
            self.pls.append((pl.id, np.array([p[1] for p in pts], float), np.array([p[0] for p in pts], float)))
        self.crossed: set[str] = set()
        self.red_adv = red_advancing(world)
        if getattr(sc, "penetration_roles", None):
            tags = tuple(f"role:{r}" for r in sc.penetration_roles)
            self.red_adv = [e for e in self.red_adv if any(t in e.tags for t in tags)]
        self.start_x = float(sc.red_start_line_x)
        camp = sc.objective(sc.camp_objective)
        # Default (notional) frame: Red attacks westward; keep the original arithmetic exactly.
        self.west = float(sc.red_advance_bearing_deg) % 360.0 == 270.0 and sc.red_start_line is None
        self.sc = sc
        if self.west:
            self.depth = max(1.0, self.start_x - float(camp.pos[0]))
        else:
            self.depth = max(1.0, sc.penetration_of(float(camp.pos[0]), float(camp.pos[1])))
            self.pl_pts = {pl.id: [tuple(p) for p in pl.points] for pl in sc.phase_lines}

    def step(self, world: Any, dt: float) -> None:
        t = world.t
        if t < self.next_t - 1e-9:
            return
        self.next_t = t + self.interval
        p = world.params
        ratio, hold = float(p.seize_ratio), float(p.seize_time_s)
        x, y, s, pw = land_power(world)
        met = world.metrics
        for o in self.objs:
            d2 = (x - o.pos[0]) ** 2 + (y - o.pos[1]) ** 2
            inside = d2 <= o.radius_m * o.radius_m
            blue = float(pw[inside & (s == 0)].sum())
            red = float(pw[inside & (s == 1)].sum())
            ctrl = world.objective_control[o.id]
            if ctrl is Side.BLUE:
                challenger, cond = Side.RED, red > 0.0 and red >= ratio * blue
            else:
                challenger, cond = Side.BLUE, blue > 0.0 and blue >= ratio * red
            if not cond:
                self.timer[o.id] = None
                continue
            t0 = self.timer[o.id]
            if t0 is None:
                self.timer[o.id] = t
                t0 = t
            if t - t0 >= hold - 1e-9:
                world.objective_control[o.id] = challenger
                self.timer[o.id] = None
                world.emit(EventType.OBJECTIVE_STATUS, side=challenger, objective=o.id,
                           controller=challenger.value, blue_power=blue, red_power=red)
                if met is not None and challenger is Side.RED and met.objective_lost_t.get(o.id) is None:
                    met.objective_lost_t[o.id] = t
        best = 0.0
        for e in self.red_adv:
            if not e.alive:
                continue
            ex, ey = e.pos.x, e.pos.y
            pen = self.start_x - ex if self.west else self.sc.penetration_of(ex, ey)
            if pen > best:
                best = pen
            for pid, ys, xs in self.pls:
                if pid in self.crossed:
                    continue
                if (ex < float(np.interp(ey, ys, xs))) if self.west else \
                        self.sc.crossed_phase_line(self.pl_pts[pid], ex, ey):
                    self.crossed.add(pid)
                    world.emit(EventType.PHASE_LINE_CROSSED, side=Side.RED, actor=e.id, phase_line=pid,
                               unit=e.unit_id, count=e.health.count, strength=world.unit_strength(e.unit_id))
                    if met is not None and met.pl_crossed.get(pid) is None:
                        met.pl_crossed[pid] = t
        if met is not None and best > met.max_pen:
            met.max_pen = best
            met.pen_frac = min(1.0, best / self.depth)
