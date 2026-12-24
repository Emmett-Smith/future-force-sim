# NEXT STEPS: Wave 3 Build Brief

For Claude Code. Read `PROMPT.md` §1 (hard constraints) first; they still apply in full: public data only, no AFSIM recreation, representative abstraction, sourced or notional parameters, no fabricated citations. Then read `PROGRESS.md`, `DECISIONS.md`, `docs/MORNING_REPORT.md`, and `docs/COMPETITION_SUMMARY.md`.

Work autonomously, commit after each item, run tests before every commit, and update `PROGRESS.md`. Do items in priority order (P0 first).

---

## P0: Finish Wave 2

1. Finish production v2, including `hybrid_resilient`. Update `MORNING_REPORT.md` with v2 results and a v1-vs-v2 comparison (what changed and why).
2. Full test suite green.

## P0: Scenario Package ingestion

The official package will be dropped into `scenario/official/` (PDFs, maps, images).

1. Write `scripts/ingest_scenario.py` plus a human checklist (`docs/SCENARIO_INGEST_CHECKLIST.md`) that walks the team through converting the package into `scenario/oland_official.yaml`: mission and key tasks, ROE, Red OOB, main and supporting efforts, threat matrix, key terrain, phase lines, map georeference.
2. Map georeferencing tool: a team member uploads a scenario map image in the UI, clicks 3+ control points, and the app warps it into a map overlay layer.
3. Every scenario value carries a `source: scenario_package p.N` tag. Anything inferred is `assumption: true` and goes into `ASSUMPTIONS.md`.
4. A one-flag switch between notional and official scenarios. Re-run production on the official one when present.

## P1: Map scale and multi-view workspace

The current map is too tight. A battalion-level defense is tactical, but air, EW, and space effects play out at theater scale.

1. **Nested map extents:** a tactical view (~30–80 km around Camp Oland), an operational view (~300 km: Arnland border, approach corridors, sea approaches, airfields), and a theater view (~1,500 km, northern Europe region, for long-range air and space context). Zoom-dependent layer visibility.
2. **2D top-down view stays primary:** MapLibre + deck.gl + MIL-STD-2525 symbols. Add range rings, phase lines, kill boxes, and named areas of interest.
3. **3D globe view as a dockable side panel**, using **CesiumJS** (Apache 2.0) with its open terrain and imagery, or a free imagery provider:
   - Satellites propagated with **satellite.js** (SGP4). Use notional constellations defined in YAML (orbit elements, sensor half-angle, revisit). Optionally load public CelesTrak TLEs for realism, labeled as such.
   - Ground tracks, sensor footprints sweeping the AO, ISR access windows shaded on the timeline.
   - Air tracks drawn in 3D with altitude.
   - EW and jamming volumes as translucent domes or cones, GNSS-denial areas as shaded regions, SATCOM links as lines to satellites (colored by availability).
   - Clock synced to the 2D map and the replay timeline.
4. **Side-profile view (altitude vs. range):** for a selected line, show terrain profile, radar horizon, UAS altitudes, and line-of-sight masking. Very useful for explaining air-defense and sensor coverage to judges.
5. **Space & EW panel:** satellite access windows (Gantt), PNT accuracy over time, SATCOM availability, jamming on/off timeline.
6. **Layout presets** (Blueprint mosaic): "Planner" (map + builder), "Analyst" (MC + sensitivity), "Space/EW" (globe + timelines), "Briefing" (clean full-screen map for screenshots).

Design all of this from first principles. Do not imitate AFSIM's UI, file formats, or naming.

## P1: Realism upgrades (still representative abstraction)

1. **Environment for Nov 18, Baltic latitude:** daylight of roughly 7–8 hours, computed per date and lat/long. A weather timeline with low cloud, rain/fog, and wind, applying modifiers to EO/IR sensors, UAS sortie availability, and air ops. Sea state for the maritime domain. Trafficability (wet ground, mud) for off-road mobility.
2. **Fog of war:** separate truth from each side's *perceived* picture (tracks with uncertainty, ID confidence, latency, false tracks). Blue and Red decide only on perceived pictures. The UI toggles truth vs. Blue COP vs. Red COP.
3. **Human-in-the-loop timing:** decision latency per authority level, operator workload limits (how many uncrewed systems one operator can supervise), and engagement-approval delays. This feeds the speed and human-risk scores.
4. **Deception and decoys:** both sides. Decoys consume enemy fires and sensor attention.
5. **Suppression and morale:** units under fire lose effectiveness temporarily. Red culmination comes from losses, suppression, and logistics, not only destruction.
6. **Civilians, ROE, and infrastructure:** civilian areas and protected sites from the scenario, ROE constraints on engagements near them, and damage to critical infrastructure counted against mission accomplishment.
7. **Layered air and counter-UAS defense:** abstract layers (detect, track, defeat) with saturation. Too many simultaneous threats lowers each layer's effectiveness.
8. **EW refinement:** simple link-budget-style degradation by distance, terrain masking, and emitter power class. Emitting makes you detectable (emission-control tradeoff).
9. **Red adaptation within the run:** Red re-plans when its main effort stalls (shifts the axis, commits its reserve, escalates EW).
10. **Validation pass:** compare outcome ranges against public wargame literature (RAND, CSIS, open reports) and document the comparison in `docs/VALIDATION.md`. Face-validity review checklist for the team.

