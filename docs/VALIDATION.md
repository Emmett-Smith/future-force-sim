# Validation: outcome ranges against public literature, and a face-validity checklist

Status: written 20 Dec 2026 (NEXT_STEPS P1, realism item 10). Owner: docs-evidence.
Data: the official-scenario production study `production_official_v2`, read from the Parquet run
store without re-running anything. It has 1,920 main-grid runs: 8 designs × 5 model variants
× 8 official Red COAs × 6 seeds. The resilience and scale excursion runs in the same store are
excluded. Notional `production_v2` (1,320 runs) is quoted for contrast where it differs.

**What this document is and is not.** This is a *face-validity and benchmark* check. It asks
whether the simulator's outcome ranges fall where public combat-modelling literature, doctrine
and recent war data say they should. It is **not** predictive validation. No public data exist
for this scenario, and the judges' ICONS model is not available to us. Every literature figure
below comes from a source in `data/sources.yaml` with `verified: true`, and was read on the
page cited in this session. Some sources are "Crossref metadata only" (Washburn & Kress,
Mearsheimer, Hughes). Those are cited for method only, never for numbers. Where we found no
verified figure, this document says "no verified public benchmark found".

---

## 1. Bottom line

1. **Direction is right.** The defender wins more often when Red's force ratio is lower. Red is
   beaten when it disperses its effort, and does best when it concentrates on one axis. Unopposed
   march speeds match doctrinal planning speeds. Exchange ratios in the official scenario
   (Red:Blue ≈ 1.5 to 2.4) sit inside or just below the range CSIS reports for Russia's war in
   Ukraine.
2. **Magnitudes are too high in three places.** These are the findings a domain expert will
   notice first:
   - **Losses before an attack is called off.** Red typically loses **~57% of its combat power**
     (P10 to P90: 49% to 77%) before it culminates and withdraws, all within about **1 to 3 hours**.
     In Helmbold's historical data (RAND R-772), neither side passed 50% casualties in 98% of
     Willard's battles, and in the median battle the larger loss was only 12.5%. RUSI reports
     Russian assault units being rotated at about 30% casualties. Helmbold also finds that a fixed
     casualty break-point (our A-RED-01/02) is not supported by the data.
   - **Advance rate through defended ground.** The fastest Red lead element crosses the Blue
     defensive zone at **~9 to 12 km/h**, and night does not slow it. ATP 5-0.2-1 gives brigade
     opposed advance rates of **0.6 to 1.5 km/h** (mounted, open terrain, attacker:defender 1:1 to
     2:1). Even with negligible resistance the rate is only 1.7 to 3.0 km/h, and every rate is
     halved at night.
   - **Blue loitering-munition effectiveness.** Blue gets **0.40 kills per launch** (median).
     RUSI's figures imply that fewer than about 0.2 drone strikes per launch destroy an armoured
     target. Red's rate (0.08) is consistent. The ew_contested variant does not lower Blue's rate,
     because the official Red has no jammers.
3. **Blue casualties are in the upper tail of history.** The repositioned designs lose a median of
   22% of their personnel in a win, and 42% of wins cost more than 25%. In Helmbold's data, 88% of
   side-casualty fractions in defender-won battles stayed below 25%.
4. **What this means for the evidence.** The model is a *relative* design-comparison tool, and these
   biases apply to every design. Their likely effect on design ranking:
   - Designs that rely on attriting Red quickly look somewhat better than they should.
   - Designs that rely on delay and time look somewhat worse.
   - Absolute casualty and time figures should not be quoted as predictions.

   Section 6 lists the cheapest calibration changes. Each is a parameter or variant change, not
   new physics.

---

## 2. How the model numbers were computed

| Metric | Definition (run-level column in `results/mc/production_official_v2/parts/*.parquet`) |
|---|---|
| Loss-exchange ratio (LER), personnel | `red_personnel_cas / blue_personnel_cas` (Blue floor 1) |
| LER, platforms | `red_platforms_lost / (blue_crewed_platforms_lost + blue_uncrewed_platforms_lost)` |
| LER, crewed | `red_platforms_lost / blue_crewed_platforms_lost` |
| Red loss fraction | `1 − red_combat_power_final_frac` (combat-value weighted, end of run) |
| Culmination time | `red_culminated_t − H-hour` (H = 6 h; 3 h hasty; 18 h night swarm) |
| Advance rate | phase-line distance from PL ALPHA (FLET) ÷ (`pl__PL_X − pl__PL_ALPHA`). Uses the **first** Red penetrating element on **any** axis (core.objectives). PL BRAVO 5.1 km, PL CHARLIE 10.6 km (airport / northern suburbs, edge of the main defence), PL DELTA 13.6 km (city crossings, beyond BP South 2) |
| Blue casualty fraction | `blue_personnel_cas ÷ design personnel` (`sim.analytics.optimizer.design_cost_personnel`: hybrid / balanced repositioned 754 / 750, legacy 1,006, autonomy_max 294, sensor_strike_mesh 430) |
| LM effectiveness | `extra__air.lm_kills_{blue,red} / extra__air.lm_launched_{blue,red}`. A swarm package counts as one launch, and its sub-munitions can each kill |
| Force ratio | Σ quantity × `combat_value` of ground maneuver platforms (catalog), from the OOB and design YAML. Fires, aviation, drones and LMs are **not** included |

Ranges are given as P10 / median / P90 across runs unless stated. Red personnel fractions use
~608 people in the official Red OOB (catalog crew + dismounts, aircrew included), so they are
approximate.

---

## 3. Model outcome ranges

### 3.1 Whole official grid (1,920 runs)

| Metric | P10 / median / P90 |
|---|---|
| LER personnel (Red:Blue) | 0.82 / **1.73** / 7.3 |
| LER platforms | 0.62 / **1.49** / 4.1 |
| LER crewed platforms | 1.03 / **2.24** / 8.4 |
| Red combat power lost (end of run) | 0.49 / **0.57** / 0.77; >50% in 88% of all runs and 96% of Blue wins |
| Red personnel lost (share of ~608) | 0.46 / **0.56** / 0.68 |
| Red battalion culminates | 92% of runs; **1.0 / 1.3 / 2.9 h** after H-hour |
| Lead element FLET → PL BRAVO | 9.3 / **20.5** / 25.7 km/h |
| Lead element FLET → PL CHARLIE | 9.1 / **11.6** / 18.8 km/h (reached in 64% of runs) |
| Lead element FLET → PL DELTA | 7.9 / **9.1** / 13.9 km/h (reached in 42% of runs) |
| Night COA (H = 18:00) vs standard (H = 06:00), FLET → PL CHARLIE | 11.4 vs 11.4 km/h (no night effect on movement) |
| Blue personnel casualties per run | 51 / **200** / 409 |
| Blue LM kills per launch | 0.25 / **0.40** / 0.54 (conservative_autonomy variant 0.25; ew_contested 0.41) |
| Red LM kills per launch | 0.00 / **0.08** / 0.22 |
| Share of Red platform losses caused by Blue LMs | 0.26 / **0.37** / 0.53 |

### 3.2 By design (medians; P(win) = share of runs won)

