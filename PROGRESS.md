# Progress

**Current phase:** 7 (overnight production runs) — started 09:00
**Last updated:** 2026-12-18 09:05

## Done
- Phases 1–6: contracts/schemas/scenario; deterministic engine (aggregate + entity); terrain/LOS/pathing/daylight;
  Red doctrine + 8 COAs + adaptive search; land, air, maritime, space, cyber/EW, C2/autonomy domains; Cycle 2 scoring;
  resumable parallel MC; sensitivity (OAT + Sobol); optimizer (NSGA-II); exports/figures; FastAPI + WS;
  React workstation with Quick Start (Playwright smoke test passes); QA/provenance/golden tests; ASSUMPTIONS.md
  generated; MODEL_REFERENCE.md assembled.
- 4 sample designs build strictly and run; 261+ tests green (commit 663b90d).

## In progress
- `scripts/overnight_production.sh` (detached; log `results/production.log`): production MC (4 designs × 5 variants ×
  8 COAs × 6 seeds + resilience/scalability), sensitivity, adaptive Red, optimizer, MC on optimizer designs, exports.

## Blocked / de-scoped (usage limits, D-013)
- 02:40–03:20 and 04:45–08:20 usage-limit pauses.
- TODO(blocked): full logistics consumption/resupply system (catalog only, D-015).
- PARAMETER_EVIDENCE.md digest not finished (sources registry with 33 verified sources is done).

## Next
- Morning report (`docs/MORNING_REPORT.md`) from production results; final test run; commit.
