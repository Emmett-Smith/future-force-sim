import type {
  AAROut,
  C2Node,
  DesignElement,
  DesignSummary,
  EventRecord,
  Fidelity,
  ForceDesign,
  Frame,
  GeorefOverlay,
  Health,
  JobKind,
  JobOut,
  MCRequest,
  MCResults,
  McRunMeta,
  OptimizeRequest,
  OptimizerResults,
  PlatformOut,
  RedCOA,
  RedOOB,
  RunOut,
  ScenarioOut,
  SensitivityRequest,
  SensitivityResults,
  ValidationOut,
  Variant,
  AdaptiveResult,
  ParamMeta,
  ProvenanceOut,
  ScenarioInfo,
  StudyInfo,
} from "../api/types";
import type { PresetId, Zone } from "../layout/panels";
import type { StepId } from "../layout/steps";
import type { GeorefMethod } from "../lib/georef";

export type LoadState = "idle" | "loading" | "ready" | "error";
export type BackendState = "unknown" | "online" | "offline";

export interface ScenarioSlice {
  backend: BackendState;
  health: Health | null;
  scenario: ScenarioOut | null;
  scenarioStatus: LoadState;
  scenarioError: string | null;
  coas: RedCOA[];
  variants: Variant[];
  redOob: RedOOB | null;
  refStatus: LoadState;
  checkHealth: () => Promise<boolean>;
  loadScenario: () => Promise<ScenarioOut | null>;
  loadReference: () => Promise<void>;
  bootstrap: () => Promise<void>;
}

export interface CatalogSlice {
  catalog: PlatformOut[];
  catalogById: Record<string, PlatformOut>;
  catalogStatus: LoadState;
  loadCatalog: () => Promise<void>;
}

export interface DesignsSlice {
  designs: DesignSummary[];
  designsStatus: LoadState;
  builder: ForceDesign | null;
  /** id of the saved design the builder was loaded from (null for new/imported) */
  builderSourceId: string | null;
  builderDirty: boolean;
  validation: ValidationOut | null;
  validating: boolean;
  selectedElementId: string | null;
  loadDesigns: () => Promise<DesignSummary[]>;
  loadDesignIntoBuilder: (id: string) => Promise<ForceDesign | null>;
  newDesign: () => void;
  setBuilder: (d: ForceDesign, sourceId: string | null, dirty?: boolean) => void;
  patchBuilder: (p: Partial<ForceDesign>) => void;
  upsertElement: (el: DesignElement, replaceId?: string) => void;
  removeElement: (id: string) => void;
  upsertC2Node: (n: C2Node, replaceId?: string) => void;
  removeC2Node: (id: string) => void;
  selectElement: (id: string | null) => void;
  validateBuilder: () => Promise<void>;
  /** Save the builder design under its id (asks before overwriting). Resolves true when saved. */
  saveBuilder: () => Promise<boolean>;
  /**
   * Interactive save. "save" keeps the chosen id (409 -> confirm overwrite dialog); "saveAs" asks for
   * a new id and saves a copy. Resolves with the saved id, or null when cancelled/failed.
   */
  saveDesignInteractive: (mode: "save" | "saveAs") => Promise<string | null>;
  /** dialog state driven by saveDesignInteractive (rendered by components/builder/SaveDialogs.tsx) */
  saveDialog: SaveDialogState | null;
  /** dialog buttons: overwrite / switch to Save As / submit a new id / cancel */
  answerSaveDialog: (a: SaveDialogAnswer) => Promise<void>;
}

export type SaveDialogState =
  | { kind: "conflict"; id: string; saveAs: boolean; busy?: boolean; error?: string }
  | { kind: "saveAs"; suggestedId: string; suggestedName: string; busy?: boolean; error?: string };

export type SaveDialogAnswer =
  | { action: "overwrite" }
  | { action: "toSaveAs" }
  | { action: "submitSaveAs"; id: string; name: string }
  | { action: "cancel" };

export type CoaMode = "standard" | "specific" | "adaptive";
export type RunPhase = "idle" | "starting" | "streaming" | "done" | "error";

