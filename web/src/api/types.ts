/**
 * TypeScript mirror of the API contract in `sim/api/schema.py` (API_VERSION 1.0.0) plus the
 * JSON shapes of the core YAML schemas in `sim/core/schemas.py` that the API returns verbatim
 * (ForceDesign, RedCOA, RedOOB, Variant) and the enums in `sim/core/contracts.py`.
 *
 * Keep field names and optionality IDENTICAL to the Python models. Python `X | None = None`
 * maps to `X | null` (optional `?` when the field has a default and may be omitted in requests).
 */

export const API_VERSION = "1.0.0";

// ------------------------------------------------------------------------------------------
// Enums (sim/core/contracts.py)
// ------------------------------------------------------------------------------------------

export type Side = "blue" | "red" | "neutral";
export type Fidelity = "aggregate" | "entity";
export type Domain = "land" | "air" | "sea" | "subsurface" | "space" | "cyber";
export type Category =
  | "maneuver"
  | "recon"
  | "isr"
  | "fires"
  | "strike"
  | "air_defense"
  | "c_uas"
  | "ew"
  | "cyber"
  | "c2"
  | "logistics"
  | "engineer"
  | "maritime"
  | "space";
export type MobilityClass =
  | "static"
  | "foot"
  | "wheeled"
  | "tracked"
  | "rotary"
  | "fixed_wing"
  | "uas"
  | "surface_vessel"
  | "subsurface";
export type AutonomyLevel =
  | "human_directed"
  | "human_in_the_loop"
  | "human_on_the_loop"
  | "autonomous_within_constraints";
export type LostLinkBehavior = "continue_last_order" | "return_to_base" | "hold" | "autonomous_engage_within_roe";
export type CommandRelationship = "OPCON" | "TACON" | "ADCON" | "DS" | "GS" | "SUPPORT" | "ORGANIC";
export type MissionKind =
  | "defend"
  | "screen"
  | "strike"
  | "reserve"
  | "counterattack"
  | "patrol"
  | "air_defense"
  | "ew_support"
  | "c2"
  | "sustain"
  | "obstacle"
  | "attack"
  | "move"
  | "withdraw";
export type EffectKind =
  | "jamming_comms"
  | "jamming_gnss"
  | "pnt_degraded"
  | "satcom_outage"
  | "space_isr_pass"
  | "cyber_c2"
  | "obstacle"
  | "sea_mines"
  | "smoke"
  | "decoy";
export type EntityStatus =
  | "active"
  | "moving"
  | "defending"
  | "engaging"
  | "halted"
  | "reserve"
  | "culminated"
  | "withdrawing"
  | "rtb"
  | "grounded"
  | "lost_link"
  | "out_of_supply"
  | "destroyed";
export type EventType =
  | "ScenarioStart"
  | "ScenarioEnd"
  | "Detected"
  | "TrackLost"
  | "TrackShared"
  | "Engaged"
  | "Damaged"
  | "Destroyed"
  | "Suppressed"
  | "OrderIssued"
  | "OrderReceived"
  | "CommsLost"
  | "CommsRestored"
  | "ObjectiveStatus"
  | "PhaseLineCrossed"
  | "DecisionPoint"
  | "UnitCulminated"
  | "Arrived"
  | "Launched"
  | "Recovered"
  | "Resupplied"
  | "SupplyExhausted"
  | "PlatformFailure"
  | "EffectStarted"
  | "EffectEnded"
  | "Weather"
  | "Note";

export const AUTONOMY_LEVELS: AutonomyLevel[] = [
  "human_directed",
  "human_in_the_loop",
  "human_on_the_loop",
  "autonomous_within_constraints",
];
export const AUTONOMY_LABEL: Record<AutonomyLevel, string> = {
  human_directed: "Human-directed",
  human_in_the_loop: "Human-in-the-loop",
  human_on_the_loop: "Human-on-the-loop",
  autonomous_within_constraints: "Autonomous (within constraints)",
};
export const MISSION_KINDS: MissionKind[] = [
  "defend",
  "screen",
  "strike",
  "reserve",
  "counterattack",
  "patrol",
  "air_defense",
  "ew_support",
  "c2",
  "sustain",
  "obstacle",
  "move",
  "withdraw",
  "attack",
];
export const COMMAND_RELATIONSHIPS: CommandRelationship[] = ["OPCON", "TACON", "ADCON", "DS", "GS", "SUPPORT", "ORGANIC"];
export const LOST_LINK_BEHAVIORS: LostLinkBehavior[] = [
  "continue_last_order",
  "return_to_base",
  "hold",
  "autonomous_engage_within_roe",
];
export const DOMAINS: Domain[] = ["land", "air", "sea", "subsurface", "space", "cyber"];