| Design | Ground CV ratio Red:Blue | P(win) | LER pers. | LER plat. | Blue cas. / run | Blue cas. fraction | Red lost |
|---|---|---|---|---|---|---|---|
| legacy_heavy | 0.52 : 1 | 0.88 | 1.08 | 1.10 | 284 | 0.28 | 0.55 |
| baseline_balanced_official | 0.74 : 1 | 0.80 | 1.91 | 2.30 | 177 | 0.23 | 0.57 |
| hybrid_resilient_official | 0.69 : 1 | 0.78 | 2.13 | 2.43 | 173 | 0.22 | 0.58 |
| hybrid_resilient (as designed) | 0.69 : 1 | 0.65 | 1.55 | 1.95 | 247 | 0.32 | 0.60 |
| baseline_balanced (as designed) | 0.74 : 1 | 0.63 | 1.54 | 1.82 | 233 | 0.29 | 0.56 |
| autonomy_max_official | 1.44 : 1 | 0.32 | 3.04 | 0.99 | 107 | 0.37 | 0.56 |
| autonomy_max (as designed) | 1.44 : 1 | 0.30 | 2.60 | 1.30 | 131 | 0.44 | 0.57 |
| sensor_strike_mesh | n/a | 0.29 | 1.89 | 1.70 | 188 | 0.42 | 0.57 |

Red ground maneuver combat value is about 50: ME 14.1, SE1 14.1 and SE2 (reserve) 22.0. On the
main (E20) axis, ME + SE2 = 36 meets Blue's forward battle position BP South 2, which has 18.2 in
the repositioned designs. That is about **2:1 at the point of attack**, or about 0.8:1 once the
city-crossings reserve (25.6) is counted. The CV ratios exclude fires, aviation, LMs and drones.
That matters most for autonomy_max and sensor_strike_mesh, whose combat power is mostly uncrewed.

**Notional scenario, for contrast** (`production_v2`, 1,320 runs): LER personnel 1.2 / **5.1** / 52,
Red lost 0.53 / **0.71** / 0.87, Blue casualties 9 / **92** / 291, Blue LM kills per launch 0.31.
The notional scenario is much more favourable to Blue than the official one.

**Documentation discrepancy found.** MORNING_REPORT W3.1 says "~290 Blue casualties per run" for
the repositioned hybrid. The study gives a mean of 214 (median 173) for `hybrid_resilient_official`.
The ~290 to 300 figure belongs to the *as-designed* crewed designs (`designs_summary.csv`). The
Orchestrator should correct the sentence.

---

## 4. Comparison with verified literature

### 4.1 Loss-exchange ratios
- **Model:** personnel LER median 1.7, or 1.9 to 2.1 for the repositioned designs. Platform LER
  1.5, or 2.3 to 2.4 repositioned. Crewed-platform LER 2.2.
- **Literature:**
  - `SRC_CSIS_BATTLEFIELD_WOES_2025` p. 2: Russian equipment losses "varying between a ratio of
    5:1 and 2:1 in Ukraine's favor". pp. 9-10, Fig. 6 (Oryx visual confirmations): fighting-vehicle
    loss ratio just under 4:1 in early 2022, ~2:1 in autumn 2022, nearly 5:1 at Avdiivka, ~2:1 in
    May 2025.
  - p. 11: over 950,000 Russian and about 400,000 Ukrainian casualties. That is about 2.4:1; the
    division is ours.
  - These are war-level figures for an attacker assaulting fortified lines over years, not a 36 h
    battle.
- **Reading:** the official-scenario LERs are inside or just below the attacker-pays range of the
  only modern public series we verified. The notional scenario's personnel LER (median 5.1, long
  tail) is above it.
- **Method note:** Lanchester's square law (`SRC_LANCHESTER_1916`, §27 p. 48) is the basis of the
  aggregate aimed-fire model. RAND's Baltic games also adjudicated with "Lanchester exchange rates"
  (`SRC_RAND_RR1253` p. 12). The method class is the standard one in public wargaming.

### 4.2 Attacker culmination and break-points
- **Model:**
  - A Red company halts below 50% strength (A-RED-01).
  - The battalion culminates below 55% of maneuver combat power (A-RED-02), on strength discounted
    by 0.3 × suppression (A-RED-07). It culminates in 92% of runs, 1.0 to 2.9 h after H.
  - By the end of the run Red has lost a median 57% of its combat power and ~56% of its people.
  - Even the `attrition_heavy` variant *lowers* the break-points (0.45 / 0.40), so Red fights to
    even heavier losses.
- **Literature:**
  - `SRC_RAND_R772_HELMBOLD_1971`, Summary pp. v-vi: the breakpoint hypothesis "yields theoretical
    implications that are at variance with the available battle termination data in several
    essential respects". Models "that make essential use of breakpoint hypotheses" are "suspect".
  - p. 3 quotes Clark (1954): a fixed casualty-percentage breakpoint is "a gross oversimplification
    not supported by combat data".
  - p. 91, Table F-1 (Willard, battles 1618-1905): share of battles in which the larger side's
    casualty fraction stayed below 10% = 41%, below 12.5% = 50%, below 25% = 82%, below 33% = 90%,
    below 50% = 98%.
  - Table F-2 (173 battles): in defender-won battles, 100% of side-casualty fractions were below 50%.
  - `SRC_RUSI_TACTICAL_2025` p. 8: Russian assault units' tempo declines "until it has taken 30%
    casualties and is rotated".
- **Reading:** Red absorbs losses that are rare in the historical record, and does so within
  hours. A modern drone-and-precision battlefield may well be bloodier than the 1618-1905 sample.
  Even so, the one modern data point (RUSI, about 30%) is also well below the model's level.
- **Score impact:** the notional OAT gives only small score swings for A-RED-01/02 (−0.3 / −0.6
  points; ASSUMPTIONS.md). Casualty, exchange and duration outputs are affected much more than the
  score.
- **Verdict:** higher.

### 4.3 Force ratio at the point of attack vs outcome
- **Model:**
  - P(win) falls steadily as the Red:Blue ground combat-value ratio rises: 0.88 at 0.5:1 (legacy),
    0.78 to 0.80 at about 0.7:1 (repositioned hybrid / balanced), 0.32 at 1.4:1 (autonomy_max).
  - Red's best COAs concentrate ME + reserve on one axis, about 2:1 against the forward battle
    position. When Red spreads over three axes without a reserve (`official_three_axes`), Blue wins
    99% of runs.
  - A-OBJ-01 lets Red seize an objective at 1.5:1 local dominance held for 30 min.
- **Literature:** `SRC_ATP_5_0_2_1_2020` p. 44, Table 2-12 "Historical minimum planning ratios":
  - deliberate attack 3:1, hasty attack 2.5:1;
  - deliberate defend 1:3, hasty defend 1:2.5;
  - counterattack 1:1, delay 1:6, penetration (lead element) 18:1.
  - Para 2-133: "defenders have over a 51% probability of defeating an attacking force
    approximately three times their equivalent strength."
  - The 3:1 rule is a planning heuristic. Mearsheimer (`SRC_MEARSHEIMER_1989`, metadata only) is
    the classic discussion of its critics. We did not read the full text, so no number is taken
    from it.
- **Reading:** the direction is consistent (concentration pays, dispersion loses). A quantitative
  test is not possible, because the model has no single combat-power score that includes fires,
  aviation and drones. Ground-vehicle ratios alone suggest Red succeeds well below 3:1. The
  official Red's FAB glide bombs, Geran-2s and Ka-52s are the uncounted reason.
