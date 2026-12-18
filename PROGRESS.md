# Progress

**Current phase:** 2 (walking skeleton) with early Phase 3 agents started
**Last updated:** 2026-12-18 02:20

## Done
- Phase 1: PROMPT + Competitor Guide read; scenario package absent → notional scenario (D-002).
- Python env (uv, 3.12) with full scientific/API stack.
- Contracts: `sim/core/contracts.py`, `sim/core/schemas.py`, `sim/api/schema.py`.
- Scenario: `scenario/oland_notional.yaml`, `red_oob_notional.yaml`, `red_coas_notional.yaml` (8 COAs); `sim/fidelity/variants.yaml` (5 variants).
- `docs/PLAN.md` (architecture, ownership, canonical ids, internal interfaces), `DECISIONS.md`, 13 agent definitions in `.claude/agents/`.

## In progress (agents running in parallel)
- sim-core (engine): world, engine loop, RNG, events, builder, generic sensing/engagement/damage/movement, objectives, metrics, fidelity resolvers.
- sim-core (terrain/API): procedural terrain, LOS, A* pathing, spatial index, environment/daylight, design tools, FastAPI + WS.
- frontend: React/Blueprint/MapLibre/deck.gl workstation, all panels, Quick Start, Playwright.
- docs-evidence: verified public sources registry + parameter evidence digest.
- red-ai: Red catalog, doctrine/COA execution, adaptive search, optional LLM planner (off).
- analytics: Cycle 2 scoring, resumable parallel MC, stats, job API, sensitivity, optimizer, exports.
- c2-autonomy: comms graph, fusion, authority/ROE, lost-link, orders, decision points, decision matrix, 4 sample designs.
- cyber-ew: jamming/GNSS zones, modifiers, cyber on C2 nodes.
- space-domain: ISR passes, PNT degradation, SATCOM availability.

## Blocked
- (none)

## Next
- When engine lands: land-domain, air-domain, maritime-domain, qa-verify wave; integrate + commit each agent's output after review.
