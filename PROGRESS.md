# Progress

**Current phase:** 3 (domains) — walking skeleton complete (commit bb50dc4)
**Last updated:** 2026-12-18 04:05

## Done
- Phase 1: contracts, schemas, notional scenario, Red OOB/COAs, variants, plan, agent definitions.
- Phase 2 (walking skeleton): deterministic engine (both fidelities), terrain/LOS/pathing/environment,
  FastAPI + WS replay, Red COA execution + adaptive search, Cycle 2 scoring, resumable parallel MC
  (~329 runs/min aggregate), sensitivity/optimizer/export modules, cyber/EW domain, 33 verified sources.
- Timings: aggregate 36 h run ~1.4 s; entity ~12.5 s (budget 60 s).
- 205 tests green at bb50dc4.

## In progress
- c2-autonomy (comms graph, fusion, authority/ROE, decision points, sample designs)
- land-domain (catalog, DEFEND/fires/obstacles/UGV), air-domain (catalog, sorties, LM, AD/C-UAS),
  maritime-domain (minimal: patrol, Red littoral, mines, port throughput), space-domain (minimal: ISR passes, SATCOM, alt-PNT flag)
- frontend (map/replay/Quick Start/MC dashboard/builder/panels)

## Blocked / issues
- 02:40–03:20 usage-limit pause (D-013).
- Sample designs need land/air/maritime/space catalog ids (in progress) for strict builds.

## Next
- Integrate domain wave → qa-verify (golden directional tests, determinism, provenance) → docs-evidence
  (ASSUMPTIONS.md, MODEL_REFERENCE.md) → production MC/sensitivity/optimizer runs → morning report.
