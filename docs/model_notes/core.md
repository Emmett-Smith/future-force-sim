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
`F_sensor` / `F_target` are named modifiers (uncrewed observers get `autonomy_pd_mult` [A-AUT-01];
jamming, smoke, etc. come from domain packages). Air radars ignore aircraft below `min_alt_target_m`.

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
  `F_shooter` includes `1 − 0.5 × suppression`, `autonomy_pk_mult` for uncrewed HOTL/autonomous shooters [A-AUT-02],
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
`round(personnel × killed / count)` unless given explicitly. Suppression rises by
`suppression_per_loss × killed / count` [A-ATT-07] (max 1) and recovers by `suppression_recovery_per_h` per hour [A-ATT-08].
Suppression halves combat power and Pk at full value and slows movement (`× (1 − 0.5 s)`).

## 6. Movement
Speed = (road speed on road cells, otherwise cross-country speed) × land-cover factor × SPEED modifiers
(`red_speed_mult × coa.speed_mult` for Red [A-RED-06]) × (1 − 0.5 × suppression). Aircraft fly at cruise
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

Non-ModelParams structural constants (for ASSUMPTIONS.md): sensor eye height 2 m AGL; signature
exponents 1/4 and 1/2; detection curve `1 − u²`; √-count diminishing returns; minimum concealment
factor 0.05; arrival tolerance 150 m; LOC buffer 1.5 km; time-to-defence 80 % / 300 m; metric
sampling 60 s; impassable-cell escape speed 25 % of cross-country; built-in C2 node (6 crew,
USD 1 M, signature 1.5) when a design's C2 node has no catalog platform.
