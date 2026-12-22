# Morning Report — Future Force Simulator (18 Dec 2026, Wave 3 update 20 Dec 2026)

**Bottom line.** The simulator is built and working end to end. That covers the engine (two fidelities), all
domains, Red AI with adaptive worst-case search, Cycle 2 scoring, the Monte Carlo ensemble, sensitivity analysis,
the optimizer, the API and the analyst web UI with Quick Start. A full production sweep ran overnight: 1,056 Monte
Carlo runs over 4 designs × 5 model variants × 8 Red COAs, plus sensitivity, adaptive Red and the optimizer. The
evidence points to one design pattern: a **balanced crewed/uncrewed force** (`baseline_balanced`) is the most
*robust* (P(win) 0.93 and the tightest spread). An **autonomy-heavy force** (`autonomy_max`) has the best average
score and the lowest casualties, but it is fragile under heavy EW. All numbers come from a *notional* scenario and
mostly notional parameters, so read them as relative design evidence, not predictions of the judges' ICONS results.

---

## WAVE 3 UPDATE (20 Dec 2026): the official Scenario Package changes the answer

**Bottom line.** The official Vanderbilt package is ingested (`scenario/oland_official.yaml`, every value tagged
with its package page or flagged as an assumption; switch with `FF_SCENARIO=official`). The real Red plan is not the
notional frontal attack: the **main effort comes down the eastern E20 avenue to the Port**, a supporting effort
attacks the **airport (K1)** down the west bank, and a reserve follows the main effort. Red also gets FAB glide-bomb
strikes, 100 Geran-2 drones, Ka-52s, UUVs/USVs and SP artillery, but **no jamming systems** (none are listed).
Every sample design was positioned for the notional central attack, so all of them lost ground on the official map.
**Repositioned for the package axis, the hybrid and balanced designs become the best designs** (mean ≈ 66,
P(win) ≈ 0.8). The optimizer finds a cheaper, autonomy-heavy design with the best mean score and the lowest
casualties, but it is fragile against a hasty attack. Scoring now follows the official Evaluation Framework
(four Mission Accomplishment conditions), and the five-year fieldability rule is enforced on designs.

### W4.0 RECALIBRATED official numbers (study `production_official_v4`, 21 Dec 2026, after D-043..D-046)

What changed vs v3: Red culminates at ~30% losses (was ~45-50%), Red's deployed/assault speed quartered toward
the Army's opposed-advance planning rates, Blue loitering munitions' armour Pk halved (all from docs/VALIDATION.md);
speed scored as the share of targets engaged promptly; the repositioned official layouts are now simply the official
versions of hybrid_resilient / baseline_balanced / autonomy_max (D-046). 6 designs × 7 model variants × 8 official
COAs × 6 seeds = 336 runs per design.

| Design | Mean (95% CI) | P(win) | Robust | 3-run-avg P10 | Casualties/run | Cost | Worst-case Red | v3 mean → v4 |
|---|---|---|---|---|---|---|---|---|
| `opt_official_01` (optimizer, autonomy-heavy) | **91.8** [91.6, 91.9] | **0.99** | yes | **91.0** | **9** | **$672M** | 92.2 → 91.2 | 87.3 → 91.8 |
| autonomy_max (official layout) | 83.7 [82.8, 84.7] | 0.90 | yes | 77.9 | 20 | $1,248M | | 67.0 → 83.7 |
| sensor_strike_mesh | 78.5 [77.6, 79.5] | 0.95 | yes | 72.7 | 54 | $1,203M | | 59.8 → 78.5 |
| hybrid_resilient (official layout) | 74.2 [73.3, 75.1] | **0.98** | yes | 64.8 | 156 | $1,375M | 81.3 → 72.0 (H+3 h deliberate attack, E20) | 71.6 → 74.2 |
| baseline_balanced (official layout) | 64.3 [63.3, 65.4] | 0.38 | no | 56.8 | 257 | $1,320M | 57.4 → 56.3 | 70.1 → 64.3 |
| legacy_heavy | 59.9 [58.9, 60.9] | 0.58 | no | 53.5 | 445 | $1,151M | 55.9 → 52.8 | 65.9 → 59.9 |

**The headline is a sensitivity finding, not just a new ranking.** Making Red behave more like the historical and
Ukraine record (it stops earlier and moves much more slowly through defended ground) flips the ranking toward
uncrewed, depth-strike designs: they have far more time to attrit a slow Red that breaks at 30% losses, and they
put almost no people forward. The crewed designs barely gain (hybrid) or lose (balanced, legacy: P(win) 0.38 / 0.58,
mostly failing the "preserve combat power" and casualty measures against glide bombs and drones).

