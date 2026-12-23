# Red force model (red-ai)

Code: `sim/red/` (`coa.py` allocation, `behavior.py` COA execution, `doctrine.py` constants,
`adaptive.py` worst-case search, `llm_planner.py` optional planner). Catalog:
`data/platforms/red.yaml`. Tests: `tests/red/`.

## 1. Catalog (`data/platforms/red.yaml`)
19 generic threat classes, one per OOB platform id ("Tracked IFV (BMP-class)" etc.). Every value
is **notional** (block-level `provenance.default`, with a rationale) until `data/sources.yaml`
has a verified source to cite. **combat_value scale** (shared with Blue): IFV = 1.0, MBT = 1.6,
recon vehicle ~0.5, dismounted team ~0.4-0.6, fires/AD/C2/engineer vehicles 0.1-0.3,
aircraft/UAS/ships/cyber/EW = 0 (they act through weapons, not ground combat power).
Red UAS: ISR UAS default HOTL (it doesn't engage), loitering munitions default HITL (HOTL and
autonomous also available), strike USVs default HITL.

## 2. COA → allocation (`sim/red/coa.py`)
* **Groups** in priority order: main axis, other `force_split` axes (largest first), feint,
  reserve. Reserve share = max(`reserve_fraction`, 1 − Σ`force_split` − feint fraction); shares
  are normalised to 1.
* **Quotas:** N maneuver platforms (3 mech companies + tank company = 40) are split by the
  largest-remainder method, so the quotas always add up to N.
* **Filling:** the main axis takes the tank company first, then the companies nearest its start;
  supporting axes and feints prefer infantry companies nearest their start; the reserve takes
  what is left.
* **Splitting:** in AGGREGATE fidelity a company shared between groups is replaced by
  sub-entities `<unit>-a`, `<unit>-b`, … in fill order. Count, initial count, personnel and cost
  are conserved exactly, and `unit_id` stays the OOB unit id. In ENTITY fidelity the platforms are
  assigned in id order instead, and the element ids come out the same. Example (standard COA
  `frontal_central`): AA_CENTRAL 24 = RTK + RCO2 + RCO1-a(4); AA_NORTH 8 = RCO1-b(6) + RCO3-a(2);
  reserve 8 = RCO3-b.
* Maritime craft: a fraction `maritime_intensity` (rounded, at least 1 if > 0) is committed. In
  AGGREGATE the craft unit splits into `RNAV-a` (committed) and `RNAV-b` (held, RESERVE).
* Published at `world.blackboard["red.allocation"]` (groups/quotas) and `["red.elements"]`
  (element → members).

## 3. Maneuver behaviour (`RedBehaviorSystem`, Phase.DECISION)
State machine per element (a company, or the part of one in a group):

| State | Entry | Speed factor (×platform terrain speed) | Detect factor |
|---|---|---|---|
| ASSEMBLY | start | 0 (waits) | 0.8 in forest/urban, else 1 |
| MARCH | t ≥ H-hour (feint: H + `t_offset_h`) | 0.55 (road column) | 1.3 |
| APPROACH | Blue ground track ≤ 6 km, or past PL BRAVO | 0.30 deliberate / 0.45 hasty | 1.0 |
| ASSAULT | objective or Blue track ≤ 2 km | 0.25 | 0.9 |
| CONSOLIDATE | inside objective radius | holds max(30 min, 1.2 × `seize_time_s`) then next objective; indefinitely on the last | 0.8 in cover |
| RESERVE | reserve group | waits (status RESERVE) until committed | 0.8 in cover |
| CULMINATED / WITHDRAWING | break-points | stop / withdraw 4 km | |

`coa.speed_mult × params.red_speed_mult` is applied separately by `core.red_speed`.
Objectives: the element pursues the first `objective_priority` entry that lies within 3 km of its
route and ahead of it. If none qualifies, it takes the scenario objectives on its route in route
order, and failing that it drives to the route end.

**Holds** (status HALTED, movement stopped; `entity.state["red"]["hold"]` names the reason), in
priority order:
1. `blocked`: any member has `entity.state["land"]["blocked_until"] > t` (obstacle).
2. `bridge`: a bridge on the route ahead is in `blackboard["land.bridges_down"]`.
3. `ground`: losses this tick, so the element goes to ground for 10 min.
4. `feint_fix`: a feint stops at PL CHARLIE.
5. `sync`: in a deliberate attack, an APPROACH element waits while it is more than 2 km ahead of
   the slowest other attacking axis, for at most 30 min per phase line.