- **Verdict:** consistent (direction); no quantitative benchmark.

### 4.4 Advance rates (Red main effort)
- **Model:**
  - Red doctrine speed factors × platform terrain speed: march 0.55 (BMP-2M road 65 km/h → ~36 km/h
    column); approach 0.30 deliberate / 0.45 hasty; assault 0.25. These are RD-01..04, with the
    platform speeds from the Scenario Package threat matrix.
  - Movement slows only for suppression (× (1 − 0.5 s)), obstacles (A-ENG-01, 30 min), 10-min
    "go to ground" holds after losses, and axis synchronisation.
  - Night does not slow movement (night affects sensors only).
  - Observed lead-element rates: FLET → PL BRAVO 20.5 km/h, → PL CHARLIE 11.6 km/h, → PL DELTA
    9.1 km/h (medians).
- **Literature:**
  - `SRC_ATP_5_0_2_1_2020` p. 217, Table D-1: M1/M2/M3 maximum road speed 40 km/h by day,
    30 km/h at night.
  - p. 218, Table D-3: typical unopposed speeds 24 km/h unrestricted, 16 km/h restricted (8 km/h
    at night).
  - p. 219, Table D-5, brigade and below *opposed* rates (km/h, mounted, unrestricted, prepared /
    hasty defence): 1:1 → 0.6 / 1.0; 2:1 → 0.9 / 1.5; 3:1 → 1.2 / 2.0; 6:1 → 1.7+ / 3.0+. Rates
    are lower in restricted terrain (e.g. 0.5 / 0.8 at 1:1) and severely restricted terrain
    (0.15 / 0.4).
  - Table D-5 notes: "Rates are reduced by ½ at night"; sustained advance is not possible below
    3:1 except with complete surprise.
  - `SRC_CSIS_BATTLEFIELD_WOES_2025` p. 8, Fig. 4 gives *campaign-average* advance of 50 to
    7,400 m/day (1914-2025). That is a different time scale, quoted for context only.