/** Cycle 2 published weights (contracts.CYCLE2_WEIGHTS). DO NOT CHANGE. */
export const CYCLE2_WEIGHTS: Record<string, number> = {
  mission_accomplishment: 0.5,
  human_risk_survivability: 0.15,
  resource_efficiency: 0.1,
  speed_responsiveness: 0.1,
  resilience: 0.1,
  force_efficiency_scalability: 0.05,
};
export const CYCLE2_NAMES: Record<string, string> = {
  mission_accomplishment: "Mission Accomplishment",
  human_risk_survivability: "Human Risk & Force Survivability",
  resource_efficiency: "Resource Efficiency",
  speed_responsiveness: "Speed & Responsiveness",
  resilience: "Resilience",
  force_efficiency_scalability: "Force Efficiency & Scalability",
};

// ------------------------------------------------------------------------------------------
// sim/api/schema.py
// ------------------------------------------------------------------------------------------

export type XY = [number, number];

export interface Health {
  status: "ok";
  version: string;
  contracts_version: string;
}

export interface LonLat {
  lon: number;
  lat: number;
}

/** Scenario geometry objects are passed through as dicts; these are their known shapes. */
export interface ObjectiveDict {
  id: string;
  name: string;
  kind: "camp" | "port" | "infrastructure" | "city" | "crossing";
  pos: XY;
  radius_m: number;
  weight: number;
  description?: string;
}
export interface PhaseLineDict {
  id: string;
  name: string;
  order: number;
  points: XY[];
}
export type NamedPositionKind =
  | "battle_position"
  | "observation_post"
  | "firing_point"
  | "launch_site"
  | "berth"
  | "patrol_box"
  | "command_post"
  | "relay"
  | "obstacle_site"
  | "assembly_area"
  | "supply_point"
  | "air_defense_site";
export interface NamedPositionDict {
  id: string;
  name: string;
  kind: NamedPositionKind;
  pos: XY;
  sector: string | null;
  radius_m: number;
  description?: string;
}
export interface RouteDict {
  id: string;
  name: string;
  kind: "road" | "cross_country" | "sea" | "air";
  axis: "north" | "central" | "south" | "littoral";
  points: XY[];
  description?: string;
}
export interface RoadDict {
  id: string;
  name: string;
  road_class: "highway" | "secondary" | "track";
  points: XY[];
}
export interface BridgeDict {
  id: string;
  name: string;
  pos: XY;
  road: string | null;
  can_be_destroyed: boolean;
}
export interface SectorDict {
  id: string;
  name: string;
  polygon: XY[];
}
export interface WeatherPointDict {
  t_h: number;
  visibility_km: number;
  ceiling_m: number;
  wind_mps: number;
  precip: "none" | "light" | "moderate" | "heavy" | "fog";
  temp_c: number;
  sea_state: number;
}
export interface LandCoverDict {
  id: string;
  code: number;
  color: string;
  [k: string]: unknown;
}

export interface ScenarioOut {
  id: string;
  name: string;
  description: string;
  notional: boolean;
  start_time: string;
  duration_h: number;
  georef: { sw_lon: number; sw_lat: number; notional?: boolean; note?: string; [k: string]: unknown };
  extent: { width_m: number; height_m: number; [k: string]: number };
  bounds_lonlat: number[][]; // [[w,s],[e,n]]
  terrain_image_url: string; // "/api/scenario/terrain.png"
  terrain_image_corners: number[][]; // [[lon,lat] TL, TR, BR, BL]
  landcover_classes: LandCoverDict[];
  objectives: ObjectiveDict[];
  phase_lines: PhaseLineDict[];
  named_positions: NamedPositionDict[];
  routes: RouteDict[];
  roads: RoadDict[];
  bridges: BridgeDict[];
  sectors: SectorDict[];
  weather: WeatherPointDict[];
  roe: Record<string, unknown>;
  standard_coa: string;
  blue_constraints: Record<string, number>;
}

export interface PlatformOut {
  id: string;
  name: string;
  side: string;
  description: string;
  domain: Domain;
  category: Category;
  target_class: string;
  mobility_class: MobilityClass;
  crewed: boolean;
  crew: number;
  dismounts: number;
  unit_cost_usd: number;
  autonomy_levels: AutonomyLevel[];
  default_autonomy: AutonomyLevel;
  endurance_h: number | null;
  sensors: Record<string, unknown>[];
  weapons: Record<string, unknown>[];
  tags: string[];
  notional_fraction: number;
  sources: string[];
}

