# Model Reference — Future Force Simulator

This document explains every model in plain language so the team can defend it in front of an
expert panel. It is assembled from the per-area notes in `docs/model_notes/` (`make model-reference`).

## How to read this model (one page)

* **What it is.** A representative-abstraction combat model of the notional Oland area defense
  (36 hours from 18 Nov 2026). Units detect each other with probability tables, fight with
  probability-of-kill tables and Lanchester-style attrition, move over a synthetic Baltic-littoral
  terrain, and are commanded through a communications network with explicit human-machine
  authority rules. It is *not* an engineering model of any weapon (PROMPT §1.3).
* **One engine, two resolutions.** In *aggregate* mode a company or platoon is one block with a
  count of platforms; detection is by area and attrition is stochastic Lanchester: aimed fire behaves
  like the square law, area (indirect) fire like the linear law. In *entity* mode every platform is
  separate and line of sight is checked on the terrain. Both use the same tables, events and scoring,
  so they should agree on direction (tested in `tests/golden/`).
* **Model ensemble.** Because the judges' engine is unknown, every design is scored in five
  variants (baseline, attrition-heavy, sensor-dominant, EW-contested, conservative-autonomy). Each
  variant is just a set of parameter overrides (`sim/fidelity/variants.yaml`), and every parameter has
  an assumption ID in `ASSUMPTIONS.md`. A design is *robust* when it still wins in its worst variant.
* **Scoring.** Mirrors the published Cycle 2 weights exactly: Mission Accomplishment 50%, Human Risk
  & Survivability 15%, Resource Efficiency 10%, Speed & Responsiveness 10%, Resilience 10%, Force
  Efficiency & Scalability 5% (see the Analytics section).
* **Determinism.** Every random draw comes from a named child stream of one seed, so a run is exactly
  reproducible (same seed → byte-identical event log).

## Contents