- **Reading:**
  - Movement up to the forward screen is consistent with unopposed planning speeds.
  - Through the defended zone the model is roughly **5 to 15 times faster** than doctrinal opposed
    rates for its force ratios, and twice that again at night. Part of the gap is the metric
    (first element on any axis, not the unit's average), but most of it is real.
  - The model has no "opposed-rate" ceiling. Combat attrites Red, but does not slow its advance in
    proportion to the force ratio.
- **Verdict:** consistent (unopposed); higher (opposed).

### 4.5 Effect of prepared defence
- **Model:** A-ATT-03 multiplies the attacker's Pk against a fully prepared defender by 0.5
  (bracket 0.3 to 0.8). Preparation builds up over 4 h in position (A-ATT-04). Blue is in position
  about 0.5 h after T0 (median `time_to_defense_s` 1,740 s) and H-hour is 06:00, so Blue is
  essentially fully prepared in every official COA except the hasty H+3 h one. Notional OAT swing −3.0 points (rank 6), Sobol ST 0.17 to 0.19.
- **Literature:**
  - `SRC_ATP_5_0_2_1_2020` p. 44: deliberate defend 1:3 vs hasty defend 1:2.5. A prepared
    defender is credited with holding about 20% more attackers.
  - p. 219, Table D-5: the attacker advances about 40% slower against a prepared defence than a
    hasty one (0.6 vs 1.0 km/h at 1:1). "Prepared defense is based on defender in positions
    prepared for a minimum of 24 hours."
- **Reading:** the direction is consistent.
  - Halving attacker Pk is worth about 1.4 times Blue's numbers under Lanchester's square law
    (√2; our derivation, method `SRC_LANCHESTER_1916`), and 2 times under the linear law. That is
    more than the ~1.2 implied by the doctrinal ratio difference.
  - Full preparation takes 4 h in the model against doctrine's 24 h threshold.
- **Verdict:** higher (moderately), and preparation is faster than doctrine.

### 4.6 Drone and loitering-munition effectiveness
- **Model:** Blue LM kills per launch median 0.40 (0.25 to 0.54). The ew_contested variant leaves
  it unchanged at 0.41, and conservative_autonomy lowers it to 0.25. Red LM 0.08 (0 to 0.22).
  Blue LMs account for 37% (26% to 53%) of Red platform losses. Notional scenario: Blue 0.31.
- **Literature:** `SRC_RUSI_TACTICAL_2025` p. 10:
  - "Between 60 and 80% of Ukrainian FPVs fail to reach their target." Of those that strike,
    "a majority fail to destroy the target system when striking armoured vehicles". Together these
    imply fewer than about 0.4 × 0.5 = **0.2 destroyed armoured targets per launch**. The upper
    bound is our arithmetic.
  - Tactical UAVs "account for 60-70% of damaged and destroyed Russian systems", and officers
    stressed UAVs were inadequate without artillery.
  - These are FPVs flown under heavy Russian EW, not Switchblade-class loitering munitions.
- **Reading:**
  - Blue's per-launch lethality is about twice the RUSI-implied ceiling against armour. It does not
    drop in ew_contested, because the official Red OOB lists no jammers (D-032) and so
    `ew_intensity_mult` scales nothing.
  - Red's rate is consistent with RUSI.
  - Blue LMs' share of Red losses (37%, destroyed only, LMs only) is lower than RUSI's 60 to 70%
    (all tactical UAVs, damaged *and* destroyed). That points the same way: the model gets fewer
    kills from more effective munitions.
- **Verdict:** higher (Blue per launch); consistent (Red); lower (share of losses; the definitions
  differ).

### 4.7 Blue casualties per run
- **Model:** median 200 per run (51 to 409).
  - As a fraction of personnel: repositioned hybrid / balanced 0.22 / 0.23 (P90 about 0.54),
    legacy 0.28, autonomy_max 0.37 to 0.44 (small crewed core, mostly forward).
  - In Blue wins the median fraction is 0.22, and 42% of wins exceed 0.25.
- **Literature:**
  - `SRC_RAND_R772_HELMBOLD_1971` Table F-2: in defender-won battles, 88% of side-casualty fractions
    were below 0.25 and 100% below 0.50.
  - `SRC_RUSI_TACTICAL_2025` p. 17: Ukrainian brigades take "approximately 50% of their casualties
    ... in the rear" from FPVs, artillery and glide bombs. That is a pattern to look for in the
    replay (§7), not a number to match.
- **Verdict:** higher (upper tail).
- **Note:** Human Risk is scored against a casualty anchor of 150, carried over from the notional
  scenario and already flagged (MORNING_REPORT W3.1).

### 4.8 Items with no verified benchmark
- **Engagement duration.** Red culminates 1.3 h (median) after H. No verified public figure for
  battalion-attack duration was found. `SRC_RAND_RR1253`'s 36 to 60 hours (pp. 1, 4) is the time
  for a multi-brigade campaign to reach the Baltic capitals. It is a different scale and states no
  distances.
- **Penetration depth.** 11.6 km median; PL DELTA is crossed in 42% of runs. No benchmark found.
- **Sensor-to-shooter time and autonomy decision latency** (A-C2-01..06). No verified public
  figure; all notional (ASSUMPTIONS.md).

---

## 5. Verdict table

| Metric | Model range (official, P10 / median / P90) | Literature range or statement | Source id | Verdict |
|---|---|---|---|---|
| LER personnel, Red:Blue | 0.8 / 1.7 / 7.3 (repositioned 1.9 to 2.1; notional 5.1) | ~950k vs ~400k casualties, ≈2.4:1 (war level) | SRC_CSIS_BATTLEFIELD_WOES_2025 p. 11 | consistent (official); higher (notional) |
| LER platforms, Red:Blue | 0.6 / 1.5 / 4.1 (repositioned 2.3 to 2.4) | fighting-vehicle loss ratio 2:1 to 5:1 | SRC_CSIS_BATTLEFIELD_WOES_2025 pp. 2, 9-10 | consistent (repositioned); lower (all designs) |
| Attacker loss before culmination | Red combat power lost 0.49 / 0.57 / 0.77, within 1.0 to 2.9 h of H | median battle: larger side <12.5% casualties; 98% <50%; defender-won battles 100% <50%; fixed break-points unsupported | SRC_RAND_R772_HELMBOLD_1971 pp. v-vi, 3, 91 | higher |
| Attacker unit break-point | company 50%, battalion 55% effective strength remaining (A-RED-01/02) | Russian assault units rotated at ~30% casualties | SRC_RUSI_TACTICAL_2025 p. 8 | higher (fights to heavier losses) |
| Force ratio vs outcome | P(win) 0.88 → 0.32 as ground CV ratio rises 0.5:1 → 1.4:1; dispersed Red: Blue wins 99% | attack 3:1 (hasty 2.5:1), defend 1:3; defender >51% at 3:1 | SRC_ATP_5_0_2_1_2020 p. 44 | consistent (direction); no quantitative benchmark |
| Objective seizure ratio | 1.5:1 for 30 min (A-OBJ-01) | deliberate attack 3:1 (planning) | SRC_ATP_5_0_2_1_2020 p. 44 | lower (different quantity: a local dominance rule) |
| Advance rate, unopposed | FLET → PL BRAVO 9.3 / 20.5 / 25.7 km/h | typical unopposed 24 km/h (unrestricted), 16 (restricted) | SRC_ATP_5_0_2_1_2020 p. 218 | consistent |
| Advance rate, opposed | → PL CHARLIE 9.1 / 11.6 / 18.8 km/h; → PL DELTA 7.9 / 9.1 / 13.9 km/h | brigade opposed 0.6 to 1.5 km/h at 1:1 to 2:1; 1.7 to 3.0+ at 6:1 | SRC_ATP_5_0_2_1_2020 p. 219 | higher (≈5 to 15×) |
| Night effect on advance | none (11.4 vs 11.4 km/h) | rates halved at night | SRC_ATP_5_0_2_1_2020 pp. 218-219 | higher (missing effect) |
| Prepared-defence effect | attacker Pk × 0.5 after 4 h (≈1.4× to 2× force equivalent) | 1:3 vs 1:2.5 (≈1.2×); prepared = ≥24 h | SRC_ATP_5_0_2_1_2020 pp. 44, 219 | higher (moderately); preparation faster |
| Blue LM kills per launch | 0.25 / 0.40 / 0.54 | <≈0.2 armoured kills per FPV launch (60-80% fail to arrive; most hits on armour do not destroy) | SRC_RUSI_TACTICAL_2025 p. 10 | higher |
| Red LM kills per launch | 0.00 / 0.08 / 0.22 | as above | SRC_RUSI_TACTICAL_2025 p. 10 | consistent |
| Drone share of Red losses | Blue LMs 0.26 / 0.37 / 0.53 of Red platforms destroyed | tactical UAVs 60-70% of damaged and destroyed systems | SRC_RUSI_TACTICAL_2025 p. 10 | lower (definitions differ) |
| Blue casualty fraction in a win | median 0.22; 42% of wins >0.25 | defender-won battles: 88% <0.25 | SRC_RAND_R772_HELMBOLD_1971 p. 91 | higher (upper tail) |
| Engagement duration | culmination 1.0 / 1.3 / 2.9 h after H | (campaign of 36 to 60 h is a different scale) | SRC_RAND_RR1253 pp. 1, 4 | no benchmark |
| Penetration depth | 5.4 / 11.6 / 16.0 km | none found | none | no benchmark |
| Decision / sensor-to-shooter latency | notional A-C2-01..06 | none found | none | no benchmark |

---

## 6. What would move the "higher" verdicts (recommendations; tested in §6.1)

These are for the team and the Orchestrator. Each is a parameter or variant change within the
existing mechanisms (D-005). Re-run the official grid after any of them.

1. **Break-points (A-RED-01/02).** Add a `historical_breakpoints` variant with company 0.75 and
   battalion 0.70 remaining strength (≈25 to 30% losses), or make the battalion break-point
   stochastic per run, drawn from a distribution centred near 25 to 30% losses. Extend the A-RED-02
   bracket above 0.7. Cite Helmbold and RUSI for the change of direction, not for the exact value.
   Also review `attrition_heavy`, which currently moves break-points the other way.
2. **Opposed advance ceiling.** Cap Red's speed in APPROACH and ASSAULT using ATP 5-0.2-1 Table
   D-5, indexed by the local force ratio and by prepared vs hasty defence. Halve it at night.
   Alternatively, as a cheaper bracket, add a variant with RD-02..04 roughly a quarter of their
   current values.
3. **Blue LM lethality.** Add a variant with Blue LM Pk × 0.5 against armour. Give the official Red
   an EW element in one excursion, so that ew_contested bites for Blue uncrewed systems. Label it
   an assumption: the package lists no Red jammers.
4. **Prepared defence.** Move A-ATT-04 toward doctrine (8 to 24 h) in one excursion.
5. **Reporting.** Quote casualties, durations and advance rates as *relative* between designs, never
   as forecasts, until 1 and 2 are done.

### 6.1 What the calibration and realism excursions show (study `calibration_excursions`, 22 Dec 2026)

Items 1 to 3 are already in the defaults since D-044 (break-points 0.7, Red approach and
assault speeds quartered, Blue LM armour Pk halved), except the opposed-advance night effect,
the stochastic break-point and Red EW. Those, item 4 and two realism items ran as named excursions, off by
default (D-048, D-049): 960 runs = 5 designs × 8 settings × 8 official Red COAs × 3 paired seeds,
aggregate mode, no failures. The excursion baseline matches the published v4 runs exactly on all
102 shared design/COA/seed cells, so the new code did not move any v4 number.

Mean score, and change from baseline on paired seeds. **Bold** = the 95% interval excludes zero
(bootstrap over the 8 COAs). † = re-run after the jammer fix (D-051, study `calibration_excursions_ew2`,
360 runs, same seeds). Tables: `results/summary/calibration_excursions/` and `..._ew2/`.

| Setting | opt_official_v4_01 | autonomy_max | sensor_strike_mesh | hybrid_resilient | baseline_balanced |
|---|---|---|---|---|---|
| Baseline (score) | 92.1 | 85.4 | 81.7 | 75.7 | 67.1 |
| Opposed advance halved at night | **+0.2** | **+1.9** | **+0.9** | **+1.0** | −0.2 |
| Stochastic Red break-points | **−0.9** | **−2.3** | **−4.4** | **−5.6** | **−2.4** |
| Red EW platoon (3 jammers)† | **−1.0** | **−1.3** | **−3.2** | −1.5 | **−2.0** |
| 16 h preparation | **−0.2** | −0.2 | **−0.1** | **−2.0** | **−2.0** |
| All four together† | **−2.4** | **−7.9** | **−7.7** | **−9.5** | **−9.8** |
| Red EW + link budget† | **−1.0** | **−1.3** | **−3.4** | −1.2 | **−1.7** |
| Air-defence saturation (stress) | 0.0 | −0.1 | **−0.4** | **−0.8** | −1.9 |

**What holds.**

- **All five designs keep the same order in every setting:** `opt_official_v4_01`, `autonomy_max`,
  `sensor_strike_mesh`, `hybrid_resilient`, `baseline_balanced`. The first version of the Red EW
  excursion swapped third and fourth place. That was an artefact of the jammers' behaviour (below).
- The optimizer design is first against every Red COA in every setting, and wins all 192 of its runs.
- `hybrid_resilient` still wins 99% of its runs, but it loses 9.5 points with all four changes
  together. `baseline_balanced` wins only 29% in that setting.

**What moved toward the literature, and what did not.**

- Night halving slows the PL BRAVO to PL CHARLIE leg from a median 2.3 h to 2.8 h.
- Stochastic break-points are centred on the same mean, so they do **not** close the "Red loses too
  much" gap in §4.2. Red's median combat-power loss rises from 0.50 to 0.56, most likely because the attacks
  that press on lose more. All four changes together give 0.54. This is still a relative model.
- Median culmination moves from 1.2 h after H-hour to 2.2 h with all four changes.

**The Red EW rows do not show robustness to heavy jamming.** In the first version the jammers drove
forward and radiated from the start, so Blue shelled them hours before the attack. Now they wait
silent with the main effort until the preparatory fires, then follow it and jam (A-EW-15, D-051). They
jam on time, but they rarely reach anyone: a 10 km ground jammer 3 km behind the lead company stays
out of range of Blue units that fight at stand-off. In three instrumented battles only one Blue unit
per battle came inside its radio-jamming radius. Setting every electronic effect to zero leaves the
result almost unchanged (standard COA, 3 seeds):

| Design | Change with Red EW | Same, electronic effects off |
|---|---|---|
| opt_official_v4_01 | −1.1 | −1.5 |
| autonomy_max | −0.5 | −0.5 |
| sensor_strike_mesh | −2.4 | −2.4 |
| hybrid_resilient | 0.0 | 0.0 |
| baseline_balanced | 0.0 | +0.9 |

So the small losses come from three more vehicles for Blue to find and shoot during the attack, not
from jamming. What can be said: short-range ground jammers moving with the attack do not change the
ranking. A longer-range or airborne jammer has not been tested, so the EW limitation in §7 stands.

**How to quote this.** "Our designs kept the same order under all seven calibration and
realism changes we tried." Do not quote the individual point changes as predictions. Three
seeds per cell is enough for the ranking, not for fine differences.

### 6.2 Geran-2 / Shahed-136 swarms against the port (study `geran_swarms`, 22 Dec 2026)

An optional excursion, off by default (D-052). It changes no design, no baseline setting and no v4
result: 40 re-run baseline battles gave the same event log and score as before, event for event.

**Setup.** The package gives Red 100 Geran-2s and describes swarms of 20 to 30 at 185 km/h (p.26). They
fly at 100 m to the port (half of each wave) and its fuel, power and comms sites. Two versions:
`geran_swarm` sends four waves of 25, two hours apart, from 3 h before H-hour. `geran_surge` is a stress
test: waves of 30 (30, 30, 30, 10), 30 minutes apart. 240 runs = 5 designs × 2 versions × 8 Red COAs × 3
seeds. Average per battle, 100 drones launched:

| Design | Shot down (2 h apart) | Interceptor cost | Cost ratio | Shot down (30 min apart) | Leakers | Hits | Interceptor cost | Cost ratio |
|---|---|---|---|---|---|---|---|---|
| opt_official_v4_01 | 100 | $55.7M | 16:1 | 99.1 | 0.9 | 0.6 | $52.8M | 15:1 |
| autonomy_max | 100 | $42.6M | 12:1 | 70.6 | **29.4** | **18.3** | $25.6M | 7:1 |
| sensor_strike_mesh | 100 | $55.7M | 16:1 | 95.8 | 4.2 | 3.0 | $45.7M | 13:1 |
| hybrid_resilient | 100 | $55.6M | 16:1 | 99.2 | 0.8 | 0.5 | $49.1M | 14:1 |
| baseline_balanced | 100 | $55.6M | 16:1 | 98.9 | 1.1 | 0.8 | $49.4M | 14:1 |

Cost ratio = Blue interceptor cost / Red drone cost at $35,000 per drone ($3.5M for 100). At $20,000 per
drone multiply it by 1.75; at $50,000 by 0.7. So across the published price range Blue spends about 9 to
28 times what Red does with waves 2 h apart. Table: `results/summary/geran_swarms/swarm_summary.csv`.

**What it says.**

- **Every design stops spaced waves, at a bad price.** Most shots are $450,000 medium-range missiles,
  because those reach furthest and fire first.
- **Magazine depth decides the surge.** `autonomy_max` has one medium-range launcher with 15 rounds; the
  others have two or three. With 30 minutes between waves it runs dry and about 3 in 10 drones get through,
  in every run.
- **The likely fix is cheap shots, not more missiles.** More guns, RF jammers and low-cost interceptors placed so
  they fire first should improve both numbers. This is untested: no design was changed.
- **The Cycle 2 score barely moves** (between −0.8 and +0.2 points), because damage to the port is not
  modelled. Do not read that as "the swarm does not matter".

**How far to trust it.** The spaced-wave result is optimistic. Shoot-down of Shaheds in Ukraine was 85.6%
from September 2022 to September 2024 (Barlow and Reilly 2024), over a whole country and not one defended
port. Launchers here reload fully in two hours, all air defence sits next to the targets, and there are no
decoys. In single test battles, tripling the time per engagement or cutting Pk by 40% let 18 to 19 drones
through `autonomy_max` and none through `opt_official_v4_01` or `hybrid_resilient`.

**Assumptions** (all notional unless a source is named; ids A-OWA-01 to 08 in `sim/core/schemas.py`):

| Item | Value | Basis |
|---|---|---|
| Speed, range, swarm size | 185 km/h, 1,000+ km, 20 to 30 | Scenario Package p.26. CSIS Missile Threat gives 180 km/h and 1,000 to 2,500 km |
| Drone cost | $35,000 (range $20,000 to $50,000) | CSIS, Feb 2025; range from Barlow and Reilly 2024 |
| A leaker hits its target | 65% | CSIS: Shaheds hit "less than 10 percent of the time" overall. With about 85% shot down, that is at most about two thirds of the leakers |
| Interceptor costs | $450,000 medium-range missile, $400,000 short-range missile, $100,000 counter-drone interceptor, $2,000 gun burst, $0 RF | Notional catalog values, unchanged. The interceptor figure matches the roughly $100,000 publicly reported for Coyote Block 2 |
| Fire rate in a raid | one shot per channel per 60 s, 4 channels per launcher; guns and RF one channel, four times faster | Notional. The catalog's hourly rates are sustained averages |
| Low flight | radar horizon × 0.5 for terrain | Notional |

### 6.3 Team gap list: scenario sweep, worst plans, night attack, cheap interceptors (23 Dec 2026)

From Avani's "gaps and fixes" list (D-053). Everything is optional and off by default: 40 re-run baseline
battles gave the same event log and score as the published ones.

**Correction (D-054).** The first version of this section, on 23 December, said the airport was a shared weak spot and
gave large worst-plan drops. Both were wrong. The sweep and the search sent Red's eastern company to the airport by
driving through Blue's own defence, and in the battles replayed the airport fell to one scout vehicle standing there
unopposed. Companies may now only use routes they can reach from their own side of the front.

**Scenario sweep** (`scripts/scenario_sweep.py`, `results/summary/scenario_sweep_v2/`). 200 Red plans drawn by Latin
hypercube over start hour, main effort, second route, attack style, opening fires, speed, reserve, feint, drones,
cyber, sea, jammers, swarms, helicopter delay and approval of each enabler. 3 designs × 3 seeds = 1,800 battles.

| Design | Average | Worst 10% of scenarios | Lowest scenario | Scenarios won | Airport lost, when it is Red's main effort |
|---|---|---|---|---|---|
| opt_official_v4_01 | 92.1 | 90.2 | 88.4 | 100% | 3% of battles |
| autonomy_max | 88.0 | 83.2 | 74.9 | 100% | 5% of battles |
| hybrid_resilient | 81.0 | 75.3 | 64.6 | 100% | 3% of battles |

- No route is a clear weak spot. An early start (before about 9 h) and approved helicopters and Geran-2s cost most.
- None of the three designs stations troops at the airport. The scenario package calls it key terrain that must be
  retained (p. 6), so that is a gap to answer for, whatever the score.
- The averages are a little above the standard plan for some designs because most sweep scenarios take some of Red's
  enablers away. Compare designs within the sweep, not with other studies. The factor table is a screen, not proof.

**Worst plan per design.** The first results are withdrawn; the corrected search is in §6.4 and `results/summary/worst_plan_search_v2/`.

**Combined night attack** (`official_night_combined` with `combined_threat`: ground attack at 20:00, four waves of 25
Geran-2s, three jammers). Compared with the same night attack without swarms and jammers, 24 seeds:
opt_official_v4_01 −1.0 (±0.4), hybrid_resilient −0.7 (±0.7), autonomy_max −4.5 (±4.8, not clearly different from
zero; it lost 3 of 24 battles against 2 without them, and about 14 of 100 drones got through). The plan is not part of "all 8 Red plans",
so study averages stay comparable.

**Donovia sends more support** (`donovia_support`: Red fires and drones +30%): no clear change for any of five designs
(−0.7 to +0.1 points, 6 seeds).

**Cheap interceptor drones** (`scripts/cheap_interceptors.py`, `results/summary/geran_swarms/cheap_interceptors.csv`,
3 seeds, standard plan). A new optional launcher, `blue_cuas_interceptor_drone`, copies the Coyote-class launcher's
range and hit chance with 24 rounds at $15,000. No saved design uses it.

| Case | Cost ratio, waves 2 h apart | Cost ratio, 30 min apart | Drones through autonomy_max, 30 min apart |
|---|---|---|---|
| Designs as they are | 12 to 16:1 | 7 to 15:1 | 29 of 100 |
| Hold missiles until drones are 5 km from the target | 9 to 13:1 | 7 to 12:1 | 29 of 100 |
| Swap the 5 or 6 Coyote-class launchers for the cheap one, and hold | about 5:1 | 4 to 6:1 | **3 of 100** |

Holding missiles without cheap rounds behind it is a bad trade: sensor_strike_mesh went from 3 to 25 leakers. The
hit chance of the cheap drone is assumed equal to the Coyote-class one, which is generous until a source says so.

**Budget and people** (`scripts/cost_check.py`, `results/summary/cost_check.csv`). The $1.5 billion and 1,500-person
limits are team assumptions; neither the package nor the guide sets one.

| Design | Platforms | One ammunition load | Total | People |
|---|---|---|---|---|
| opt_official_v4_01 | $672M | $63M | $735M | 396 |
| autonomy_max | $1,248M | $53M | $1,301M | 294 |
| sensor_strike_mesh | $1,203M | $69M | $1,272M | 430 |
| hybrid_resilient | $1,375M | $102M | $1,476M | 754 |
| baseline_balanced | $1,320M | $96M | $1,416M | 750 |

All fit $1.5 billion with ammunition included; hybrid_resilient only just. At $1.0 billion only the optimizer design
fits. The people limit never binds, even at 1,000. Public prices checked: Merops about $15,000 (Army Secretary, April
2026), Coyote 2C $125,000 ($75 million for 600, Army, February 2024) against $100,000 in the catalog. Re-optimising at
$1.0 and $2.0 billion has not been done.

### 6.4 Team gap list of 24 December: what the final design does under each case (D-055)

Every case is an optional switch (`docs/model_notes/gaps.md`). `scripts/gap_study.py` fought each one with `layered_v1`
on three Red plans (package plan, airport plan, night attack with swarms and jammers) and 8 new seeds: 24 battles per
case and model, 2,400 in all (`results/summary/gap_study/cases.csv`). "±" is a 95% interval on the paired difference.

**Two errors in our own model, found while building this.** Neither was known when the drafts were written.

1. *Passive radio sensors saw silent units.* Blue's 12 ESM sets and 12 EW aircraft detected every Red vehicle and even
   men on foot at 25 to 40 km, transmitting or not. Blue therefore saw all of Red's force in the first minutes.
2. *Red's headquarters drove into our lines.* It and other support vehicles went to the main road at once, past our
   obstacle sites, and the HQ died about 45 minutes in, five hours before the attack.

Both are corrected by the switches in `model_corrections`. They stay off by default so that published numbers can be
reproduced, and every result below is given for both. The truth about the first lies between the two columns: real
companies do use their radios. With a tenth of the old chance against units that are not dedicated emitters, the base
case scores 86.7 with 23 of 24 won.

| `layered_v1`, three hard plans | Published model | Corrected model |
|---|---|---|
| Score, battles won | 92.4, 24 of 24 | **83.0, 16 of 24** |
| Casualties, average and worst | 5, 13 | 18, 79 |
| Camp and Port held at the end | 24 of 24 | 24 of 24 |
| Red main-force units seen by H-hour | 100% | 43% |

The eight losses are losses by our own rule: Red crossed our limit line (PL DELTA) before its attack stalled.

**The one-time final test** (200 new random Red plans, Latin hypercube seed 2412, 3 seeds, run once;
`results/summary/final_test_published`, `final_test_corrected`). `layered_v1` includes its hold-fire order. If the design
changes, it needs a new set.

| Design | Published: score / worst 10% of battles / lost of 600 | Corrected: same | Airport lost, corrected |
|---|---|---|---|
| **layered_v1** | 93.1 / 90.7 / 0 | 89.4 / 79.7 / **29** | **2 of 600** |
| opt_official_v4_01 (best earlier) | 92.6 / 90.0 / 0 | 89.0 / 79.8 / 27 | 68 of 600 |
| autonomy_max | 88.8 / 85.1 / 0 | 86.7 / 81.1 / 2 | 79 of 600 |
| hybrid_resilient | 81.6 / 76.0 / 0 | 79.5 / 68.2 / 0 | 75 of 600 |

`layered_v1` still has the best average in both models (+0.5 ± 0.1 and +0.4 ± 0.3 over the best earlier design). Corrected,
it no longer has the better worst case: its lowest score is 39.8 against 61.0, it lost the Camp and Port in 2 battles, and
`autonomy_max` and `hybrid_resilient`, which cost about twice as much and score lower, lose far fewer battles. What clearly survives is the airport guard.

**Fix first**

| Item | Result |
|---|---|
| Autonomous fire near towns | Cutting the five towns out (500 m margin) changes nothing measurable. No battle had an autonomous shot into a town except with swarms moved forward (2 shots in 24 battles, corrected model); with the cut-out there are none. The "largely evacuated" assumption can go. |
| Autonomy when jammed | Moderate long-range jamming cuts few links. Strong jamming cuts about 70% and the design collapses: 1 of 24 won in either model. Then 9 (published) or 26 (corrected) autonomous shots per battle are fired with no link, so **nobody could have vetoed them**. Tightening removes every one, and costs a lot in the corrected model: 54 to 39 points, 204 to 336 casualties. |
| Interceptor savings | Confirmed, and only with both parts. Per 100 drones: $56M as Coyote-class without the rule, $37 to 39M with the rule only, $53 to 56M with cheap launchers only, **$19M with both**, no leaker in 20 battles. Coyote-class plus the rule let up to 15 drones through (`cheap_interceptors_split.csv`). |
| Swarm packages | They barely act: 0.3 of 9 packages launched per battle (1.5 corrected), because from the Camp almost no target is within 15 km. From BP Central 2 they launch 3 to 5 and the score does not change. Removing them does not change it either. **The 399 small loitering munitions have the same problem:** 0.2 launched per battle (0.6 corrected). |

**Close next** (difference from the base case: score, casualties)

| Item | Published | Corrected |
|---|---|---|
| Drone damage to port, fuel, power | about 0: almost no drone gets through | same. Without interceptors, 7 hits per battle cost 1.2 points and cut port throughput by about 8 points |
| Lose the main command post | −2.8, +40 | −3.9, +45 |
| Lose all relays | −2.4, 0 | **−10.0, +30** |
| Lose all missile and interceptor launchers | **−4.9, +34** | **−21.1, +178** |
| Lose half the sensors / half the attack drones / satellites | −0.1 / −0.2 / 0 | −1.3 / 0 / +0.4 (all inside the noise) |
| Force at 75% | −0.5 ± 1.3; 23 of 24 won | −2.8 ± 3.5; 11 of 24 won, Camp and Port always held |
| Force at 125% | −1.4 | +0.9 ± 2.4; 20 of 24 won |
| Special-forces raids (4 teams) | +0.1: seen at once by the faulty sensors | **−7.7, +45**; 3.8 demolition tasks per battle |
| Same, with a 72-person security unit | | **+7.0, −32** against the raids case |
| Civilians, 30% stay | −0.3; 0.5 incidents per battle | −0.4; 0.75 incidents |
| Same, stricter identification | fewer identification errors, −0.2 | errors 0.46 to 0.13, but −4.9 and +22 casualties |
| Support company on the map | −0.4, +0.8 | −2.6, +24: they become targets |

*Breaking point.* Published model: all won at +25% and +50%; at twice the strength 21 of 24, and the city crossings fall
first. Corrected model: 15 of 24 at +25%, 5 of 24 at +50%, and the airport falls first (held in 71% at +25%).

*Score weights.* With 2,000 random sets of inner weights `layered_v1` ranks first in 99.5% (published) and 87% (corrected;
autonomy_max takes 12%) (`results/summary/score_weights.csv`). *Five key tasks:* `gap_study/key_tasks.csv`.

**Added**

| Item | Published | Corrected |
|---|---|---|
| Red HQ lost as the attack starts, against surviving | Red starts an hour later; score unchanged (+0.1 ± 0.4) | +0.6 ± 2.1 |
| Maximum cyber against none, old model / with effect | 0.0 / −1.1 | +0.7 / −2.9 ± 3.1 |
| 30% / 60% of our flights denied | −1.0 / −2.5 | −1.2 ± 2.4 / −3.9 |
| Decoys / lasers in a drone surge | 0.0 / −0.8 (cost; nothing left to shoot) | +0.9 ± 2.7 / −0.6 |
| Armed underwater drones (assumption) | −1.2 | −1.2 |
| Moderate long-range jamming (assumption) | −0.7 | **−5.0, +17** |
| Enemy radio silence | **−3.7, +4**: takes away the sight the faulty sensors gave | −0.6 ± 2.4: little left to hide |

**The drafts' headline claims, re-fought on the corrected model** (`scripts/claim_check.py`, same plans and seeds as the
published battles, 726 new battles; `gap_study/claim_check.csv`)