**What to take to the thesis.**
- **hybrid_resilient is the only design that wins in both calibrations** (P(win) 0.84 in v3, 0.98 in v4; robust in
  both). That is the defensible recommendation if the team wants one design that does not depend on which way the
  model's uncertain Red behaviour falls.
- **The autonomy-heavy concepts are now the best performers** (optimizer design 91.8, P(win) 0.99, 9 casualties,
  half the cost; autonomy_max 83.7). They were fragile in v3. Their result depends on Red being slow and breaking
  early, and on our autonomy assumptions (their worst variant is `conservative_autonomy`). Present them as the
  high-payoff option with that dependency stated explicitly.
- Quote absolute scores only as relative evidence. The ranking itself moved with a documented calibration change, and
  the judges' simulator will have its own Red behaviour.

**Optimizer re-run on the recalibrated model** (6 generations × 10, seeded with the five designs incl.
`opt_official_01`; full MC on the top 2, 7 variants × 8 COAs × 3 seeds, study `production_official_v4_top`):
`opt_official_v4_01` 92.1 [91.9, 92.3], P(win) 1.00, robust, worst variant conservative_autonomy 91.2, worst COA the
hasty attack 90.5, $672M; `opt_official_v4_02` 91.5, P(win) 0.99, $847M. Under the recalibrated Red the
autonomy-heavy family is robust across every variant and COA we model, including degraded autonomy, which it was not
in v3. The caveat moves to the calibration itself: these designs win because Red is slow and breaks early, which the
validation sources support in direction but not in exact value.

### W3.0 FINAL official numbers (study `production_official_v3`, after the realism upgrades D-039..D-041 and the speed-score fix D-042)

9 designs × 6 model variants (incl. `translation_loss`) × 8 official Red COAs × 6 seeds = 288 runs per design,
plus resilience/scalability excursions; worst-case Red = adaptive search (16 evaluations × 3 seeds). Sections W3.1–W3.3
below are the earlier v2 numbers (before these changes); the conclusions hold, the levels moved up.

| Design | Mean (95% CI) | P(win) | Robust | 3-run-avg P10 | Casualties/run | Cost | Worst-case Red |
|---|---|---|---|---|---|---|---|
| `opt_official_01` (optimizer, autonomy-heavy) | **87.3** [86.5, 88.1] | 0.74 | no (conservative autonomy: P(win) 0.23) | **81.9** | **18** | **$672M** | 92.2 → 86.2 (H+3 h hasty, E20) |
| hybrid_resilient_official | 71.6 [70.6, 72.5] | **0.84** | **yes** | 61.0 | 201 | $1,375M | 72.2 → **70.9** |
| baseline_balanced_official | 70.1 [69.1, 71.0] | 0.82 | yes | 57.7 | 207 | $1,320M | 70.1 → 66.1 |
| hybrid_resilient (as designed) | 67.8 | 0.72 | no | 57.4 | 268 | $1,375M | |
| autonomy_max_official | 67.0 | 0.42 | no | 36.7 | 114 | $1,248M | |
| baseline_balanced (as designed) | 66.4 | 0.69 | yes | 52.8 | 280 | $1,320M | |
| legacy_heavy | 65.9 | **0.86** | yes | 61.7 | 317 | $1,151M | 69.7 → 56.4 (H+3 h, airport axis) |
| autonomy_max (as designed) | 61.5 | 0.26 | no | 42.0 | 142 | $1,248M | |
| sensor_strike_mesh | 59.8 | 0.35 | no | 39.9 | 198 | $1,203M | |

**Read this as:** the **repositioned hybrid** is the most defensible recommendation: highest P(win) among the
designs that are robust in every variant, the smallest drop against the worst-case Red (−1.3), and P(win) 0.97 against
the hasty attack. The **optimizer design** has by far the best average, casualties and cost, but it still fails
when our autonomy assumptions are too optimistic (P(win) 0.23 in `conservative_autonomy`) and wins only 56% against
the hasty attack: keep it as the argued upgrade path, not the submission.

**Caveats found in this run.**
- The Speed criterion jumped to 93–98 for most designs after D-042. Tracks already held when Red starts moving now count as instant response. The criterion discriminates again but is generous: treat it as a ranking signal, not an absolute.
- `translation_loss` now scores slightly *higher* than `baseline` for several designs: it switches off the GS coordination delay (D-037) along with the autonomy advantages. That makes it a mixed test rather than a pure loss; it should be split into "autonomy loss" and "doctrine off" variants.
- docs/VALIDATION.md flags three magnitudes as too high (opposed advance speed, Red losses before culmination, Blue loitering-munition kills per launch) and lists parameter-only recalibrations. They are not applied yet.

