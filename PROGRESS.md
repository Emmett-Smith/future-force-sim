# Progress

**Current phase:** Wave 2 (post-DoD model-integrity pass + production re-run) — started 17:18
**Last updated:** 2026-12-18 17:58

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

## In progress (wave 2, D-019)
- sim-core: split autonomy multipliers by side (A-AUT-01/02 Blue; new A-AUT-04/05 Red); implement uncrewed
  reliability (A-AUT-03 was dead code); minimal logistics dynamics (ammo/fuel resupply; A-LOG-01 was dead code).
- c2-autonomy: comms-graph update cadence (perf target ≥100 runs/min) + `scripts/bench_aggregate.py`.
- qa-verify: aggregate-vs-entity loitering-munition launch discrepancy; citation spot-check.
- docs-evidence: `docs/evidence/PARAMETER_EVIDENCE.md`.
- Next: integrate + commit; hybrid design (`hybrid_resilient`); production re-run v2 (MC, sensitivity, adaptive Red
  incl. optimizer designs, optimizer seeded with hybrid); regenerate ASSUMPTIONS/figures; update MORNING_REPORT.

## Blocked / de-scoped (usage limits, D-013)
- 02:40–03:20 and 04:45–08:20 usage-limit pauses.
- ~~Logistics consumption/resupply~~ — done in wave 2 (D-024).
- ~~PARAMETER_EVIDENCE.md digest~~ — written in wave 2 (18 cited fields; 98.8% of numeric catalog fields notional).

## Next (for the team — see MORNING_REPORT §7)
- Scenario Package → `scenario/`; split autonomy assumptions by side; harden northern avenue; hybrid design;
  finish optimizer-design validation + adaptive Red on them; comms-graph cadence speed-up; logistics dynamics.
