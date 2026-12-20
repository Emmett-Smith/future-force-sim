# Progress

**Current phase:** Wave 3 (docs/NEXT_STEPS.md) — P0 Scenario Package ingestion, started 2026-12-20 13:25
**Last updated:** 2026-12-20 14:45

## Wave 3 status (resume here)
- DONE (uncommitted->WIP commit): official package rendered (scenario/official/maps/p-NN.png); sources
  SRC_FF_SCENARIO_PACKAGE + SRC_FF_EVAL_FRAMEWORK; engine generalised to any Red attack bearing
  (ScenarioSpec.red_advance_bearing_deg/red_start_line/penetration_roles; notional path byte-identical);
  COA `assignments` (explicit task org) + reserve rule `follow_and_assume`; scenario/oland_official.yaml,
  red_oob_official.yaml, red_coas_official.yaml (8 COAs); data/platforms/red_official.yaml (20 platforms
  from threat matrix); FF_SCENARIO=official one-flag switch (sim/core/scenario_select.py);
  scoring profile eval_framework_2026 (sim/analytics/scoring.yaml, rescore.py); data/fielding.yaml +
  validator error for beyond_5yr platforms; Georeference UI panel + /api/georef.
- Official smoke run works (baseline_balanced, ~5 s/run aggregate). Sweep of 5 designs x 8 COAs running.
- NEXT: full fast test suite; DECISIONS D-029..D-034; ASSUMPTIONS official section; scripts/ingest_scenario.py +
  docs/SCENARIO_INGEST_CHECKLIST.md + provenance-coverage test; production on official
  (FF_SCENARIO=official, study production_official); MORNING_REPORT before/after; then P1.

## Done
- Phases 1–6: contracts/schemas/scenario; deterministic engine (aggregate + entity); terrain/LOS/pathing/daylight;
  Red doctrine + 8 COAs + adaptive search; land, air, maritime, space, cyber/EW, C2/autonomy domains; Cycle 2 scoring;
  resumable parallel MC; sensitivity (OAT + Sobol); optimizer (NSGA-II); exports/figures; FastAPI + WS;
  React workstation with Quick Start (Playwright smoke test passes); QA/provenance/golden tests; ASSUMPTIONS.md
  generated; MODEL_REFERENCE.md assembled.
- 4 sample designs build strictly and run; 261+ tests green (commit 663b90d).

- Production (09:00–10:40, `results/production.log`): MC 1,056 runs (68 runs/min), OAT+Sobol sensitivity
  (55 assumptions), adaptive worst-case Red for 4 designs, NSGA-II optimizer (115 designs), partial validation of
  top-5 optimizer designs (D-017), figures/tables/evidence exports. Summaries in `results/summary/`.
- `docs/MORNING_REPORT.md` written.

- Definition of Done verified 17:20: 253 fast + 8 slow tests pass, Playwright Quick Start passes, tsc/ruff clean (commit 38e878a).

## Wave 2 done (commits 38ac21b, 57a3722)
- Autonomy split by side (D-022); uncrewed reliability (D-023); logistics resupply/fuel (D-024); comms cadence
  (D-025, ~89 runs/min est.); tick-independent track quality fixes entity-mode LM gap (D-026); evidence digest +
  new citations + provenance fixes (D-020); hybrid_resilient design (D-021, D-027); validator/design-lookup fixes.
- Tests: 279 fast + 11 slow pass; Playwright passed before wave 2 (re-run after production).

## In progress
- `scripts/production_v2.sh` started 18:31 (log `results/production_v2.log`): MC 5 designs × 5 variants × 8 COAs ×
  6 seeds, sensitivity (baseline OAT+Sobol, hybrid OAT), adaptive Red (incl. opt_production_03/05), optimizer v2,
  MC on v2 top designs, exports.
- sim-core (worktree): output-identical sensing speed-up toward ≥100 runs/min; merge after production.
- Next: `make summary`; MORNING_REPORT v2; regenerate ASSUMPTIONS (sensitivity column); Playwright re-run; commit.

## Blocked / de-scoped (usage limits, D-013)
- 02:40–03:20 and 04:45–08:20 usage-limit pauses.
- ~~Logistics consumption/resupply~~ — done in wave 2 (D-024).
- ~~PARAMETER_EVIDENCE.md digest~~ — written in wave 2 (18 cited fields; 98.8% of numeric catalog fields notional).

## Next (for the team — see MORNING_REPORT §7)
- Scenario Package → `scenario/`; split autonomy assumptions by side; harden northern avenue; hybrid design;
  finish optimizer-design validation + adaptive Red on them; comms-graph cadence speed-up; logistics dynamics.
