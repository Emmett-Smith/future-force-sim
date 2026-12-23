# Progress

**Current phase:** Wave 3 (docs/NEXT_STEPS.md) — P0 Scenario Package ingestion, started 2026-12-20 13:25
**Last updated:** 2026-12-20 14:45

## Wave 4 status — 2026-12-22 20:20
- DONE: A (Pages viewer), B1..B10, calibration and realism excursions with results (D-048..D-050, VALIDATION.md §6.1),
  click-through help tooltips; browser suites pass (main, views, basemap, viewer).
- OPEN: see the end of docs/NEXT_STEPS.md (long-range jammer; fog of war). Red EW fix and 360-run re-run done (D-051).

## Wave 4 queue (see docs/NEXT_STEPS.md "Wave 4") — 2026-12-20 22:20
- DONE: D-043 translation split, D-044 recalibration (break-points 0.7, Red approach/assault speeds quartered, Blue LM
  armour Pk halved), D-045 speed score mean-ramp, D-046 official layouts canonical (data/designs/oland_official/).
- NEXT: production_official_v4 (recalibrated) -> MORNING_REPORT; real basemap (frontend); A GitHub Pages viewer
  (workflow on a branch, NOT pushed to master until Emmett OKs a public site); B1..B10.

## Wave 3 status — updated 2026-12-20 21:55
- DONE + pushed (origin/master 964669a): official scenario ingestion and tooling, eval-framework scoring,
  fieldability rule, frontend workstation (tour, results summary, compare, globe/profile/Space-EW, run picker,
  Save/Save As, Playwright on 8010/5180), DS/GS (D-037), repositioned designs (D-036), translation_loss variant
  (D-038), realism P1 items 3/5/9 (D-039..D-041), s2s from H-hour (D-042), VALIDATION.md, anticipated-questions
  generator (exports/<design>/anticipated_questions.md), MORNING_REPORT W3.0 final numbers (production_official_v3).
- Final official ranking (v3): opt_official_01 87.3 (P(win) .74, not robust) > hybrid_resilient_official 71.6
  (.84, robust; recommended) > baseline_balanced_official 70.1 > ... legacy_heavy 65.9 (.86).
- NEXT (not started): split translation_loss into autonomy-loss vs doctrine-off variants; VALIDATION §6
  recalibration variants (opposed-advance speed cap, earlier Red break-points, Blue LM Pk vs armour, Red EW
  excursion); remaining P1 realism (fog of war/COP, decoys, civilians/infrastructure damage, layered AD
  saturation, EW link budget); P2 fresh-clone `make dev` check; notional production re-run (stale since D-037).
- Ports 8000/5173 = Emmett's frozen demo worktree (/Users/owner/Downloads/future-force-sim-demo). Don't touch.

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