**Break-points (losses and suppression).** With `w = params.red_culm_suppression_weight` [A-RED-07,
0.3] and `s` the suppression of each platform (0..1, `docs/model_notes/core.md` §5), an element whose
*effective* strength `(alive / initial) × (1 − w × s_mean)` falls below `params.red_unit_breakpoint`
becomes CULMINATED and emits one `UNIT_CULMINATED` (actor = element id, data `strength`, `effective`,
`suppression`, `unit`, `level="company"`). When the battalion's effective maneuver combat power,
Σ count × combat_value × (1 − w × s) with the reserve included, falls below `coa.breakpoint` (or
`params.red_force_breakpoint`) × initial, Red emits **exactly one** `UNIT_CULMINATED` with
`actor="RED_FORCE"` (data `strength` = effective fraction, `losses_only`, `level="force"`, `breakpoint`)
and sets `blackboard["red.culminated_t"]`. Every maneuver element then withdraws 4 km along its axis
(mission WITHDRAW, status WITHDRAWING) and stays CULMINATED. Plain words: a unit that is pinned down
*and* bleeding breaks earlier than one that is only bleeding; suppression alone cannot break a
unit while `w < 0.5` (`w = 0` restores the losses-only rule).

**In-run adaptation** (`coa.adapt_on_stall`, default `true`; NEXT_STEPS P1 realism item 9). Red
re-plans **once**, after H-hour and before culmination, when either
* *stall*: the main-effort lead has gained less than 500 m (RD-37) in `red_adapt_stall_min`
  [A-RED-08, 60 min] (time consolidating on an objective counts as progress), or
* *strength*: battalion effective strength < force break-point + `red_adapt_strength_margin`
  [A-RED-09, 0.10].

The re-plan (a) reinforces success: candidate axes are land routes where Red still has live, attacking
elements; among those within 2 km (RD-39) of the deepest penetration it picks the one with the
weakest *observed* Blue (Σ count × combat_value of Blue ground units Red tracks within 3 km (RD-38) of
the route ahead of its lead), then the deepest -- possibly the current main axis; (b) if the axis
changes, old main-effort elements become supporting and supporting elements on the new axis become
the main effort (followers, fires, EW and strike aim points follow); (c) commits the reserve to that
axis at once if still uncommitted; (d) raises EW and UAS intensity by `red_adapt_intensity_boost`
[A-RED-10, +0.25, capped at 1]. One NOTE (`kind="red_replan"`, data `trigger`, `from_axis`,
`to_axis`, `strength`, `observed_blue`, `reserve_committed`) and `blackboard["red.replan"]` record it.
Set `adapt_on_stall: false` in a COA to reproduce the scripted plan.

Observed effect (official scenario, 6 seeds, suppression on): close to neutral for most designs
(−0.2 to +0.6 points) because the strength trigger fires shortly before culmination and mainly
commits the reserve ~0.5 h early. The exception is autonomy_max_official vs official_hasty, about
+8 points *for Blue*: there the early commitment feeds the reserve into the defence and the
battalion culminates sooner. The stall trigger rarely fires on the official map because the main
effort keeps advancing until it culminates.

**Reserve commitment** (`coa.commit_reserve_on`):
* `main_axis_success` (default): when any attacking element crosses PL CHARLIE.
* `pl:<id>`: when any attacking element crosses that phase line.
* `time:<h>`: at that hour.

The reserve goes to the axis of the deepest live attacking element and a NOTE event is logged.
Phase lines are treated as roughly N-S lines that Red crosses westwards. Red does not emit
`PHASE_LINE_CROSSED`; core objectives emits it.

**Followers** move along the main axis relative to the lead main-effort element:
* recon goes up to 5 km ahead, departs 30 min before H and halts 2.5 km from Blue tracks;
* trailing distances behind the lead: engineers 1 km, MANPADS 1.5 km, SHORAD 2 km, mortars
  2.5 km, EW 3 km, HQ 4 km;