| Claim | Published | Corrected |
|---|---|---|
| Night attack with swarms and jammers, 50 battles: ours against the best earlier design | 92.6 against 90.0; lowest 90.5 against 57.1; lost 0 against 1; casualties 5 against 15 | 87.5 against 86.2 (difference +1.2 ± 1.7); lowest 77.6 against 40.9; lost **14 against 15**; casualties 13 against 16 |
| Official-style plans, 7 sets of assumptions, 168 battles | 91.5 against 91.3; lost 1 each | 85.2 against 84.6; lost **37 against 38**; airport held 98% against 76% |
| Armed robots, 40 random plans: with / without / eight infantry squads instead | casualties 4 / 10 / 33; none lost | casualties **14 / 152 / 191**; lost **5 / 18 / 18** |
| Without swarms, same plans | no change | no change (88.5 against 88.6) |
| Attack 2 h in, against the same hour a day later | 91.0 and 14 casualties against 93.6 and 6 | 85.2 and 16 against 85.8 and 14: **no clear difference** |

**Deeper worst-plan search** (300 tries per design and model, 3 seeds each, best plan re-fought on 20 fresh seeds;
`results/summary/worst_plan_search_v3/`; Red companies keep to routes they can reach)

| Design | Published: worst plan / package plan | Corrected: worst plan / package plan |
|---|---|---|
| layered_v1 | 86.6 / 91.6 (airport attack 2 h in) | **57.7 / 87.6** (attack down the Gota valley 2 h in) |
| opt_official_v4_01 | 83.1 / 91.4 (airport attack 2 h in) | 66.3 / 86.5 (Gota valley 2 h in) |