export interface DesignSummary {
  id: string;
  name: string;
  description: string;
  n_elements: number;
  n_platforms: number;
  cost_usd: number;
  personnel: number;
  personnel_forward: number;
  crewed_platforms: number;
  uncrewed_platforms: number;
  uncrewed_fraction: number;
  within_budget: boolean;
  tags: string[];
}

export interface DesignOut {
  design: ForceDesign;
  summary: DesignSummary;
}

export interface ValidationOut {
  valid: boolean;
  errors: string[];
  warnings: string[];
  summary: DesignSummary | null;
}

export interface RunRequest {
  design_id?: string | null;
  design?: ForceDesign | null;
  coa_id?: string;
  variant?: string;
  seed?: number;
  fidelity?: Fidelity;
  duration_h?: number | null;
  frame_interval_s?: number;
  realtime_factor?: number;
}

export interface RunCreated {
  run_id: string;
  ws_url: string;
}

export interface EntityFrame {
  id: string;
  unit_id: string;
  name: string;
  side: string;
  platform: string;
  domain: string;
  category: string;
  mobility_class: string;
  crewed: boolean;
  x: number;
  y: number;
  z: number;
  heading: number;
  count: number;
  initial: number;
  status: string;
  autonomy: string | null;
  connected: boolean;
}

/** Frame.effects item: id, kind, owner, affects, x, y, radius_m, intensity. */
export interface EffectDict {
  id: string;
  kind: EffectKind | string;
  owner: string;
  affects: string;
  x?: number | null;
  y?: number | null;
  radius_m?: number;
  intensity: number;
  [k: string]: unknown;
}
/** Frame.links item: a, b (entity/node ids), quality. */
export interface LinkDict {
  a: string;
  b: string;
  quality: number;
  [k: string]: unknown;
}
/** Frame.engagements item: shooter, target, kind (since last frame). */
export interface EngagementDict {
  shooter: string;
  target: string;
  kind: string;
  [k: string]: unknown;
}
/** Frame.sensor_footprints item: id, x, y, radius_m, kind (Blue only). */
export interface SensorFootprintDict {
  id: string;
  x: number;
  y: number;
  radius_m: number;
  kind: string;
  [k: string]: unknown;
}

export interface Frame {
  t: number;
  entities: EntityFrame[];
  effects: EffectDict[];
  links: LinkDict[];
  objectives: Record<string, string>;
  engagements: EngagementDict[];
  tracks: Record<string, string[]>;
  sensor_footprints: SensorFootprintDict[];
}

export interface EventRecord {
  seq: number;
  t: number;
  type: EventType | string;
  side: string | null;
  actor: string | null;
  target: string | null;
  data: Record<string, unknown>;
}

export interface CriterionOut {
  key: string;
  name: string;
  weight: number;
  score: number;
  submetrics: Record<string, number>;
}

export interface ScoreOut {
  total: number;
  win: boolean;
  criteria: CriterionOut[];
}

export type RunStatus = "queued" | "running" | "done" | "error";

export interface RunOut {
  run_id: string;
  status: RunStatus;
  spec: Record<string, unknown>;
  progress: number;
  score: ScoreOut | null;
  metrics: Record<string, unknown> | null;
  n_events: number;
  n_frames: number;
  error: string | null;
}

export type WsMessageType = "meta" | "frame" | "events" | "done" | "error" | "progress";

export interface WsMessage {
  type: WsMessageType;
  data: Record<string, unknown>;
}

export interface AAROut {
  run_id: string;
  markdown: string;
  key_moments: { t: number; title: string; detail: string; event_seq?: number | null; [k: string]: unknown }[];
  red_culminated_t: number | null;
  decision_points: Record<string, unknown>[];
  losses: Record<string, unknown>;
}

export interface MCRequest {
  design_ids: string[];
  coa_ids?: string[] | "all" | "standard";
  variants?: string[] | "all";
  n_runs?: number;
  fidelity?: Fidelity;
  seed0?: number;
  include_resilience?: boolean;
}

export interface JobCreated {
  job_id: string;
  ws_url: string;
}

export type JobKind = "mc" | "sensitivity" | "optimize";
export type JobStatus = "queued" | "running" | "done" | "error" | "cancelled";

export interface JobOut {
  job_id: string;
  kind: JobKind;
  status: JobStatus;
  done: number;
  total: number;
  message: string;
  result: Record<string, unknown> | null;
  created: string;
}