## P1: Judge-translation robustness

The judges may approximate our capabilities with generic parameters (FAQ).

1. A **capability-effects layer:** every platform maps to generic effect categories (sense, strike, protect, sustain, connect, decoy) with representative strengths.
2. A **"translation loss" variant:** rerun designs with notional capabilities downgraded to generic equivalents, plus 3-run-average sampling. Report how much each design depends on things the judges might not model.
3. Prefer and flag designs whose score holds up under translation loss.

## P1: Team customization (no coding required)

1. **Design files:** `data/designs/*.yaml` with a documented, commented template (`data/designs/_TEMPLATE.yaml`): units, quantities, autonomy levels, command relationships, positions or areas, phases, and decision points.
2. **In-app Force Builder:** create, edit, duplicate, import, and export designs (YAML upload/download button). Validation errors are shown in plain English.
3. **Map planning tools:** draw positions, battle positions, engagement areas, obstacles, phase lines, and routes directly on the map. Saved into the design file.
4. **Phase and timeline editor:** "Phase 1 (H to H+6): screen with UAS; Phase 2: ..." and when each unit acts.
5. **Decision point editor:** trigger, authority, options, default branch. Exports directly to the CONOPS decision matrix.
6. **Wargame notes:** a notes panel tied to each design and run ("Red came north; reserve was late"). Saved to `data/notes/`, included in exports.
7. **Custom Red COAs:** the same YAML pattern in `scenario/red_coas/`, so the team can test "what if Red does X."
8. **Compare view:** pick 2–4 designs and see side-by-side scores and differences.
9. Write `docs/TEAM_GUIDE.md`: a 1-page "how to make and test your own design" guide with screenshots.

## P2: Writeup support (from sim to submission)

The submission is documents, not a sim upload, so make the path from sim to paper easy.

1. **CONOPS exports:** clean, high-resolution map images per phase (positions, arrows, phase lines), a force composition table (quantities, roles, crewed/uncrewed, cost), a command-relationship diagram, and a decision matrix table, formatted to drop into the Vanderbilt CONOPS shell. The team pastes them into the required shell; don't generate a replacement deck.
2. **Thesis evidence pack:** for a chosen design, auto-generate `exports/<design>/evidence.md` with key result figures, the per-criterion score table, sensitivity tornado chart, top assumptions with sources, risks found in the sim (worst-case Red, EW-degraded results), and a methods paragraph describing our model honestly (including its limits).
3. **Cycle 3 prep:** an "anticipated questions" generator. From the weakest results (worst variant, worst COA, top sensitivity), list likely judge questions with the evidence that answers each.
4. **AI-use disclosure draft** kept up to date in `docs/AI_USE_DISCLOSURE.md`.

## P2: Performance and housekeeping

1. Speed up the entity mode so the 3D replay is smooth.
2. Make sure `make dev` works from a fresh clone (README quick start tested).
3. Push to GitHub after each phase (`git push`).

## Definition of Done (Wave 3)

- Official scenario can be ingested via the checklist; notional/official toggle works.
- Tactical, operational, and theater 2D views; 3D globe with satellites, ISR footprints, EW volumes, and air tracks; side-profile view; layout presets.
- Realism items 1–9 implemented with tests; `VALIDATION.md` written.
- Translation-loss variant in production runs.
- Team can build, import, and export designs and COAs entirely in the UI; `TEAM_GUIDE.md` written.
- CONOPS exports and thesis evidence pack generate for any design.
- All tests green, pushed to GitHub, `PROGRESS.md` updated, `MORNING_REPORT.md` refreshed.

---

# Wave 4 (queued 20 Dec 2026 by Emmett)

Order: the two fixes first, then A, then B in order, then the remaining calibration/realism items.

**Fixes (first)**
- Official placement is the default: one design, scenario-specific layouts (`data/designs/<scenario>/<id>.yaml`, D-046). DONE.
- Real basemap on the 2D map: free no-key tiles (OSM / Esri imagery or topo, with attribution) plus an offline fallback; the official package map pages as a georeferenced overlay toggle; the synthetic terrain grid semi-transparent on top; zoom-dependent layers for the operational/theater views; legend; readable units/arrows at each zoom (cluster or scale symbols, highlight selection). Test in a browser, screenshots.

**A. Host on GitHub Pages (viewer mode).** Static build of web/ (vite base `/future-force-sim/`) reading precomputed JSON under web/public/data (designs, official scenario, latest MC/sensitivity/optimizer/worst-case/translation results, a few replays per top design, figures, exports); Run/Save disabled with the banner "Viewer mode — run the full simulator locally to launch new runs"; README instructions; `scripts/export_static.py`; `.github/workflows/pages.yml` (upload-pages-artifact + deploy-pages on push to master). URL https://emmett-smith.github.io/future-force-sim/ . DONE 21 Dec 2026 (Emmett approved the public site): `scripts/build_viewer.sh`, `.github/workflows/pages.yml`, spec `web/tests/viewer.spec.ts`. 22 Dec: step 8 "Final products" on the site shows the committed exports (thesis/abstract drafts, CONOPS, DSM, anticipated questions); Emmett is fine with them being public.