export interface RunSettings {
  coaMode: CoaMode;
  coaId: string;
  variant: string;
  seed: number;
  fidelity: Fidelity;
  frameIntervalS: number;
}

export interface RunSlice {
  runSettings: RunSettings;
  runId: string | null;
  runPhase: RunPhase;
  runError: string | null;
  runProgress: number;
  runMeta: Record<string, unknown> | null;
  runOut: RunOut | null;
  runLabel: string;
  frames: Frame[];
  events: EventRecord[];
  aar: AAROut | null;
  aarStatus: LoadState;
  playhead: number;
  playing: boolean;
  speed: number;
  followLive: boolean;
  selectedEntityId: string | null;
  setRunSettings: (p: Partial<RunSettings>) => void;
  effectiveCoaId: () => string | null;
  startReplay: () => Promise<void>;
  /** Viewer mode: load one of the precomputed replays (data/replays/index.json) onto the map/timeline. */
  loadPrecomputedReplay: (runId?: string) => Promise<void>;
  stopStream: () => void;
  loadRunArtifacts: (runId: string) => Promise<void>;
  setPlayhead: (t: number) => void;
  setPlaying: (p: boolean) => void;
  setSpeed: (s: number) => void;
  setFollowLive: (f: boolean) => void;
  selectEntity: (id: string | null) => void;
  runDuration: () => number;
}

export interface JobsSlice {
  trackedJobs: Record<string, JobOut>;
  jobList: JobOut[];
  mc: MCResults | null;
  sens: SensitivityResults | null;
  opt: OptimizerResults | null;
  latestStatus: LoadState;
  launchMc: (r: MCRequest) => Promise<string | null>;
  launchSensitivity: (r: SensitivityRequest) => Promise<string | null>;
  launchOptimize: (r: OptimizeRequest) => Promise<string | null>;
  watchJob: (jobId: string, kind: JobKind, wsPath?: string) => void;
  waitForJob: (jobId: string) => Promise<JobOut>;
  refreshJobs: () => Promise<void>;
  loadLatest: () => Promise<void>;
  activeJob: (kind: JobKind) => JobOut | null;
}

export type LeftTab = "builder" | "redcoa" | "georef";
export type RightTab = "mc" | "sens" | "opt" | "dsm" | "export";
export type BottomTab = "events" | "aar";

export const LAYER_KEYS = [
  "terrain",
  "sectors",
  "phaseLines",
  "objectives",
  "routes",
  "roads",
  "positions",
  "units",
  "trails",
  "engagements",
  "sensors",
  "effects",
  "links",
  "labels",
] as const;
export type LayerKey = (typeof LAYER_KEYS)[number];

export type QsStepState = "pending" | "running" | "done" | "error" | "skipped";

export interface QuickStartState {
  running: boolean;
  steps: QsStepState[];
  message: string;
  error: string | null;
  jobId: string | null;
}

export interface UiSlice {
  leftTab: LeftTab;
  rightTab: RightTab;
  bottomTab: BottomTab;
  layers: Record<LayerKey, boolean>;
  quickStartOpen: boolean;
  quickStart: QuickStartState;
  mcFocus: string | null;
  setLeftTab: (t: LeftTab) => void;
  setRightTab: (t: RightTab) => void;
  setBottomTab: (t: BottomTab) => void;
  toggleLayer: (k: LayerKey) => void;
  setQuickStartOpen: (o: boolean) => void;
  setMcFocus: (id: string | null) => void;
  runQuickStart: () => Promise<void>;
}

export interface OverlayView {
  visible: boolean;
  opacity: number;
}

/** A control point being edited: image pixel (px, py) and/or scenario metres (x, y). */
export interface DraftPoint {
  px?: number;
  py?: number;
  x?: number;
  y?: number;
}

export interface GeorefDraft {
  file: File;
  /** object URL of the uploaded image (revoked on clear) */
  imageUrl: string;
  filename: string;
  name: string;
  width: number;
  height: number;
  method: GeorefMethod;
  points: DraftPoint[];
  preview: boolean;
  opacity: number;
  saving: boolean;
}