### W3.1 Official scenario, same designs (v2, before the realism upgrades) (study `production_official_v2`: 6 seeds × 5 variants × 8 official COAs = 240 runs per design; DS/GS fires model, D-037)

| Design | Notional v2 (official-framework score) | Official, as designed | Official, **repositioned** (D-036) | P(win) official → repositioned | Worst-case Red (repositioned) |
|---|---|---|---|---|---|
| hybrid_resilient | 75.7 | 61.8 | **66.5** [65.4, 67.6] | 0.65 → **0.78** | 67.5 → 60.9 |
| baseline_balanced | 73.8 | 60.0 | **66.0** [64.9, 67.0] | 0.63 → **0.80** (robust) | 63.4 → 60.5 |
| autonomy_max | 68.6 | 56.3 | 60.8 [58.3, 63.2] | 0.30 → 0.33 | 72.9 → 59.3 |
| legacy_heavy | 63.3 | 63.4 | (not repositioned) | 0.88 (robust) | 67.6 → 55.2 |
| sensor_strike_mesh | 65.7 | 56.4 | (not repositioned) | 0.29 | 51.8 → 47.7 (v1) |

"Repositioned" = one fixed remap, same force (`scripts/reposition_for_official.py`): main belt on the E20 avenue,
reserve on the city river crossings, airport defence unchanged. Worst-case Red = adaptive search, 16 evaluations ×
3 seeds; the worst plans are an **early (H+3 h) hasty attack down the eastern avenue** (autonomy_max) and an **early
attack on the airport axis** (legacy_heavy).

**Per official COA (P(win), repositioned hybrid / balanced):** the package's standard plan and its variants are
the hard cases; Red committing everything forward on three axes without a reserve (`official_three_axes`) is
the easiest for every design. Per-COA tables: `results/summary/official_v2/by_coa.csv`.

**Criteria (repositioned hybrid):** Mission 83.8, Human risk 24.3, Resource 35.8, Speed 52.8, Resilience 91.6,
Force efficiency 59.7. Human risk is low for every crewed design (≈290 Blue casualties per run as designed, ≈214 repositioned, against glide
bombs and drone swarms); the casualty anchor (150) was carried over from the notional scenario and is flagged
for review rather than retuned after seeing results.

### W3.2 Concept or placement? (optimizer on the official scenario, fieldability enforced)

NSGA-II, 6 generations × 10 designs, seeded with the repositioned designs; then a full MC on the top 3
(`production_official_v2_top`, 6 variants incl. translation loss × 8 COAs × 3 seeds).

| Design | Mean | P(win) | Casualties/run | Cost | Weak spots |
|---|---|---|---|---|---|
| `opt_official_01` (autonomy-heavy: 77 crewed, 773 uncrewed) | **79.9** [78.1, 81.8] | 0.69 | **38** | **$672M** | hasty attack P(win) 0.06; conservative-autonomy variant 0.17 |
| hybrid_resilient_official | 66.5 | 0.78 | ~214 | $1,375M | attrition-heavy variant 59.5 |

**Answer:** both. Placement costs every design 4–6 points. Beyond that, an autonomy-heavy force *tuned for this
axis* gets the best average, casualties and cost, but loses to a fast early attack and if our autonomy assumptions
are optimistic (same pattern as the notional results). The optimizer's search score (87) did not hold in the full
MC (79.9): with 2 runs per evaluation it overfit. Treat `opt_official_01` as a hypothesis for a cheaper hybrid,
not an answer. Recommended path for the thesis: the **repositioned hybrid** as the main design, with the optimizer's
uncrewed layer (armed UGVs on the obstacle belts, more LMs) as the argued upgrade path.

### W3.3 Judge-translation robustness (variant `translation_loss`, D-038; study `translation_official`)

Score drop when autonomy decision speed, uncrewed Pd/Pk and DS/GS doctrine are reduced to generic values
(paired seeds, 8 COAs × 6 seeds): legacy_heavy −0.2, baseline_balanced −0.1, hybrid_resilient −0.4,
hybrid_resilient_official −1.2, opt_official_01 −1.3, sensor_strike_mesh −1.7, autonomy_max_official −2.7,
baseline_balanced_official −2.8, autonomy_max −5.1. The repositioned designs lose a little more because they
lean on DS fires on the main axis; the autonomy-heavy designs depend most on capabilities the judges may not model.

### W3.4 What else changed in Wave 3

- **Engine:** any Red attack direction (penetration, phase lines, exposure along the axis); explicit Red task
  organisation and a follow-and-assume reserve; DS/GS command relationships now change fire support (faster,
  close-support priority for DS; coordination delay for GS). Notional results are unchanged by the axis work;
  notional `production_v2` predates the DS/GS change (D-037) and has not been re-run.