On that corrected plan `layered_v1` won 1 of 12 re-fought battles, with 168 casualties on average, and lost the Camp and
the Port in 2 of them. The drafts' "about 91.0" came from 25 tries. An early attack down the valley is a real weak spot:
random plans rarely combine the two.

---

## 7. Known limitations that affect validity

- **Representative abstraction.** Combat is resolved with Pd/Pk tables, attrition coefficients and
  effect modifiers (PROMPT.md §1.3). There is no ballistics, armour penetration or guidance model.
  Aggregate mode resolves aimed fire as square-law-like and area fire as linear-law-like (MODEL_REFERENCE §1.4).
  Entity mode agrees on direction for ISR and LM effects only (D-026).
- **Notional Pk and most performance values.** All Pk tables, costs and most sensor values are
  notional, with rationales (ASSUMPTIONS.md §7). Speeds and ranges of Red systems come from the
  Scenario Package threat matrix. The top-sensitivity assumptions (autonomy Pd/Pk, Red AD, C2
  processing time) have no public benchmark.
- **Deterministic break-points by default.** These are exactly the assumption Helmbold calls suspect
  (§4.2). The `stochastic_breakpoints` excursion draws them per run (§6.1).
- **No night movement effect by default** (§4.4). The `night_halving` excursion adds it (§6.1).
- **The eight Red COAs are not eight independent tests.** `official_southbank` uses the same road as
  `official_standard` until it reaches the city, so in 86% of v4 baseline runs the two are the same
  battle (same casualties, losses, penetration and culmination time). `official_valley` moves only
  the supporting effort, and gives the same battle as each of them in 44% of runs, mostly when Blue
  stops the main effort early. Say "all eight Red plans", but do not treat them as eight
  independent samples: averages over COAs lean toward the eastern-avenue attack.
