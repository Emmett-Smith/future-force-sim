# Analytics: scoring, Monte Carlo, sensitivity, optimizer

Code: `sim/analytics/` (`scoring.py` + `scoring.yaml`, `montecarlo.py`, `results_db.py`, `stats.py`,
`sensitivity.py`, `optimizer.py`, `export.py`, `figures.py`), API routers `sim/api/routes_jobs.py` and
`sim/api/routes_export.py`.

## Cycle 2 scoring (one run)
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

## Design-level resilience and scalability (Monte Carlo)
Each design is also run with paired seeds on the standard COA and the baseline variant under these excursions:
`ew_contested` (also paired across all COAs in the main grid), main CP destroyed at H-hour, and 50% of ISR lost
at H-hour. It is also run with the force scaled to 0.75 and 1.25.
* degraded ratio = mean over excursions of min(1, mean degraded mission score / mean nominal mission score)
* scaling score = 0.6 x min(1, M(0.75)/M(1.0)) + 0.4 x (M(1.25) - M(1.0)) / (100 - M(1.0)), clipped to [0, 1]
  (= 1 when there is less than 1 point of headroom)
* final criterion = 0.5 x run proxy + 0.5 x 100 x design-level value; the total is recomputed (`total_final`).

## Monte Carlo statistics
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

## Sensitivity
OAT tornado: every ModelParams assumption is set to its low bound and then its high bound, on paired seeds with the standard COA and baseline variant.
`swing = score(high) - score(low)`. Sobol: SALib Saltelli/Sobol' sampling over the top-k OAT parameters, with
first-order S1 and total ST indices. Values are rounded to 3 decimals so that each point has a unique run key. The swing and ST values are written into
the ASSUMPTIONS.md Sensitivity column (HIGH >= 5 points, medium >= 2 points).

## Optimizer
The optimizer uses NSGA-II (Optuna) over a genome with these genes: seed design, per-element quantity multiplier {0..2},
uncrewed autonomy level (within platform support and ROE), position template (forward/depth swap of battle positions),
reserve share, and add-on packages from a catalog menu (~2% of the budget cap per lot, with sector choice). After each change, the design is repaired to fit
the budget and personnel caps by trimming the largest contributor by 10%. Every candidate runs on the same
(variant, COA, seed) cells. The objectives are to maximise the robust score `mean - lam x std`, minimise cost, and minimise mean Blue
casualties. The top designs are saved as YAML, with evidence JSON and an optional confirmation MC.

## Scoring profiles and re-scoring (2026-12-20)
* `scoring.yaml: profiles.eval_framework_2026` gives the four official Mission Accomplishment conditions (SRC_FF_EVAL_FRAMEWORK
  pp. 3-4) at 0.25 each, and adds `personnel_exposure` to Human Risk. The formulas are in the scoring.yaml comments and in
  MODEL_REFERENCE §10. `ScenarioSpec.scoring_profile` selects the profile (None = default, unchanged).
  Precedence: explicit `profile=` argument, then a profile already applied to `config`, then the scenario field.
* `python -m sim.analytics.rescore --study S` re-scores stored runs from their metric columns. It writes
  `results/summary/rescore_<S>.csv/json`.
* Five-year fieldability: `data/fielding.yaml` is checked in `sim/core/design_tools.validate_design`, and
  `optimizer.build_menu` filters on it. The optimizer also skips seed designs that use `beyond_5yr` platforms.
  `apply_genome` now resets lost-link `autonomous_engage_within_roe` to `hold` whenever it lowers an element below AUTONOMOUS.
