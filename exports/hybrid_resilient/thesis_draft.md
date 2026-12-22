# THESIS DRAFT: Hybrid Resilient Defense (crewed core + uncrewed depth)

> **DRAFT generated with AI assistance** by `scripts/draft_thesis.py` (Claude Code, Anthropic) from the simulator's data on 2026-12-21. The AI-use disclosure applies (Competitor Guide pp. 9-10; Submission Template p. 3; Student Code of Conduct section 3). This is scaffolding, not submission text: the team must rewrite every section in its own words, make the design decisions, and verify every number and citation against the files named below. Delete this header before submitting.

**Required format (verify against the current official documents).**

- Thesis: 5-10 pages, double-spaced; references excluded from the page limit (Competitor Guide p. 8; Submission Template pp. 1-2; Evaluation Framework p. 2).
- English; 8.5 x 11-inch pages; 12-point font; 1-inch margins; figures, tables and charts may use 8-10-point font (Competitor Guide p. 9, Formatting Requirements).
- Submission Template (pp. 1-3): cover information (force design title, team name, Research Challenge ID, faculty adviser, student point of contact), abstract, thesis, AI Use Disclosure, References. Its six thesis content areas are guidance, not mandatory headings; this draft orders them to follow the Cycle 1 rubric.
- Any recognised citation style, applied consistently; sources must be traceable; fabricated citations are prohibited (Competitor Guide p. 9).

**Rubric map (Cycle 1, Evaluation Framework p. 3; Competitor Guide p. 11).**

| Section | Cycle 1 criterion | Points | Submission Template area |
|---|---|---|---|
| 1 | Understanding of the Mission & Problem | 15 | 1. Central Thesis and Operational Rationale |
| 2 | Force Design & Integration | 25 | 2. Proposed Force Design; 3. Integration and Dependencies |
| 3 | Concept of Operations | 25 | (CONOPS shell + DSM carry the detail) |
| 4 | Evidence, Assumptions & Analysis | 20 | 4. Evidence, Assumptions, and Analysis |
| 5 | Feasibility, Risk & Tradeoffs | 15 | 5. Feasibility, Risks, Vulnerabilities, and Tradeoffs |
| 6 | (synthesis) | - | 6. Conclusion |

**Data this draft was built from** (re-run the script after any change):

- Design `hybrid_resilient`, official layout `data/designs/oland_official/hybrid_resilient.yaml` (scenario `oland_official`); narrative framing `crewed_core`.
- Monte Carlo study `production_official_v4`: `results/summary/official_v4/` (designs_summary, by_variant, by_coa); row label `hybrid_resilient`.
- Previous calibration for the ranking check: `production_official_v3` (`results/summary/official_v3/`).
- Worst-case Red: `results/adaptive_official/hybrid_resilient.json` (written 2026-12-20 23:08, during or after the production_official_v4 pipeline).
- Sensitivity: `results/sensitivity/hybrid_resilient_oat.json` (design `hybrid_resilient`).
- Decision points: `exports/hybrid_resilient/submission/submission_manifest.json` and the DSM workbook.
- Fieldability: `data/fielding.yaml`; sources: `data/sources.yaml` (verified entries only); assumption ids: `ASSUMPTIONS.md`.

> **DECISION FOR THE TEAM.** In study `production_official_v4`, `opt_official_01` (mean 91.8, P(win) 0.994), `autonomy_max` (mean 83.7, P(win) 0.905), `sensor_strike_mesh` (mean 78.5, P(win) 0.946) score higher than `hybrid_resilient` (mean 74.2, P(win) 0.982) on mean score. Only `hybrid_resilient` is robust in both `production_official_v3` and `production_official_v4`; the higher scorers that were not robust before the recalibration depend on Red behaving as recalibrated, and before it they failed mainly under conservative autonomy (section 4, Table 4). This draft argues for the design it was asked to draft; section 5 lists the arguments for and against. Decide which design you submit and say why, or regenerate with `--design <id>`.

