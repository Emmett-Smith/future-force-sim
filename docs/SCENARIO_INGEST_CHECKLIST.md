# Scenario Package ingest checklist

How the official Vanderbilt package became `scenario/oland_official.yaml` (done 20 Dec 2026), and how
to redo it if Vanderbilt issues a revised package. Tool: `scripts/ingest_scenario.py`. Rule for every
value: `source: SRC_FF_SCENARIO_PACKAGE, note: "p.N"` when the package states it, otherwise
`assumption: true` with a one-line rationale (it then appears in ASSUMPTIONS.md §10 automatically).

## 0. Get the files
- [ ] PDFs into `scenario/official/` (package, CONOPS shell, decision-support template, evaluation framework, competitor guide).
- [ ] Text transcripts: `python scripts/ingest_scenario.py extract scenario/official/*.pdf`
- [ ] Map pages to PNG: `python scripts/ingest_scenario.py render --pdf scenario/official/Future_Force_Challenge_Scenario_Package.pdf --pages 8-22`
- [ ] Add/refresh the source entry in `data/sources.yaml` (id, URL, accessed date, what pages say what).

## 1. Mission, intent, ROE (package pp.3-7)
- [ ] Mission statement, start date → `start_time`, `description` (p.6).
- [ ] Key terrain → `objectives` (Camp/Port K2, Airport K1, p.6). Weights are ours: tag `objective_weights` as an assumption.
- [ ] End state and key tasks → check the scoring profile still matches (`scoring_profile`, Eval Framework pp.3-4).
- [ ] ROE (pp.5-6) → `roe` + notes. Anything stricter or looser we add (autonomy ceilings, no-strike sites) is an assumption.

## 2. Georeference the map (p.10 SITTEMP)
- [ ] Pick pixel origin and scale. There is no scale bar, so fix the scale from two identifiable features (we used 86 m per 150-dpi pixel; x = (px − 380) × 86, y = (822 − py) × 86).
- [ ] Overlay a km grid to read coordinates: `python scripts/ingest_scenario.py grid --page scenario/official/maps/p-10.png --x0 380 --y0 822 --mpp 86`
- [ ] Or use the app: **Georeference** tab → upload the PNG → click 3+ matching points → save overlay (checks the trace against the sim map).
- [ ] Set `extent`, `georef` (display/daylight anchor), and the Red attack axis: `red_advance_bearing_deg` (180 = southward) and `red_start_line` (= −y of the FLET).

## 3. Terrain and control measures
- [ ] Trace coast (south → north, sea to the west), rivers, lakes, towns, forests → `terrain.features`.
- [ ] Roads, bridges, Red avenues (`routes`, north → south). Keep the route/sector/position ids the designs use (AA_NORTH/CENTRAL/SOUTH, BP_*, OP_*, …) and say in the name what each is on the official map.
- [ ] FLET → `PL_ALPHA` (sourced). Other phase lines and Blue positions are our planning choices (assumptions).

## 4. Red force (pp.9-27)
- [ ] Threat matrix → platforms in `data/platforms/red_official.yaml` (cite stated speeds/ranges/crews per field; Pk, signature, cost stay notional).
- [ ] Task organisation (p.9) and each effort's composition (pp.11-22) → `scenario/red_oob_official.yaml`; check the totals add up (header comment).
- [ ] Main/supporting efforts and reserve → `scenario/red_coas_official.yaml`, standard COA with `assignments` (explicit task org) and `commit_reserve_on: follow_and_assume`.
- [ ] Excursion COAs (not in the package) tagged as assumptions.

## 5. Verify
- [ ] `python scripts/ingest_scenario.py check oland_official` → OK (schema, provenance coverage, ids, extent, weights).
- [ ] `make assumptions` → ASSUMPTIONS.md §10 lists every assumption entry.
- [ ] `pytest tests/scenario` (includes a smoke run).
- [ ] Load it in the app (`FF_SCENARIO=official make dev`) and eyeball units, routes and phase lines on the map.

## 6. Run
- [ ] One flag: `FF_SCENARIO=official` (or `notional`) for every CLI and the API. Production: `bash scripts/production_official.sh`.
