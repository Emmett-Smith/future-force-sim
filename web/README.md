# Future Force Simulator — web UI

Dark analyst workstation (React 18 + TypeScript + Vite, Blueprint 5 dark, MapLibre + deck.gl, milsymbol,
Recharts, Zustand). It talks only to the FastAPI backend (contract: `sim/api/schema.py`, mirrored in
`src/api/types.ts`). There is no mock data: when the API is down the UI shows "Backend offline — run `make api`".

## Run
```bash
make dev                 # from repo root: uvicorn :8000 + vite :5173 (proxy /api and /ws -> :8000)
# or separately
make api                 # backend
cd web && npm run dev    # http://127.0.0.1:5173
```
Scripts: `npm run build` (tsc -b + vite build), `npm run typecheck`, `npm run lint`, `npm run test:unit`
(vitest: geo formula, time format, SIDC, markdown, replay interpolation), `npm run test:e2e` (Playwright
Quick Start smoke test; starts/reuses both servers; run `npx playwright install chromium` once; ~6 min because
it runs a real 100-run Monte Carlo).

## Layout
Navbar (scenario, replay status, running jobs, **Quick Start**, backend status) · left: Force Builder / Red COA &
Run · centre: map + timeline + Event Log / AAR · right: Monte Carlo / Sensitivity / Optimizer / Decisions / Export.
All panels resize; the sizes persist in localStorage.

**Quick Start** (shown on first visit, also in the navbar): 2 clicks. It loads the scenario, loads
`baseline_balanced` (or the first design), runs `n_runs = round(100 / #variants)` aggregate runs against the standard
COA across all variants (`include_resilience: false`, so ~100 runs in total), then opens the results.

## Code map
- `src/api/` typed fetch client, WebSocket helper with reconnect, contract types
- `src/store/` Zustand slices: scenario, catalog, designs/builder, run/replay (WS frame buffering, polling
  fallback), jobs (WS `/ws/jobs/{id}` with polling fallback), ui (tabs, layers, Quick Start)
- `src/lib/geo.ts` metre to lon/lat conversion. This MUST match the formula in the `sim/api/schema.py` docstring.
- `src/lib/sidc.ts` maps platforms to MIL-STD-2525C SIDCs (side/domain/category/mobility/crewed). Uncrewed systems
  get a "U" badge in `symbols.ts`, which also caches the icon atlas per SIDC.
- `src/components/map/` MapLibre blank style with the terrain PNG as an image source, plus deck.gl layers:
  sectors, phase lines, objectives coloured by controller, dashed Red avenues (main axis of the selected COA is
  highlighted), positions, units, trails, fading engagement lines, sensor footprints, effect zones, and comms links
  coloured by quality
- Charts use the dark steps of a CVD-validated categorical palette (`src/lib/colors.ts`). Magnitudes use a
  single-hue blue ramp. Status colours are used only for link quality.