- **Scoring:** profile `eval_framework_2026` (retain key terrain, defeat the Red offensive, preserve combat power,
  preserve infrastructure, 0.25 each; personnel exposure added to human risk). `python -m sim.analytics.rescore`.
- **Fieldability:** `data/fielding.yaml` (37 fielded, 8 near-term, 0 beyond five years); the validator rejects
  beyond-five-year platforms. `blue_uas_swarm` is near-term but contested: the thesis must justify it.
- **Team tooling:** ingest checklist + `scripts/ingest_scenario.py`; map georeferencing tab; design template
  (`data/designs/_TEMPLATE.yaml`), `docs/TEAM_GUIDE.md`, `docs/AI_USE_DISCLOSURE.md`; every MC result kept
  (`results/mc/runs/`); Force Builder saves keep your name and comments (Save As for copies).
- **Decisions:** D-029 … D-038 in `DECISIONS.md`. Assumptions: `ASSUMPTIONS.md` §10 (official scenario).


---

## 1. What was built

| Area | What exists | Where |
|---|---|---|
| Contracts & schemas | Runtime contracts, Pydantic YAML schemas with provenance enforcement, API contract | `sim/core/contracts.py`, `sim/core/schemas.py`, `sim/api/schema.py` |
| Scenario | Notional Oland AO (48×36 km synthetic Baltic littoral: coast and port to the west, Vessa river, 3 land avenues + 1 littoral), 6 weighted objectives, 4 phase lines, weather and daylight, notional ROE, Red OOB (reinforced mech battalion + enablers), 8 Red COAs | `scenario/*.yaml` |
| Engine | Deterministic hybrid time-step engine with an event queue and a seeded RNG tree (same seed gives a byte-identical event log). ECS-lite entities with counts. Procedural terrain, LOS with 4/3-earth curvature, A* pathing, daylight model, generic sensing/engagement/damage, objective control, metrics, replay frames | `sim/core/` |
| Two fidelities + ensemble | Aggregate mode (stochastic Lanchester: aimed fire ≈ square law, area fire ≈ linear law) and entity mode (per platform, LOS, per-shot Pk) share the same tables. Five ensemble variants: baseline, attrition-heavy, sensor-dominant, EW-contested, conservative-autonomy | `sim/fidelity/` |
| Domains | **Land:** defend/dig-in, withdrawal, counterattack, area fires (ROE-checked), obstacles/engineers, urban defender, UGVs. **Air:** sortie availability, weather grounding, ISR orbits, loitering munitions (single use, launch-rate-limited, flight time), AD/C-UAS, attack aviation. **Maritime:** patrol, Red littoral attack, sea mines + mine countermeasures, port throughput. **Space:** ISR passes (EO/SAR), SATCOM availability, alt-PNT. **Cyber/EW:** jamming (comms/GNSS), radar jamming, cyber delay/degrade/deny on CPs, emitter detectability | `sim/domains/` |
| C2 & autonomy | Comms graph (NetworkX) with jamming, SATCOM and relays, CP succession; track sharing with latency (the kill chain); authority by autonomy level × ROE × link state; lost-link behaviours; orders; **decision points** (trigger → authority → options → default/contingency) with a Blue policy; Decision Support matrix export (CSV/PNG/mermaid) | `sim/c2/` |
| Red AI | Company state machine (assembly → march → approach → assault → consolidate), H-hour, prep fires, feints, reserve commitment, breakpoints and battalion culmination; tasking of fires, UAS, LMs, EW, cyber, helicopters and the maritime group; **adaptive worst-case Red** ((μ+λ) evolutionary search + UCB1); optional LLM planner (off, needs a key) | `sim/red/` |
| Analytics | Cycle 2 scoring with the exact published weights and documented sub-metrics; parallel **resumable** MC (Parquet + DuckDB); stats (CI, worst variant, P(win), 3-run-average distribution, convergence); design-level resilience (EW / CP-loss / ISR-loss excursions) and scalability (±25%); OAT + Sobol sensitivity; NSGA-II optimizer with Pareto front; figures and exports | `sim/analytics/` |
| API + UI | FastAPI + WebSockets (live replay streaming, job progress). React + Blueprint (dark) + MapLibre + deck.gl + milsymbol workstation: map layers, replay timeline, Force Builder, Red COA, MC dashboard, sensitivity, optimizer, AAR, Decision Support, Export, **Quick Start** | `sim/api/`, `web/` |
| Evidence docs | `ASSUMPTIONS.md` (generated: 55 global assumptions with sensitivity, plus scenario, Red, catalog and domain constants), `docs/MODEL_REFERENCE.md` (every model in plain language), `data/sources.yaml` (33 sources, each retrieved and verified), `DECISIONS.md` (16 logged decisions) | repo root, `docs/` |