* artillery/MLRS displace forward to 0.4 × range behind the lead once the lead is beyond
  0.75 × range.

Logistics trucks are not moved by Red; sim-core logistics owns them.

## 4. Mission interface for domain systems (what Red emits; domains execute)
All Red missions carry `issued_t`. A mission object is replaced only when kind/route/area changes;
otherwise `target_xy`, `radius_m` and `params` are updated in place every tasking interval (30 s).
`phase` ∈ `idle` (before prep window) | `prep` (H − `prep_fires_h` … H) | `support` (after H) |
`cover` (after battalion culmination).

| Unit (role) | Mission kind | Fields / `params` | Timing |
|---|---|---|---|
| Maneuver elements | `ATTACK` | `route_id`, `area_id` = current objective id, `target_xy`; params `element`, `group`, `role` (main/support/feint/reserve), `formation` (assembly/march/approach/assault/consolidate/withdrawing/culminated), `objective`, `depart_t` | from setup; reserve: `RESERVE` until committed |
| Maneuver after force culmination | `WITHDRAW` | `route_id`, `target_xy` (withdrawal point) | once |
| Mortars, SPG, MLRS (`fires`) | `STRIKE` (`RESERVE` before prep window) | `area_id` = main axis route id, `target_xy` = aim point 4 km ahead of the main-axis lead; params `phase`, `axis`, `aim_xy`, `priority_targets` (≤8 Blue track ids nearest the aim point), `axes` {route: lead arc length m}, `target_policy="blue_tracks"`, `displacing` (bool: don't fire while true) | prep window onward |
| ISR UAS (`uas`) | `SCREEN` (`RESERVE` when not airborne) | `area_id` = route id, `target_xy` = screen point 8 km ahead of the axis lead, `radius_m` 3000; params `intensity` = min(1, `uas_intensity`×`red_uas_mult`), `n_airborne` (AGGREGATE: number of the unit's airframes to keep airborne; ENTITY: 1 per tasked entity), `screen_points` [{route, xy}] | from H − prep − 1 h |
| Loitering munitions (`strike_uas`) | `STRIKE` (`RESERVE` otherwise) | `area_id` = main axis, `target_xy` aim point, `radius_m` 5000; params `intensity`, `launch_rate_per_h` = 12 × `uas_intensity` × `red_uas_mult` (per unit, total), `priority_targets`, `target_policy`, `phase`, `axes` | prep window onward |
| EW vehicles (`ew`) | `EW_SUPPORT` (always) | `route_id`/`area_id` = main axis, `target_xy` = aim point; params `ew_intensity` = `coa.ew_intensity`, `jam_comms` true, `jam_gnss` true, `phase`, `axis`. **cyber_ew applies the time profile a(t) and `ew_intensity_mult`** (Red never sets `activity`) | from t = 0 |
| Cyber team (`cyber`) | `EW_SUPPORT` | `area_id="blue_c2"`; params `cyber_intensity` = `coa.cyber_intensity`, `target="blue_c2"`, `phase` | from t = 0 |
| Attack helicopters (`aviation`) | `STRIKE` (`RESERVE` before) | `area_id` = main axis, `target_xy` aim point, `radius_m` 5000; params `intensity` 1.0, `priority_targets`, `phase`, `axis` | H-hour (+`helo_delay_h`) until force culmination |
| FAC / strike USV committed part | `ATTACK` (`RESERVE` before H) | `route_id` = littoral route (`axis: littoral`), `area_id` = port objective id, `target_xy` = port; params `commit_fraction` = `maritime_intensity`, `objective`. Red sets a path along the littoral route once | H-hour |
| FAC / USV held part | `RESERVE` (status RESERVE) | params `commit_fraction` | always |
| Minelayer | `OBSTACLE` (`RESERVE` before / if `maritime_intensity` = 0) | `area_id="PB_HARBOR"` (else the patrol box nearest the port), `target_xy`, `radius_m` = box radius; params `effect="sea_mines"`, `intensity` = `maritime_intensity`. Red sails it to the box; **maritime creates the SEA_MINES zone** | H − 2 h |
| Recon | `SCREEN` | `route_id` = main axis, `target_xy` = desired screen point; params `role="recon"` | H − 0.5 h |
| SHORAD / MANPADS | `AIR_DEFENSE` | `route_id`/`area_id` = main axis; params `protect="main_effort"` | always |
| Engineers | `MOVE` | `route_id` = main axis; params `breach` true, `gap_crossing` {bridge: ready_t} | always |
| HQ | `C2` | `route_id` = main axis | always |
| Logistics | `SUSTAIN` | `area_id` = main axis | always |

**Per-entity state for domains:** `entity.state["red"]` = {`element`, `group`, `role`,
`formation`, `speed_factor`, `detect_factor`, `held`, `hold`}. Land can use
`formation == "assault"` to model dismounted infantry.

**Handshakes:**
* **Obstacles.** Land sets `entity.state["land"]["blocked_until"] = t_end`, and Red holds until
  then. Red publishes `blackboard["red.breach_requests"][element] = {x, y, t, engineers_near}`;
  land may shorten the delay if `engineers_near`.
* **Destroyed bridges.** Land publishes `blackboard["land.bridges_down"]` (iterable of bridge
  ids).
  * On the main axis with engineers alive, Red waits. Engineers within 1.5 km of the bridge start
    a 2 h gap crossing, published at `blackboard["red.gap_crossing"]`; the element waits at most
    3 h in total.
  * Otherwise Red waits up to 1 h on the main axis (immediately on other axes), then reroutes to
    the nearest axis with intact bridges (NOTE event).
* **Blackboard status.** `blackboard["red.state"]` holds the force-culminated flag, the reserve
  commitment, the main-axis lead position, the current main axis, the re-plan flag (`adapted`) and
  each element's state.

## 5. Adaptive worst-case Red (`sim/red/adaptive.py`)
* `search_worst_coa(evaluate, base, budget=, seed=)` is a (μ+λ) evolutionary search. Each
  candidate is a full RedCOA. Mutation can change:
  * the main axis (and which share is largest);
  * the force split, a random redistribution on the simplex;
  * reserve fraction, H-hour (2-12 h), hasty/deliberate, prep fires (0-3 h);
  * EW/UAS/cyber/maritime intensities (0-1);
  * feint on/off with its route, fraction and offset;
  * speed_mult (0.8-1.25).

  Uniform crossover mixes two parents. Every child is validated against `schemas.RedCOA`.
  `evaluate(coa)` returns the Blue score and the search **minimises** it, so Red tries to hurt
  Blue. The search is deterministic for a given seed and caches duplicate genomes.
* `select_coa_bandit(evaluate, coas, budget=, seed=)` runs UCB1 over the discrete COA library. It
  minimises the mean Blue score, with the exploration bonus scaled by the observed score range.
  The evaluator should be stochastic per call; `seeded(fn, base_seed)` turns `fn(coa, seed)` into
  such an evaluator deterministically.

## 6. Doctrine constants
`sim/red/doctrine.py` lists RD-01…RD-34 (all notional), the rows to add to ASSUMPTIONS.md.
Global knobs used: `red_unit_breakpoint` (A-RED-01), `red_force_breakpoint` (A-RED-02),
`red_uas_mult` (A-RED-03), `red_speed_mult` (A-RED-06, via core), `seize_time_s` (A-OBJ-02),
`red_culm_suppression_weight` (A-RED-07), `red_adapt_stall_min` (A-RED-08),
`red_adapt_strength_margin` (A-RED-09), `red_adapt_intensity_boost` (A-RED-10). New doctrine
constants RD-37 `adapt_progress_m` (500 m), RD-38 `adapt_corridor_m` (3 km), RD-39
`adapt_depth_tie_m` (2 km). COA field `adapt_on_stall` (default true).

## Optional plan settings (D-053, defaults change nothing)

* `enabler_arrivals_h`: enabler unit (or `all`) -> hour it becomes available. `null` = refused: the unit is removed. Late
  units wait in reserve with no mission and sensors off, then are tasked at their hour.
* `helo_delay_h`, `helo_axis`: when the attack helicopters are committed after H-hour, and which route's lead they support.
* `reserve_route`: the reserve goes to this route instead of the one its commitment rule would choose.
* `assignments` may name `feint`: that company marches on the feint route and stops at the feint limit phase line.
* `excursion: true`: the plan runs only when named and is left out of "all".
