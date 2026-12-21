# Core engine — model notes (sim-core)

Plain-language description of every equation in `sim/core/` and `sim/fidelity/`. Symbols in
`code font` are YAML catalog values or `ModelParams` fields (assumption IDs in brackets).

## 1. Time, randomness, determinism
* **Hybrid clock.** Fixed tick `dt` (aggregate 60 s, entity 10 s; `aggregate_dt_s` / `entity_dt_s`
  or `RunSpec.dt_s`), `t = tick × dt`. A priority queue holds discrete callbacks (e.g. a track
  reaching the network); each runs at the start of the tick containing its time, ties broken by
  scheduling order. Systems then run in fixed (phase, name) order.
* **Random numbers.** Every draw comes from a stream named by stable strings (e.g. `fire/MECH_C1`),
  seeded via SHA-256 of the names + run seed. Same seed ⇒ byte-identical event log; adding a unit
  never changes another unit's stream. Detection uses counter-based uniforms: one independent
  number per (sensor, target, tick) from a SplitMix64 hash.
* The event log is canonical JSON; its SHA-256 is the run fingerprint (`RunResult.event_hash`).

## 2. Building the forces
* AGGREGATE: one entity per design element / Red OOB unit carrying `count` platforms. ENTITY: one
  entity per platform, scattered uniformly in a disc of radius `spread_m` around the assigned
  position (land units never on water).
* Blue quantities × `force_scale`, rounded half up. Red UAS / loitering-munition units × `red_uas_mult` [A-RED-03].
* Personnel = count × (crew + dismounts). Blue starts at the Camp supply point (land/air), the port
  berths (sea), or the main CP (space/cyber) and drives to its position from t = 0.

## 3. Detection (`sim/fidelity/aggregate.py`)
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

## 4. Engagement and attrition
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

## 5. Damage and suppression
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

## 6. Movement
Speed = (road speed on road cells, otherwise cross-country speed) × land-cover factor × SPEED modifiers
(`red_speed_mult × coa.speed_mult` for Red [A-RED-06]; `logistics.fuel` = 0 for a vehicle with an empty
tank, see §9) × (1 − 0.5 × suppression). Aircraft fly at cruise
speed ignoring terrain; boats stay on water. Units follow A* paths over the terrain.

## 7. Default behaviour (only if no domain behaviour is installed)
Blue moves to its positions and digs in: `posture` grows linearly to 1 over `prepare_time_h` [A-ATT-04].
A Blue defending unit below `blue_unit_breakpoint` [A-BLU-01] withdraws to Camp. Red manoeuvre units follow
the COA main axis from H-hour; a Red company below `red_unit_breakpoint` [A-RED-01] halts; the Red attack
culminates when manoeuvre + armour combat power falls below `red_force_breakpoint` [A-RED-02] (or the COA's).

## 8. Objectives and metrics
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

## 9. Logistics (`sim/domains/logistics/`, Phase.LOGISTICS, bookkeeping every 5 min [LOG-00])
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