**Generator notes:**

- A later optimizer re-run on this calibration (results/summary/official_v4_top, study production_official_v4_top) found `opt_official_v4_01` 92.1 (P(win) 1.00), `opt_official_v4_02` 91.5 (P(win) 0.99). Not used in this draft's tables; cite it separately if you discuss the optimizer.

> **Length check (generator):** 2263 words of body prose (instructions in [[...]] excluded; 60 words budgeted per paragraph the team still has to write) ≈ 8.2 double-spaced pages at ~275 words/page, plus 4 tables and 1 figures (≈0.3-0.6 page each): total ≈ 9.7-11.2 pages against the 5-10 page limit (references excluded). **Over the limit at the high end: cut prose, or drop Table 2 (CONOPS Slide 3 and the DSM carry it) or the figure.** Check the real page count in your word processor after formatting.

---

## Cover information (Submission Template p. 1)

- Force Design Title: Hybrid Resilient Defense (crewed core + uncrewed depth)  [[team: final title]]
- Team Name: [[Team name]]
- Research Challenge ID: [[assigned Team ID from the registration confirmation email (Competitor Guide p. 8)]]
- Faculty Adviser: [[Name]]
- Student Point of Contact: [[Name and email]]

<!-- THESIS BODY START -->

## 1. The mission and the problem

Starting on 18 November 2026, Joint Force Next conducts an area defense centered on Camp Oland to deny the enemy advance and ensure friendly access to key terrain [1, p. 6]. The Camp is co-located with the Port of Oland (K2), Arnland's only deep-water port on its western coast [1, p. 4], and our aviation flies from Oland Airport (K1) about five miles away; both are key terrain, and the Port is where additional forces will enter [1, p. 6]. The end state: we hold the Camp and the Port with capability to spare, Torrike cannot break through and must retrograde, and civilian damage is limited [1, p. 7]. The judges score the same four things: key terrain, Red's offensive, Blue combat power and infrastructure [2, pp. 3-4].

The threat is the Torrike 1133 Mechanized Infantry Battalion, about 20 miles north of Oland and preparing to seize the Port [1, p. 5]. In our transcription of its task organisation [1, pp. 9-27] it has 46 units, including about 39 BMP-class infantry fighting vehicles, 11 T-90 tanks, engineers, artillery and FPV and ISR drones. Higher-echelon enablers add 15 Ka-52 helicopters, glide-bomb and missile strikes from protected airspace, 100 Geran-2 one-way attack drones, uncrewed vessels and cyber attacks on ports [1, pp. 6, 23-27]. Red's plan is a main effort down the eastern E20 avenue to the Port, a supporting effort down the west bank to the airport, and a reserve following the main effort [1, pp. 10-22]. We assume all enablers are approved, the harder case (A-SCN-33), and, as the package lists no Red jammers, test jamming only as a model variant (A-SCN-34).

Three constraints shape the design: lethal force only against positively identified Torrike forces under the Law of War [1, pp. 5-6], protecting civilians and infrastructure [1, p. 7]; systems fielded within five years [1, p. 3]; and a fast targeting cycle synchronising human, crewed, uncrewed and autonomous decisions [1, p. 7]. The problem is to stop a mechanised battalion while drones and glide bombs strike the Camp, the Port and our positions, without putting people where the strikes land.

**Central claim.** [[Team: your claim in one or two sentences, e.g.: a crewed core on the decisive ground, wrapped in uncrewed layers that attrit Red before it reaches people, defeats the E20 main effort and keeps the Camp, Port and airport working.]]

> **Team: rewrite in your own words; verify every number.**

## 2. Force design and integration

The force has 576 platforms in 44 elements, plus 6 command and relay nodes. 138 platforms are crewed and 438 uncrewed (76%; this count includes 272 loitering munitions and 40 SATCOM terminals), with 754 personnel (crews plus dismounted infantry). The catalog cost is $1,375M, using notional class-level costs, not prices (A-SCN-22). Table 1 uses the element names from CONOPS Slide 1.

