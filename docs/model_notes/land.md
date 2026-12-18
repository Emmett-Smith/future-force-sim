# Land domain — model notes (land-domain)

Code: `sim/domains/land/` (`behavior.py`, `fires.py`, `obstacles.py`, `__init__.py`). Catalog:
`data/platforms/land.yaml`. Symbols in `code font` are catalog values or `ModelParams` fields
(assumption IDs in brackets). The engine applies Red speed/fires multipliers, autonomy Pd/Pk,
prepared defence and land-cover cover exactly once; nothing here re-applies them.

## 1. Blue land behaviour (`land.behavior`, DECISION phase)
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

## 2. Indirect fires (`land.fires`, ENGAGEMENT phase; claims `WeaponKind.INDIRECT`)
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

## 3. Obstacles and engineers (`land.obstacles`, MOVEMENT phase after core movement)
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

## 4. Urban defender (`PK_TARGET land.urban_defender`)
The core multiplies Pk by the land-cover `cover_pk_mult` c (urban 0.6) for everyone. A unit
DEFENDING in urban cover gets `urban_defender_mult` u [A-ATT-05] *instead of* c, via the factor
`min(1, u / c)`, so the net urban effect is `min(c, u)` — no double counting. Defaults u = c = 0.6
mean no extra effect; it bites in sensitivity runs with u < c. Prepared posture stacks (fortified buildings).

## 5. Catalog
Blue crewed: IFV, MBT, infantry squad (ATGM), ATGM team, 155 mm SP howitzer, rocket launcher,
120 mm mortar, engineer squad, scatterable obstacle system. Uncrewed: small ISR UGV, armed medium
UGV, obstacle UGV (`blue_ugv_obstacle`, notional). Combat value on the red.yaml scale (IFV 1.0,
MBT 1.6). Cited: rocket range 70 km (`SRC_CRS_R46721`), rocket load 6 (`SRC_LM_HIMARS`), 155 mm range
30 km (`SRC_CRS_R46721`). Everything else is notional with a rationale.

## 6. Structural constants (for ASSUMPTIONS.md)
Arrival tolerance 150 m; counterattack radius 3 km / re-goal 500 m; fires priority ×2,
counter-battery ×1.5, 5 candidates per shooter, fire only from the halt; Red breach ×0.5, lane
fraction 0.25, engineer reach 1.5 km, site match 1 km, default belt radius 700 m; engineer fall-back
to the nearest battle position closer to Camp.
