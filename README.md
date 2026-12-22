# Future Force Simulator

Model-ensemble simulator for *Future Force: The Autonomous Warfare Challenge* (Vanderbilt Institute of
National Security) — notional defense of Camp Oland, the Port of Oland and critical infrastructure
against the Torrike 1133 Mechanized Infantry Battalion (+ enablers), 18 Nov 2026.

Unclassified, public-data, **representative-abstraction** model: probability-of-detection /
probability-of-kill tables, stochastic Lanchester attrition, effect modifiers. Every parameter is
either cited to a verified public source (`data/sources.yaml`) or flagged notional with a rationale
(`ASSUMPTIONS.md`). Two scenarios: the official Vanderbilt Scenario Package, ingested as
`scenario/oland_official.yaml` (Red attacks south from the FLET; see docs/SCENARIO_INGEST_CHECKLIST.md),
and the original synthetic Baltic-littoral analogue `scenario/oland_notional.yaml`. Select with
`FF_SCENARIO=official|notional` (default notional).

## Read-only viewer (no install)
**https://emmett-smith.github.io/future-force-sim/** shows the saved official-scenario results (production
Monte Carlo study, compare, sensitivity, optimizer front, worst-case Red, translation loss, decision matrices,
exports), the map and 3D globe, and a few precomputed battle replays. Running, saving and uploads are disabled
there. It is rebuilt on every push to master by `.github/workflows/pages.yml` (`scripts/build_viewer.sh` =
`scripts/export_static.py` + `VITE_VIEWER=1` Vite build) from the committed snapshot in
`results/summary/viewer_snapshot` (refresh it after a new study with `python scripts/export_static.py --refresh-snapshot`).
Team submission drafts (thesis and abstract drafts, CONOPS decks, DSM workbooks, anticipated questions under
`exports/<design>/`) are neither committed nor published; generate them locally with `scripts/export_submission.py`
and `scripts/draft_thesis.py`.

## Run it on your own computer (no Node)
```bash
curl -fsSL https://emmett-smith.github.io/future-force-sim/install.sh | bash   # or, by hand:
git clone https://github.com/Emmett-Smith/future-force-sim.git && cd future-force-sim
./scripts/install.sh   # .venv + dependencies + ~/.local/bin/ffsim (never overwrites; prints PATH hint)
ffsim                  # API + prebuilt UI on one port (first free from 8765), opens the browser; Ctrl-C stops
ffsim doctor           # checks and fixes  ·  ffsim update: git pull + reinstall
```
Defaults to the official scenario (`--scenario notional` to switch). Windows: WSL2 recommended, or
`scripts\install.ps1`. Full guide: [`docs/INSTALL.md`](docs/INSTALL.md).

## Quick start (development)
```bash
make setup          # Python venv (uv, 3.12) + npm install
make dev            # API on :8000 + web UI on :5173  → open http://127.0.0.1:5173
```
In the UI press **Quick Start**: loads the Oland scenario → sample design `baseline_balanced` → runs a
100-run Monte Carlo (5 model variants × standard Red COA) → shows the Cycle 2 score breakdown.

## Scenarios
Set `FF_SCENARIO` to choose which scenario the app and every CLI tool use:

```bash
FF_SCENARIO=official make dev   # official Vanderbilt Scenario Package (scenario/oland_official.yaml): use for the submission
make dev                        # default = notional (scenario/oland_notional.yaml), the earlier synthetic map
```

Both maps share the same position, sector and route ids, so every design runs on both (DECISIONS.md
D-029..D-035). How the official package was ingested, and how to redo it for a revised package:
[`docs/SCENARIO_INGEST_CHECKLIST.md`](docs/SCENARIO_INGEST_CHECKLIST.md). To build and test your own
design, see [`docs/TEAM_GUIDE.md`](docs/TEAM_GUIDE.md) and the commented template
`data/designs/_TEMPLATE.yaml`.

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
