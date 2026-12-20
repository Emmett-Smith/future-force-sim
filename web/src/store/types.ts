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
} from "../api/types";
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
  saveBuilder: () => Promise<boolean>;
}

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

export type AppState = ScenarioSlice & CatalogSlice & DesignsSlice & RunSlice & JobsSlice & UiSlice & GeorefSlice;
