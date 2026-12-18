# Maritime domain: model notes (maritime-domain)

Code: `sim/domains/maritime/systems.py`. Constants: `sim/domains/maritime/params.yaml`. All of them are
notional with a stated rationale, because no verified maritime source exists in `data/sources.yaml`.
A ModelParams field named `maritime_<key>` overrides the YAML value. Catalog: `data/platforms/maritime.yaml`.

## 1. Blue sea behaviour (`maritime.behavior`, DECISION)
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

## 2. Red littoral threats (mechanics only; red-ai does the tasking, see red.md §4)
* Committed fast attack craft and strike USVs follow the path Red sets along AA_LITTORAL to the port.
* **Minelaying.** A Red vessel on an OBSTACLE mission with `params.effect = "sea_mines"` must spend
  `mine_lay_time_s` (30 min) inside its mission disc (PB_HARBOR). It then creates one SEA_MINES zone:
  owner Red, affects Blue, intensity = `params.intensity` (= COA `maritime_intensity`), with the mission
  disc's centre and radius. The mines stay if the layer is later sunk.
* **One-way attack craft** (tag `one_way_attack`, either side): every anti-ship shot fired uses up one
  platform. It is recorded as a loss with cause `expended_one_way`, so the expended craft shows up in loss
  costs.

## 3. Mines and clearance (`maritime.mines`, ENGAGEMENT)
* **Mine hazard.** A Blue surface vessel inside mines of combined intensity I loses platforms
  ~ Binomial(n, 1 − exp(−λ · I · Δt_h)), with λ = `mine_hazard_per_h` (0.05). UUVs are exempt.
* **Clearance.** This follows the random-search law: coverage grows exponentially with swept area. With
  n MCM platforms inside a zone of area A km², the intensity update is
  I ← I · exp(−n · q · Δt_h / A), with q = `mcm_sweep_km2_per_h` (0.5). The zone is deleted, and a Note
  event emitted, once I < `mine_clear_threshold` (0.02). Example: two UUVs in the 7.1 km² harbor box cut
  the intensity by a factor e every ~7 h.

## 4. Port throughput (`maritime.port`, LOGISTICS, before metrics sampling)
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

## 5. Assumptions for ASSUMPTIONS.md
A-MAR-01 patrol dwell 600 s; A-MAR-02 intercept reach box + 4 km, re-plan 120 s; A-MAR-03 lay time 30 min;
A-MAR-04 mine hazard 0.05 /platform-h; A-MAR-05 MCM sweep 0.5 km²/UUV-h, clear threshold 0.02;
A-MAR-06 port radius 5 km, 0.15 per craft, mine weight 0.8; A-MAR-07 one shot = one expended
one-way craft; A-MAR-08 Red fires on the port are not modelled in F (open issue).