1. [Engine, detection and attrition](#1-engine-detection-and-attrition)
2. [Terrain, line of sight, movement and daylight](#2-terrain-line-of-sight-movement-and-daylight)
3. [Red force doctrine and adaptive Red](#3-red-force-doctrine-and-adaptive-red)
4. [Land domain](#4-land-domain)
5. [Air domain](#5-air-domain)
6. [Maritime domain](#6-maritime-domain)
7. [Space domain](#7-space-domain)
8. [Cyber and electronic warfare](#8-cyber-and-electronic-warfare)
9. [Command, control and autonomy](#9-command-control-and-autonomy)
10. [Scoring, Monte Carlo, sensitivity and optimisation](#10-scoring-monte-carlo-sensitivity-and-optimisation)
11. [gaps](#11-gaps)

## 1. Engine, detection and attrition

Plain-language description of every equation in `sim/core/` and `sim/fidelity/`. Symbols in
`code font` are YAML catalog values or `ModelParams` fields (assumption IDs in brackets).

### 1. Time, randomness, determinism
* **Hybrid clock.** Fixed tick `dt` (aggregate 60 s, entity 10 s; `aggregate_dt_s` / `entity_dt_s`
  or `RunSpec.dt_s`), `t = tick × dt`. A priority queue holds discrete callbacks (e.g. a track
  reaching the network); each runs at the start of the tick containing its time, ties broken by
  scheduling order. Systems then run in fixed (phase, name) order.
* **Random numbers.** Every draw comes from a stream named by stable strings (e.g. `fire/MECH_C1`),
  seeded via SHA-256 of the names + run seed. Same seed ⇒ byte-identical event log; adding a unit
  never changes another unit's stream. Detection uses counter-based uniforms: one independent
  number per (sensor, target, tick) from a SplitMix64 hash.
* The event log is canonical JSON; its SHA-256 is the run fingerprint (`RunResult.event_hash`).

### 2. Building the forces
* AGGREGATE: one entity per design element / Red OOB unit carrying `count` platforms. ENTITY: one
  entity per platform, scattered uniformly in a disc of radius `spread_m` around the assigned
  position (land units never on water).
* Blue quantities × `force_scale`, rounded half up. Red UAS / loitering-munition units × `red_uas_mult` [A-RED-03].
* Personnel = count × (crew + dismounts). Blue starts at the Camp supply point (land/air), the port
  berths (sea), or the main CP (space/cyber) and drives to its position from t = 0.

### 3. Detection (`sim/fidelity/aggregate.py`)
Effective range of one sensor against one target:

`R_eff = range_m × signature^e × F_env × C_eff × M`

* `e` = 1/4 for radars (radar range equation), 1/2 for other sensors.
* `F_env`: visual sensors `min(1, visibility/visibility_ref_km)` [A-DET-04], × `night_visual_mult`
  at night [A-DET-02]; EO/IR the square root of that ratio, × `night_eoir_mult` at night [A-DET-03].
* `C_eff = clip(1 − (1 − concealment) × concealment_mult, 0.05, 1)` [A-DET-05] for land targets
  (land-cover concealment under the target; forest 0.45, urban 0.5, open 1).
* `M = moving_detect_mult` for a moving target [A-DET-06]; a GMTI radar cannot see a stationary land target.

Chance of detection on one look, at slant range r: `p = pd × max(0, 1 − (r/R_eff)²) × F_sensor × F_target × pd_mult` [A-DET-01].
`F_sensor` / `F_target` are named modifiers (Blue uncrewed observers get `autonomy_pd_mult` [A-AUT-01],
Red uncrewed observers `red_autonomy_pd_mult` [A-AUT-04] -- split by side so "better Blue autonomy" or the
`conservative_autonomy` variant never changes Red's drones; jamming, smoke, etc. come from domain packages). Air radars ignore aircraft below `min_alt_target_m`.

Chance a unit is detected during one tick: `P = 1 − (1 − p)^(√n_obs × looks × √n_tgt)`, with
`looks = dt / scan_interval_s` (≥ 1). The square roots mean more observers / bigger formations help,
with diminishing returns. In ENTITY mode the counts are 1 and terrain line of sight is also required.
A track not re-detected for `track_timeout_s` is dropped [A-DET-07]; a track older than
`track_current_s` is "stale" [A-DET-08]. Without a C2 package, a new track reaches the network after
`comms_hop_latency_s + c2_processing_s` [A-C2-05, A-C2-06].

### 4. Engagement and attrition
* **Who fires.** A shooter can use its own unit's fresh detection immediately, or a shared track once
  `t ≥ t_shared + decision latency`. Decision latency = `latency_human_directed_s` / `latency_hitl_s` /
  `latency_hotl_s` / `latency_autonomous_s` by autonomy level (crewed = human-directed) [A-C2-01..04],
  × DECISION_LATENCY modifiers. The target is the one with the highest `pk × (0.2 + combat_value) × track quality` in range.
* **Rate.** Aggregate: expected shots `shots_per_hour × dt/3600 × count` (whole part + random
  remainder). Entity: one shot interval at a time. Capped by ammunition.
* **Kill probability per shot:** `Pk_eff = pk[target class] × pk_mult × F_shooter × F_target × S` [A-ATT-01] where
  `F_shooter` includes `1 − 0.5 × suppression`, `autonomy_pk_mult` for Blue uncrewed HOTL/autonomous shooters [A-AUT-02]
  (Red: `red_autonomy_pk_mult` [A-AUT-05]),
  `red_fires_mult` / `red_ad_mult` for Red artillery / air defence [A-RED-05, A-RED-04];
  `F_target` includes prepared defence `1 − (1 − prepared_defense_mult) × posture` [A-ATT-03] and the
  land-cover `cover_pk_mult`; `S = unobserved_fire_mult` on a stale track [A-ATT-06].
* **Aimed fire, aggregate:** kills ~ Binomial(n_t, 1 − exp(−shots × Pk_eff / n_t)) — more shooters ⇒ more
  kills (Lanchester square-law-like), saturating at the target's size.
* **Area fire (indirect), aggregate:** lethal area of a round `a = π × lethal_radius² × Pk_eff × area_fire_mult` [A-ATT-02];
  unit footprint `A = π × spread_m²`; kills ~ Binomial(n_t, 1 − exp(−rounds × a / A)) — proportional to target
  density (linear-law-like), so dispersion protects.
* **Entity mode:** aimed fire needs line of sight, each shot kills with probability `Pk_eff`; an area-fire
  round aimed at one platform kills it with `min(Pk_eff, a / (A / n_unit))`, which gives the same expected
  kills per round as the aggregate model.

### 5. Damage and suppression
Losses are applied once per tick: count never increases or goes below 0; personnel lost =
`round(personnel × killed / count)` unless given explicitly.

**Suppression** `s` (0 = fresh, 1 = pinned) is the temporary loss of effectiveness of a unit under
fire, whether or not the fire kills anyone (NEXT_STEPS P1 realism item 5):

* *Incoming fire.* Every aimed or area engagement reports the **expected** fraction of the target
  unit it would kill, `F = 1 − exp(−shots × Pk_eff / n)` (aimed) or `1 − exp(−rounds × a_lethal / A_unit)`
  (area) -- the same probabilities the kill draw uses, so a miss suppresses as much as a hit.
* *Shock per tick.* `x = suppression_per_fire × ΣF` [A-ATT-09, 3.0] `+ suppression_per_loss × killed / count`
  [A-ATT-07, 0.25] and `s ← 1 − (1 − s) × exp(−x)` (rises fast, saturates at 1). Example: fire that
  would kill 10 % of a company in a minute takes a fresh company to `s ≈ 0.26`. Expended one-way
  munitions do not suppress their own launcher.
* *Recovery.* `s ← max(0, min(s × 2^(−dt/half_life), s − suppression_recovery_per_h × dt))`: half-life
  `suppression_half_life_min` [A-ATT-10, 10 min], with the slow linear floor [A-ATT-08, 0.6/h]
  finishing off small residues.
* *Effects.* Own Pk × `(1 − 0.5 s)`, speed × `(1 − 0.5 s)`, objective-control combat power ×
  `(1 − 0.5 s)`; Red break-points use effective strength `strength × (1 − red_culm_suppression_weight × s)`
  [A-RED-07, 0.3] (`docs/model_notes/red.md` §3). A `Suppressed` event is logged when `s` rises through 0.5.

### 6. Movement
Speed = (road speed on road cells, otherwise cross-country speed) × land-cover factor × SPEED modifiers
(`red_speed_mult × coa.speed_mult` for Red [A-RED-06]; `logistics.fuel` = 0 for a vehicle with an empty
tank, see §9) × (1 − 0.5 × suppression). Aircraft fly at cruise
speed ignoring terrain; boats stay on water. Units follow A* paths over the terrain.

### 7. Default behaviour (only if no domain behaviour is installed)
Blue moves to its positions and digs in: `posture` grows linearly to 1 over `prepare_time_h` [A-ATT-04].
A Blue defending unit below `blue_unit_breakpoint` [A-BLU-01] withdraws to Camp. Red manoeuvre units follow
the COA main axis from H-hour; a Red company below `red_unit_breakpoint` [A-RED-01] halts; the Red attack
culminates when manoeuvre + armour combat power falls below `red_force_breakpoint` [A-RED-02] (or the COA's).

### 8. Objectives and metrics
* Combat power = count × `combat_value` × (1 − 0.5 suppression), land units within the objective radius.
  Red seizes a Blue objective when Red > 0 and Red ≥ `seize_ratio` × Blue [A-OBJ-01] for `seize_time_s`
  continuously [A-OBJ-02]; Blue retakes it the same way. Checked every 60 s.
* Phase line crossed when any Red manoeuvre/armour/recon unit is west of it. Penetration = furthest
  Red advance west of the start line, as a fraction of the distance to Camp Oland.
* LOC open = Camp and Port Blue-held and no Red land unit within 1.5 km of the Camp–Port road.
* Time to defence = first time ≥ 80 % of Blue DEFEND combat power is within 300 m of its position.
* Kill chain: attempts = Red entities ever detected by Blue; completions = of those, engaged by Blue.
  Sensor-to-shooter time = first engagement time − first detection time, per track.
* Costs: force = Σ initial platforms × unit cost (incl. C2 nodes); losses = Σ lost × unit cost; munitions = Σ shots × cost per shot.
* Not losses: expended single-use effectors (counted as munitions, D-016) and uncrewed reliability
  failures (§9; mission aborts, platform assumed recovered after the battle). Both still count as
  surviving combat power in the final combat-power fraction.

### 9. Logistics (`sim/domains/logistics/`, Phase.LOGISTICS, bookkeeping every 5 min [LOG-00])
**Uncrewed reliability (`reliability.py`).** Uncrewed, non-expendable platforms (not loitering munitions /
one-way attack craft / space services) fail at random with a constant rate: during an interval each one
fails with probability `1 − exp(−Δt_op / MTBF_eff)`, `MTBF_eff = MTBF × m`, where MTBF is the catalog
`reliability_mtbf_h` (operating hours) or `uxs_default_mtbf_h` [A-AUT-06] and `m = uxs_reliability_mult`
[A-AUT-03] for Blue, 1.0 for Red. `Δt_op` counts operating time: aircraft operate for their airborne fraction
`E/(E+T)` and not while grounded; all other platforms operate continuously from scenario start. Implemented
as an exponential "next failure" clock per entity (same distribution as a per-interval binomial draw, much
cheaper), own RNG stream per entity. A failure permanently removes the platform for the rest of the scenario
(`PlatformFailure` event); it is not a combat loss, casualty or loss cost. Crewed platforms' reliability is
folded into the design quantities / availability assumptions and is not simulated.

**Fuel (`supply.py`).** Wheeled and tracked vehicles and surface vessels burn `distance_km / range_km` of a
tank; notional ranges [LOG-01]: tracked 400 km, wheeled 600 km, surface vessel 800 km. Empty tank → speed 0
until refuelled. Foot infantry, aircraft (sortie model), UUVs and the resupply vehicles themselves are not
fuel-limited.

**Resupply (`supply.py`).** Units with a finite ammunition basic load or fuel below full are restored at
`resupply_rate_mult` [A-LOG-01] × (Σ over resupply vehicle units in reach of `r × count_v / Σ count_served`
+ supply-point rate) basic loads per hour per platform, capped at the full load (each vehicle delivers `r`
platform basic loads per hour, shared over the platforms it serves; same totals in both fidelities). Resupply vehicles: catalog tags `resupply_rate_per_h:r`,
`resupply_radius_m:R` (blue truck 0.25 /h within 2.5 km, resupply UGV 0.15 /h within 2 km; notional). Supply points: Blue's Camp and Port objectives while Blue
holds them, radius 5 km [LOG-02], 0.10 basic loads/h [LOG-03], not split (depot stock assumed sufficient for 36 h).
Red has no supply points and its catalog logistics truck carries no `resupply` tag, so Red fights on its basic
load. Aircraft rearm through their sortie turnaround (air.sortie) and single-use effectors are never restored.
Metrics: `logistics.<side>_rounds_resupplied`, `_fuel_resupplied`, `_units_out_of_ammo`, `_units_out_of_fuel`,
`_uxs_failures`; events `SupplyExhausted`, `Resupplied`, `PlatformFailure`.

Non-ModelParams structural constants (for ASSUMPTIONS.md): sensor eye height 2 m AGL; signature
exponents 1/4 and 1/2; detection curve `1 − u²`; √-count diminishing returns; minimum concealment
factor 0.05; arrival tolerance 150 m; LOC buffer 1.5 km; time-to-defence 80 % / 300 m; metric
sampling 60 s; impassable-cell escape speed 25 % of cross-country; built-in C2 node (6 crew,
USD 1 M, signature 1.5) when a design's C2 node has no catalog platform. Logistics (all notional):
bookkeeping interval 300 s [LOG-00]; fuel ranges tracked 400 / wheeled 600 / surface vessel 800 km
[LOG-01]; supply-point radius 5 km [LOG-02] and rate 0.10 basic loads/h [LOG-03]; one rate restores
both ammunition and fuel; supply-point throughput not split among units.

## 2. Terrain, line of sight, movement and daylight

Code: `sim/core/terrain.py`, `los.py`, `pathing.py`, `environment.py`, `spatial.py`.
Preview: `docs/evidence/terrain_preview.png`.

### Terrain generator
The Oland area of operations (48 x 36 km) is a grid of 200 m cells. Row 0 is the south edge. The
official Scenario Package map was not available, so the terrain is a **synthetic Baltic-littoral
analogue**. It is generated deterministically from the features and seed in
`scenario/oland_notional.yaml`, so the same scenario always gives the same map.

1. **Sea** lies west of the coast line. Small smooth noise roughens the shore. The harbour inlet at
   the Port of Oland comes from the coast polyline.
2. **Elevation** rises from sea level at the shore to about 60 % of `max_elevation_m` (84 m) at the
   eastern edge. Gentle multi-scale noise (±12 m) is added. Hills (Hogberg, Camp Heights) are
   Gaussian bumps, and the eastern ridge is a Gaussian ridge along a line. River valleys and lake
   basins are carved so that water lies in low ground. The sea is at 0 m. Rivers and lakes sit
   1 m below the land around them. Summits above `max_elevation_m` are softly compressed.
3. **Land cover**: the base is open farmland. About 75 % of each forest polygon is filled with
   natural-looking patches. About 8 % of the remaining open land gets small scattered woods,
   clustered by region. Wetlands, towns, lakes, the sea and the river are painted on top. The river
   is drawn **4-connected**, so it has no diagonal gaps and ground units cannot slip through it.
4. **Roads** come from the scenario road list and get the `road` land-cover class. Where a road
   crosses the river the cell stays road. These cells are the **bridges** (North, Highway, South).
   A bridge can be destroyed later (`destroy_bridge`), which turns its cells back into river.

Every cell's concealment, LOS blocking height, Pk cover factor and speed factor per mobility class
come from the scenario's land-cover table. Speed convention: the factor multiplies the platform's
road speed on road cells and its cross-country speed everywhere else. A factor of 0 means
impassable. The raster is cached in memory and in `results/cache/terrain_*.npz`.

Resulting land cover: about 66 % open, 16 % forest, 2.5 % urban, 11 % sea and lakes, 2 % road.
Highest point: about 155 m (Hogberg).

### Line of sight
We walk along the straight line between observer and target in steps of at most 100 m. At each
step we compare the height of the sight line with the height of the obstacle there:

* obstacle height = ground elevation + land-cover blocking height (forest 18 m, town 12 m) + Earth bulge
* Earth bulge = s·(D−s) / (2·k·R), with the standard 4/3 effective Earth radius (k = 4/3, R = 6371 km)

Ground units are treated as 2 m above ground. The observer's and target's own cells count as bare
ground, so a unit at the edge of a wood can see out. Concealment is a separate factor in the
detection probability. Results are cached by (cell, height band). Because each result is computed
from the quantised values, the cache can never change an outcome.

Typical results on this map: a ground observer sees about 46 % of ground points 1 km away and about
21 % at 2 km. A UAS at 300 m sees about 84 % at 4 km.

### Route planning
Ground and water units use A* on an 8-connected grid. The cost of a cell is the time to cross it,
relative to road speed: 1 / (land-cover speed factor × off-road ratio). The off-road ratio is
1 on roads; elsewhere it is 0.5 for wheeled, 0.7 for tracked and 0.9 for foot (notional planning
proxy). Diagonal moves may not cut the corner of an impassable cell. The heuristic is an
admissible octile distance, so A* returns a least-cost path. Paths are simplified by dropping
collinear cells and are cached by (start cell, goal cell, class).

Aircraft fly straight lines. Boats use water cells only. A start or goal on an impassable cell is
moved to the nearest reachable cell. `follow_route` turns a scenario avenue of approach into a
passable path, with A* between consecutive waypoints. A 31 km tracked route across the map takes
about 1–10 ms to plan.

### Weather and daylight
Weather is a step timeline: the latest scenario weather point applies. The sun's elevation comes
from the NOAA solar-position approximation, evaluated at the AO centre (≈57.06° N, 20.4° E) from
the scenario start time. It counts as **night** when the sun is more than 6° below the horizon
(end of civil twilight). On 18 Nov 2026 the sun rises at about 07:35 and sets at about 15:15 local
time (UTC+1), so a 36 h scenario contains two long nights. A `Weather` event is logged at the start
and whenever precipitation, night/day or the visibility band changes.

## 3. Red force doctrine and adaptive Red

Code: `sim/red/` (`coa.py` allocation, `behavior.py` COA execution, `doctrine.py` constants,
`adaptive.py` worst-case search, `llm_planner.py` optional planner). Catalog:
`data/platforms/red.yaml`. Tests: `tests/red/`.

### 1. Catalog (`data/platforms/red.yaml`)
19 generic threat classes, one per OOB platform id ("Tracked IFV (BMP-class)" etc.). Every value
is **notional** (block-level `provenance.default`, with a rationale) until `data/sources.yaml`
has a verified source to cite. **combat_value scale** (shared with Blue): IFV = 1.0, MBT = 1.6,
recon vehicle ~0.5, dismounted team ~0.4-0.6, fires/AD/C2/engineer vehicles 0.1-0.3,
aircraft/UAS/ships/cyber/EW = 0 (they act through weapons, not ground combat power).
Red UAS: ISR UAS default HOTL (it doesn't engage), loitering munitions default HITL (HOTL and
autonomous also available), strike USVs default HITL.

### 2. COA → allocation (`sim/red/coa.py`)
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

### 3. Maneuver behaviour (`RedBehaviorSystem`, Phase.DECISION)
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

### 4. Mission interface for domain systems (what Red emits; domains execute)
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

### 5. Adaptive worst-case Red (`sim/red/adaptive.py`)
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

### 6. Doctrine constants
`sim/red/doctrine.py` lists RD-01…RD-34 (all notional), the rows to add to ASSUMPTIONS.md.
Global knobs used: `red_unit_breakpoint` (A-RED-01), `red_force_breakpoint` (A-RED-02),
`red_uas_mult` (A-RED-03), `red_speed_mult` (A-RED-06, via core), `seize_time_s` (A-OBJ-02),
`red_culm_suppression_weight` (A-RED-07), `red_adapt_stall_min` (A-RED-08),
`red_adapt_strength_margin` (A-RED-09), `red_adapt_intensity_boost` (A-RED-10). New doctrine
constants RD-37 `adapt_progress_m` (500 m), RD-38 `adapt_corridor_m` (3 km), RD-39
`adapt_depth_tie_m` (2 km). COA field `adapt_on_stall` (default true).

### Optional plan settings (D-053, defaults change nothing)

* `enabler_arrivals_h`: enabler unit (or `all`) -> hour it becomes available. `null` = refused: the unit is removed. Late
  units wait in reserve with no mission and sensors off, then are tasked at their hour.
* `helo_delay_h`, `helo_axis`: when the attack helicopters are committed after H-hour, and which route's lead they support.
* `reserve_route`: the reserve goes to this route instead of the one its commitment rule would choose.
* `assignments` may name `feint`: that company marches on the feint route and stops at the feint limit phase line.
* `excursion: true`: the plan runs only when named and is left out of "all".

## 4. Land domain

Code: `sim/domains/land/` (`behavior.py`, `fires.py`, `obstacles.py`, `__init__.py`). Catalog:
`data/platforms/land.yaml`. Symbols in `code font` are catalog values or `ModelParams` fields
(assumption IDs in brackets). The engine applies Red speed/fires multipliers, autonomy Pd/Pk,
prepared defence and land-cover cover exactly once; nothing here re-applies them.

### 1. Blue land behaviour (`land.behavior`, DECISION phase)
Every Blue land entity follows its current mission. Decision points (C2 package) change missions;
this system only reacts.
* **Go to the position.** A stationary entity more than 150 m from its mission point gets an A*
  route there (one attempt per order; if the route ends short it holds where it is).
* **Dig in.** In position, preparation grows linearly: `posture += dt / (prepare_time_h × 3600)`
  up to 1 [A-ATT-04]; moving resets it to 0. The engine turns posture into protection
  (`Pk × (1 − (1 − prepared_defense_mult) × posture)`, [A-ATT-03]).
* **Reserve** units wait in place, not digging, until an order changes their mission.
* **Counterattack.** Drive to the ordered point; once there, close on the nearest Red land track
  within 3 km of that point (keep the same goal until the track moves more than 500 m); with no
  track, hold the point (DEFENDING).
* **Withdrawal.** A DEFEND or COUNTERATTACK unit whose strength (platforms alive / initial) falls
  below `blue_unit_breakpoint` [A-BLU-01] withdraws to the Camp supply point, then defends there.
* **UGVs.** ISR UGVs (SCREEN) move to their screen position; sensing is generic. Armed UGVs defend
  like infantry; the generic engagement system lets them shoot only when C2 grants
  `autonomy.can_engage` (ROE, autonomy level, link state).
* **C2 state honoured.** Lost-link entities (status LOST_LINK/RTB or `mission.params.c2_lost_link`)
  are left to C2; `keep_position` STRIKE orders (shift fires) fire from where they are; C2 chains
  WITHDRAW → `c2_next_mission` itself. An obstacle order for a site the element has already
  finished is ignored (it holds).

### 2. Indirect fires (`land.fires`, ENGAGEMENT phase; claims `WeaponKind.INDIRECT`)
Mortars, howitzers and rockets of both sides fire only from the halt.
* **Who may fire.** Blue: any mission except RESERVE/WITHDRAW. Red: from the preparatory-fires
  window (`h_hour_h − prep_fires_h`), under a STRIKE mission, not while `displacing`.
* **Targets.** Tracks of the firing side in `[min_range_m, range_m]` of the aim point (the track
  position) with Pk > 0, usable under the same rule as direct fire (own fresh detection, or shared
  track after the decision latency).
* **Choice.** Highest `E[kills] × (0.2 + combat_value) × quality × S × P` with
  `E[kills] = n × (1 − exp(−R × π r² × Pk / (π spread²)))` — dense, big formations score highest.
  `S = unobserved_fire_mult` for stale tracks (only to prefer current tracks; the effect itself is in
  the resolver). `P = 2` for priority targets (Red `priority_targets`; Blue aim point inside the
  mission sector / shifted `priority_area`), × 1.5 for Blue counter-battery on detected Red fires units.
* **ROE (Blue).** No aim point in urban land cover (unless `urban_indirect_fire_allowed`) or inside a
  no-strike objective radius; plus the C2 ROE check (`c2.roe_check`) on the target when present.
  Red has no ROE restriction in the model.
* **Volume.** Rounds per tick `= shots_per_hour × dt/3600 × count` (random remainder), capped by
  ammunition; munition cost is booked to the side.
* **Effect.** The fidelity resolver's area fire: aggregate kills ~ Binomial(n, 1 − exp(−rounds × a / A)),
  `a = π r² × Pk_eff × area_fire_mult` [A-ATT-02], `A = π spread²` — linear-law attrition, dispersion
  protects. `Pk_eff` already contains stale-track, Red fires, prepared-defence, cover and urban factors.

### 3. Obstacles and engineers (`land.obstacles`, MOVEMENT phase after core movement)
* **Emplacement.** Platforms tagged `obstacle_emplacer` with an OBSTACLE mission start work when
  stationary at the site and finish after `emplace_h` hours (tag). The belt is an OBSTACLE effect
  zone at the site (radius from the scenario, default 700 m) with strength
  `I = min(1, Σ count × obstacle_intensity)` (four engineer squads = one full belt). Engineers then
  pull back to the nearest battle position closer to Camp. Decision-point requests
  (`land.obstacle_requests`) without named elements go to the nearest idle emplacer.
* **Crossing.** The first time a Red land unit enters a belt it is held for
  `obstacle_delay_s × I` [A-ENG-01] and loses `Binomial(count, obstacle_attrition × I)` [A-ENG-02]
  platforms. Red engineers within 1.5 km (or Red's breach request reporting engineers near) halve
  the delay. Once the first unit gets through, a lane is open: followers take 25 % of the delay and
  attrition. Red units already inside a site when the belt is finished are unaffected. Handshake:
  `entity.state["land"]["blocked_until"]` (Red holds until then).
* Bridges: not modelled by land yet (`land.bridges_down` is never published).

### 4. Urban defender (`PK_TARGET land.urban_defender`)
The core multiplies Pk by the land-cover `cover_pk_mult` c (urban 0.6) for everyone. A unit
DEFENDING in urban cover gets `urban_defender_mult` u [A-ATT-05] *instead of* c, via the factor
`min(1, u / c)`, so the net urban effect is `min(c, u)` — no double counting. Defaults u = c = 0.6
mean no extra effect; it bites in sensitivity runs with u < c. Prepared posture stacks (fortified buildings).

### 5. Catalog
Blue crewed: IFV, MBT, infantry squad (ATGM), ATGM team, 155 mm SP howitzer, rocket launcher,
120 mm mortar, engineer squad, scatterable obstacle system. Uncrewed: small ISR UGV, armed medium
UGV, obstacle UGV (`blue_ugv_obstacle`, notional). Combat value on the red.yaml scale (IFV 1.0,
MBT 1.6). Cited: rocket range 70 km (`SRC_CRS_R46721`), rocket load 6 (`SRC_LM_HIMARS`), 155 mm range
30 km (`SRC_CRS_R46721`). Everything else is notional with a rationale.

### 6. Structural constants (for ASSUMPTIONS.md)
Arrival tolerance 150 m; counterattack radius 3 km / re-goal 500 m; fires priority ×2,
counter-battery ×1.5, 5 candidates per shooter, fire only from the halt; Red breach ×0.5, lane
fraction 0.25, engineer reach 1.5 km, site match 1 km, default belt radius 700 m; engineer fall-back
to the nearest battle position closer to Camp.

## 5. Air domain

Code: `sim/domains/air/` (`sortie.py` = behaviour, `loitering.py` = loitering munitions and
terminal air defence). Catalog: `data/platforms/air.yaml`. Both sides use the same rules (Red
tasking comes from red-ai missions, see `red.md` §4). Constants marked AIR-xx are notional
module constants (listed at the end for ASSUMPTIONS.md).

### 1. Sorties and availability
A unit cannot keep all its aircraft over the area: each airframe flies for its endurance `E`,
then needs a turnaround `T` (refuel / recharge / rearm). For uncrewed aircraft `T` is multiplied
by `battery_turnaround_mult` [A-LOG-02]. With cruise speed `v` and distance `d` from base to the
orbit:

* airborne fraction `A = E / (E + T)`
* on-station fraction `S = max(0, E − 2d/v) / (E + T)` (time spent transiting is lost)

The entity flies to its orbit and stays there. `S` multiplies its sensors' per-look detection
probability (DETECT_SENSOR modifier `air.availability`) and its weapons' Pk (PK_SHOOTER), so on
average only the airborne share of the unit is looking or shooting. The same rule applies in
both fidelities. Red ISR tasking can ask for fewer airframes than it has (`n_airborne`):
`S × min(1, n_airborne / count)`. Aircraft without an endurance limit have `S = 1`.

**Weather.** An aircraft is GROUNDED while the wind is above `weather_limits.wind_mps`, the cloud
ceiling is below `ceiling_m`, or the visibility is below `visibility_km`. While grounded it has
altitude 0, its sensors and weapons are off, it cannot be targeted (it is treated as back at
base), and loitering munitions cannot launch. It flies again when the weather is back inside its
limits. A `Note` event records each change. Small UAS (wind limit about 10–13 m/s) are the first
to be grounded.

### 2. Where aircraft fly
* **SCREEN** (ISR, both sides): orbit over the element's assigned position if that position is
  inside the mission's sector, otherwise over the sector centroid. A named-position area is used
  directly; otherwise `mission.target_xy` (for Red, the screen point 8 km ahead of the axis lead,
  updated every 30 s). The aircraft circles a 6-waypoint orbit with radius `radius_m`, clipped to
  800–3000 m (default 1500 m, AIR-01).
* **STRIKE / COUNTERATTACK / ATTACK** by armed aircraft (attack helicopters, MALE UAS): hold a
  battle position short of the strike point, `0.6 ×` the longest air-to-ground range back toward
  base (AIR-03). The generic engagement then fires at tracks in range.
* **RESERVE**: return to base and land (sensors and weapons off).
* **LOST_LINK / RTB**: left to c2-autonomy (lost-link behaviour).
* **Base** = the start position (launch site or airfield). Small Blue UAS tagged
  `forward_launch` launch from the element's assigned position.

**Crewed aviation** follows the same sortie rules. Each loss costs 2 crew. RunMetrics.extra
records `air.blue_crewed_sortie_h` (aircraft-hours airborne: the human exposure),
`air.blue_uas_on_station_h` and `air.grounded_platform_h`.

### 3. Loitering munitions (claimed kind LOITERING)
* **Stock model.** Each LM element is one entity whose `count` is the number of munitions (or
  swarm packages) still available at the launch site. Launcher teams are abstracted. A launch
  removes one from `count`: munitions are single use. Stocks sit on the ground (altitude 0), so
  air radars do not see them.
* **Launch rate.** `R` launches per hour for the whole element: Red's `launch_rate_per_h`, or the
  weapon's `shots_per_hour` for Blue (e.g. 8/h for a large-LM element). Each tick gives
  `R × dt/3600` launch opportunities (whole part, plus one more with probability equal to the
  remainder). In ENTITY mode this is shared across the element's entities.
* **Targeting.** The target must have a *current* track (seen within `track_current_s`). The
  track must be the stock's own unit's detection, or shared and older than the shooter's
  decision latency (latency depends on the autonomy level). It must pass `c2.roe_check`, be within
  `min(range_m, speed × endurance)` of the launch site, be inside the mission sector (for Red:
  within `radius_m` of the aim point, or listed in `priority_targets`), and have Pk > 0. The best
  score is `pk × (0.2 + combat_value) × quality` (doubled for priority targets). At most one
  munition is in flight per target platform (AIR-05).
* **Flight time.** The effect lands `distance / cruise speed` after launch. If the target has
  died, the munition re-targets the nearest valid track within 2 km of the aim point (AIR-04);
  otherwise it is wasted.
* **Datalink.** A munition that needs a datalink and is not AUTONOMOUS is lost if the link
  quality at the target, `q = 1 − jam_comms_effect × I_jam` [A-EW-02], is below
  `jam_link_loss_threshold` [A-EW-03]. This is the same formula cyber-ew uses. Autonomous
  munitions continue.
* **Terminal air defence.** Each enemy SAM, AD gun or C-UAS weapon on a platform with an
  air-capable sensor and within its range of the target gets one shot at each arriving munition.
  Shots are taken in id order and stop once the munition is killed. Per tick, shots are limited
  by rate (`shots_per_hour × dt × count`) and by ammunition. Shot Pk is
  `pk[munition class] × pk_mult × PK_SHOOTER modifiers` (Red AD includes `red_ad_mult`, applied
  once by the core). RF defeat against a munition that needs no link, or is AUTONOMOUS, is
  multiplied by 0.3 (AIR-06). Mass launches therefore saturate a defence. Intercept shots emit
  `Engaged` with `intercept: true`.
* **Effect.** Surviving sub-munitions (swarm tag `salvo:<n>`, default 1) are resolved with the
  fidelity resolver (`resolve_fire`: the same `Pk_eff` as all aimed fire). The `Engaged` event
  carries `latency_s` from `mark_engaged`. Counters are recorded in RunMetrics.extra:
  `air.lm_{launched,intercepted,kills,link_lost,wasted}_{blue,red}`.

### 4. Air defence and C-UAS against aircraft
SHORAD, MRAD and C-UAS vehicles/teams are LAND-domain entities on AIR_DEFENSE missions. They are
moved to their site by the land/default behaviour. They fire at air *tracks* (UAS, helicopters)
through the generic engagement. Their air-search radars (`min_alt_target_m` 5–30 m) see aircraft
flying at cruise altitude. Red SHORAD and MANPADS engage Blue aircraft in the same way.
"Protecting the asset" emerges from where they are placed: they intercept loitering munitions
aimed at anything within their weapon range.

### 5. Catalog provenance
Cited (verified sources): G1 quad speed and wind limit (SRC_SKYDIO_X10D); G2 endurance 18 h
(SRC_INSITU_SCANEAGLE); G4 endurance 25 h (SRC_GAASI_GRAY_EAGLE); small LM speed, endurance and
10 km range (SRC_AV_SWITCHBLADE_300_B20); large LM speed and endurance (SRC_AV_SWITCHBLADE_600);
attack helicopter crew 2 (SRC_BOEING_AH64E). Every other value is notional and carries a
rationale: Pk tables, rates, load-outs, costs, radar ranges, weather limits, and the whole swarm
concept.

### 6. Constants (notional)
AIR-01 orbit radius 1500 m (800–3000 m); AIR-02 re-plan transit when the orbit point moves
> 500 m; AIR-03 helicopter stand-off 0.6 × A2G range; AIR-04 re-target radius 2 km; AIR-05 at
most one munition in flight per target platform; AIR-06 RF-defeat Pk × 0.3 against no-link or
autonomous munitions; 6 orbit waypoints; arrival tolerance 150 m.

### Geran-2 swarm excursion (D-052, off by default)

With `owa_swarm_size` > 0 (variants `geran_swarm`, `geran_surge`) the Geran-2 stock flies in waves at fixed port
infrastructure instead of leaving one at a time against tracked units. Each group flies straight at cruise speed in 10 s
steps. Blue finds it with the standard per-look detection equation inside the terrain-masked radar horizon, then every
air-defence channel in range fires once per engagement cycle until its magazine is empty. Drones that arrive hit with
probability `owa_hit_prob`. Counts and costs go to `owa.*` in the run metrics. Hits do not change the score. Equations and
assumptions: `sim/domains/air/swarm.py`; results: VALIDATION.md §6.2.

## 6. Maritime domain

Code: `sim/domains/maritime/systems.py`. Constants: `sim/domains/maritime/params.yaml`. All of them are
notional with a stated rationale, because no verified maritime source exists in `data/sources.yaml`.
A ModelParams field named `maritime_<key>` overrides the YAML value. Catalog: `data/platforms/maritime.yaml`.

### 1. Blue sea behaviour (`maritime.behavior`, DECISION)
Setting `blackboard["maritime.behavior_installed"]` hands Blue SEA/SUBSURFACE entities over from
`core.default_behavior` to this package. Entities that are static, in reserve, RTB, lost-link, grounded or
withdrawing are left alone.
* **Patrol.** Each craft belongs to the patrol box (named position of kind `patrol_box`) nearest its
  mission position. If no box is nearby it uses a 1 km disc around that position. The craft picks a
  random water point in the box, using its own random stream keyed by entity id, and avoids known
  minefields. It sails there on a water-only A* route (`world.pathing.route` with its SURFACE_VESSEL or
  SUBSURFACE class), loiters for `patrol_dwell_s` (600 s), then repeats.
* **Intercept (denial).** An armed craft must have an anti-ship, naval-gun or direct-fire weapon with
  Pk > 0 against surface vessels and ammo left. It heads for the nearest Blue track of a Red vessel within
  box radius + `intercept_extra_m` (4 km) of its box centre and re-plans every `replan_s` (120 s). The
  generic engagement system resolves the shots.
* **Mine countermeasures.** Craft tagged `mcm` sail to the nearest active sea-mine zone and search it on
  random legs inside the zone until it is cleared. Then they go back to patrolling.
* **Coastal anti-ship battery.** This is a LAND platform (truck launchers on the shore). Land/core
  behaviour moves it to its position, and generic engagement fires its ANTI_SHIP weapon on shared tracks.
* **Harbor sensor.** A STATIC sea node (radar + hydrophone) at the port berths. It only senses.

### 2. Red littoral threats (mechanics only; red-ai does the tasking, see red.md §4)
* Committed fast attack craft and strike USVs follow the path Red sets along AA_LITTORAL to the port.
* **Minelaying.** A Red vessel on an OBSTACLE mission with `params.effect = "sea_mines"` must spend
  `mine_lay_time_s` (30 min) inside its mission disc (PB_HARBOR). It then creates one SEA_MINES zone:
  owner Red, affects Blue, intensity = `params.intensity` (= COA `maritime_intensity`), with the mission
  disc's centre and radius. The mines stay if the layer is later sunk.
* **One-way attack craft** (tag `one_way_attack`, either side): every anti-ship shot fired uses up one
  platform. It is recorded as a loss with cause `expended_one_way`, so the expended craft shows up in loss
  costs.

### 3. Mines and clearance (`maritime.mines`, ENGAGEMENT)
* **Mine hazard.** A Blue surface vessel inside mines of combined intensity I loses platforms
  ~ Binomial(n, 1 − exp(−λ · I · Δt_h)), with λ = `mine_hazard_per_h` (0.05). UUVs are exempt.
* **Clearance.** This follows the random-search law: coverage grows exponentially with swept area. With
  n MCM platforms inside a zone of area A km², the intensity update is
  I ← I · exp(−n · q · Δt_h / A), with q = `mcm_sweep_km2_per_h` (0.5). The zone is deleted, and a Note
  event emitted, once I < `mine_clear_threshold` (0.02). Example: two UUVs in the 7.1 km² harbor box cut
  the intensity by a factor e every ~7 h.

### 4. Port throughput (`maritime.port`, LOGISTICS, before metrics sampling)
`F = clip(1 − P_craft − P_mines, 0, 1)`, and `F = 0` if Red controls the port objective.
* `P_craft = min(1, port_craft_penalty × N_red)`. N_red = live Red sea platforms within `port_radius_m`
  (5 km) of the port. The penalty is 0.15 per craft, so 7 craft close the port.
* `P_mines = port_mine_weight × (1 − Π(1 − I_k))`, taken over active Blue-affecting SEA_MINES zones that
  reach within 5 km of the port. The weight is 0.8, so a fully mined approach still lets 20 % of traffic
  through via a swept channel.

F is published every tick to `blackboard["maritime.port_throughput"]`. `core.metrics` time-averages it
into `RunMetrics.port_throughput_frac` (× Port Blue-held). Details go to `blackboard["maritime.port_detail"]`
and `metrics.extra`: `maritime.craft_penalty_avg`, `maritime.mine_penalty_avg`, `maritime.mine_zones_laid`,
`maritime.mine_zones_cleared`.

### 5. Assumptions for ASSUMPTIONS.md
A-MAR-01 patrol dwell 600 s; A-MAR-02 intercept reach box + 4 km, re-plan 120 s; A-MAR-03 lay time 30 min;
A-MAR-04 mine hazard 0.05 /platform-h; A-MAR-05 MCM sweep 0.5 km²/UUV-h, clear threshold 0.02;
A-MAR-06 port radius 5 km, 0.15 per craft, mine weight 0.8; A-MAR-07 one shot = one expended
one-way craft; A-MAR-08 Red fires on the port are not modelled in F (open issue).

## 7. Space domain

Owner: space-domain. Code: `sim/domains/space/`. Constants: `sim/domains/space/params.yaml` (all
notional, each with a one-line rationale). Catalog: `data/platforms/space.yaml`.

The space domain has no combat units. It adds three simple, periodic layers that other domains
use. Blue "buys" a space service by adding an element with that platform id to its force design
(quantity 1 = theatre service; more adds cost only). The builder places the service as a static,
non-targetable entity at CP_MAIN.

| Service (platform id) | Notional cost | Effect |
|---|---|---|
| `blue_space_isr_service` (commercial SAR/EO tasking) | $20M | adds a SAR pass stream (night, all weather), halves Blue revisit, faster reports |
| `blue_pleo_satcom` (proliferated-LEO terminals) | $8M | higher SATCOM availability, shorter outages, lower latency, harder to jam |
| `blue_alt_pnt` (assured / alternative PNT) | $12M | removes most of the GNSS-denial penalty for Blue (applied by cyber-ew) |

### 1. Satellite ISR passes (`space.isr`, SENSING phase)
* **Pass streams.** Each stream has a random start time, then one pass per revisit interval
  (plus or minus 10 %). Blue baseline (national/commercial, optical only): revisit
  T = `space_isr_revisit_h` (A-SP-01, 2 h). The purchased service adds a second stream of SAR
  passes at revisit T, so Blue's combined revisit is T/2. Red: alternating optical/radar passes
  every 2T.
* **Weather.** Optical (EO) imaging needs daylight, a cloud base of at least 1,000 m, and no fog or
  moderate/heavy precipitation. Radar (SAR) works at night and through cloud. In the notional
  November weather only about 3 of 18 baseline EO passes are usable in 36 h, so the SAR service
  is what gives deep-area cueing before Red reaches PL ALPHA.
* **What is seen.** Enemy land vehicle formations (units with 4 or more vehicles, or any moving
  vehicle) and boats on open water. Each pass rolls once per formation:
  `P = pd_mode x pd_mult x concealment(land cover) x (1 - 0.5 x prepared)`, where pd_mode is
  0.7 for EO and 0.6 for SAR.
* **Delay.** A detection becomes a report after downlink and processing: 15–30 min for purchased
  tasking, 30–60 min for baseline, 45–90 min for Red. Blue reports also wait while Blue SATCOM
  reach-back is down. When a report arrives, the side's track is created at the image position
  (about 250 m error), with quality 0.5–0.55. Its `t_first` is the image time (so
  sensor-to-shooter time includes the delay), and its `t_last` and `t_shared` are the arrival
  time. A new track emits `Detected` (sensor `space_sar` / `space_eo`, data `t_image`,
  `latency_s`) and `TrackShared`. A report older than the side's current track is ignored.
* **Replay.** Each pass is a theatre-wide `SPACE_ISR_PASS` zone (8 min) plus a `Note` event
  saying whether the pass was usable and how many vehicles it imaged.

### 2. SATCOM availability (`space.satcom`, ENVIRONMENT phase)
Blue SATCOM is either up or down. It switches like a two-state Markov chain whose long-run up
share equals the target availability A:
`A = A_base x (1 - s x J_cp)`. Here `A_base = satcom_availability` (A-SP-02). With PLEO,
`A_base` becomes `1 - 0.3 x (1 - satcom_availability)`. `J_cp` is the Red comms-jamming
intensity at Blue command posts, and s is 0.5 for legacy terminals or 0.15 for PLEO.
Each tick: `P(down→up) = b = 1 - exp(-dt / mean_outage)` (30 min legacy, 10 min PLEO) and
`P(up→down) = b(1 - A)/A`. Published on the blackboard every tick:
`space.satcom_available` (bool, used by c2-autonomy), `space.satcom_latency_s` (0.6 s legacy,
0.06 s PLEO), `space.satcom_availability`, and `space.pleo_satcom`. Each outage is a
theatre-wide `SATCOM_OUTAGE` zone.

### 3. PNT (`space.pnt`, ENVIRONMENT phase)
* `space.alt_pnt = True` when `blue_alt_pnt` is bought. `space.alt_pnt_residual = 1 -
  gnss_alt_pnt_mitigation` (A-EW-08) is the share of the GNSS penalty that remains (0.3).
* When Red's effective EW effort `coa.ew_intensity x ew_intensity_mult` is 0.7 or more, Red adds
  wide-area counter-PNT. This is one theatre-wide `PNT_DEGRADED` zone on Blue, from
  H-hour − prep_fires_h to H-hour + 6 h, with intensity `0.6 x (e − 0.7)/0.3`, capped at 0.6.
* **Split with cyber-ew (no double counting).** cyber-ew owns GNSS jamming zones and the only
  GNSS Pk and speed modifiers. Those modifiers combine jamming and space degradation as
  `g = 1 − (1 − I_jam)(1 − I_pnt)` and apply the alt-PNT mitigation. The space package
  registers no modifiers.

### Metrics (`RunMetrics.extra`)
`space.satcom_uptime_frac`, `space.satcom_outages`, `space.isr_<stream>` (passes / usable /
detections), `space.isr_new_tracks_<side>`, `space.pnt_degraded_h`.

### Limitations
Theatre-wide footprints (the AO is small compared with imaging swaths). Space reports carry the
image position but the report time as `t_last`, because core drops a track `track_timeout_s`
after `t_last`; staleness is shown only by the lower quality. Red SATCOM is not modelled.

## 8. Cyber and electronic warfare

Cyber and EW are modelled as simple, explainable probabilistic modifiers. There is no RF
propagation and no exploit modelling. Both sides use the same mechanics.

### 1. Jamming zones (`EWSystem`, Phase ENVIRONMENT)
- **Who jams.** A jammer is any live platform in the EW category, or tagged `jammer`, that is on an `EW_SUPPORT` mission. Red EW with no mission yet also counts. A jammer is silent under EMCON (runtime tag `emcon`) or while in reserve, returning to base (RTB) or grounded.
- **Zones.** Each jammer projects a **JAMMING_COMMS** zone that degrades the enemy's radios and UAS control links. Red jammers also project a **JAMMING_GNSS** zone. Blue jammers do so only if tagged `jam_gnss`. Zones are centred on the emitter and move with it. They carry `source_entity`, so they disappear when the emitter dies.
- **Radius.** Taken from the platform tag `jam_radius_m:<m>`. Defaults are 10 km on the ground and 20 km in the air (CE-01/02). The GNSS radius is 1.5 × the comms radius (CE-03), or the `gnss_jam_radius_m` tag.
- **Per-platform intensity:** `i = mission intensity × activity(t) × ew_intensity_mult`, clamped to 0..1.
  - Red's mission intensity defaults to the COA's `ew_intensity`.
  - Blue's comes from the mission param, otherwise the `jam_intensity` tag, otherwise 0.6 (CE-04).
- **Red activity(t).** Before preparatory fires it is `ew_pre_h_level` (0.25). During preparatory fires it ramps linearly to 1. From H-hour it is 1. An EW-heavy COA (tag `ew` or ew_intensity ≥ 0.9) is at full effort for the whole preparatory window.
- **Several platforms in one entity:** `I = 1 − (1 − i)^n`. This is the same rule the registry uses for overlapping zones, so aggregate and entity modes agree, and losses reduce the jamming.

### 2. Modifiers
| Channel | Name | Factor |
|---|---|---|
| COMMS | `cyber_ew.jamming` | `q = 1 − jam_comms_effect × I_comms` at the entity, for its side |
| PK_SHOOTER | `cyber_ew.gnss` | weapons with `requires_gnss`: `1 − (1 − gnss_denial_pk_mult) × g` |
| PK_SHOOTER | `cyber_ew.link` | weapons with `requires_link`: `q`; AUTONOMOUS shooters: `1 − 0.5(1 − q)` (CE-05) |
| SPEED | `cyber_ew.gnss_nav` | `gnss_dependent` platforms: `1 − (1 − gnss_denial_speed_mult) × g` |
| DETECT_SENSOR | `cyber_ew.radar_jam` | radar sensors: `1 − radar_jam_effect × I_comms` at the observer |
| DETECT_TARGET | `cyber_ew.emitting` | active jammer: × `emitter_detect_mult` (1.75); ESM sensor vs non-emitting target: 0 |
| PK_TARGET | `cyber_ew.decoy` | inside own-side DECOY zone: `1 − (1 − decoy_pk_mult) × I_decoy` |

- **GNSS denial g.** `g = 1 − (1 − I_jam_gnss)(1 − I_pnt_degraded)`. This includes the space domain's PNT_DEGRADED layer, so GNSS denial is counted in one place only. For Blue with assured alternative PNT (`blackboard["space.alt_pnt"]`) or a platform tagged `alt_pnt`, `g` is multiplied by `1 − gnss_alt_pnt_mitigation` (0.7).
- **Where GNSS and link effects are evaluated.** They are evaluated at the shooter's position. This is a proxy, because the shooter-scope channel does not know the target.
- **Lost link.** `link_loss(world, e)` is true when `q < jam_link_loss_threshold`. It is published at `blackboard["cyber_ew.link_loss"]`.
- **ESM rule.** A passive ESM sensor only detects targets that are radiating. Radiating targets are:
  - active jammers;
  - platforms tagged `emitter` or `rf_emitter`;
  - command posts;
  - platforms with an active radar;
  - uncrewed aircraft (datalinks).

  Anything under EMCON, or tagged `passive`, is silent. **Correction, 24 December (D-055):** the engine never passed the observing sensor to this rule, so in every study up to 23 December ESM sensors also saw silent units. The rule now works through `esm_silent_factor` (A-EW-20): 1 = as in those studies (default), 0 = as written here. It is also exposed as `blackboard["cyber_ew.esm_can_detect"]`.

### 3. Cyber attacks on C2 nodes (`CyberSystem`, Phase C2)
- **Attack tempo:** `T = Σ intensity × platforms` over the attacker's live offensive cyber teams.
  - Red teams are CYBER-category platforms. Their intensity comes from the COA or mission `cyber_intensity`, times activity(t).
  - Blue teams are platforms tagged `offensive_cyber`. Their intensity comes from the `cyber_intensity` tag, default 0.5.
- **Attempts:** each enemy C2 node (C2-category entities grouped by unit) is attempted as a Poisson process with rate `λ = cyber_attempt_rate_per_h × T`.
- **Success probability:** `p = cyber_success_prob × (1 − D)`, where `D = min(cyber_defense_cap, 1 − (1 − cyber_defense_per_team)^n)` for n defensive teams (tag `cyber_defense`).
- **Effect of a success.** The node gets a CYBER_C2 zone. `data.mode` is delay (50%), degrade (35%) or deny (15%) (CE-08). The effect lasts U(30, 120) minutes (CE-09).
  - The zone's `data` also carries `node` (unit id), `entities`, `attacker` and `duration_s`.
  - The c2 domain applies the mode.
  - A NOTE event records the mode.
  - A node that is already affected cannot receive a second effect.
- **Red C2 degradation.** `blackboard["cyber_ew.red_c2_degraded"]` is the worst active mode on any Red C2 node: delay 0.8, degrade 0.6, deny 0.3, and 1.0 when there is no effect (CE-10).
- **Randomness.** One stream per (side, node). Exactly four uniforms are drawn per node per tick, so runs are deterministic.

### 4. Parameters
- **ModelParams (assumption IDs):**
  - A-EW-01..05 and A-CY-01/02 (existing);
  - A-CY-03 `cyber_defense_per_team` 0.3;
  - A-CY-04 `cyber_defense_cap` 0.8;
  - A-EW-06 `emitter_detect_mult` 1.75;
  - A-EW-07 `radar_jam_effect` 0.3;
  - A-EW-08 `gnss_alt_pnt_mitigation` 0.7;
  - A-EW-09 `ew_pre_h_level` 0.25;
  - A-EW-10 `decoy_pk_mult` 0.8.
- **Module constants (notional):** CE-01..CE-11, listed in the `common.py` and `cyber.py` docstrings.
- **Catalog.** All values in `data/platforms/cyber_ew.yaml` are notional, and each carries a rationale.

## 9. Command, control and autonomy

Owner: c2-autonomy. All C2 constants are **notional** (assumption IDs A-C2-10..30, listed by
`sim.c2.runtime.c2_assumption_rows()`); global knobs A-C2-01..07, A-EW-02/03, A-SP-02 live in `ModelParams`.

### 1. Command structure
A design lists C2 nodes (`main_cp`, `tac_cp`, `fires_cell`, `ship`, `relay`, `aerostat`) and gives every
element a `parent` node and a command relationship (OPCON/TACON/DS/GS/...). `sim.c2.export.command_hierarchy`
returns the tree for the CONOPS slides. **Succession:** command is held by the highest surviving CP:
main CPs in design order (primary, then alternate), then TAC CP, ship, fires cell. A decision point can
also transfer command explicitly (`relocate_c2` to another node, after a 10 min handover).

### 2. Communications network (`c2.comms`, every 120 s + on topology events)
* Nodes: Blue entities with comms + CPs/relays + one virtual SATCOM node. CPs and `mesh_relay` platforms
  form the backbone and relay traffic; other entities are leaves (they talk, but do not relay).
* Radio link between two nodes if distance <= min(ranges) (relays get x(1 + min(0.5, height/400 m))).
* Link quality = (1 - 0.4 (d/R)^2) x (1 - jam_comms_effect x worst jamming at either end) x other COMMS
  modifiers x 0.5 per end under cyber "degrade". Usable if quality >= `jam_link_loss_threshold` and the
  link passes this refresh's availability draw (`comms_base_reliability`). Jamming therefore *shrinks
  effective range*: long links fail first.
* SATCOM: terminals link via the SATCOM node when space reports it available, with probability
  `satcom_availability x (1 - outage)`, quality 0.85, half as sensitive to ground jamming, +1 s latency.
* Each node takes the lowest-latency path to the command root; each hop costs
  `comms_hop_latency_s / quality` (+ cyber delay at nodes passed). Result per entity: `connected`,
  `quality` (worst link), `latency_s` (x2 under EMCON). COMMS_LOST/RESTORED events are debounced
  (2 updates). Cyber "deny" removes a CP (a CP with `redundancy >= 2` is only degraded).
* Outputs: `world.c2` (root, node status, graph + articulation points = single points of failure),
  `blackboard["c2.links"]` for the replay map. The engine's comms-uptime metric reads `connected`.
* **Update cadence (A-C2-10, notional).** The network is rebuilt every `COMMS_UPDATE_S` = 120 s of
  simulated time (`sim/c2/runtime.py`), and *immediately* on the tick when something discrete changes
  the network: a command post or relay is destroyed, displaces or is grounded; a jamming, cyber-C2 or
  SATCOM-outage zone starts or ends; SATCOM service drops; command is handed over; EMCON is ordered;
  the Red HQ is lost. Between refreshes every entity keeps its last link, quality and latency
  (positions are effectively sampled every 2 min: a ground unit moves 1-2 km in that time, small
  against 10-30 km radio ranges; a moving jammer's footprint is likewise re-sampled at the refresh).
  The random link-availability draw is made once per refresh and holds until the next one. 120 s
  equals the lost-link timeout, so lost-link behaviour starts on the same schedule as before; if a
  forced refresh shifts the timer, the authority/lost-link check still runs on the tick the timer
  expires. Why: the graph rebuild was ~30 % of aggregate run time when done every 60 s tick; halving
  the cadence keeps Monte Carlo throughput within the performance budget while keeping every
  discrete C2 event (node loss, EW on/off, succession) on the tick it happens.

### 3. Kill chain: sensor -> C2 -> shooter
1. Sensor detects at t0 (if it is cut off, the report leaves when it reconnects).
2. Report reaches the root CP after the path latency; the targeting cell needs `c2_processing_s`.
   `t_shared = t0 + latency + c2_processing_s` (TRACK_SHARED event).
3. A different shooter must be connected and the track must have reached it (`+ its latency`).
4. The shooter's engagement decision takes `world.decision_latency` (by autonomy level: human-directed
   180 s, HITL 90 s, HOTL 20 s, autonomous 5 s), x operator load (below).
Own detections skip steps 2-3. Red shares tracks with a fixed 120 s latency (x2 if its HQ is lost).

**Operator load** (modifier `c2.operator_load`, recomputed after every comms refresh):
* *Engagement-approval queue* [A-C2-21]: 8 concurrent HITL approvals per main CP, 4 per other CP;
  demand = connected HITL/human-directed armed uncrewed platforms with a track in weapon range;
  `approval_load = max(1, demand / capacity)`.
* *Span of control* [A-C2-31..33] (NEXT_STEPS P1 realism item 3): operators =
  `operator_crew_frac` (0.25) x surviving crew of every working CP (main/tac CP, fires cell, ship; crew
  from the platform catalog, so CP casualties or a cyber-denied CP shrink the pool). One operator
  supervises `uxs_per_operator` (4) HITL or human-directed uncrewed systems; a HOTL system counts
  `hotl_supervision_weight` (0.5), an autonomous one 0. Supervised = alive, connected Blue uncrewed
  platforms in operation (not reserve, not grounded), excluding single-use munitions in the magazine
  (their human burden is the approval queue), space/reach-back services and passive sensor nodes.
  `supervision_load = max(1, weighted supervised / (operators x uxs_per_operator))`.
* *Effect*: HITL/human-directed uncrewed decision latency x `max(approval_load, supervision_load)`
  (the same saturated operators, so not multiplied); HOTL x `supervision_load`; autonomous and crewed
  unaffected. Tracks reported by supervised uncrewed sensors wait `c2_processing_s x supervision_load`
  before they are shared (step 2). One NOTE (`kind="operator_overload"`) is logged the first time the
  pool is overloaded; `RunMetrics.extra["c2.supervision_load_max"]` records the peak.
* Example: a design with the standard three CPs (40 + 12 + 12 crew) has 16 operators, i.e. capacity for
  64 HITL-equivalent systems (128 HOTL). The optimizer's opt_official_01 (114 HOTL quads, 24 HOTL armed
  UGVs, 24 HOTL resupply UGVs, 15 HITL ISR UGVs, ...) peaks at about x2.

### 4. Authority, ROE and lost link
* Crewed platforms always hold engagement authority. Uncrewed operate at min(level, ROE maximum).
* AUTONOMOUS may engage without a link **only inside the ROE autonomous engagement zones** (EA EAST);
  elsewhere it behaves as human-on-the-loop. HOTL/HITL/human-directed uncrewed systems need a live link.
* ROE check (every Blue engagement): no indirect fire into urban terrain; no indirect/loitering/air-to-
  ground strikes inside no-strike objectives (the Port); autonomous shooters without a link may only
  fire at targets inside the zones; positive ID = own detection, or a shared track of quality >= 0.5
  that has reached the shooter. RF C-UAS is non-lethal.
* Lost link (after 120 s without a link): HOLD (stop, weapons tight), RETURN_TO_BASE (route home, RTB),
  CONTINUE_LAST_ORDER (keep mission; autonomous-zone engagements only), AUTONOMOUS_ENGAGE (only legal at
  AUTONOMOUS; else treated as HOLD). Mission restored on reconnection.
* Operator load: each CP supervises 8 (main) / 4 (other) concurrent HITL approvals; HITL decision
  latency x max(1, demand / capacity).

### 5. Decision points
Each design DP = trigger + authority + decision time + options (+ `when` rules) + default + contingency.
* Triggers use **Blue perception** (tracks, not ground truth): phase line crossed by >= X% of Red
  maneuver strength; Red in sector; objective threatened/lost; ISR coverage of a sector (fraction of a
  1 km grid inside 50% of sensor ranges or a space-ISR pass); Blue/Red strength; comms connectivity;
  CP lost; time. Optional `hold_s` (condition must persist).
* Decision delay: commander/staff = decision time (x1.5 after succession, + cyber delay); pre-delegated
  ("autonomous"/"pre-delegated" authority) = decision time x autonomous/HITL latency ratio and executed
  directly on the platforms; **contingency** (authority CP lost or cut off) = subordinates execute the
  default after 2x the decision time.
* Policy: first option whose `when` rule holds (e.g. `red_axis: AA_NORTH`, `comms_connected_below: 0.5`),
  else the default. Actions: commit_reserve, retask_isr, set_autonomy, shift_fires, reposition, withdraw,
  activate_obstacle (request in `blackboard["land.obstacle_requests"]`), relocate_c2, emcon, none.
  Orders travel over the network (`c2.orders`; disconnected recipients wait; expire after 2 h).
* Metrics: DECISION_POINT events, `RunMetrics.decision_points_fired` (trigger, option, mode, times) and
  `decision_latency_s` = first effect (first order received / direct execution) - trigger.
* Exports: `sim.c2.decision_support.decision_matrix_rows`, `sim.c2.export.decision_matrix_csv`,
  `decision_tree_mermaid`.

### 6. Sample designs (data/designs)
| Design | Concept | Est. cost / personnel (notional catalog costs) |
|---|---|---|
| baseline_balanced | crewed mech at the crossings, uncrewed ISR/LM screen, fires, AD, 3 CPs + relays + aerostat | ~0.86 B / ~750 |
| legacy_heavy | crewed armor/mech mass, attack aviation, HITL-only uncrewed | ~1.05 B / ~1,010 |
| autonomy_max | armed UGV belt + LM/swarms in EA EAST, crewed reserve only, dense mesh | ~0.48 B / ~280 |
| sensor_strike_mesh | layered ISR + fires cell + LM/rockets, thin ATGM screen | ~0.62 B / ~420 |

Limitations: no radio LOS/terrain masking; one shared track per target; Red C2 reduced to an HQ latency
factor; Red strength for rules assumes accurate battle-damage assessment.

## 10. Scoring, Monte Carlo, sensitivity and optimisation

Code: `sim/analytics/` (`scoring.py` + `scoring.yaml`, `montecarlo.py`, `results_db.py`, `stats.py`,
`sensitivity.py`, `optimizer.py`, `export.py`, `figures.py`), API routers `sim/api/routes_jobs.py` and
`sim/api/routes_export.py`.

### Cycle 2 scoring (one run)
`total = 50% Mission + 15% Human risk + 10% Resources + 10% Speed + 10% Resilience + 5% Scalability`
(the published weights, fixed in `contracts.CYCLE2_WEIGHTS`). Each criterion is `100 x sum(w_i x s_i)`. Each
sub-metric `s_i` runs from 0 to 1, and the sub-metric weights `w_i` (in `scoring.yaml`) sum to 1. Most sub-metrics use a linear
ramp: `ramp(x, good, bad)` = 1 at or better than `good`, 0 at or worse than `bad`. Anchors come from `scoring.yaml`, and
`scenario.scoring_refs` overrides them. All sub-metric weights and anchors are **notional** (the judges' sub-metrics are
not published).

| Criterion | Sub-metric (weight) | Formula |
|---|---|---|
| Mission | objective_control (.35) | objective-weighted time-average Blue control |
| | red_penetration (.20) | 1 - Red penetration fraction toward Camp Oland |
| | end_state (.20) | 0.6 x Camp held + 0.4 x Port held at end |
| | friendly_access (.15) | 0.5 x LOC open fraction + 0.5 x port throughput fraction |
| | red_culmination (.10) | 1 if Red culminated before crossing PL DELTA; <= 0.5 decaying if after; 0.5 if never culminated and never crossed; 0 if crossed and never culminated |
| Human risk | personnel_casualties (.50) | ramp(casualties, 0, personnel_cas_ref=150) |
| | crewed_platform_losses (.20) | ramp(crewed losses, 0, crewed_loss_ref=20) |
| | uncrewed_loss_share (.15) | uncrewed / all platform losses (1 if none) |
| | combat_power_retained (.15) | Blue combat power at end / start |
| Resources | force_cost (.50) | ramp(cost / budget cap, 0.30, 1.00); over budget is flagged |
| | loss_and_expenditure (.50) | ramp((loss + munitions cost) / force cost, 0, 0.5) |
| Speed | sensor_to_shooter (.45) | ramp(median latency, 60 s, 900 s) |
| | time_to_defense (.35) | ramp(time to 80% defend power in position, 2 h, 6 h); never = 0 |
| | decision_latency (.20) | ramp(median decision-point latency, 120 s, 1800 s) |
| Resilience (run proxy) | comms_uptime (.40), kill_chain_completion (.35), c2_node_survival (.25) | fractions |
| Scalability (run proxy) | mission_per_cost (.50) | min(1, mission(0..1) / (cost/cap) / 2.0) |
| | red_destroyed_per_cost (.50) | min(1, Red power destroyed / (cost/cap) / 1.5) |

If a sub-metric can't be measured (for example, no engagements happened), it gets a neutral 0.5 and a note. It never raises an error.
**Win** (PLAN §6) = Camp AND Port Blue-held at end AND (Red never crossed PL DELTA OR culminated first).
Known incentive: `uncrewed_loss_share` rises when extra uncrewed systems are lost. This follows the guide's "fraction of losses that
are uncrewed". The effect is bounded because combat_power_retained and loss cost penalise the same losses.

### Design-level resilience and scalability (Monte Carlo)
Each design is also run with paired seeds on the standard COA and the baseline variant under these excursions:
`ew_contested` (also paired across all COAs in the main grid), main CP destroyed at H-hour, and 50% of ISR lost
at H-hour. It is also run with the force scaled to 0.75 and 1.25.
* degraded ratio = mean over excursions of min(1, mean degraded mission score / mean nominal mission score)
* scaling score = 0.6 x min(1, M(0.75)/M(1.0)) + 0.4 x (M(1.25) - M(1.0)) / (100 - M(1.0)), clipped to [0, 1]
  (= 1 when there is less than 1 point of headroom)
* final criterion = 0.5 x run proxy + 0.5 x 100 x design-level value; the total is recomputed (`total_final`).

### Monte Carlo statistics
Cells = designs x COAs x variants x seeds (`seed0 + i`, the same seeds everywhere: common random numbers).
Per design the runner reports these statistics:
* mean, std, and the Student-t 95% CI of the total score
* P(win), with a Wilson CI
* worst variant (the lowest mean). The design is robust if P(win) >= 0.5 in that variant.
* by-variant and by-COA tables, and a histogram
* the 3-run-average distribution. Pick a variant at random, use the standard COA, draw 3 runs, and average them. This is repeated 4000 times and gives the mean, std, P10 and P90.
* convergence: the running mean moved < 1 point over the last 25% of runs (n >= 8).

Runs are stored one row per run in `results/mc/<study>/parts/*.parquet` and queried with DuckDB. Resume skips
`RunSpec.key()` + the design content hash, so a design edited under the same id is re-run.

### Sensitivity
OAT tornado: every ModelParams assumption is set to its low bound and then its high bound, on paired seeds with the standard COA and baseline variant.
`swing = score(high) - score(low)`. Sobol: SALib Saltelli/Sobol' sampling over the top-k OAT parameters, with
first-order S1 and total ST indices. Values are rounded to 3 decimals so that each point has a unique run key. The swing and ST values are written into
the ASSUMPTIONS.md Sensitivity column (HIGH >= 5 points, medium >= 2 points).

### Optimizer
The optimizer uses NSGA-II (Optuna) over a genome with these genes: seed design, per-element quantity multiplier {0..2},
uncrewed autonomy level (within platform support and ROE), position template (forward/depth swap of battle positions),
reserve share, and add-on packages from a catalog menu (~2% of the budget cap per lot, with sector choice). After each change, the design is repaired to fit
the budget and personnel caps by trimming the largest contributor by 10%. Every candidate runs on the same
(variant, COA, seed) cells. The objectives are to maximise the robust score `mean - lam x std`, minimise cost, and minimise mean Blue
casualties. The top designs are saved as YAML, with evidence JSON and an optional confirmation MC.

### Scoring profiles and re-scoring (2026-12-20)
* `scoring.yaml: profiles.eval_framework_2026` gives the four official Mission Accomplishment conditions (SRC_FF_EVAL_FRAMEWORK
  pp. 3-4) at 0.25 each, and adds `personnel_exposure` to Human Risk. The formulas are in the scoring.yaml comments and in
  MODEL_REFERENCE §10. `ScenarioSpec.scoring_profile` selects the profile (None = default, unchanged).
  Precedence: explicit `profile=` argument, then a profile already applied to `config`, then the scenario field.
* `python -m sim.analytics.rescore --study S` re-scores stored runs from their metric columns. It writes
  `results/summary/rescore_<S>.csv/json`.
* Five-year fieldability: `data/fielding.yaml` is checked in `sim/core/design_tools.validate_design`, and
  `optimizer.build_menu` filters on it. The optimizer also skips seed designs that use `beyond_5yr` platforms.
  `apply_genome` now resets lost-link `autonomous_engage_within_roe` to `hold` whenever it lowers an element below AUTONOMOUS.

## 11. gaps

Everything here is **off by default**. With every switch off, the same seeds give the same event logs as before
(checked on 32 battles and pinned in `tests/gaps/test_gap_list.py`). Each switch is a parameter in `ModelParams`, so its
number is listed with a reason in `ASSUMPTIONS.md`. Named cases are in `sim/fidelity/variants.yaml`; design what-ifs are
written `layered_v1+tighten` (`sim/core/design_edits.py`) and never change the design file.

### 1. Two model errors found on the way
| Error | Effect | Correction (off by default) |
|---|---|---|
| Passive radio sensors saw units that were not transmitting. The rule in the cyber/EW note was never applied, because the engine did not tell it which sensor was looking. | Blue's 12 ESM sets and 12 EW aircraft saw silent tanks and men on foot at 25 to 40 km from the first minute. | `esm_silent_factor` = 0 (A-EW-20) |
| Red's HQ and support vehicles all joined the main effort's road from the first minute. | The HQ drove past Blue's obstacle sites and died about 45 minutes in, five hours before the attack. | `red_support_own_company` = 1 (A-RED-15) |

Both together are the variant `model_corrections`. The published studies used neither, so both settings are reported.

### 2. Fix first
- **Autonomous fire near towns** (`autonomy_town_buffer_m`, A-ROE-01). The five towns in EA EAST are cut out of it with a
  margin. A system in autonomous mode may not fire at a target there, and a munition whose target has driven into one
  aborts. Systems with a person in or on the loop are not affected.
- **Autonomy when jammed** (`+tighten`). Every element in autonomous mode holds fire when cut off, and the decision that
  would have released more autonomy takes it back instead.
- **Swarm packages** (`+swarm_fwd`, `+no_swarm`). `el.launched.*` counts what each element launched.

### 3. Close next
- **Port, fuel and power damage** (`owa_damage_per_hit`, `owa_port_dependence`). A site hit h times keeps `(1 - d)^h`.
  Port throughput = port × (1 - 0.3 × fuel lost) × (1 - 0.3 × power lost). `civil.infrastructure_damage_frac` is the
  weighted loss over the four sites; the score takes up to half of the infrastructure condition away for it.
- **Loss of a key capability** at H-hour: `excursion_*_loss*`. Main command post, all relays, satellite support, all
  missile and interceptor launchers, half the attack drones, half the sensors.
- **Special-forces raids** (`sof_teams`). Teams of eight wait about 3 km from the Port or the airport, walk in one hour
  before H-hour and, while alive, unpinned and within 300 m, finish one demolition task per 30 minutes, four at most. At
  the Port a task cuts throughput; at the airport it destroys parked drones and munitions. `+security` adds eight squads.
- **Red strength** (`red_strength_mult`). Every unit, rounded so that totals per role are right.
- **Civilians** (`civ_present`). Nobody is placed on the map. Each Blue shot at a ground target harms civilians with chance
  `civ_present × presence × [civ_id_error × 2(1 - track quality) + civ_area_harm for area fire in a town]`, presence 1 in
  a town, 0.3 within 500 m of a road, 0.05 elsewhere. Index = `1 - exp(-incidents / 10)`. It counts incidents, not people.
- **Support company** (`+support_co`). 190 people, 70 vehicles, $35 million. It is a target; it does not make drones fail less.
- **Key-task measures** (`task_measures`). `kt1.*` to `kt5.*`, see `sim/domains/gaps/measures.py`.

### 4. Added
- **Red HQ destroyed** (`red_hq_loss_delay_min`): companies halt, no reserve, no re-planning for that long.
- **Cyber with effect** (`cyber_order_delay_min`, `cyber_port_cut`), **air contested** (`blue_flight_denial`,
  `red_jet_denial`), **decoys and lasers** (`+decoys`, `+lasers`; lasers weaken with haze and rain).
- **Assumed threats:** armed underwater drones (`uuv_*`; package pp. 19 and 26 disagree) and long-range jamming
  (`lr_jam_*`; the package lists no jammer).
- **Enemy radio silence** (`red_radio_silence`). Until H-hour Red's emitters are off the air and its linked drones are down,
  and Red passes its own sightings on 30 minutes later.

### 5. Not modelled
A misidentified target still counts as fired at. Raiders do not hide again after a task. Cut-off munitions can still only
hit what their own unit sees, so more authority does not help them. Civilians do not move. Damage is not repaired.
