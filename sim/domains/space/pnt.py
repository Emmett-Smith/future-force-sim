"""Space-segment PNT layer (``space.pnt``).

Plain language:
* If Blue buys ``blue_alt_pnt`` (assured / alternative PNT package) this system publishes
  ``blackboard["space.alt_pnt"] = True`` and ``["space.alt_pnt_residual"]`` = 1 -
  ModelParams.gnss_alt_pnt_mitigation (share of the GNSS-denial penalty that remains, 0.3 by
  default). cyber-ew's GNSS modifiers read the flag and apply the mitigation.
* If Red's effective EW effort e = coa.ew_intensity * ew_intensity_mult reaches
  ``coa_ew_threshold``, Red adds wide-area counter-PNT: ONE theatre-wide PNT_DEGRADED zone
  affecting Blue from (H-hour - prep_fires_h) to (H-hour + coa_duration_after_h_hour_h) with
      intensity = coa_max_intensity * (e - threshold) / (1 - threshold)   (clipped to [0, 1]).
* Split with cyber-ew (no double counting): cyber-ew owns local GNSS *jamming* zones AND the only
  GNSS PK_SHOOTER / SPEED modifiers; those combine JAMMING_GNSS and PNT_DEGRADED as
  g = 1 - (1 - I_jam)(1 - I_pnt). This package therefore registers NO modifiers; it only
  provides the PNT_DEGRADED zone and the alt-PNT flag.
"""

from __future__ import annotations

from typing import Any

from sim.core.contracts import EffectKind, EffectZone, Phase, Side

from .common import ALT_PNT_ID, ServiceProbe, clamp01, param, publish_metric, space_param


def coa_pnt_zone(world: Any) -> EffectZone | None:
    coa = getattr(world, "coa", None)
    if coa is None:
        return None
    e = float(coa.ew_intensity) * param(world, "ew_intensity_mult", 1.0)
    thr = float(space_param(world, "pnt", "coa_ew_threshold"))
    if e < thr:
        return None
    inten = clamp01(float(space_param(world, "pnt", "coa_max_intensity")) * min(1.0, (e - thr) / max(1e-9, 1.0 - thr)))
    if inten <= 0.0:
        return None
    h = 3600.0 * float(coa.h_hour_h)
    return EffectZone(
        id="space.pnt_degraded.red_coa", kind=EffectKind.PNT_DEGRADED, owner=Side.RED, affects=Side.BLUE,
        intensity=inten, t_start=max(0.0, h - 3600.0 * float(coa.prep_fires_h)),
        t_end=h + 3600.0 * float(space_param(world, "pnt", "coa_duration_after_h_hour_h")),
        data={"cause": "red_wide_area_counter_pnt", "ew_effective": round(e, 3)},
    )


class PNTSystem:
    name = "space.pnt"
    phase = Phase.ENVIRONMENT

    def __init__(self) -> None:
        self.probe = ServiceProbe(ALT_PNT_ID)
        self.degraded_s = 0.0

    def _publish(self, world: Any) -> None:
        alt = self.probe.active(world)
        world.blackboard["space.alt_pnt"] = alt
        world.blackboard["space.alt_pnt_residual"] = (
            1.0 - clamp01(param(world, "gnss_alt_pnt_mitigation", 0.7)) if alt else 1.0)

    def setup(self, world: Any) -> None:
        self._publish(world)
        self.zone = coa_pnt_zone(world)
        if self.zone is not None:
            world.effects.add(self.zone)  # registry starts / expires it on schedule

    def step(self, world: Any, dt: float) -> None:
        self._publish(world)
        if self.zone is not None and self.zone.active(world.t):
            self.degraded_s += dt
            publish_metric(world, "pnt_degraded_h", self.degraded_s / 3600.0)
