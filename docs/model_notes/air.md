# Air domain — model notes (air-domain)

Code: `sim/domains/air/` (`sortie.py` = behaviour, `loitering.py` = loitering munitions and
terminal air defence). Catalog: `data/platforms/air.yaml`. Both sides use the same rules (Red
tasking comes from red-ai missions, see `red.md` §4). Constants marked AIR-xx are notional
module constants (listed at the end for ASSUMPTIONS.md).

## 1. Sorties and availability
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

## 2. Where aircraft fly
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

## 3. Loitering munitions (claimed kind LOITERING)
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

## 4. Air defence and C-UAS against aircraft
SHORAD, MRAD and C-UAS vehicles/teams are LAND-domain entities on AIR_DEFENSE missions. They are
moved to their site by the land/default behaviour. They fire at air *tracks* (UAS, helicopters)
through the generic engagement. Their air-search radars (`min_alt_target_m` 5–30 m) see aircraft
flying at cruise altitude. Red SHORAD and MANPADS engage Blue aircraft in the same way.
"Protecting the asset" emerges from where they are placed: they intercept loitering munitions
aimed at anything within their weapon range.

## 5. Catalog provenance
Cited (verified sources): G1 quad speed and wind limit (SRC_SKYDIO_X10D); G2 endurance 18 h
(SRC_INSITU_SCANEAGLE); G4 endurance 25 h (SRC_GAASI_GRAY_EAGLE); small LM speed, endurance and
10 km range (SRC_AV_SWITCHBLADE_300_B20); large LM speed and endurance (SRC_AV_SWITCHBLADE_600);
attack helicopter crew 2 (SRC_BOEING_AH64E). Every other value is notional and carries a
rationale: Pk tables, rates, load-outs, costs, radar ranges, weather limits, and the whole swarm
concept.

## 6. Constants (notional)
AIR-01 orbit radius 1500 m (800–3000 m); AIR-02 re-plan transit when the orbit point moves
> 500 m; AIR-03 helicopter stand-off 0.6 × A2G range; AIR-04 re-target radius 2 km; AIR-05 at
most one munition in flight per target platform; AIR-06 RF-defeat Pk × 0.3 against no-link or
autonomous munitions; 6 orbit waypoints; arrival tolerance 150 m.

## Geran-2 swarm excursion (D-052, off by default)

With `owa_swarm_size` > 0 (variants `geran_swarm`, `geran_surge`) the Geran-2 stock flies in waves at fixed port
infrastructure instead of leaving one at a time against tracked units. Each group flies straight at cruise speed in 10 s
steps. Blue finds it with the standard per-look detection equation inside the terrain-masked radar horizon, then every
air-defence channel in range fires once per engagement cycle until its magazine is empty. Drones that arrive hit with
probability `owa_hit_prob`. Counts and costs go to `owa.*` in the run metrics. Hits do not change the score. Equations and
assumptions: `sim/domains/air/swarm.py`; results: VALIDATION.md §6.2.
