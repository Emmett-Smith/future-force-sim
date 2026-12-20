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