export interface DesignMCStats {
  design_id: string;
  n: number;
  mean_total: number;
  ci95: number[];
  std_total: number;
  worst_variant: string;
  worst_variant_mean: number;
  p_win: number;
  robust: boolean;
  three_run_avg_mean: number;
  three_run_avg_std: number;
  three_run_avg_p10: number;
  criteria_mean: Record<string, number>;
  by_variant: Record<string, Record<string, number>>;
  by_coa: Record<string, Record<string, number>>;
  histogram: Record<string, number[]>; // bins (edges), counts
  cost_usd: number;
  converged: boolean;
  /** analytics: design-level resilience/scalability details, P(win) CI, submetric means, etc. */
  extras?: Record<string, unknown>;
}

export interface MCResults {
  job_id: string;
  created: string;
  designs: DesignMCStats[];
  n_runs_total: number;
  variants: string[];
  coas: string[];
  /** results/mc/<study>/ (analytics) */
  study?: string;
  /** who/when/which scenario (present on /api/mc/latest and /api/mc/runs/{id}) */
  run_meta?: McRunMeta;
  /** results/mc/runs/<run_id>.json (relative to results/mc) */
  run_file?: string;
}

/** One saved Monte Carlo result (GET /api/mc/runs, newest first). Every MC result is kept. */
export interface McRunMeta {
  run_id: string;
  study: string;
  scenario_id: string;
  created: string;
  user: string;
  designs: string[];
  coas?: string[];
  variants?: string[];
  n_runs?: number;
  job_id?: string | null;
}

export interface SensitivityRequest {
  design_id: string;
  coa_ids?: string[] | "standard" | "all";
  params?: string[] | null;
  method?: "sobol" | "oat";
  n_base?: number;
  runs_per_point?: number;
}

export interface SensitivityParam {
  param: string;
  assumption: string;
  description: string;
  low: number;
  high: number;
  score_low: number;
  score_high: number;
  swing: number;
  S1: number | null;
  ST: number | null;
}

export interface SensitivityResults {
  job_id: string;
  design_id: string;
  method: string;
  baseline_score: number;
  params: SensitivityParam[];
}

/** One saved sensitivity result file (GET /api/sensitivity/saved, newest first). */
export interface SensitivitySaved {
  name: string;
  design_id: string;
  method: string;
  baseline_score: number;
  n_params: number;
  modified: string;
}

export interface OptimizeRequest {
  budget_cap_usd?: number | null;
  generations?: number;
  population?: number;
  runs_per_eval?: number;
  lam?: number;
  variants?: string[] | "all";
  coas?: string[] | "all" | "standard";
  seed?: number;
  seed_designs?: string[];
}

export interface ParetoPoint {
  design_id: string;
  robust_score: number;
  mean_score: number;
  cost_usd: number;
  human_risk: number;
  personnel: number;
  on_front: boolean;
}

export interface OptimizerResults {
  job_id: string;
  created: string;
  points: ParetoPoint[];
  top_designs: string[];
}

export interface FigureOut {
  name: string;
  title: string;
  formats: string[];
  created: string;
}

// ------------------------------------------------------------------------------------------
// sim/core/schemas.py JSON shapes (ForceDesign, RedCOA, RedOOB, Variant)
// ------------------------------------------------------------------------------------------

/** Exactly one of named / xy / sector. */
export interface PositionRef {
  named?: string | null;
  xy?: XY | null;
  sector?: string | null;
  spread_m?: number;
}

export interface DesignElement {
  id: string;
  name?: string | null;
  platform: string;
  quantity: number;
  autonomy?: AutonomyLevel | null;
  lost_link?: LostLinkBehavior | null;
  mission: MissionKind;
  position: PositionRef;
  start?: PositionRef | null;
  area?: string | null;
  parent?: string | null;
  relationship?: CommandRelationship;
  reserve?: boolean;
  notes?: string;
}

export type C2NodeKind = "main_cp" | "tac_cp" | "relay" | "fires_cell" | "ship" | "aerostat";
export const C2_NODE_KINDS: C2NodeKind[] = ["main_cp", "tac_cp", "relay", "fires_cell", "ship", "aerostat"];

export interface C2Node {
  id: string;
  name: string;
  kind: C2NodeKind;
  position: PositionRef;
  platform?: string | null;
  parent?: string | null;
  redundancy?: number;
}

export type TriggerKind =
  | "phase_line_crossed"
  | "enemy_in_sector"
  | "objective_threatened"
  | "objective_lost"
  | "isr_coverage_below"
  | "blue_strength_below"
  | "red_strength_below"
  | "comms_degraded"
  | "c2_node_lost"
  | "time_elapsed";

export interface Trigger {
  kind: TriggerKind;
  params?: Record<string, unknown>;
}

export type ActionKind =
  | "commit_reserve"
  | "retask_isr"
  | "set_autonomy"
  | "shift_fires"
  | "reposition"
  | "withdraw"
  | "activate_obstacle"
  | "relocate_c2"
  | "emcon"
  | "none";

