# Future Force Simulator — Build Plan

Owner: Orchestrator. Source of truth for module ownership and cross-agent interfaces.
Brief: `PROMPT.md`. Decisions: `DECISIONS.md`. Status: `PROGRESS.md`.

## 1. What we are building and why
A **model ensemble** simulator for the notional Oland area-defense scenario. The judges' Cycle 2
engine (ICONS, "standardized or representative parameters") is unknown, so we bracket it with
several abstraction levels and parameter sets and look for Blue designs that win **robustly**.
The primary product is *defensible evidence* for Cycle 1 (assumptions, sensitivity, design
comparisons, decision support), the secondary product is a credible Cycle 2 score estimate.

## 2. Architecture (one engine, two resolutions)
```
            scenario/*.yaml   data/platforms/*.yaml   data/designs/*.yaml   sim/fidelity/variants.yaml
                    \                 |                     |                    /
                     +-------> sim/core/schemas.py (Pydantic, provenance-checked) <------+
                                          |
                                  sim/core/builder.py  (design + Red OOB -> entities; AGGREGATE: 1 entity
                                          |             per element w/ count=N; ENTITY: N entities)
                                          v
   sim/core/engine.py  World + ordered Systems per tick (Phase enum)  <-- provide_systems() from:
     ENVIRONMENT  core.environment, space, cyber_ew (zones)                 sim.fidelity, sim.domains.*,
     C2           c2.comms, c2.orders, c2.decision_points                   sim.c2, sim.red
     SENSING      core.sensing (uses fidelity.detect_probability)
     FUSION       c2.fusion (track sharing latency)
     DECISION     red.behavior, land/air/maritime mission behaviours
     MOVEMENT     core.movement (paths from core.pathing)
     ENGAGEMENT   core.engagement (generic) + claimed kinds (land.fires, air.loitering, ...)
     DAMAGE       core.damage
     LOGISTICS    domains.logistics
     OBJECTIVES   core.objectives + core.metrics
                                          |
                     EventBus (canonical JSONL)  +  RunMetrics  +  frames (replay)
                                          |
           sim/analytics: scoring (Cycle 2 weights) -> Monte Carlo (N x variants x COAs) -> DuckDB/Parquet
                          sensitivity (OAT tornado + Sobol) -> optimizer (robust objective, Pareto)
                                          |
                          sim/api (FastAPI + WS)  ->  web/ (React + Blueprint + MapLibre + deck.gl)
```

### 2.1 Fidelity
* **AGGREGATE** (default 60 s tick): units = company/platoon blocks; detection by area
  (range curve x land-cover concealment x modifiers, no LOS); attrition = stochastic Lanchester:
  aimed fire (direct/ATGM/AD/LM) -> kills ~ Binomial(n_target, 1-exp(-shots*Pk/n_target)) (square-law-like),
  area fire (indirect) -> kills ~ Binomial(n_target, 1-exp(-rounds*lethal_area*density)) (linear-law-like).
* **ENTITY** (default 10 s tick): platforms as count=1 entities; LOS raster ray-march with 4/3-earth
  curvature; per-shot Bernoulli with the same Pk tables.
* **Ensemble variants**: `baseline`, `attrition_heavy`, `sensor_dominant`, `ew_contested`,
  `conservative_autonomy` — implemented ONLY as `ModelParams` overrides (`sim/fidelity/variants.yaml`).

### 2.2 Engine entry points (sim-core implements; everyone else calls)
```python
from sim.core.engine import run, build_world, Engine
result: RunResult = run(spec: RunSpec, *, design: ForceDesign | None = None,
                        on_frame: Callable[[dict], None] | None = None,
                        providers: list[str] | None = None)   # None => sim.core.registry.PROVIDERS
world = build_world(spec, design=None, providers=None); eng = Engine(world); eng.run_until(t_end)
```
World extras beyond `contracts.WorldView` (sim-core documents in its module docstring):
`world.queue_damage(target_id, killed, actor=, cause=)`, `world.los(pos_a, pos_b) -> bool`,
`world.terrain` (TerrainGrid: `landcover_at(x,y)`, `elevation_at(x,y)`, `is_water(x,y)`),
`world.pathing.route(start_xy, goal_xy, mclass) -> list[xy]`, `world.spatial.near(x, y, r, side=None)`,
`world.env` (current weather/daylight: `is_night`, `visibility_km`, `wind_mps`, `ceiling_m`, `precip`),
`world.add_entity(e)`, `world.claim_weapon_kind(kind, owner)`, `world.decision_latency(entity) -> s`.