**B. Submission exports and usability**
1. Fill the official BLUFOR Decision Support Matrix (`[TeamName]_DSM_[date].xlsx`) from the design's decision points: the 3 required decisions (Commence Phase, Commit the reserve, Withdraw), If/And/Then, who decides (Human / Human on the loop / Autonomy), fallback, delays/rules, Slide 3 Index sheet, 8–14 decisions; follow scenario/official/Future_Force_Challenge_Decision_Support_Matrix_BLUFOR_Template.pdf exactly.
2. CONOPS slides matching scenario/official/Future_Force_CONOPS_Shell.pdf: cover; Slide 1 line-and-block force diagram (crewed/uncrewed/autonomous legend, quantities, command/support relationships, enablers); Slide 2 concept on the scenario terrain (positions, movements, phases, numbered DP markers matching the DSM); Slide 3 decision index. 16:9 .pptx + high-res PNGs.
3. Thesis and abstract draft generator mapped to the Cycle 1 rubric (15/25/25/20/15) with figures, tables, citations to package pages and ASSUMPTIONS; abstract ≤500 words; clearly marked DRAFT for the team to rewrite (AI-use disclosure applies).
4. Briefing video mode: auto-play a replay with phase captions/callouts, ≤3 min, record MP4 720p+, room for voiceover. DONE 22 Dec (draft): "Play as briefing" in the What happened tab or `?briefing=<replay>`; `scripts/make_briefing_video.sh`; AI-voiced draft `exports/hybrid_resilient/briefing_video_draft.mp4` (1:52) + `briefing_script.md`. The team must rewrite and voice it themselves.
5. Submission checklist page: every Vanderbilt requirement and deadline, Cycle 0 completeness check, self-score vs the Cycle 1 rubric.
6. Team access via hosted link (covered by A).
7. "What happened" after-action story: auto timeline of key moments; click jumps the map/replay. DONE 22 Dec (What happened tab; `web/src/lib/story.ts`).
8. Click-a-unit info card: what it is, status, why it is doing what it is doing. DONE 22 Dec (`web/src/components/map/UnitCard.tsx`).
9. What-if sliders on Results (e.g. drone effectiveness −30%, Red speed +20%) with quick re-score. DONE 22 Dec: estimate from the OAT study (official-scenario OAT re-run for hybrid_resilient and opt_official_v4_01).
10. Design advisor: plain-English tips from the weakest results. DONE 22 Dec (Design tips card on Results; `web/src/lib/advisor.ts`).

**Then:** remaining calibration (night halving of opposed advance, stochastic break-points, Red EW excursion, prepared-defence timing) and realism items (fog of war / COP, decoys, civilians and ROE / infrastructure damage, layered air-defence saturation, EW link budget).

**Status 22 Dec:** calibration items, air-defence saturation and EW link budget are DONE as excursions, off by default (D-048, D-049); results in docs/VALIDATION.md §6.1 (D-050). Still open:
- Red EW: DONE as a fix and re-run (D-051). A sourced long-range or airborne jammer is still untested; the current 10 km one rarely reaches Blue.
- Full fog of war: each side acts on perceived positions and false tracks.
- More independent Red plans: `official_southbank` is the same battle as `official_standard` in 86% of v4 baseline runs (VALIDATION.md §7).
- Geran-2 swarms: DONE as optional excursions (D-052, VALIDATION.md §6.2). Not done, on hold: damage to the port and civilian areas, Red radio silence, a simple mode on the site.

**Team gap list, status 23 Dec** (D-053, VALIDATION.md §6.3). Done: sweep, night starts, main-effort, reserve and feint settings, enabler approval and timing, helicopter timing and route, combined night attack, Donovia support, cheap interceptor drones, budget and price check. Open:
- **Needs Emmett's yes (paused 22 Dec):** port and infrastructure damage feeding the score; civilians and misidentification.
- **New model behaviour, not started:** Special Forces behind the lines and rear security, Red slowed by headquarters or signal losses, cyber that reaches tracks, orders and the port, contest for the air, low-cost US attack drones, camouflage and decoys, 30 kW lasers (needs weather limits), casualty-evacuation robots.
- **Needs a source or an answer first:** long-range jamming; armed or mine-laying underwater drones (pages 19 and 26 of the package conflict: ask the organizers).
- Re-optimise at $1.0 and $2.0 billion.

**Team gap list of 24 Dec, status** (D-055, VALIDATION.md §6.4). All rows built and run, plus enemy radio silence. Open:
- **Team decisions:** quote the corrected model or the published one; small loitering munitions and swarms (move or cut); security unit; what cut-off systems do when jammed. A changed design needs a new final-test set.
- **Not done:** re-tune any design on the corrected model; make the corrections the default and re-run the published studies; rewrite the drafts, slides and workbook.
- **Known gaps in the new features:** docs/model_notes/gaps.md §5.