## 2. How to run it

```bash
make setup     # once: Python venv + npm install
make dev       # API :8000 + UI :5173 → open http://127.0.0.1:5173 → press "Quick Start"
make test      # full test suite (make test-fast skips slow golden tests)
make mc / make sensitivity / make optimize / make assumptions / make model-reference
python scripts/adaptive_red.py             # worst-case Red per design
bash scripts/overnight_production.sh       # the full overnight evidence pipeline (≈1.5 h on 8 cores)
```
Results: `results/mc/production/` (Parquet; query with `sim.analytics.results_db.load_runs("production")`),
`results/sensitivity/`, `results/adaptive/`, `results/optimizer/`, `results/figures/` (300-dpi PNG + SVG),
`results/production.log`.

## 3. Test status

Final check, 18 Dec 17:20:

| Suite | Result |
|---|---|
| Fast suite (`make test-fast`): unit, property/invariant (Hypothesis), provenance/citation, determinism, API, C2, Red, domains, analytics | **253 passed**, 1 skipped (`PARAMETER_EVIDENCE.md` digest not written) |
| Slow suite (golden directional scenarios + space integration), run serially (D-018) | **8 passed** |
| Determinism (same seed → byte-identical event log hash, both fidelities) | passes (in fast suite) |
| Playwright Quick Start smoke test (real backend; load scenario → sample design → 100-run MC → results) | **passed** (2.6 min) |
| `tsc --noEmit` (frontend) / `ruff check sim tests` | clean / clean |

## 4. Results

### 4.1 Sample designs: production Monte Carlo (aggregate, 6 seeds × 5 variants × 8 COAs = 240 runs each, + resilience/scalability excursions)

| Design | Concept | Cost | Mean score (95% CI) | P(win) | Worst variant | Robust | 3-run-avg P10 |
|---|---|---|---|---|---|---|---|
| `baseline_balanced` | Crewed mech/infantry core + UAS ISR + LMs + fires, layered AD/C-UAS | $1.32B | **69.3** [68.4, 70.1] | **0.93** | conservative_autonomy (67.9) | yes | **68.4** |
| `autonomy_max` | Uncrewed-heavy (UGVs, UAS, LMs, swarm), HOTL/autonomous within ROE, thin crewed core | $1.25B | **70.0** [68.2, 71.8] | 0.78 | ew_contested (59.1) | yes | 58.5 |
| `sensor_strike_mesh` | Dense ISR + loitering munitions + long-range fires, thin crewed screen | $1.20B | 62.5 [60.4, 64.5] | 0.60 | ew_contested (49.3) | **no** | 35.2 |
| `legacy_heavy` | Conventional crewed armor/mech-heavy | $1.15B | 60.5 [59.6, 61.4] | 0.76 | ew_contested (57.6) | yes | 60.5 |

Robust = P(win) ≥ 0.5 in the worst variant. 3-run-avg P10 = the 10th percentile of the average of 3 runs, which
mimics the judges' "run 3 times and average" protocol (the bad-luck case).

**Per-criterion means (0–100):**

| Design | Mission (50%) | Human risk (15%) | Resource (10%) | Speed (10%) | Resilience (10%) | Force eff. (5%) |
|---|---|---|---|---|---|---|
| baseline_balanced | **82.6** | 42.3 | 41.3 | 53.4 | **94.3** | 54.0 |
| autonomy_max | 78.0 | **68.0** | 39.6 | **54.0** | 85.1 | **58.9** |
| sensor_strike_mesh | 68.5 | 52.5 | 40.6 | 49.4 | 83.8 | 58.7 |
| legacy_heavy | 77.9 | 13.8 | 28.4 | 49.3 | 89.1 | 55.3 |

**Mean total score by model variant** (design-level scores, with resilience/scalability blended in; from `results/summary/by_variant.csv`):

| Design | baseline | attrition-heavy | sensor-dominant | EW-contested | conservative-autonomy |
|---|---|---|---|---|---|
| baseline_balanced | 70.6 | 69.6 | 70.0 | 68.2 | 67.9 |
| autonomy_max | 75.7 | 74.1 | 77.2 | **59.1** | 63.9 |
| sensor_strike_mesh | 68.0 | 69.8 | 71.4 | **49.3** | **53.8** |
| legacy_heavy | 60.8 | 59.2 | 62.7 | 57.6 | 61.9 |

**Mean total score by Red COA** (the standard COA is `frontal_central`; `results/summary/by_coa.csv`):