### 2.3 Extension mechanisms (how domains plug in without editing core)
1. `provide_systems(world) -> list[System]` in each package `__init__.py` (listed in `sim/core/registry.py`).
2. `world.modifiers.register(ModChannel.X, "<pkg>.<name>", fn)` — named multiplicative factors.
3. `world.effects.add(EffectZone(...))` — jamming, GNSS denial, ISR passes, cyber, obstacles, mines, smoke.
4. `world.claim_weapon_kind(WeaponKind.X, "<pkg>")` — take over resolution of a weapon family from
   the generic engagement system (e.g. land claims INDIRECT, air claims LOITERING).
5. `world.blackboard["<pkg>.<key>"]` — shared scratch (namespaced).
6. `RunMetrics.extra["<pkg>.<metric>"]` for domain metrics (e.g. maritime port throughput detail).

## 3. Module ownership (agents never edit another agent's directory; propose instead)
| Path | Owner |
|---|---|
| `sim/core/contracts.py`, `sim/core/schemas.py`, `sim/api/schema.py`, `scenario/*.yaml`, `sim/fidelity/variants.yaml`, `docs/PLAN.md`, `DECISIONS.md`, `PROGRESS.md` | orchestrator |
| `sim/core/*` (rest), `sim/fidelity/*.py`, `sim/domains/logistics/`, `sim/api/app.py`, `sim/api/routes_scenario.py`, `routes_designs.py`, `routes_runs.py`, `data/platforms/logistics.yaml` | sim-core |
| `sim/domains/land/`, `data/platforms/land.yaml` | land-domain |
| `sim/domains/air/`, `data/platforms/air.yaml` | air-domain |
| `sim/domains/maritime/`, `data/platforms/maritime.yaml` | maritime-domain |
| `sim/domains/space/`, `data/platforms/space.yaml` | space-domain |
| `sim/domains/cyber_ew/`, `data/platforms/cyber_ew.yaml` | cyber-ew |
| `sim/c2/`, `data/platforms/c2.yaml`, `data/designs/*.yaml` (sample designs; orchestrator approves) | c2-autonomy |
| `sim/red/`, `data/platforms/red.yaml`, Red OOB/COA content proposals | red-ai |
| `sim/analytics/`, `sim/api/routes_jobs.py`, `sim/api/routes_export.py`, `results/` | analytics |
| `web/` | frontend |
| `tests/` cross-cutting (`tests/qa/`), golden scenarios, review notes `docs/reviews/` | qa-verify |
| `ASSUMPTIONS.md`, `docs/MODEL_REFERENCE.md`, `data/sources.yaml`, `docs/evidence/` | docs-evidence |

Tests live in `tests/<area>/test_*.py` (pytest `--import-mode=importlib`, so basenames may repeat).

## 4. Shared-interface change protocol
Agents do **not** commit. The Orchestrator reviews `git diff` of shared files before each commit.
An agent needing a contract change makes the smallest additive edit and lists it under
`CONTRACT CHANGES` at the top of its final report (file, symbol, why).

## 5. Phases (PROMPT §8) and agent waves
1. Recon & plan — orchestrator (this file, contracts, schemas, scenario, agents).
2. Walking skeleton — **sim-core** (engine, terrain, movement, generic sensing/engagement, metrics,
   minimal API + WS), **frontend** (app shell + map + WS replay), **docs-evidence** (verified public
   sources registry), **red-ai** (Red catalog + doctrine design).
3. Domains — land, air, maritime, space, cyber-ew, c2-autonomy, red-ai (behaviour), sim-core
   (logistics + performance), analytics (scoring + MC), frontend (panels), qa-verify.
4. Red adaptive + full scoring + MC ensemble — red-ai, analytics.
5. Frontend complete + Quick Start + Playwright — frontend.
6. Sensitivity + optimizer + exports — analytics, docs-evidence.
7. Overnight production runs — orchestrator.
8. Morning report — orchestrator + docs-evidence.

## 6. Scoring (mirror Cycle 2; details in sim/analytics/scoring.py + MODEL_REFERENCE)
Weights fixed in `contracts.CYCLE2_WEIGHTS`. Run-level criterion scores 0-100 from `RunMetrics`;
design-level resilience (paired degraded runs) and scalability (+/-25% force) computed by the MC
runner and blended in. "Win" = Blue holds Camp Oland and the Port at end AND Red never crossed
PL DELTA with >= 1 maneuver company (or Red culminated first).

## 7. Performance budgets
Aggregate: >= 100 runs/min on the 8-core laptop (parallel), i.e. <= ~4 s per run per core.
Entity: one 36 h scenario < 60 s single core.

