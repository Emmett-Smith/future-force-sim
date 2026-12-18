# Progress

**Current phase:** 8 (morning report) — production runs complete
**Last updated:** 2026-12-18 17:00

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

## In progress
- Final slow-test run (golden directional + integration), serial (D-018); log `results/slow_tests.log`.

## Blocked / de-scoped (usage limits, D-013)
- 02:40–03:20 and 04:45–08:20 usage-limit pauses.
- TODO(blocked): full logistics consumption/resupply system (catalog only, D-015).
- PARAMETER_EVIDENCE.md digest not finished (sources registry with 33 verified sources is done).

## Next (for the team — see MORNING_REPORT §7)
- Scenario Package → `scenario/`; split autonomy assumptions by side; harden northern avenue; hybrid design;
  finish optimizer-design validation + adaptive Red on them; comms-graph cadence speed-up; logistics dynamics.