| Design | frontal (std) | northern env. | southern flank | feint N / main S | EW-heavy | drone swarm | hasty 3-axis | littoral |
|---|---|---|---|---|---|---|---|---|
| baseline_balanced | 73.0 | **63.0** | 66.3 | 68.4 | 72.0 | 71.5 | 67.4 | 72.4 |
| autonomy_max | 71.1 | 78.3 | 64.4 | 79.7 | 66.6 | 74.7 | **60.8** | 64.4 |
| sensor_strike_mesh | 60.6 | 67.0 | 58.8 | 74.5 | 59.9 | 72.3 | **46.1** | 60.5 |
| legacy_heavy | 63.1 | **53.2** | 58.7 | 59.9 | 61.7 | 64.0 | 62.7 | 60.4 |

**Losses (means per run):** Blue casualties: legacy_heavy 291, baseline_balanced 127, sensor_strike_mesh 115,
autonomy_max 60. Crewed platforms lost: 49 / 20 / 26 / 13 respectively. Red keeps 28% of its combat power against
autonomy_max, compared with 49% against legacy_heavy.

### 4.2 Adaptive worst-case Red (evolutionary search over COA parameters, 25 evaluations × 4 seeds per design)

| Design | Standard Red | Adaptive worst Red | Drop | What the worst Red does |
|---|---|---|---|---|
| autonomy_max | 77.1 | **63.3** | −13.8 | Hasty central main effort right at H-hour, heavier UAS use, full littoral effort |
| baseline_balanced | 72.4 | 53.9 | −18.5 | Deliberate attack split ~40/40 between the north (main) and centre, H+1.6 h |
| legacy_heavy | 63.3 | 42.8 | −20.5 | 82% of maneuver force on the northern avenue, late H-hour |
| sensor_strike_mesh | 71.9 | 42.5 | −29.4 | Very early (H = T+2 h) hasty three-axis attack, +20% speed, no prep fires, before the mesh is up |

Interpretation: the northern avenue (Route 2 via Hogberg) is the main weak point of the crewed-centric designs.
Speed and simultaneity defeat the sensor-strike concept before it is established.

### 4.3 Optimizer

NSGA-II search (Optuna) over Blue composition: quantity multipliers per element, autonomy level per element,
positioning template, reserve fraction, and add-ons from a platform menu. It ran under the $1.5B cap, seeded with the
4 sample designs, for 10 generations × 12 candidates, evaluating 115 unique designs on common random numbers. The
objective was *robust score = mean − 0.5·std* over variant × COA cells. The Pareto front is score vs cost vs expected
casualties (`results/summary/figures/pareto_front.png`).

| Design | Search robust score | Search mean | Cost | Expected Blue casualties | Pareto |
|---|---|---|---|---|---|
| `opt_production_01` | 84.9 | 85.4 | $1.07B | 0.6 | yes |
| `opt_production_02` | 84.8 | 85.5 | $1.14B | 0.0 | yes |
| `opt_production_03` | 84.7 | 85.2 | $1.12B | 0.6 | no |
| `opt_production_04` | 84.4 | 85.0 | $1.13B | 0.4 | yes |
| `opt_production_05` | 84.1 | 84.6 | $1.14B | 0.0 | yes |

**Partial validation** across all 5 variants × all 8 COAs. This was 208 runs, 24–44 per design, before it was
stopped for time: these designs run ~10× slower because they field hundreds of uncrewed platforms.

| Design | Mean | P(win) | Baseline | Attrition | Sensor-dom. | EW-contested | Cons. autonomy | Casualties |
|---|---|---|---|---|---|---|---|---|
| opt_production_01 | 83.9 | 0.98 | 86.9 | 85.3 | 86.1 | 78.4 | 82.6 | 6.2 |
| opt_production_02 | 83.7 | 0.98 | 86.4 | 85.2 | 85.7 | 76.9 | 84.1 | 5.4 |
| opt_production_03 | 84.5 | 0.98 | 86.8 | 84.9 | 85.9 | 81.2 | 83.6 | 3.2 |
| opt_production_04 | 83.5 | 0.98 | 86.4 | 85.2 | 85.5 | 78.2 | 82.1 | 7.8 |
| opt_production_05 | 83.4 | 1.00 | 84.7 | 84.1 | 85.2 | 80.6 | 82.4 | 1.5 |

All five are derived from `autonomy_max`. They use a *defense-in-depth* positioning template, no held reserve, and a
mix of human-on-the-loop and human-in-the-loop autonomy. They add uncrewed ISR/strike layers in the north and centre,
field ~750–880 uncrewed and ~80 crewed platforms, and cost $1.07–1.14B, which is *less* than any sample design.