- **Terrain.** The official map is digitised from commercial imagery with an assumed scale of
  86 m per 150-dpi px (D-029). Land cover and LOS are representative, not surveyed. Urban terrain
  enters only through the urban-defender Pk factor (A-ATT-05).
- **No fog of war in movement decisions yet.** Red does re-plan on observed Blue only (D-041). Blue
  doctrine and decision points use the model's track picture, but there is no deception beyond
  decoys and no misidentification of friend or foe. Positive ID is a quality threshold.
- **Red without EW in the official OOB** (D-032). The ew_contested variant changes Blue comms,
  SATCOM and cyber, but there are no Red jamming zones for it to scale, so the "EW-contested"
  robustness claim is weaker on the official scenario than on the notional one. The `red_ew` excursion does
  not settle this: its short-range jammers rarely reach Blue (§6.1).
- **Stand-off enablers** (Su-34 FAB, Su-57) are fires points in sanctuary, not aircraft (D-032),
  and are assumed approved in the standard case.
- **Scripted Red with one re-plan** (D-041). Adaptive worst-case Red searches COA parameters, not
  new doctrine.
- **Short window.** The 36 h window and a single battle mean no reconstitution, replacement or
  second echelon beyond SE2. The logistics model is minimal (D-024).
- **Scoring choices.** The Human Risk anchor (150 casualties) was carried over from the notional
  scenario. The Speed score uses detection-to-response measured from max(detection, H-hour) (D-042).