*Table 1. Force composition (quantity and platform class; loitering munitions are counted as munitions).*

| Element (CONOPS Slide 1) | Composition | Crewed / uncrewed / autonomous |
|---|---|---|
| Main defense (maneuver) | 32 Infantry fighting vehicle (Bradley-class); 8 Dismounted ATGM team (Javelin-class); 6 Dismounted infantry squad with ATGM; 16 Armed medium UGV (RCV-Medium class) | 46 crewed, 16 uncrewed |
| Reserve | 14 Main battle tank (Abrams-class); 2 Attack helicopter (AH-64E-class) | 16 crewed |
| ISR and screen | 24 Small ISR UGV; 36 Group 1 ISR quadcopter (small sUAS); 16 Group 2 ISR UAS (ScanEagle-class); 4 Group 3 tactical ISR UAS; 3 Group 4/5 MALE armed UAS (Gray Eagle-class); 1 Commercial SAR/EO tasking subscription; 5 Passive RF sensor node (unattended ESM / SIGINT) | 5 autonomous, 84 uncrewed |
| Strike and fires | 6 155 mm self-propelled howitzer; 4 Wheeled rocket launcher (HIMARS-class effects); 6 120 mm mortar carrier; 200 Small loitering munition stock (Switchblade 300-class); 72 Large loitering munition stock (Switchblade 600-class); 3 Autonomous attack swarm package (concept) | 203 autonomous, 16 crewed, 72 uncrewed |
| Obstacles (engineers) | 6 Combat engineer squad (mounted); 5 Scatterable obstacle system (truck-mounted) | 11 crewed |
| Air defense and C-UAS | 6 Maneuver SHORAD vehicle (M-SHORAD-class); 2 Medium-range air defence launcher + radar (IFPC Inc 2-class); 6 Kinetic C-UAS interceptor system (Coyote/LIDS-class); 6 RF-defeat C-UAS team | 20 crewed |
| Port and littoral defense | 4 Small patrol USV (picket); 2 Crewed patrol boat (gun-armed); 2 Harbor surveillance node (radar + hydrophone); 2 Coastal anti-ship missile launcher (truck-mounted); 2 MCM UUV (mine countermeasures) | 4 crewed, 8 uncrewed |
| Enablers (network, EW, cyber, sustainment) | 2 Ground EW team (vehicle-mounted tactical jammer + direction finding); 1 Defensive cyber protection team (forward element); 40 Proliferated LEO SATCOM terminal package; 1 Assured / alternative PNT package; 16 Tactical supply truck; 6 Autonomous resupply UGV; 3 Field charging / battery-swap station | 6 autonomous, 22 crewed, 41 uncrewed |

**Crewed core.** Three mechanised infantry companies hold the avenues Red will use, the strongest on the E20 main-effort axis, with a tank and attack-helicopter reserve, artillery, rockets, mortars, city infantry and engineers. People are where judgment is needed: holding ground, counterattacking, and using lethal force near the city.

**Uncrewed depth.** 59 ISR aircraft and 24 ISR ground robots watch the approaches. 16 armed UGVs hold the obstacle belts, and 272 loitering munitions and 3 swarm packages strike in the rural engagement area, to find and hurt Red before it reaches crewed positions (authority levels: 214 autonomous within constraints, 179 crewed / human-directed, 174 human-on-the-loop, 3 human-in-the-loop).

**Command and dependencies.** Command runs through three command posts (JFN Main CP (Camp Oland), TF Tactical CP, Alternate CP (Port)), connected by 2 relays and 1 aerostat relay and 40 proliferated-LEO SATCOM terminals, with assured PNT. The heavy mortar platoon is in direct support of the forward companies; the 155 mm battery and rocket platoon are in general support (A-C2-08, A-C2-09). The critical dependency is the sensor-network-shooter chain, so every uncrewed element has a lost-link rule.

