"""API schema contract (ORCHESTRATOR-OWNED). FastAPI app: sim/api/app.py; routers per area in
sim/api/routes_*.py. The React client mirrors these types in web/src/api/types.ts.

Coordinate conversion (backend and frontend MUST use the same formula):
    lat0 = georef.sw_lat + extent.height_m / 2 / 110540
    lon  = georef.sw_lon + x / (111320 * cos(radians(lat0)))
    lat  = georef.sw_lat + y / 110540

ENDPOINTS (all JSON unless noted; prefix /api):
  GET  /api/health                         -> Health
  GET  /api/scenario                       -> ScenarioOut
  GET  /api/scenario/terrain.png           -> image/png land-cover + hillshade, covers extent exactly
  GET  /api/catalog                        -> list[PlatformOut]
  GET  /api/designs                        -> list[DesignSummary]
  GET  /api/designs/{id}                   -> DesignOut
  GET  /api/designs/{id}/yaml              -> text/yaml
  POST /api/designs                        body ForceDesign JSON -> DesignSummary (saved to data/designs/user_<id>.yaml)
  POST /api/designs/validate               body ForceDesign JSON -> ValidationOut
  GET  /api/designs/{id}/decision-matrix.csv -> text/csv  (Decision Support matrix)
  GET  /api/designs/{id}/decision-matrix.png -> image/png
  GET  /api/red/oob                        -> RedOOB JSON
  GET  /api/red/coas                       -> list[RedCOA JSON]
  GET  /api/variants                       -> list[Variant JSON]
  POST /api/runs                           body RunRequest -> RunCreated
  GET  /api/runs/{run_id}                  -> RunOut
  GET  /api/runs/{run_id}/frames           -> list[Frame]
  GET  /api/runs/{run_id}/events           ?type=&side=&limit=&offset= -> list[EventRecord]
  GET  /api/runs/{run_id}/aar              -> AAROut
  WS   /ws/runs/{run_id}                   -> stream of WsMessage (meta, frame*, done | error)
  POST /api/mc                             body MCRequest -> JobCreated
  GET  /api/jobs                           -> list[JobOut]
  GET  /api/jobs/{job_id}                  -> JobOut (progress; result when done)
  WS   /ws/jobs/{job_id}                   -> stream of {"type":"progress",...} then {"type":"done","result":...}
  GET  /api/mc/latest                      -> MCResults | 404
  POST /api/sensitivity                    body SensitivityRequest -> JobCreated
  GET  /api/sensitivity/latest             -> SensitivityResults | 404
  POST /api/optimize                       body OptimizeRequest -> JobCreated
  GET  /api/optimize/latest                -> OptimizerResults | 404
  GET  /api/export/{design_id}/evidence.md -> text/markdown evidence summary
  GET  /api/export/figures                 -> list[FigureOut]
  GET  /api/export/figures/{name}          -> image/png | image/svg+xml
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

API_VERSION = "1.0.0"


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    version: str = API_VERSION
    contracts_version: str = ""


class LonLat(BaseModel):
    lon: float
    lat: float


class ScenarioOut(BaseModel):
    id: str
    name: str
    description: str
    notional: bool
    start_time: str
    duration_h: float
    georef: dict[str, Any]
    extent: dict[str, float]
    bounds_lonlat: list[list[float]]  # [[w,s],[e,n]]
    terrain_image_url: str  # "/api/scenario/terrain.png"
    terrain_image_corners: list[list[float]]  # [[lon,lat] TL, TR, BR, BL] for MapLibre image source
    landcover_classes: list[dict[str, Any]]  # id, code, color
    objectives: list[dict[str, Any]]
    phase_lines: list[dict[str, Any]]
    named_positions: list[dict[str, Any]]
    routes: list[dict[str, Any]]
    roads: list[dict[str, Any]]
    bridges: list[dict[str, Any]]
    sectors: list[dict[str, Any]]
    weather: list[dict[str, Any]]
    roe: dict[str, Any]
    standard_coa: str
    blue_constraints: dict[str, float]


class PlatformOut(BaseModel):
    id: str
    name: str
    side: str
    description: str
    domain: str
    category: str
    target_class: str
    mobility_class: str
    crewed: bool
    crew: int
    dismounts: int
    unit_cost_usd: float
    autonomy_levels: list[str]
    default_autonomy: str
    endurance_h: float | None
    sensors: list[dict[str, Any]]
    weapons: list[dict[str, Any]]
    tags: list[str]
    notional_fraction: float  # share of numeric params that are notional (vs sourced)
    sources: list[str]  # source ids cited


class DesignSummary(BaseModel):
    id: str
    name: str
    description: str
    n_elements: int
    n_platforms: int
    cost_usd: float
    personnel: int  # crew + dismounts of crewed platforms + C2 node staff
    personnel_forward: int  # personnel deployed east of the port (exposure)
    crewed_platforms: int
    uncrewed_platforms: int
    uncrewed_fraction: float
    within_budget: bool
    tags: list[str] = Field(default_factory=list)


class DesignOut(BaseModel):
    design: dict[str, Any]  # ForceDesign JSON
    summary: DesignSummary


class ValidationOut(BaseModel):
    valid: bool
    errors: list[str]
    warnings: list[str]
    summary: DesignSummary | None


class RunRequest(BaseModel):
    design_id: str | None = None
    design: dict[str, Any] | None = None  # inline ForceDesign (unsaved builder state)
    coa_id: str = "frontal_central"
    variant: str = "baseline"
    seed: int = 1
    fidelity: Literal["aggregate", "entity"] = "entity"
    duration_h: float | None = None
    frame_interval_s: float = 60.0
    realtime_factor: float = 0.0  # 0 = as fast as possible (frames streamed as produced)


class RunCreated(BaseModel):
    run_id: str
    ws_url: str


class EntityFrame(BaseModel):
    id: str
    unit_id: str
    name: str
    side: str
    platform: str
    domain: str
    category: str
    mobility_class: str
    crewed: bool
    x: float
    y: float
    z: float
    heading: float
    count: int
    initial: int
    status: str
    autonomy: str | None = None
    connected: bool = True


class Frame(BaseModel):
    t: float  # seconds since start
    entities: list[EntityFrame]
    effects: list[dict[str, Any]] = Field(default_factory=list)  # id, kind, owner, affects, x, y, radius_m, intensity
    links: list[dict[str, Any]] = Field(default_factory=list)  # a, b (entity/node ids), quality
    objectives: dict[str, str] = Field(default_factory=dict)  # obj id -> controller side
    engagements: list[dict[str, Any]] = Field(default_factory=list)  # shooter, target, kind, since last frame
    tracks: dict[str, list[str]] = Field(default_factory=dict)  # side -> target ids currently tracked
    sensor_footprints: list[dict[str, Any]] = Field(default_factory=list)  # id, x, y, radius_m, kind (Blue only)


class EventRecord(BaseModel):
    seq: int
    t: float
    type: str
    side: str | None
    actor: str | None
    target: str | None
    data: dict[str, Any]


class CriterionOut(BaseModel):
    key: str
    name: str
    weight: float
    score: float
    submetrics: dict[str, float]


class ScoreOut(BaseModel):
    total: float
    win: bool
    criteria: list[CriterionOut]


class RunOut(BaseModel):
    run_id: str
    status: Literal["queued", "running", "done", "error"]
    spec: dict[str, Any]
    progress: float = 0.0  # 0..1 sim time fraction
    score: ScoreOut | None = None
    metrics: dict[str, Any] | None = None
    n_events: int = 0
    n_frames: int = 0
    error: str | None = None


class WsMessage(BaseModel):
    type: Literal["meta", "frame", "events", "done", "error", "progress"]
    data: dict[str, Any]


class AAROut(BaseModel):
    run_id: str
    markdown: str
    key_moments: list[dict[str, Any]]  # t, title, detail, event_seq
    red_culminated_t: float | None
    decision_points: list[dict[str, Any]]
    losses: dict[str, Any]


class MCRequest(BaseModel):
    design_ids: list[str]
    coa_ids: list[str] | Literal["all", "standard"] = "all"
    variants: list[str] | Literal["all"] = "all"
    n_runs: int = 20  # seeds per (design, coa, variant) cell
    fidelity: Literal["aggregate", "entity"] = "aggregate"
    seed0: int = 1000
    include_resilience: bool = True  # also run degraded + scaled variants for criteria 5 & 6


class JobCreated(BaseModel):
    job_id: str
    ws_url: str


class JobOut(BaseModel):
    job_id: str
    kind: Literal["mc", "sensitivity", "optimize"]
    status: Literal["queued", "running", "done", "error", "cancelled"]
    done: int
    total: int
    message: str = ""
    result: dict[str, Any] | None = None
    created: str = ""


class DesignMCStats(BaseModel):
    design_id: str
    n: int
    mean_total: float
    ci95: list[float]
    std_total: float
    worst_variant: str
    worst_variant_mean: float
    p_win: float
    robust: bool  # wins (mean win rate >= 0.5) in the worst variant
    three_run_avg_mean: float
    three_run_avg_std: float
    three_run_avg_p10: float
    criteria_mean: dict[str, float]
    by_variant: dict[str, dict[str, float]]  # variant -> {mean_total, p_win, ...}
    by_coa: dict[str, dict[str, float]]
    histogram: dict[str, list[float]]  # bins (edges), counts
    cost_usd: float
    converged: bool
    # analytics: design-level resilience/scalability details, P(win) CI, submetric means, etc.
    extras: dict[str, Any] = Field(default_factory=dict)


class MCResults(BaseModel):
    job_id: str
    created: str
    designs: list[DesignMCStats]
    n_runs_total: int
    variants: list[str]
    coas: list[str]
    study: str = ""  # results/mc/<study>/ (analytics)


class SensitivityRequest(BaseModel):
    design_id: str
    coa_ids: list[str] | Literal["standard", "all"] = "standard"
    params: list[str] | None = None  # None => all ModelParams with assumption metadata
    method: Literal["sobol", "oat"] = "oat"
    n_base: int = 64
    runs_per_point: int = 2


class SensitivityParam(BaseModel):
    param: str
    assumption: str
    description: str
    low: float
    high: float
    score_low: float
    score_high: float
    swing: float
    S1: float | None = None
    ST: float | None = None


class SensitivityResults(BaseModel):
    job_id: str
    design_id: str
    method: str
    baseline_score: float
    params: list[SensitivityParam]  # sorted by |swing| (oat) or ST (sobol), descending


class OptimizeRequest(BaseModel):
    budget_cap_usd: float | None = None  # None => scenario cap
    generations: int = 20
    population: int = 24
    runs_per_eval: int = 6
    lam: float = 0.5  # robust objective = mean - lam * std over variants x COAs
    variants: list[str] | Literal["all"] = "all"
    coas: list[str] | Literal["all", "standard"] = "all"
    seed: int = 7
    seed_designs: list[str] = Field(default_factory=list)


class ParetoPoint(BaseModel):
    design_id: str
    robust_score: float
    mean_score: float
    cost_usd: float
    human_risk: float  # expected Blue personnel casualties
    personnel: int
    on_front: bool


class OptimizerResults(BaseModel):
    job_id: str
    created: str
    points: list[ParetoPoint]
    top_designs: list[str]


class FigureOut(BaseModel):
    name: str
    title: str
    formats: list[str]
    created: str
