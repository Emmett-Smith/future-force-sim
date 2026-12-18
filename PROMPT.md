# FUTURE FORCE SIMULATOR — OVERNIGHT BUILD BRIEF

You are the **Orchestrator** (lead engineer + program manager) for an autonomous, multi-agent build session that will run unattended for ~10 hours. Nobody will be at the keyboard. Read this whole file before doing anything, then work through it until the Definition of Done is met or time runs out.

---

## 0. CONTEXT

We are a Stanford undergraduate team competing in **Future Force: The Autonomous Warfare Challenge** (Vanderbilt Institute of National Security). The competitor guide is in `./docs/Future_Force_Competitor_Guide.pdf`. The official Scenario Package (if present) is in `./scenario/`. Read both first.

Key facts from the guide that drive everything:

- Scenario: northern Europe, defense of the City and Port of Oland. Torrike invaded Arnland and is advancing on Oland. Red main body: **Torrike 1133 Mechanized Infantry Battalion** plus enablers. Blue: **Joint Force Next** (U.S.) conducts an **area defense centered on Camp Oland** starting **Nov 18, 2026**, to deny enemy advance and ensure friendly access to key terrain (Camp Oland, Port of Oland, critical infrastructure).
- We design the Blue force: autonomous + uncrewed + crewed + human-directed capabilities, any domains that help (not required to use all).
- **Cycle 1 (gate to Top 10) is qualitative and comes FIRST**: Mission understanding 15%, Force design & integration 25%, CONOPS 25%, Evidence/assumptions/analysis 20%, Feasibility/risk/tradeoffs 15%. Our simulator's biggest value is producing *defensible evidence* for this cycle.
- **Cycle 2 (Top 10 → Top 5)**: judges translate designs into their own simulation (built with **ICONS**), run each design 3 times, average. Weights: Mission accomplishment 50%, Human risk & force survivability 15%, Resource efficiency 10%, Speed & responsiveness 10%, Resilience 10%, Force efficiency & scalability 5%. They use "standardized or representative simulation parameters" — i.e. a deliberately abstracted model, not engineering-grade physics.
- **Cycle 3**: interpret sim performance, defend the design, C2 and decision-making.
- Teams have no access to the official sim. We build our own.
- Deliverables we must eventually produce (humans write them; the tool supports them): Abstract, Thesis (5–10 pp), CONOPS slides (Force Design, Concept of Operations, Decision Support matrix/tree), 3-min video.

**Strategic consequence:** We cannot copy the judges' engine, and we must not pretend to. Instead we build a **model ensemble**: several plausible abstraction levels and parameter sets that bracket what a representative-parameter sim is likely to do. A force design that wins *robustly across all variants* is the one most likely to score well in a sim we can't see, and it's also the most defensible in front of the expert panel.

---

## 1. HARD CONSTRAINTS (never violate)

1. **Unclassified, public data only.** Every numeric parameter (speeds, ranges, sensor performance, Pk values, costs, crew sizes) must be either (a) from a publicly available source, cited in the parameter file with a URL or reference, or (b) explicitly marked `notional: true` with a one-line rationale. No guesses presented as facts.
2. **Do not reproduce AFSIM.** Do not attempt to recreate AFSIM's architecture, input syntax, file formats, or models from memory, and don't name files or modules after it. AFSIM and its outputs are export controlled. Design everything from first principles and open literature (Lanchester models, open M&S textbooks, RAND/CSIS public wargame reports, standard radar range equation, etc.).
3. **Representative abstraction, not weapon engineering.** Combat effects are modeled with probability-of-detection / probability-of-kill tables, attrition coefficients, and effect modifiers at the level of a serious commercial wargame. Do not build detailed munition design, warhead, guidance, or targeting-optimization physics. That level of fidelity is not needed and the judges' sim won't have it either.
4. **No fabricated citations.** The competition disqualifies for fabricated sources. If you can't verify a source, mark the value notional.
5. **Every assumption logged** in `ASSUMPTIONS.md` with ID, description, rationale, sensitivity (later filled in by the analytics agent), and source/notional flag. The team will cite these in the thesis.
6. **Nothing confidential** in the repo. No API keys committed. Use `.env` and `.gitignore`.

---

## 2. AUTONOMY RULES (you are unattended)