**Treat these with caution.** They score highest exactly where the model is least certain: uncrewed-system
effectiveness (A-AUT-01/02, top of the sensitivity ranking, still applied to both sides), notional LM/UGV Pk and
cost, and a human-risk criterion that rewards having almost no people forward. They are strong *hypotheses* for a
hybrid design, not answers. The YAML is in `results/summary/optimizer_designs/` (loadable in the Force Builder).
Before relying on one: finish its MC, run `scripts/adaptive_red.py` against it, and check that it still wins with
side-split autonomy parameters.

### 4.4 Top designs: summary for the team

| Rank | Design | Why it ranks here | Mean | P(win) | Worst variant | Adaptive-Red worst | Main risk |
|---|---|---|---|---|---|---|---|
| 1 | `opt_production_03` (optimizer) | Highest validated mean, best EW-contested score of the optimized set, 3 casualties | 84.5* | 0.98* | 81.2 (EW)* | not yet run | Rests on notional autonomy performance; partial validation only |
| 2 | `opt_production_05` (optimizer) | P(win) 1.00 in partial validation, lowest casualties | 83.4* | 1.00* | 80.6 (EW)* | not yet run | As above |
| 3 | `baseline_balanced` | **Most robust fully-validated design**: tightest spread across variants (67.9–70.6), 3-run P10 68.4, best mission score (82.6) | 69.3 | 0.93 | 67.9 (cons. autonomy) | 53.9 (north) | Northern avenue; higher casualties (127/run) |
| 4 | `autonomy_max` | Best fully-validated mean and lowest casualties of the sample designs (60/run); smallest adaptive-Red drop | 70.0 | 0.78 | 59.1 (EW) | 63.3 | EW-contested and conservative-autonomy variants; hasty multi-axis Red |
| 5 | `legacy_heavy` | Wins often but costs people: human-risk score 13.8, 291 casualties/run | 60.5 | 0.76 | 57.6 (EW) | 42.8 (north) | Casualties; northern envelopment |
| – | `sensor_strike_mesh` | **Not robust**: collapses under EW (49.3) and a fast multi-axis Red (46.1); adaptive Red 42.5 | 62.5 | 0.60 | 49.3 (EW) | 42.5 | Needs time to set up; network-dependent |

\* partial validation (24–44 runs over all variants × COAs, fewer seeds); the other rows are 240-run production MC.

**Recommended narrative for Cycle 1 (team decision):** lead with a hybrid of `baseline_balanced`'s crewed,
EW-resilient core (robustness, mission score) and the optimizer's uncrewed depth layers (casualties, cost). Use
`legacy_heavy` and `sensor_strike_mesh` as contrasts that show why neither pure mass nor pure networking is robust.

## 5. Which assumptions matter most (sensitivity, `baseline_balanced`, standard COA)

OAT swing in mean total score when each parameter moves from the low to the high end of its bracket (3 seeds per
point; full table in `ASSUMPTIONS.md` and `results/sensitivity/`). Sobol total-order indices (ST) cover the top 6.

| Rank | Assumption | Parameter | Low → high score | Swing | Sobol ST |
|---|---|---|---|---|---|
| 1 | A-AUT-01 | `autonomy_pd_mult` (onboard autonomy detection) | 76.3 → 70.9 | −5.4 | 0.63 |
| 2 | A-RED-04 | `red_ad_mult` (Red AD/C-UAS effectiveness) | 75.4 → 70.8 | −4.6 | 0.26 |
| 3 | A-C2-06 | `c2_processing_s` (fusion/targeting cell time) | 72.3 → 68.6 | −3.7 | 0.30 |
| 4 | A-AUT-02 | `autonomy_pk_mult` (autonomous engagement effectiveness) | 67.7 → 71.1 | +3.4 | 0.45 |
| 5 | A-ATT-03 | `prepared_defense_mult` (dug-in protection) | 73.3 → 70.3 | −3.0 | 0.19 |
| 6 | A-ATT-06 | `unobserved_fire_mult` (fire on stale tracks) | 69.1 → 71.6 | +2.5 | 0.00 |
| 7 | A-DET-01 | `pd_mult` (global detection) | 73.8 → 76.2 | +2.3 | – |
| 8 | A-EW-06 | `emitter_detect_mult` | 73.9 → 71.6 | −2.3 | – |

**Important caveat for the thesis.** The autonomy multipliers (A-AUT-01/02/03) currently apply to *all* uncrewed
systems on *both* sides, including Red's ISR drones and loitering munitions. Better autonomous detection therefore
also helps Red find Blue. That is why A-AUT-01 has a negative sign, and the `conservative_autonomy` variant degrades
Red drones too. This is defensible ("the same technology maturity applies to both sides") but it must be stated.
Splitting these parameters into Blue and Red versions is the first recommended model change.

What this means for the design argument: the result is driven by **autonomy maturity, Red air defense, and C2
processing speed** much more than by raw lethality (`pk_mult`) or Red mass. These are exactly the assumptions the
thesis should defend with evidence, or hedge with design choices (redundant ISR, fast fusion, layered C-UAS).