export interface Action {
  kind: ActionKind;
  params?: Record<string, unknown>;
}

export interface DecisionOption {
  id: string;
  name: string;
  description?: string;
  actions?: Action[];
  when?: Record<string, unknown>;
}

export interface DecisionPoint {
  id: string;
  name: string;
  description?: string;
  trigger: Trigger;
  authority: string;
  decision_time_s?: number;
  options: DecisionOption[];
  default_option: string;
  contingency?: string;
  once?: boolean;
}

export interface ForceDesign {
  id: string;
  name: string;
  description?: string;
  author?: string;
  version?: string;
  concept?: string;
  c2_nodes?: C2Node[];
  elements: DesignElement[];
  decision_points?: DecisionPoint[];
  tags?: string[];
}

export interface RedUnit {
  id: string;
  name: string;
  platform: string;
  quantity: number;
  role: string;
  echelon?: string;
  parent?: string | null;
  start: PositionRef;
  enabler?: boolean;
  notes?: string;
}

export interface RedOOB {
  id: string;
  name: string;
  description?: string;
  notional?: boolean;
  units: RedUnit[];
  provenance?: Record<string, unknown>;
}

export interface Feint {
  route: string;
  fraction: number;
  t_offset_h?: number;
}

export interface RedCOA {
  id: string;
  name: string;
  description?: string;
  main_axis: string;
  force_split: Record<string, number>;
  reserve_fraction?: number;
  h_hour_h?: number;
  attack_type?: "hasty" | "deliberate";
  prep_fires_h?: number;
  ew_intensity?: number;
  uas_intensity?: number;
  cyber_intensity?: number;
  maritime_intensity?: number;
  feint?: Feint | null;
  objective_priority?: string[];
  speed_mult?: number;
  breakpoint?: number | null;
  commit_reserve_on?: string;
  tags?: string[];
}

export interface Variant {
  id: string;
  name: string;
  description: string;
  rationale: string;
  overrides: Record<string, number | boolean>;
  /** calibration excursion: only run when picked, never part of "all" */
  excursion?: boolean;
}

/** Georeferenced map-image overlay (sim/api/routes_georef.py; planning aid, not in schema.py). */
export interface GeorefOverlay {
  id: string;
  name: string;
  filename?: string | null;
  image_ext: "png" | "jpg";
  image_width: number;
  image_height: number;
  image_url: string;
  created: number;
  control_points: { px: number; py: number; x: number; y: number; label?: string }[];
  method: "affine" | "projective";
  coeffs: number[];
  residuals_m: number[];
  rms_m: number;
  max_residual_m: number;
  /** TL, TR, BR, BL image corners in scenario local metres */
  corners_xy: [number, number][];
  warnings: string[];
  opacity: number;
}

// ------------------------------------------------------------------------------------------
// sim/api/routes_workstation.py (workstation helper routes; additive)
// ------------------------------------------------------------------------------------------

export interface ScenarioInfo {
  id: string;
  name: string;
  description: string;
  notional: boolean;
  official: boolean;
  active: boolean;
  loads: boolean;
  duration_h?: number;
  standard_coa?: string;
  n_objectives?: number;
  n_phase_lines?: number;
  n_provenance?: number;
  n_assumptions?: number;
  n_sourced?: number;
}

export interface ProvenanceItem {
  key: string;
  kind: "source" | "assumption" | "notional";
  source: string | null;
  notional: boolean;
  assumption: boolean;
  rationale: string | null;
  note: string | null;
}

export interface ProvenanceOut {
  scenario_id: string;
  notional: boolean;
  items: ProvenanceItem[];
}

export interface ParamMeta {
  param: string;
  default: number | boolean;
  description: string;
  assumption: string;
  bounds: [number, number];
  rationale: string;
  source: string | null;
  notional: boolean;
  group: string;
}

export interface StudyInfo {
  study: string;
  created: string;
  n_runs_total: number;
  designs: string[];
  variants: string[];
  coas: string[];
}

export interface AdaptiveResult {
  set: string;
  file: string;
  design: string;
  standard_coa: string;
  standard_score: number;
  worst_score: number;
  worst_coa: RedCOA | null;
  evaluations: number;
  seeds_per_eval: number;
  wall_s: number;
  history: { eval: number; coa_id: string; score: number; best: number; main_axis: string; h_hour_h: number; attack_type: string; ew_intensity: number; uas_intensity: number }[];
}

export interface ExpertRunRequest extends RunRequest {
  param_overrides: Record<string, number | boolean>;
}