export interface GeorefSlice {
  overlays: GeorefOverlay[];
  overlaysStatus: LoadState;
  overlayViews: Record<string, OverlayView>;
  georefDraft: GeorefDraft | null;
  /** index of the draft control point awaiting a click on the sim map (null = not picking) */
  mapPick: number | null;
  loadOverlays: () => Promise<void>;
  overlayView: (id: string) => OverlayView;
  setOverlayView: (id: string, p: Partial<OverlayView>) => void;
  deleteOverlay: (id: string) => Promise<void>;
  startDraft: (file: File) => Promise<void>;
  patchDraft: (p: Partial<GeorefDraft>) => void;
  setDraftPoint: (i: number, p: DraftPoint) => void;
  /** appends a point and returns its index */
  addDraftPoint: (p?: DraftPoint) => number;
  removeDraftPoint: (i: number) => void;
  clearDraft: () => void;
  saveDraft: () => Promise<boolean>;
  setMapPick: (i: number | null) => void;
}

export interface AnalysisRun {
  jobId: string;
  designId: string;
  startedAt: number;
}

export interface RunAnalysisOpts {
  designId?: string;
  seeds?: number;
  coas?: MCRequest["coa_ids"];
  variants?: MCRequest["variants"];
  goToResults?: boolean;
}

export interface WorkstationSlice {
  step: StepId;
  visited: StepId[];
  preset: PresetId;
  /** "<preset>:<zone>" -> active panel id */
  activeTabs: Record<string, string>;
  /** user re-docking: preset -> panel id -> zone */
  dock: Partial<Record<PresetId, Record<string, Zone>>>;
  expertMode: boolean;
  tourOpen: boolean;
  tourStep: number;
  helpDrawer: "glossary" | "help" | null;
  scenarios: ScenarioInfo[];
  scenariosStatus: LoadState;
  switchingScenario: boolean;
  provenance: ProvenanceOut | null;
  params: ParamMeta[];
  paramOverrides: Record<string, number | boolean>;
  studies: StudyInfo[];
  /** every saved Monte Carlo result (GET /api/mc/runs), newest first */
  mcRuns: McRunMeta[];
  /** keyed by study id or "run:<run_id>" */
  studyCache: Record<string, MCResults>;
  compareIds: string[];
  /** "latest" or a study id */
  compareSource: string;
  adaptive: AdaptiveResult[];
  adaptiveStatus: LoadState;
  analysis: AnalysisRun | null;
  goStep: (id: StepId) => void;
  setPreset: (p: PresetId) => void;
  setActiveTab: (preset: PresetId, zone: Zone, id: string) => void;
  focusPanel: (id: string) => void;
  zoneOf: (id: string, preset: PresetId) => Zone | null;
  dockPanel: (preset: PresetId, id: string, zone: Zone) => void;
  resetDock: () => void;
  setExpertMode: (on: boolean) => void;
  openTour: () => void;
  setTourStep: (i: number) => void;
  closeTour: (completed?: boolean) => void;
  tourDone: () => boolean;
  setHelpDrawer: (d: "glossary" | "help" | null) => void;
  loadScenarios: () => Promise<void>;
  selectScenario: (id: string) => Promise<boolean>;
  loadProvenance: () => Promise<void>;
  loadParams: () => Promise<void>;
  setParamOverride: (k: string, v: number | boolean | null) => void;
  clearParamOverrides: () => void;
  loadStudies: () => Promise<void>;
  loadMcRuns: () => Promise<void>;
  loadStudy: (id: string) => Promise<MCResults | null>;
  setCompare: (ids: string[], source?: string) => void;
  loadAdaptive: () => Promise<void>;
  runAnalysis: (opts?: RunAnalysisOpts) => Promise<string | null>;
  /** after a reload: keep following the analysis job started before it (sessionStorage) */
  followAnalysis: (goToResults?: boolean) => void;
}

export type AppState = ScenarioSlice &
  CatalogSlice &
  DesignsSlice &
  RunSlice &
  JobsSlice &
  UiSlice &
  GeorefSlice &
  WorkstationSlice;
