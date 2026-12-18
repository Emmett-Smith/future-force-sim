# Future Force Simulator

Model-ensemble simulator for *Future Force: The Autonomous Warfare Challenge* (Vanderbilt Institute of
National Security) — notional defense of Camp Oland, the Port of Oland and critical infrastructure
against the Torrike 1133 Mechanized Infantry Battalion (+ enablers), 18 Nov 2026.

Unclassified, public-data, **representative-abstraction** model: probability-of-detection /
probability-of-kill tables, stochastic Lanchester attrition, effect modifiers. Every parameter is
either cited to a verified public source (`data/sources.yaml`) or flagged notional with a rationale
(`ASSUMPTIONS.md`). The official Scenario Package was not available; the scenario is a synthetic
Baltic-littoral analogue in `scenario/oland_notional.yaml` (swap in real data there, no code changes).

## Quick start
```bash
make setup          # Python venv (uv, 3.12) + npm install
make dev            # API on :8000 + web UI on :5173  → open http://127.0.0.1:5173
```
In the UI press **Quick Start**: loads the Oland scenario → sample design `baseline_balanced` → runs a
100-run Monte Carlo (5 model variants × standard Red COA) → shows the Cycle 2 score breakdown.

## Command line
| Command | What it does |
|---|---|
| `make test` | full test suite (unit, invariants, provenance, determinism, golden directional; `make test-fast` skips slow) |
| `make mc` | Monte Carlo: designs × 5 variants × 8 Red COAs, parallel, resumable (Parquet + DuckDB in `results/mc/`) |
| `make sensitivity` | OAT tornado over every assumption + Sobol on the top-k (`results/sensitivity/`) |
| `make optimize` | robust force-design optimizer (NSGA-II, Pareto: score vs cost vs human risk) |
| `make assumptions` | regenerate `ASSUMPTIONS.md` (incl. sensitivity column) |
| `make model-reference` | assemble `docs/MODEL_REFERENCE.md` from `docs/model_notes/` |
| `python scripts/adaptive_red.py` | worst-case adaptive Red COA per design |
| `python -m sim.analytics.export all` | figures (300 dpi PNG/SVG), CSV tables, evidence markdown per design |

## Layout
```
scenario/   notional Oland scenario, Red OOB, 8 Red COAs          data/   platform catalogs, sources, designs
sim/core/   engine, terrain/LOS/pathing, sensing, engagement      sim/fidelity/  aggregate/entity resolvers, variants
sim/domains/{land,air,maritime,space,cyber_ew}   sim/c2/  comms, authority/ROE, decision points
sim/red/    Red doctrine, COA execution, adaptive search          sim/analytics/ scoring, MC, sensitivity, optimizer
sim/api/    FastAPI + WebSockets                                  web/    React + Blueprint + MapLibre + deck.gl
docs/       PLAN, MODEL_REFERENCE, MORNING_REPORT, evidence/      tests/  per-area + qa + golden
```
Key documents: `docs/PLAN.md` (architecture), `docs/MODEL_REFERENCE.md` (every equation in plain
language), `ASSUMPTIONS.md`, `DECISIONS.md`, `docs/MORNING_REPORT.md` (status + results).