- **Never stop to ask a question.** If something is ambiguous, pick the most reasonable option, log it in `DECISIONS.md` (timestamp, decision, alternatives, reason), and keep going.
- If the Scenario Package is missing from `./scenario/`, build a **notional Oland scenario** from the guide's description (coastal city + port, camp, approach corridors from the Arnland border, mixed forest/farmland/urban terrain typical of the Baltic littoral). Put all scenario-specific values in `scenario/oland_notional.yaml` so the team can swap in real data in the morning with zero code changes.
- If a dependency fails to install, choose an alternative and log it. If a feature is blocked for more than ~30 minutes, stub it with a clear `TODO(blocked):` comment, log it in `PROGRESS.md`, and move on.
- **Commit to git after every meaningful unit of work** with descriptive messages. Never leave the repo broken at a commit; run the test suite before each commit.
- Keep `PROGRESS.md` updated (phase, done, in progress, blocked, next). If your context gets compacted or the session restarts, **re-read `PROMPT.md`, `PROGRESS.md`, and `DECISIONS.md` first** and resume from where you left off.
- Do not run anything that needs an external paid API overnight unless a key is already present in `.env`. The LLM red-team planner is optional and off by default.
- Do not touch files outside this repository.

---

## 3. AGENT TEAM

Create subagent definitions in `.claude/agents/` (one markdown file each, with a name, description, and focused system prompt), then delegate to them with the Task tool. Run independent agents in parallel. The Orchestrator owns integration, interface contracts, and approvals: **no agent merges a change to a shared interface (`sim/core/contracts.py`, event schema, API schema, YAML schemas) without the Orchestrator reviewing it.**

| Agent | Owns |
|---|---|
| `orchestrator` (you) | Plan, contracts, reviews, integration, PROGRESS/DECISIONS, final report |
| `sim-core` | Engine loop, clock, RNG, ECS, event bus, spatial index, terrain/LOS, movement, determinism |
| `land-domain` | Maneuver units, mech infantry, armor, fires (abstracted), obstacles, engineers, urban terrain effects, UGVs |
| `air-domain` | Crewed aircraft, UAS (Group 1–5), loitering munitions as abstract effectors, air defense (SHORAD/MRAD), counter-UAS |
| `maritime-domain` | Port defense, littoral surface/subsurface, USV/UUV, mine effects, sea lines into the Port of Oland |
| `space-domain` | ISR revisit windows, PNT degradation, SATCOM availability, all as effect layers on other domains |
| `cyber-ew` | Jamming, comms degradation, GPS denial, cyber effects on C2 nodes, modeled as probabilistic modifiers |
| `c2-autonomy` | Command hierarchy, orders, comms latency/connectivity graph, human-on/in-the-loop authority, autonomy levels, decision points & triggers |
| `red-ai` | Red doctrine, COA generation, adaptive opponent, Red search/optimization |
| `analytics` | Monte Carlo runner, scoring, sensitivity analysis, force-design optimizer, results DB, figure export |
| `frontend` | Dashboard UI, map, panels, replay, builder |
| `qa-verify` | Tests, invariants, determinism checks, code review, sanity reviews of parameter values and sources |
| `docs-evidence` | `ASSUMPTIONS.md`, `docs/MODEL_REFERENCE.md`, thesis-ready figures and tables, CONOPS decision-matrix export |

Each domain agent's prompt must include: the contracts it implements against, its directory, the hard constraints in §1, the requirement to write tests, and the requirement to cite or flag every parameter.

---

## 4. TECH STACK