## 6. Known limitations and blocked items

- **The scenario is notional.** The official Scenario Package was missing, so terrain, objectives, ROE, Red OOB and
  COAs are inferred from the Competitor Guide. Swap in `scenario/*.yaml` when the package is available; no code
  changes are needed.
- **Parameters are mostly notional.** 33 verified public sources exist. Cited values include HIMARS-class and
  155 mm ranges, several UAS/LM endurance and speed figures, and AH-64 crew. All Pk tables, costs and most
  performance values are notional with a rationale (see `ASSUMPTIONS.md` §7, which gives the notional fraction per
  platform). `docs/evidence/PARAMETER_EVIDENCE.md` was not finished.
- **Throughput:** aggregate MC runs at **68 runs/min** on this 8-core laptop (~7 s per 36 h run per core), below the
  brief's 100 runs/min target. The profile shows the C2 comms-graph rebuild is ~30% of run time; updating it every
  2–3 min of sim time instead of every tick is a low-risk fix that was deliberately not applied mid-production.
  Entity mode runs a 36 h scenario in ~12–30 s (budget 60 s).
- **Aggregate vs entity agreement:** directional agreement is tested for the ISR effect. The air agent observed far
  fewer Blue LM launches in entity mode (fewer current tracks under LOS sensing). This needs a QA look before
  entity-mode results are quoted.
- **Logistics:** the catalog only (trucks, resupply UGV, charging station; costs and crew are counted). Fuel/ammo
  consumption and resupply dynamics are `TODO(blocked)` (D-015).
- **Calibration flags:** Blue area fire kills little (notional Pk/lethal radius vs armor). Red fires on the port do
  not yet reduce port throughput. Bridges cannot be destroyed. The "uncrewed share of losses" sub-metric follows
  the guide's wording and rewards losing drones instead of people (by design, but explain it).
- **Usage limits:** the build was paused twice by API usage limits (02:40–03:20, 04:45–08:20). That forced scope
  cuts (D-013): minimal space and maritime layers, no logistics dynamics, a lighter QA pass, and no dedicated
  qa-verify or docs-evidence agent runs after 03:00 (the Orchestrator wrote the QA/golden tests and assembled the
  docs).

## 7. Recommended next steps (in order)

1. **Get the Scenario Package** and transcribe it into `scenario/` (objectives, ROE, Red OOB/Threat Matrix, maps).
   Re-run `scripts/overnight_production.sh`.
2. **Split the autonomy assumptions by side** (A-AUT-01..03 → Blue/Red) and re-run sensitivity. This is the
   largest single driver.
3. **Harden the northern avenue** in `baseline_balanced` (obstacle belt + ISR + LM coverage on Route 2 / Hogberg).
   That is where adaptive Red hurts most. Test with `scripts/adaptive_red.py`.
4. **Hybridise:** take `autonomy_max`'s uncrewed layers (low casualties, best mean) and give them
   `baseline_balanced`'s EW resilience (crewed core, PLEO SATCOM, autonomous-within-ROE fallback) to target both a
   high mean and a high worst case. Use the optimizer seeded with both.
5. **Cite more parameters.** Prioritise the top-sensitivity assumptions, Red AD/C-UAS effectiveness and C2
   processing times. Use only sources you have retrieved (`data/sources.yaml` `verified: true`).
6. Apply the comms-graph cadence speed-up; QA aggregate vs entity LM behaviour; add logistics dynamics if time
   allows.
7. For Cycle 1, use: the variant table (robustness), the 3-run-average P10 (judging-protocol risk), the adaptive
   Red table (resilience), the decision-support matrix export (`/api/designs/<id>/decision-matrix.csv`), and the
   tornado figure (`results/figures/`).

## 8. Draft AI-use disclosure (for the submission; edit to reflect what the team actually did)

> *Use of generative AI.* The team used Anthropic's Claude (via the Claude Code agentic coding tool) to help build
> the open-source simulation tool we used for analysis. Claude wrote most of the code for the simulation engine,
> analytics and web interface from a specification the team wrote, and ran it in an automated overnight build with
> several AI agents working on separate modules. It also proposed placeholder (notional) parameter values and
> searched for public sources. Every source cited from the tool's registry was retrieved and checked, and
> unverifiable values are explicitly labelled notional in our assumptions register. The team set the scenario
> interpretation, force-design concepts, evaluation criteria and all conclusions. The team reviewed, tested and can
> explain every model used in this submission. AI-generated text was not used for the thesis or CONOPS narrative
> without team rewriting and verification.

(The last two sentences are commitments the team must make true before submitting.)