**Rules for autonomy.** Every lethal engagement requires positive identification. No Blue indirect fire goes into urban areas, and the Port and power plant are no-strike areas. Only the small loitering munitions and autonomous attack swarm packages are set to engage without a human link, and only inside the rural engagement area (EA_EAST). Every other uncrewed engagement needs a live link to a human operator; when the network degrades, the commander's pre-delegated decision DP 4 lets the other armed uncrewed systems engage autonomously in the same area. This is our reading of the package ROE (A-SCN-21). DoD Directive 3000.09 sets U.S. policy on autonomy in weapon systems [3]. [[Team: map our levels to its definitions.]]

**How integration creates advantage.** [[Team: your paragraph. Suggested logic: uncrewed layers buy time and attrition; obstacles hold Red under observed fire; the crewed core and reserve decide the fight; air defense keeps the Camp, Port and airport working.]]

> **Team: rewrite in your own words; verify every number.**

## 3. Concept of operations

The operation has 3 phases, shown on CONOPS Slide 2: (1) screen and shape, from H-hour; (2) main defense, on contact at PL ALPHA (FLET) (DP 1); (3) counterattack and consolidate, when REDFOR stalls (DP 8).

**Phase 1, screen and shape.** Air, ground, space and passive RF sensors watch the three avenues; engineers prepare obstacle belts; air defenses cover the Camp, Port and airport; fires and loitering munitions strike Red artillery, command posts and reconnaissance as soon as they are found (key tasks i-ii) [1, p. 7].

**Phase 2, main defense.** Defending platforms (counts in brackets) are concentrated at BP South 2 [20], BP Central 1 [10], Obstacle Site North [10], BP North 1 [8]. When Red crosses the forward line, the obstacle belt on its axis holds it under observed fire and uncrewed strike; the reserve is committed on the DP 2 trigger (Table 2).

**Phase 3, counterattack and consolidate.** When Red's main effort stalls short of PL CHARLIE at or below its assessed break-point (A-RED-01, A-RED-02), the reserve counterattacks to restore the battle positions and the uncrewed screen re-forms; there is no pursuit beyond Arnland's borders [1, p. 5].

*Table 2. Decision points (numbers match the DSM workbook and the CONOPS Slide 2 markers; the full If / And / Then, fallback and delays are in the DSM).*

