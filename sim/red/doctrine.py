"""Red doctrine constants (NOTIONAL) for the mechanized-battalion offensive.

These are behaviour-rule constants of the Red doctrine model, not physical parameters of any
platform. They are all notional (chosen to be plausible for a generic mechanized battalion
attack; no verified source) and are listed with ids RD-xx for ASSUMPTIONS.md. Global knobs
that ensemble variants / sensitivity analysis vary are in ``schemas.ModelParams``
(``red_unit_breakpoint``, ``red_force_breakpoint``, ``red_speed_mult``, ``red_uas_mult``,
``red_fires_mult``, ``seize_time_s``); COA-level knobs are ``schemas.RedCOA`` fields.

Speed factors multiply the platform's terrain speed (road speed on roads) through the
``ModChannel.SPEED`` modifier ``red.formation`` together with ``coa.speed_mult`` and
``params.red_speed_mult``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class RedDoctrine:
    # --- formations: speed (fraction of platform speed) -------------------------------------
    march_speed_factor: float = 0.55  # RD-01 road column average incl. spacing/halts (~30 km/h IFV)
    approach_speed_factor_deliberate: float = 0.075  # D-044: quartered toward ATP 5-0.2-1 Table D-5 opposed rates (0.6-1.5 km/h)  # RD-02 deployed, bounding, deliberate attack
    approach_speed_factor_hasty: float = 0.11  # RD-03 deployed, hasty attack (less coordination)
    assault_speed_factor: float = 0.0625  # RD-04 assault formation, dismounts with vehicles
    # --- formations: detectability (DETECT_TARGET factor on Red entities) --------------------
    detect_march: float = 1.3  # RD-05 dense road column is easy to see/cue
    detect_approach: float = 1.0  # RD-06 deployed
    detect_assault: float = 0.9  # RD-07 dispersed assault formation, smoke/fire & movement
    detect_halted_cover: float = 0.8  # RD-08 halted/assembled in forest or urban (hasty camouflage)
    # --- triggers -------------------------------------------------------------------------
    approach_trigger_m: float = 6000.0  # RD-09 deploy when a Blue ground track is this close
    approach_pl_order: int = 2  # RD-10 ... or once past this phase line (order 2 = PL BRAVO)
    assault_trigger_m: float = 2000.0  # RD-11 assault when objective/enemy within this distance
    objective_route_tol_m: float = 3000.0  # RD-12 objective counts as "on the axis" within this
    consolidate_min_s: float = 1800.0  # RD-13 minimum consolidation time on an objective
    consolidate_seize_mult: float = 1.2  # RD-13b consolidation = max(min, mult x params.seize_time_s)
    # --- reactions ------------------------------------------------------------------------
    ground_time_s: float = 600.0  # RD-14 company goes to ground after taking losses
    sync_lead_m: float = 2000.0  # RD-15 deliberate: max lead over the slowest adjacent axis
    sync_max_wait_s: float = 1800.0  # RD-16 deliberate: max wait for adjacent axis per phase line
    withdraw_dist_m: float = 4000.0  # RD-17 withdrawal distance after battalion culmination
    feint_limit_pl_order: int = 3  # RD-18 feint stops (fixes) at this phase line (PL CHARLIE)
    # --- obstacles & gaps -----------------------------------------------------------------
    bridge_corridor_m: float = 600.0  # RD-19 bridge within this distance of the route = on route
    gap_crossing_s: float = 7200.0  # RD-20 engineer gap crossing time at a destroyed bridge
    engineer_reach_m: float = 1500.0  # RD-21 engineers "at" a bridge / obstacle within this
    bridge_wait_max_s: float = 3600.0  # RD-22 non-main axis / no engineers: wait at most this, then reroute
    # --- recon & followers (distance along the main axis relative to the lead company) ----
    recon_lead_h: float = 0.5  # RD-23 recon departs this long before H-hour
    recon_max_lead_m: float = 5000.0  # RD-24 recon stays at most this far ahead of the lead company
    recon_standoff_m: float = 2500.0  # RD-25 recon halts (observes) this close to a Blue track
    follow_gap_m: dict[str, float] = field(default_factory=lambda: {  # RD-26
        "engineer": 1000.0, "manpads": 1500.0, "air_defense": 2000.0, "mortar": 2500.0,
        "ew": 3000.0, "hq": 4000.0,
    })
    fires_displace_frac: float = 0.75  # RD-27 artillery displaces when lead company beyond this x range
    fires_standoff_frac: float = 0.40  # RD-28 ... to a point this fraction of range behind the lead
    # --- supporting assets ----------------------------------------------------------------
    isr_lead_h: float = 1.0  # RD-29 ISR UAS launch this long before the prep-fires window
    isr_ahead_m: float = 8000.0  # RD-30 ISR screens this far ahead of each axis' lead company
    lm_max_launch_rate_per_h: float = 12.0  # RD-31 LM launches per hour at intensity 1.0 (x red_uas_mult)
    strike_ahead_m: float = 4000.0  # RD-32 fires/helo/EW aim point ahead of the main-axis lead
    helo_delay_h: float = 0.0  # RD-33 attack helicopters committed this long after H-hour
    mine_lead_h: float = 2.0  # RD-34 minelayer sails this long before H-hour
    tasking_interval_s: float = 30.0  # RD-35 support-asset re-tasking / follower update interval
    route_join_tol_m: float = 300.0  # RD-36 entity farther than this from its route joins via pathing
    # --- in-run adaptation (thresholds/boost in ModelParams A-RED-08..10) ------------------
    adapt_progress_m: float = 500.0  # RD-37 main-effort lead must gain this much to count as progress
    adapt_corridor_m: float = 3000.0  # RD-38 Blue tracks within this of a route count against that axis
    adapt_depth_tie_m: float = 2000.0  # RD-39 axes within this of the deepest penetration are compared on observed Blue

    def as_dict(self) -> dict:
        return asdict(self)


DOCTRINE = RedDoctrine()

#: Assumption-table rows (id, field, description) for docs-evidence / ASSUMPTIONS.md.
DOCTRINE_ASSUMPTIONS: list[tuple[str, str, str]] = [
    ("RD-01", "march_speed_factor", "Road-column average speed as a fraction of vehicle road speed"),
    ("RD-02", "approach_speed_factor_deliberate", "Deployed approach speed fraction, deliberate attack"),
    ("RD-03", "approach_speed_factor_hasty", "Deployed approach speed fraction, hasty attack"),
    ("RD-04", "assault_speed_factor", "Assault speed fraction"),
    ("RD-05", "detect_march", "Detectability multiplier for a road column"),
    ("RD-06", "detect_approach", "Detectability multiplier, deployed approach"),
    ("RD-07", "detect_assault", "Detectability multiplier, dispersed assault"),
    ("RD-08", "detect_halted_cover", "Detectability multiplier, halted in forest/urban"),
    ("RD-09", "approach_trigger_m", "Distance to a known Blue ground track that triggers deployment"),
    ("RD-10", "approach_pl_order", "Phase line after which Red deploys regardless of contact"),
    ("RD-11", "assault_trigger_m", "Distance to objective/enemy that triggers the assault"),
    ("RD-12", "objective_route_tol_m", "Max distance of an objective from an axis to be pursued on it"),
    ("RD-13", "consolidate_min_s", "Minimum consolidation time on an objective"),
    ("RD-14", "ground_time_s", "Time a company goes to ground after taking losses"),
    ("RD-15", "sync_lead_m", "Deliberate attack: max lead over the slowest adjacent axis"),
    ("RD-16", "sync_max_wait_s", "Deliberate attack: max synchronisation wait per phase line"),
    ("RD-17", "withdraw_dist_m", "Withdrawal distance after battalion culmination"),
    ("RD-18", "feint_limit_pl_order", "Phase line at which a feint halts"),
    ("RD-19", "bridge_corridor_m", "Bridge counts as on-route within this distance"),
    ("RD-20", "gap_crossing_s", "Engineer gap-crossing time at a destroyed bridge"),
    ("RD-21", "engineer_reach_m", "Engineer proximity required to start a gap crossing"),
    ("RD-22", "bridge_wait_max_s", "Max wait at a destroyed bridge before rerouting"),
    ("RD-23", "recon_lead_h", "Recon departs this long before H-hour"),
    ("RD-24", "recon_max_lead_m", "Max recon lead over the lead company"),
    ("RD-25", "recon_standoff_m", "Recon halts this close to a Blue track"),
    ("RD-26", "follow_gap_m", "Follow distances behind the main-axis lead company by role"),
    ("RD-27", "fires_displace_frac", "Artillery displaces forward beyond this fraction of max range"),
    ("RD-28", "fires_standoff_frac", "Artillery displaces to this fraction of range behind the lead"),
    ("RD-29", "isr_lead_h", "ISR UAS launch lead time before preparatory fires"),
    ("RD-30", "isr_ahead_m", "ISR screen distance ahead of each axis' lead company"),
    ("RD-31", "lm_max_launch_rate_per_h", "Loitering-munition launch rate at intensity 1.0"),
    ("RD-32", "strike_ahead_m", "Aim point of fires/helo/EW ahead of the main-axis lead"),
    ("RD-33", "helo_delay_h", "Attack helicopter commitment delay after H-hour"),
    ("RD-34", "mine_lead_h", "Minelayer departure lead time before H-hour"),
    ("RD-37", "adapt_progress_m", "Main-effort advance that counts as progress for the re-plan stall test"),
    ("RD-38", "adapt_corridor_m", "Corridor either side of a route in which observed Blue counts against that axis"),
    ("RD-39", "adapt_depth_tie_m", "Re-plan: axes within this of the deepest penetration are compared on observed Blue strength"),
]