- **Backend:** Python 3.11+, FastAPI + WebSockets, NumPy, SciPy, Pydantic v2, NetworkX (C2 graph), Shapely/rasterio (terrain), DuckDB + Parquet (results), `multiprocessing`/`concurrent.futures` for parallel Monte Carlo (Ray optional only if it installs cleanly), SALib (Sobol sensitivity), Optuna or a hand-rolled GA (force-design search). Numba optional for hot loops.
- **Frontend:** React + TypeScript + Vite, **Blueprint.js** (Palantir's open-source UI toolkit, dark theme — gives the Foundry/Gotham look), **MapLibre GL** + **deck.gl** for the map layers, **milsymbol** for MIL-STD-2525/APP-6 unit symbols, Recharts or Plotly for analytics charts, Zustand for state.
- **Tooling:** `pyproject.toml` with uv or pip, `pytest`, `ruff`, `mypy` (lenient), Playwright for one frontend smoke test, `Makefile` with `make dev`, `make test`, `make mc`, `make optimize`.
- One-command start: `make dev` launches backend and frontend.

Repo layout:

```
future-force-sim/
  PROMPT.md  PROGRESS.md  DECISIONS.md  ASSUMPTIONS.md  README.md  Makefile
  docs/        (competitor guide, MODEL_REFERENCE.md, morning report)
  scenario/    (official package if provided, oland_notional.yaml, terrain data)
  data/        (platform catalog YAMLs with sources, cost tables)
  sim/
    core/      (engine, clock, rng, ecs, events, contracts.py, terrain, los, movement)
    domains/   (land/ air/ maritime/ space/ cyber_ew/)
    c2/        (hierarchy, comms graph, autonomy, decision points)
    red/       (doctrine, coa, adaptive)
    fidelity/  (aggregate model, entity model, model-ensemble variants)
    analytics/ (montecarlo, scoring, sensitivity, optimizer, export)
    api/       (FastAPI app, websocket streaming)
  web/         (React app)
  tests/
  results/     (gitignored except small summary files)
```

---

## 5. SIMULATION DESIGN

### 5.1 Core engine (`sim-core`)
- Hybrid time-stepped engine (default 10 s tick, configurable) with a priority queue for discrete events (detections, engagements, order arrivals, comms drops).
- **Fully deterministic given a seed.** Single `numpy.random.Generator` tree; each entity/subsystem draws from a spawned child stream so adding an entity doesn't perturb others. Determinism test: same seed → byte-identical event log.
- Entity-component layout: entities have components (Position, Mobility, Sensor[], Effector[], Health, Logistics, Comms, Autonomy, Cost, Crew).
- Spatial index (uniform grid or R-tree) for neighbor queries.
- Terrain: DEM raster (use public SRTM/Copernicus if downloadable, otherwise procedurally generate a plausible coastal DEM), land-cover classes (urban, forest, open, wetland, water) with mobility and concealment modifiers, road network graph for movement. Line-of-sight via raster ray-marching with earth curvature.
- Movement: A* on a cost grid / road graph per mobility class; speed modifiers by terrain, weather, damage.
- Weather/time-of-day: day/night, visibility, wind, precipitation as a timeline; effects on sensors, UAS ops, mobility.
- Event bus emitting typed events (`Detected`, `Engaged`, `Damaged`, `Destroyed`, `OrderIssued`, `OrderReceived`, `CommsLost`, `ObjectiveStatus`, ...). Every event is logged; the replay and the scoring both read this log.

### 5.2 Two fidelity levels + model ensemble (`fidelity/`)
- **Aggregate mode:** units as aggregated combat-power blocks, stochastic Lanchester-style attrition with terrain/posture/C2/EW multipliers, probabilistic detection by area. Fast (target: 1,000 runs in minutes). This is probably closest in spirit to what a representative-parameter competition sim does.
- **Entity mode:** individual platforms with sensors and effectors, Pd/Pk tables, LOS, comms graph. Slower, richer, used for the replay visualization and validation.
- **Model ensemble:** at least 4 named variants, e.g. `attrition_heavy`, `sensor_dominant` (ISR/kill-chain driven), `ew_contested` (heavy comms/GPS degradation), `conservative_autonomy` (autonomous systems less effective and less reliable than claimed). Every force design is scored across all variants. Report mean, worst-case, and spread. A design is "robust" when it wins in the worst variant.
- Cross-check: aggregate and entity modes should agree directionally on a set of golden scenarios. `qa-verify` writes these checks.

### 5.3 Domains (abstracted effects, all parameters in YAML with sources)
- **Land:** Red mech infantry battalion behavior (movement in march/approach/attack formations, dismount, assault), Blue defensive positions, obstacles and engineer effects (delay, canalize), indirect fires as area-effect attrition, urban terrain defender advantage, UGVs.
- **Air:** UAS by group with endurance, speed, sensor footprint, survivability vs. air defense; Red air defense and counter-UAS reducing Blue UAS effectiveness; Blue counter-UAS against Red drones; crewed aviation as high-value, high-human-risk assets.
- **Maritime:** port and littoral approach, USV/UUV patrol and denial effects, port throughput as a sustainment metric.
- **Space:** satellite ISR revisit windows (simple periodic availability), PNT accuracy degradation zones, SATCOM bandwidth/availability, all feeding other domains as modifiers.
- **Cyber/EW:** jamming zones reducing comms link quality and UAS control range, GPS-denial zones, probabilistic cyber effects on C2 nodes (delay/degrade/deny). Blue and Red both have these.
- **Logistics:** fuel, munitions, battery/charge cycles for uncrewed systems, resupply from Port/Camp; running out degrades units.

### 5.4 C2 and autonomy (`c2-autonomy`) — this matters a lot for Cycle 1 and Cycle 3
- Explicit command hierarchy with command relationships (OPCON/TACON-style labels), comms connectivity graph with latency and reliability degraded by EW.
- Autonomy levels per system: human-in-the-loop, human-on-the-loop, human-directed, autonomous within constraints. Engagement authority rules enforce the scenario ROE (load from scenario file).
- **Decision points as first-class objects:** trigger condition (e.g. "Red main effort crosses Phase Line X", "Blue ISR coverage < N%"), decision authority, options, default branch. The sim fires them; Blue policy chooses. These export directly to the CONOPS Decision Support matrix.
- Degraded-comms behavior: what each autonomy level does when cut off (continue last order, return, hold, autonomous engagement within ROE).

### 5.5 Red AI (`red-ai`)
- Base layer: doctrinal behavior for a mechanized infantry battalion offensive (main effort + supporting efforts per Scenario Package), behavior trees.
- COA library: several distinct Red COAs (frontal on main axis, flanking via secondary route, deliberate vs. hasty attack, heavy-EW opening, drone-swarm-led, feint plus main effort).
- **Adaptive layer:** for a given Blue design, search over Red COA parameters (axis, timing, force split, EW use) with an evolutionary algorithm or bandit to find the Red COA that hurts Blue most. Blue designs are scored against both the "standard" Red (likely what judges use) and the "worst-case adaptive" Red (resilience evidence).
- Optional LLM operational planner (off by default; behind a flag; uses `ANTHROPIC_API_KEY` only if present) that picks a Red COA given a situation summary.

### 5.6 Scoring (`analytics/scoring.py`) — mirror Cycle 2
Implement a scoring function whose top-level weights match the published criteria exactly, with each sub-metric documented and configurable:
- **Mission accomplishment (50%):** key terrain held (Camp Oland, Port, critical infrastructure) over time, Red advance denied (furthest penetration, time-to-culmination), friendly access maintained.
- **Human risk & force survivability (15%):** Blue personnel casualties (weighted heavily), crewed platform losses, fraction of total losses that are uncrewed.
- **Resource efficiency (10%):** total cost of force plus cost of losses/expenditure, normalized.
- **Speed & responsiveness (10%):** time from Red action to Blue effect (sensor-to-shooter latency), time to establish defense.
- **Resilience (10%):** performance retained under EW/cyber/space degradation and after losing key nodes (run degraded variants automatically).
- **Force efficiency & scalability (5%):** score per unit cost, and performance when the force is scaled ±25%.
Output a per-criterion breakdown for every run. The judges average 3 runs, so also report the distribution of 3-run averages (variance matters: a high-variance design can get unlucky).

### 5.7 Monte Carlo, sensitivity, and optimization (`analytics`)
- Runner: N runs × M model variants × K Red COAs, parallel across all CPU cores, resumable (skip completed seeds), results to Parquet + DuckDB.
- Statistics: mean, CI, worst-case, P(win), score distribution, per-criterion breakdown, convergence check.
- **Sensitivity:** Sobol indices and tornado charts over the most uncertain parameters (especially every `notional: true` parameter). Write results back into `ASSUMPTIONS.md` sensitivity column. This becomes the "Evidence, Assumptions & Analysis" backbone of the thesis.
- **Force-design optimizer:** search over Blue force composition (quantities per platform type, positioning templates, autonomy levels, reserve size) under a cost cap, objective = robust score (e.g. mean minus λ·std across variants and Red COAs). Keep a Pareto front: score vs. cost vs. human risk.
- Overnight job: after the system is working, run the optimizer for as long as time allows and save the top 10 designs with full evidence.

---

## 6. FRONTEND (`frontend`) — dark, Palantir-style analyst workstation

Blueprint.js dark theme, dense but readable, resizable panel layout. Panels:

1. **Operational map (center):** MapLibre + deck.gl; MIL-STD-2525 symbols via milsymbol; layers toggle for terrain, phase lines, objectives (Camp Oland, Port, infrastructure), sensor coverage footprints, weapons/air-defense rings (abstract), EW/jamming zones, GPS-denied zones, comms links (colored by quality), movement trails, engagement lines. Hover/click a unit → detail drawer.
2. **Timeline / replay scrubber (bottom):** play, pause, speed control, jump to event, decision-point markers on the timeline.
3. **Force Builder (left):** order-of-battle tree (Blue), drag platforms from a catalog, set quantities, autonomy levels, command relationships, initial positions; live cost / crew-at-risk totals; save/load designs as YAML.
4. **Red COA panel:** choose standard, specific, or adaptive worst-case Red.
5. **Monte Carlo dashboard (right/tab):** launch runs (N, variants, Red COAs), live progress, score distribution histogram, P(win), per-criterion radar chart against Cycle 2 weights, design comparison table, variance of 3-run average.
6. **Sensitivity view:** tornado chart, Sobol bar chart, list of assumptions ranked by impact.
7. **Optimizer view:** Pareto front scatter (score vs. cost vs. human risk), top designs, one-click load into the builder.
8. **Event log / AAR:** filterable event stream; auto-generated after-action summary per run (key moments, where Red culminated, which decision points fired).
9. **Decision Support panel:** the decision points with triggers, authorities, and branches; export as a matrix (CSV + PNG) ready for the CONOPS shell.
10. **Export:** thesis-ready figures (PNG/SVG, 300 dpi), tables (CSV), and a Markdown evidence summary for any design.

Intuitiveness: a first-run "Quick Start" flow (load Oland scenario → load sample Blue design → run 100 MC → view results) that works in under 5 clicks. Empty states, loading states, and errors must be handled gracefully. One Playwright smoke test covering that flow.

---

## 7. QUALITY BAR (`qa-verify`)

- Unit tests for every engine module; property tests for invariants (no negative health/fuel, units never inside water unless maritime, casualties monotonic, cost totals consistent).
- Determinism test (same seed → same event log hash).
- Golden scenarios with expected directional outcomes (e.g. "Blue with zero ISR does worse than Blue with ISR"; "more Red does not make Red worse"; "heavier EW reduces Blue UAS effectiveness"). These sanity checks catch inverted logic.
- Performance budget: aggregate mode ≥ 100 runs/min on a laptop; entity mode one full scenario in under a minute.
- `qa-verify` reviews every domain merge, and spot-checks parameter citations (any value without a source or a `notional` flag fails review).

---

## 8. PHASES (follow in order; parallelize inside phases)

1. **Recon & plan (≤ 30 min):** read guide and scenario, write `docs/PLAN.md`, `sim/core/contracts.py`, YAML schemas, event schema, API schema. Create agent files. Commit.
2. **Walking skeleton (≤ 1.5 h):** engine loop, notional terrain, one Blue and one Red unit type, aggregate attrition, scoring stub, FastAPI endpoint, frontend map showing units moving via WebSocket. End-to-end works. Commit.
3. **Domains in parallel (≤ 3 h):** land, air, maritime, space, cyber/EW, C2/autonomy, logistics. Each with tests and sourced parameters. Orchestrator integrates continuously.
4. **Red AI + full scoring + Monte Carlo + model ensemble (≤ 1.5 h).**
5. **Frontend panels complete + Quick Start flow (in parallel with 3–4).**
6. **Sensitivity + optimizer + exports (≤ 1 h).**
7. **Overnight production run (all remaining time):** run the optimizer and full MC sweeps; save top designs with evidence; generate figures.
8. **Final 30 min — morning report** (`docs/MORNING_REPORT.md`): what was built, how to run it, test status, top 5 Blue designs with robust scores and per-criterion breakdowns, which assumptions matter most, known limitations and blocked items, recommended next steps, and a draft AI-use disclosure paragraph describing how Claude Code was used (the competition requires disclosure).

---

## 9. DEFINITION OF DONE

- `make dev` starts everything; Quick Start flow works.
- All tests pass; determinism test passes.
- Monte Carlo across ≥ 4 model variants and ≥ 4 Red COAs works and is resumable.
- Scoring mirrors the Cycle 2 weights with per-criterion output.
- Sensitivity analysis and optimizer produce outputs.
- Every parameter is sourced or flagged notional; `ASSUMPTIONS.md` complete.
- `MORNING_REPORT.md` written.

---

## 10. REMINDERS FOR THE WHOLE TEAM

- The humans must be able to understand and defend every part of this in front of an expert panel. Prefer clear, documented, simple models over clever opaque ones. `docs/MODEL_REFERENCE.md` explains every equation in plain language.
- Optimize for **robustness across model variants**, not for one guessed engine.
- Keep going. Log, decide, commit, continue.
