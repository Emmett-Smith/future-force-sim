"""SATCOM availability layer (``space.satcom``).

Plain language: Blue's satellite communications are either UP or DOWN each tick. Outages come
and go like a two-state Markov chain whose long-run share of UP time equals the target
availability A:

    A_base = ModelParams.satcom_availability                      (A-SP-02)
    A_svc  = 1 - (1 - A_base) * pleo_unavailability_mult          if blue_pleo_satcom is bought
    A      = A_svc * (1 - jam_sensitivity * J_cp)                  J_cp = Red comms-jamming at the CP
    per tick:  P(DOWN -> UP) = b = 1 - exp(-dt / mean_outage)
               P(UP -> DOWN) = a = b * (1 - A) / A                 (so the stationary UP share = A)

Proliferated-LEO (PLEO) terminals also shorten outages, are less sensitive to jamming and cut
latency. Published every tick for c2-autonomy (SATCOM links) and others:
``blackboard["space.satcom_available"]`` (bool), ``["space.satcom_latency_s"]``,
``["space.satcom_availability"]`` (target A this tick) and ``["space.pleo_satcom"]``.
Each outage is a theatre-wide SATCOM_OUTAGE zone (affects Blue) for the replay.
"""

from __future__ import annotations

import math
from typing import Any

from sim.core.contracts import Category, EffectKind, EffectZone, Phase, Side

from .common import (
    PLEO_SATCOM_ID,
    ServiceProbe,
    clamp01,
    named_position,
    param,
    publish_metric,
    rng_stream,
    space_param,
)


class SatcomSystem:
    name = "space.satcom"
    phase = Phase.ENVIRONMENT

    def __init__(self) -> None:
        self.pleo_probe = ServiceProbe(PLEO_SATCOM_ID)
        self.up = True
        self.n_up = 0
        self.n_ticks = 0
        self.n_outages = 0
        self._zone_id: str | None = None
        self._first = True

    # ---- model ---------------------------------------------------------------------------
    def _jam_at_cp(self, world: Any) -> float:
        pts = [(e.pos.x, e.pos.y) for e in world.alive(Side.BLUE) if e.platform.category is Category.C2]
        if not pts:
            cp = named_position(world, "CP_MAIN")
            pts = [cp] if cp else []
        eff = world.effects
        return max((eff.intensity(EffectKind.JAMMING_COMMS, x, y, Side.BLUE, world.t) for x, y in pts), default=0.0)

    def target_availability(self, world: Any) -> tuple[float, float]:
        """(A, J_cp) for this tick."""
        a = clamp01(param(world, "satcom_availability", 0.95))
        g = "satcom"
        if self.pleo:
            a = 1.0 - (1.0 - a) * float(space_param(world, g, "pleo_unavailability_mult"))
            sens = float(space_param(world, g, "pleo_jam_sensitivity"))
        else:
            sens = float(space_param(world, g, "jam_sensitivity"))
        j = clamp01(self._jam_at_cp(world))
        return max(0.01, clamp01(a * (1.0 - sens * j))), j

    def _publish(self, world: Any, a: float) -> None:
        bb = world.blackboard
        bb["space.satcom_available"] = self.up and not bb.get("excursion.space_lost")
        bb["space.satcom_latency_s"] = float(space_param(world, "satcom", "pleo_latency_s" if self.pleo else "latency_s"))
        bb["space.satcom_availability"] = a
        bb["space.pleo_satcom"] = self.pleo

    # ---- System protocol -----------------------------------------------------------------
    def setup(self, world: Any) -> None:
        self.rng = rng_stream(world, "satcom")
        self.pleo = self.pleo_probe.active(world)
        a, _ = self.target_availability(world)
        self.up = bool(self.rng.random() < a)  # start from the stationary distribution
        self._publish(world, a)

    def step(self, world: Any, dt: float) -> None:
        a, j = self.target_availability(world)
        u = self.rng.random()  # exactly one draw per tick (stable stream)
        if self._first:
            self._first = False
            if not self.up:
                self._start_outage(world, a, j)
        else:
            mean_s = 60.0 * float(space_param(world, "satcom", "pleo_mean_outage_min" if self.pleo else "mean_outage_min"))
            b = 1.0 - math.exp(-dt / mean_s)
            p_down = min(1.0, b * (1.0 - a) / a)
            if self.up and u < p_down:
                self.up = False
                self._start_outage(world, a, j)
            elif not self.up and u < b:
                self.up = True
                if self._zone_id:
                    world.effects.remove(self._zone_id)
                    self._zone_id = None
        self.n_ticks += 1
        self.n_up += int(self.up)
        self._publish(world, a)
        publish_metric(world, "satcom_uptime_frac", self.n_up / self.n_ticks)
        publish_metric(world, "satcom_outages", self.n_outages)

    def _start_outage(self, world: Any, a: float, j: float) -> None:
        self.n_outages += 1
        self._zone_id = f"space.satcom_outage.{self.n_outages}"
        contested = j > 0.05
        world.effects.add(EffectZone(
            id=self._zone_id, kind=EffectKind.SATCOM_OUTAGE, owner=Side.RED if contested else Side.NEUTRAL,
            affects=Side.BLUE, intensity=1.0, t_start=world.t,
            data={"cause": "contested" if contested else "natural", "service": "pleo" if self.pleo else "legacy",
                  "availability": round(a, 3)},
        ))