| DP | Decision | Trigger (If) | Who decides |
|---|---|---|---|
| 1 | Commence Phase 2 (main defense) (required) | Blue sensors report REDFOR maneuver units crossing PL ALPHA (FLET). | Human |
| 2 | Commit the reserve (required) | Blue sensors report REDFOR maneuver units crossing PL BRAVO. | Human |
| 3 | Withdraw (forward screen) (required) | Forward ISR UGV screen, G2 ISR UAS - North and G2 ISR UAS - South fall below 50… | Human |
| 4 | Release autonomous engagement | Fewer than 70% of Blue nodes are connected to the command network (jamming, cyb… | Human on the loop |
| 5 | Retask ISR to restore coverage | Blue ISR coverage of the rural Engagement Area (EA EAST) falls below 30%. | Human |
| 6 | Transfer command to the alternate CP | JFN Main CP (Camp) is destroyed or cyber-denied (no reports from it). | Human |
| 7 | Activate the obstacle belt | Blue sensors report REDFOR maneuver units crossing PL ALPHA (FLET). | Human |
| 8 | Commence Phase 3 (counterattack and consolidate) | The REDFOR main effort has stopped advancing short of PL CHARLIE (airport / nor… | Human |

Of the 8 decisions, 7 are human and 1 is human on the loop. People keep every decision that commits crewed forces or changes the phase; extra machine authority is pre-delegated only for a degraded network, only in the rural engagement area, and is reversible. Every decision has a lost-comms default. DPs 1 and 8 are team proposals that the simulator does not model as decisions.

**Adapting to events:**

- Red shifts west to the airport: the DSM branches of DPs 2, 5, 7 switch the reserve, ISR and obstacle effort to the western avenue.
- Main CP lost or cyber-denied: the alternate CP takes command (DP 6).
- Early attack before Blue is set: [[Team: no DSM row covers this (the hardest Red course of action in our runs); add one, or explain the default.]]

<!-- Optional figures (the CONOPS already carries them; each costs ~0.5 page): submission/TeamName_CONOPS_20261220_slide1_force_design.png, submission/TeamName_CONOPS_20261220_slide2_concept.png -->

> **Team: rewrite in your own words; verify every number.**

## 4. Evidence, assumptions and analysis

**Method.** We built a Monte Carlo wargame model of the official scenario to compare designs, not to predict the judges' scores. Detection and kill probability tables and attrition coefficients give a representative abstraction in the tradition of Lanchester [4, sect. 27] and standard combat modelling [5]. Red follows the package plan or one of 7 variations (our assumptions). Runs are scored on our mirror of the Cycle 2 criteria [2, pp. 3-4] under 7 model variants that bracket how a different engine might behave. A win means Blue holds the Camp and Port and Red did not cross the city crossings before culminating (A-SCN-10).

**Results.** Study `production_official_v4` had 336 runs per design (7 variants x 8 Red courses of action x 6 seeds). The design's mean score was 74.2/100 (95% CI 73.3-75.0), and it won 98.2% of runs, with P(win) of at least 0.94 in every model variant. Its worst variant was attrition-heavy (66.6). The judges average three runs per design [2, p. 3]; the 10th percentile of our three-run averages is 64.8. Criterion scores: Mission 88, Human risk 33, Resources 41, Speed 88, Resilience 92, Force efficiency 61; human risk is weakest (156 Blue casualties per run).

The hardest Red courses of action were “Hasty attack at H+3 h before Blue is set” (69.8, P(win) 0.95) and “SE1 down the valley to the city crossings” (72.2, P(win) 0.95). The easiest was “All companies forward on three axes, no reserve” (83.8): a Red that spreads its effort is defeated easily.

**Worst-case Red.** An adaptive search over Red's axis, timing, split and intensity (17 plans x 3 seeds) found that the worst plan was a deliberate attack at H+3 h on the eastern E20 avenue (main-effort axis). It lowered the score from 81.3 against the package plan (same seeds) to 72.0: an early attack on the main axis is the threat to plan against.

**Does the advantage survive the judges' translation?** The judges may use generic parameters [2, p. 4]. Generic autonomy values changed our mean by -0.5 points; dropping the DS/GS doctrine, by +0.2. Conservative autonomy (lower uncrewed detection, kill probability and reliability) changed it by -3.9 points, with P(win) 0.94: the crewed core holds even if autonomy disappoints.

**Which assumptions matter most.** A one-at-a-time sensitivity analysis ranked A-AUT-02, A-RED-04, A-ATT-01, A-DET-04 highest: uncrewed kill probability, Red air defense, overall lethality, visibility. All are notional and logged in ASSUMPTIONS.md. [[Team: this analysis (18 Dec 2026) was run on the notional scenario before the official one was ingested; re-run it on the official scenario before quoting swings.]]

**Does the ranking survive a change in calibration?** Between study `production_official_v3` (v3) and this one (v4), we recalibrated three magnitudes toward the published record (D-044): Red now culminates at about 30% losses instead of 45-50%, advances about four times more slowly through defended ground, and our loitering munitions are half as lethal against armour (plus two scoring refinements, D-043 and D-045). Table 4 shows the 6 designs scored in both. `hybrid_resilient` is the only design that was robust (P(win) at least 0.5 even in its worst model variant) in both calibrations: P(win) 0.84 in v3 and 0.98 in v4. `opt_official_01`, `autonomy_max` and `sensor_strike_mesh` score higher here (91.8, 83.7, 78.5) but were not robust in v3 (P(win) 0.74, 0.42, 0.35). Their lead depends on Red being slow and breaking early; in v3 they failed mainly under conservative autonomy (P(win) 0.23, 0.23, 0.19), which is still their weakest variant here. `baseline_balanced` and `legacy_heavy` lost robustness (P(win) 0.82 to 0.38, 0.86 to 0.58). We therefore use absolute scores only as relative evidence: the ranking moved with a documented calibration change, and the judges' simulator will have its own Red behaviour.

*Table 4. The same designs under two calibrations (official layouts; v3 = `production_official_v3`, v4 = `production_official_v4`).*

| Design | v3 mean / P(win) | v4 mean / P(win) | Robust v3 / v4 | Worst variant (v4) | Casualties per run (v4) |
|---|---|---|---|---|---|
| `opt_official_01` | 87.3 / 0.74 | 91.8 / 0.99 | no / yes | conservative autonomy | 9 |
| `autonomy_max` | 67.0 / 0.42 | 83.7 / 0.90 | no / yes | conservative autonomy | 20 |
| `sensor_strike_mesh` | 59.8 / 0.35 | 78.5 / 0.95 | no / yes | conservative autonomy | 54 |
| `hybrid_resilient` (this design) | 71.6 / 0.84 | 74.2 / 0.98 | yes / yes | attrition-heavy | 156 |
| `baseline_balanced` | 70.1 / 0.82 | 64.3 / 0.38 | yes / no | attrition-heavy | 257 |
| `legacy_heavy` | 65.9 / 0.86 | 59.9 / 0.58 | yes / no | attrition-heavy | 445 |

**How credible is the model?** Before that recalibration, an official-scenario study had loss-exchange ratios inside or just below the range CSIS reports for Ukraine [6, pp. 2, 11] and doctrinal unopposed march rates [7, p. 218]. The three recalibrated magnitudes were the ones that disagreed with break-point data [8, pp. v-vi, 91][9, p. 8], doctrinal opposed advance rates [7, p. 219] and field reports on drone lethality [9, p. 10]. The sources support the direction of each change, not its exact value, and the benchmark comparison has not yet been repeated on this study.

**Established versus assumed.** Red's composition and capabilities are the package's established planning assumptions [1, p. 3]. The map scale and terrain (A-SCN-03, A-SCN-04), weather (A-SCN-20), objective weights (A-SCN-07), scoring anchors (A-SCN-23) and the 36-hour window (A-SCN-24) are ours, as are most Blue performance values (notional, each with a rationale).

<!-- Optional figure (Table 4 carries the same comparison; ~0.4 page): ![Mean score and P(win) per design in our model (study production_official_v4). Notional parameters; relative evidence only.](thesis_figures/fig_designs.png) -->

![hybrid_resilient: score by Red course of action (42 runs each) and by model variant (48 runs each), study production_official_v4.](thesis_figures/fig_coa_variant.png)
*Figure: hybrid_resilient: score by Red course of action (42 runs each) and by model variant (48 runs each), study production_official_v4.*

> **Team: rewrite in your own words; verify every number.**

## 5. Feasibility, risks and tradeoffs

**Fieldability.** Of the 41 platform classes, 36 are in service today as a class and 5 are near-term: Assured / alternative PNT package (team judgement); Medium-range air defence launcher + radar [10]; Autonomous attack swarm package (contested) (team judgement); Armed medium UGV [11]; Autonomous resupply UGV (team judgement). None is beyond five years, as the package requires [1, p. 3]. The loitering munitions are classes in current production [12][13]. [[Team: justify the contested swarm package, or replace it with more loitering munitions and show the score change.]]

**Resources.** The design costs $1,375M in our notional catalog and needs 754 personnel; its resource and force-efficiency scores are 41 and 61. Sustainment (trucks, resupply UGVs, charging stations) sits at the Camp under the air-defense umbrella.

*Table 3. Main risks and how the design responds.*

| Risk or vulnerability | Effect in our model | Response in the design |
|---|---|---|
| Glide-bomb, Geran-2 and FPV strikes on crewed positions and the Camp | 156 casualties per run; human-risk score 33 | Layered SHORAD, MRAD and C-UAS; dispersal; uncrewed systems forward [[team: more?]] |
| Early attack on the main axis | worst-case Red score 72.0 | Main belt and strongest element on the E20; uncrewed screen gives warning |
| Autonomy performs worse than assumed | score 71.9, P(win) 0.94 | The crewed core still wins most runs in the conservative-autonomy variant |
| Red fights on longer and advances faster than in our recalibration | v3 calibration: P(win) 0.84, robust | Robust under both calibrations (Table 4) |
| Network loss (jamming, cyber, CP destroyed) | resilience score 92 | Three CPs, relays, aerostat, pLEO SATCOM; lost-link rules; DP 6 |
| Heavier attrition than we assume | attrition-heavy 66.6 | Reserve; prepared positions; obstacle belts |

**Tradeoffs.** The main tradeoff is human risk against robustness. The crewed core held in every model variant (P(win) at least 0.94) but puts people where Red's drones and glide bombs land; an uncrewed-heavy force risks fewer people and costs less but rests on unbenchmarked autonomy assumptions and on how Red behaves. Our model's Blue casualties are high by historical standards [8, p. 91], so read them only as comparisons between designs.

**Higher-scoring alternatives in our own model.** `opt_official_01` (91% uncrewed, 396 personnel, $672M) scored 91.8 with P(win) 0.994 and 9 casualties per run, against 74.2, 0.982 and 156 for this design; `autonomy_max` and `sensor_strike_mesh` also scored higher (Table 4). Arguments for submitting `hybrid_resilient` anyway: under the v3 calibration `opt_official_01` was not robust (P(win) 0.74, 0.23 under conservative autonomy) while this design was, so its lead depends on Red behaving as recalibrated; and the optimizer searched this same model, so part of its margin is tuning to our own notional parameters (an earlier optimizer design lost about 7 points between search and full Monte Carlo). Against: here `opt_official_01` wins 99% of runs, even under conservative autonomy, and the recalibration moved the model toward the published record. [[Team: decide and say why.]]

> **Team: rewrite in your own words; verify every number.**

## 6. Conclusion

The design puts crewed strength where Red's main effort will go, lets uncrewed layers attrit Red before it reaches people, and keeps humans on the decisions that matter. In our model it won 98% of 336 runs and was the only design robust under both calibrations; its weaknesses are casualties from air and drone strikes and the need to read Red's main axis early. The conclusion depends on the package's Red plan holding and on the force being in position before an early attack. [[Team: final synthesis in your words.]]

> **Team: rewrite in your own words; verify every number.**

<!-- THESIS BODY END -->

## AI Use Disclosure (Submission Template p. 3)

[[Team: paste and edit the paragraph from docs/AI_USE_DISCLOSURE.md section 2. It must also say that this thesis and abstract were first drafted by an AI tool from the simulator's data (scripts/draft_thesis.py) and then rewritten by the team, if that is what happened.]]

## References (excluded from the page limit)

Only entries marked `verified: true` in data/sources.yaml are cited. Entries marked "bibliographic record only" were confirmed to exist (Crossref) but their full text was not read; they are cited for method, never for numbers. [[Team: put these in one citation style and check every page reference.]]

1. Vanderbilt Institute of National Security (2026) *Future Force: The Autonomous Warfare Challenge - Scenario Package (Scenario, Maps, Threat Capabilities Matrix)*. https://www.vanderbilt.edu/national-security/research-challenge/ (accessed 2026-12-20). `SRC_FF_SCENARIO_PACKAGE`
2. Vanderbilt Institute of National Security (2026) *Future Force: The Autonomous Warfare Challenge - Submission & Evaluation Framework*. https://www.vanderbilt.edu/national-security/research-challenge/ (accessed 2026-12-20). `SRC_FF_EVAL_FRAMEWORK`
3. Office of the Under Secretary of Defense for Policy (2023) *DoD Directive 3000.09, Autonomy in Weapon Systems*. U.S. Department of Defense. https://www.esd.whs.mil/portals/54/documents/dd/issuances/dodd/300009p.pdf (accessed 2026-12-18). `SRC_DODD_3000_09_2023`
4. Lanchester, Frederick William (1916) *Aircraft in Warfare: The Dawn of the Fourth Arm*. Constable and Company, London. https://archive.org/details/aircraftinwarfar00lancrich (accessed 2026-12-18). `SRC_LANCHESTER_1916`
5. Washburn, Alan; Kress, Moshe (2009) *Combat Modeling*. Springer US (International Series in Operations Research & Management Science). https://doi.org/10.1007/978-1-4419-0790-5 (accessed 2026-12-18). [bibliographic record only; cited for method] `SRC_WASHBURN_KRESS_2009`
6. Jones, Seth G.; McCabe, Riley (2025) *Russia's Battlefield Woes in Ukraine (CSIS Brief)*. Center for Strategic and International Studies. https://www.csis.org/analysis/russias-battlefield-woes-ukraine (accessed 2026-12-20). `SRC_CSIS_BATTLEFIELD_WOES_2025`
7. Headquarters, Department of the Army (2020) *ATP 5-0.2-1, Staff Reference Guide Volume I: Unclassified Resources*. https://armypubs.army.mil/epubs/DR_pubs/DR_a/ARN34870-ATP_5-0.2-1-000-WEB-1.pdf (accessed 2026-12-20). `SRC_ATP_5_0_2_1_2020`
8. Helmbold, Robert L. (1971) *Decision in Battle: Breakpoint Hypotheses and Engagement Termination Data (R-772-PR)*. RAND Corporation (prepared for United States Air Force Project RAND). https://www.rand.org/pubs/reports/R0772.html (accessed 2026-12-20). `SRC_RAND_R772_HELMBOLD_1971`
9. Watling, Jack; Reynolds, Nick (2025) *Tactical Developments During the Third Year of the Russo-Ukrainian War*. Royal United Services Institute (RUSI). https://www.rusi.org/explore-our-research/publications/special-resources/tactical-developments-during-third-year-russo-ukrainian-war (accessed 2026-12-20). `SRC_RUSI_TACTICAL_2025`
10. Feickert, Andrew (2026) *The U.S. Army's Indirect Fire Protection Capability System (IF12421)*. Congressional Research Service. https://www.congress.gov/crs_external_products/IF/PDF/IF12421/IF12421.14.pdf (accessed 2026-12-18). `SRC_CRS_IF12421`
11. Feickert, Andrew (2025) *The Army's Robotic Combat Vehicle (RCV) Program (IF11876)*. Congressional Research Service. https://www.congress.gov/crs_external_products/IF/PDF/IF11876/IF11876.15.pdf (accessed 2026-12-18). `SRC_CRS_IF11876`
12. AeroVironment, Inc. *Switchblade 300 Block 20 (product page)*. https://www.avinc.com/solution/switchblade-300-block-20/ (accessed 2026-12-18). `SRC_AV_SWITCHBLADE_300_B20`
13. AeroVironment, Inc. *Switchblade 600 (product page)*. https://www.avinc.com/solution/switchblade-600/ (accessed 2026-12-18). `SRC_AV_SWITCHBLADE_600`

Assumption ids cited (ASSUMPTIONS.md): A-SCN-33, A-SCN-34, A-SCN-22, A-C2-08, A-C2-09, A-SCN-21, A-RED-01, A-RED-02, A-SCN-10, A-AUT-02, A-RED-04, A-ATT-01, A-DET-04, A-SCN-03, A-SCN-04, A-SCN-20, A-SCN-07, A-SCN-23, A-SCN-24.