## 8. Canonical platform IDs (designs, builder and catalogs must agree; owners may add more)
| File (owner) | IDs |
|---|---|
| `land.yaml` (land-domain; seeded by sim-core) | `blue_ifv`, `blue_mbt`, `blue_inf_squad` (dismounted, ATGM), `blue_atgm_team`, `blue_spg_155`, `blue_rocket_launcher`, `blue_mortar_120`, `blue_engineer_squad`, `blue_obstacle_system`, `blue_ugv_isr_small`, `blue_ugv_armed_medium` |
| `air.yaml` (air-domain; seeded by sim-core) | `blue_uas_g1_quad`, `blue_uas_g2_isr`, `blue_uas_g3_isr`, `blue_uas_g4_male`, `blue_lm_small`, `blue_lm_large`, `blue_attack_helo`, `blue_cuas_kinetic`, `blue_cuas_rf`, `blue_shorad`, `blue_mrad`, `blue_uas_swarm` |
| `maritime.yaml` | `blue_usv_patrol`, `blue_usv_attack`, `blue_uuv_mcm`, `blue_patrol_boat`, `blue_coastal_asm`, `blue_harbor_sensor` |
| `space.yaml` | `blue_space_isr_service`, `blue_pleo_satcom`, `blue_alt_pnt` |
| `cyber_ew.yaml` | `blue_ew_team`, `blue_ew_uas_pod`, `blue_cyber_team`, `blue_esm_sensor` |
| `c2.yaml` | `blue_cp_main`, `blue_cp_tac`, `blue_relay_node`, `blue_relay_aerostat` |
| `logistics.yaml` (sim-core) | `blue_supply_truck`, `blue_ugv_resupply`, `blue_charging_station` |
| `red.yaml` (red-ai) | every platform id in `scenario/red_oob_notional.yaml`: `red_hq_vehicle`, `red_recon_vehicle`, `red_ifv`, `red_mbt`, `red_mortar_120`, `red_spg_152`, `red_mlrs`, `red_shorad`, `red_manpads_team`, `red_ew_vehicle`, `red_uas_isr`, `red_lm`, `red_engineer`, `red_attack_helo`, `red_fac`, `red_usv`, `red_minelayer`, `red_cyber_team`, `red_logistics_truck` |

## 9. sim/core internal interfaces (engine <-> terrain/API split inside sim-core)
```python
# sim/core/terrain.py
class TerrainGrid:
    cell_m: float; nx: int; ny: int                  # grid shape (ny rows = y, nx cols = x); row 0 = south
    elevation: np.ndarray  # (ny, nx) float32 metres ASL
    landcover: np.ndarray  # (ny, nx) uint8 codes (scenario.landcover_classes)
    road_mask: np.ndarray  # (ny, nx) bool
    @classmethod
    def from_scenario(cls, spec: ScenarioSpec) -> "TerrainGrid"   # cached (in-process + results/cache/*.npz)
    def in_bounds(self, x, y) -> bool
    def cell_of(self, x, y) -> tuple[int, int]        # (row, col)
    def center_of(self, row, col) -> tuple[float, float]
    def landcover_at(self, x, y) -> str               # class id ("open", "forest", ...)
    def elevation_at(self, x, y) -> float
    def is_water(self, x, y) -> bool                  # sea, lake or river
    def speed_mult(self, x, y, mclass: MobilityClass) -> float   # 0 = impassable; road cells use road speed
    def concealment_at(self, x, y) -> float
    def cover_pk_at(self, x, y) -> float
    def obstruction_at(self, x, y) -> float           # landcover obstruction height for LOS
    def render_png(self) -> bytes                     # land cover + hillshade, row 0 at the bottom of the map
# sim/core/los.py
class LineOfSight:
    def __init__(self, terrain: TerrainGrid): ...
    def visible(self, ax, ay, az_agl, bx, by, bz_agl) -> bool   # ray-march, 4/3 earth curvature, cached
# sim/core/pathing.py
class Pathfinder:
    def __init__(self, terrain: TerrainGrid, spec: ScenarioSpec): ...
    def route(self, start_xy, goal_xy, mclass: MobilityClass) -> list[tuple[float, float]]  # A*, cached; air = straight line
    def follow_route(self, route_id: str, mclass, start_xy=None) -> list[tuple[float, float]]  # scenario route polyline
# sim/core/spatial.py
class SpatialIndex:
    def rebuild(self, entities: Iterable[Entity]) -> None
    def near(self, x, y, r, side: Side | None = None) -> list[Entity]
# sim/core/environment.py
class EnvState: t, is_night: bool, sun_elev_deg, visibility_km, ceiling_m, wind_mps, precip, sea_state, temp_c
class EnvironmentSystem(System)   # Phase.ENVIRONMENT, sets world.env, emits Weather events on change
# sim/core/design_tools.py
def summarize_design(design, catalog, scenario) -> sim.api.schema.DesignSummary
def scale_design(design, factor) -> ForceDesign
def validate_design(design, catalog, scenario) -> (errors, warnings)
```