- **Literature mismatch.** The historical casualty data (Willard 1618-1905; Helmbold's
  compilations) predate drones and precision fires. CSIS and RUSI describe an attritional
  fortified-front war, not a 36 h defence of a port. Treat every benchmark as an order-of-magnitude
  check.

---

## 8. Face-validity review checklist (one page, for the team)

Use this when watching replays with someone who knows land warfare. Pick three runs from the
**Results** step: the median-score run of the repositioned hybrid, its worst run, and one
`official_hasty` run. For each question, note yes / no / unsure and the run id.

| # | Question a domain expert will ask | What to look for | Where in the UI |
|---|---|---|---|
| 1 | Does Red go where the Scenario Package says? | ME down the E20 to the Port, SE1 west bank to the airport (K1), reserve following the ME | Map replay + Timeline; Red COAs panel |
| 2 | Is Red's approach speed believable? | Time from the FLET to the first contact with BP South 2. Under about 1 h for ~10 km through a screen and obstacle belt is fast (§4.4) | Timeline scrub; Event Log `PHASE_LINE_CROSSED` |
| 3 | Does night change anything? | Movement tempo before and after first light (sun is below −6° until ~07:15 on 18 Nov at this latitude). Only sensors should change today | Timeline; Space & EW / weather events |
| 4 | Does Red stop at plausible losses? | Strength at the `UNIT_CULMINATED` RED_FORCE event. Today ~45% losses or more; experts will expect ~25 to 30% (§4.2) | AAR (culmination time); Event Log |
| 5 | Is the fight too short? | Hours from H-hour to culmination. Today a median of 1.3 h | AAR; Results score by Red plan |
| 6 | Does concentration matter? | Red wins more often on one axis with its reserve than on three axes (`official_three_axes` should be easy for Blue) | Monte Carlo detail → By Red COA |
| 7 | Are the obstacles doing work? | Red halts at OBS_S (hold reason `blocked`) and takes fire while halted | Map (obstacle layer); Event Log |
| 8 | Do LMs kill at a believable rate? | Blue LM launches vs kills, intercepts and wasted rounds. About 0.4 kills per launch is high against armour (§4.6) | Run metrics `air.lm_*` (Results technical detail or the run summary JSON); Event Log `Engaged` |
| 9 | Where do Blue casualties happen? | Forward battle positions vs the Camp/Port and rear. RUSI: about half of casualties occur in the rear from FPVs, artillery and glide bombs | Map replay (FAB / Geran strikes); AAR key moments |
| 10 | Are Blue casualties plausible for a win? | Blue casualties ÷ personnel. Above 25% in a win is the upper tail of history (§4.7) | Compare (casualties, personnel); Results |
| 11 | Does the prepared defence matter, and when? | Hasty H+3 h attack vs standard H+6 h, for the same design | Monte Carlo detail → By Red COA |
| 12 | Does EW change the picture? | ew_contested vs baseline. On the official scenario Red has no jammers, so expect little change | Monte Carlo detail → By variant |
| 13 | Do DS and GS fires behave differently? | DS fires answer the supported company faster near its position (D-037) | Event Log (fires); Translation Loss panel |
| 14 | Are the autonomy claims doing the winning? | Score drop under conservative_autonomy and translation_loss | Monte Carlo detail → By variant; Translation Loss |
| 15 | Is the worst case plausible? | The adaptive worst Red (early hasty attack) is something a real commander could do | Worst-case Red panel |
| 16 | Would a parameter change flip the conclusion? | Rerun with A-RED-02 = 0.70 and A-ATT-03 = 0.8 and check the ranking holds | Model Parameters (expert); Run |

**Scoring the review.** Fewer than 3 "no" answers in rows 1 to 8 means face-valid for relative
design comparison. Rows 2, 4, 5 and 8 are known "no" answers today (§5). Say so in the thesis
rather than letting a judge find them. Log every new "no" in `docs/NEXT_STEPS.md`, with the run id.

---

## Sources used (all `verified: true` in `data/sources.yaml`)

`SRC_ATP_5_0_2_1_2020`, `SRC_RAND_R772_HELMBOLD_1971`, `SRC_RUSI_TACTICAL_2025` and
`SRC_CSIS_BATTLEFIELD_WOES_2025` were added on 20 Dec 2026, after retrieving and reading each
document. `SRC_RAND_RR1253` was re-read the same day and its note extended. `SRC_LANCHESTER_1916`
is used for method. `SRC_MEARSHEIMER_1989` and `SRC_WASHBURN_KRESS_2009` (metadata only) are
context and method; no numbers are taken from them. The scenario facts come from
`SRC_FF_SCENARIO_PACKAGE`.
