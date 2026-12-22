/**
 * PANEL / VIEW REGISTRY — the single place that says which views exist and where they dock.
 *
 * To add a view: import it lazily and append a `PanelDef` to `PANELS`. Nothing else needs editing —
 * the workspace (src/layout/Workspace.tsx) groups the registry by preset and zone and renders each
 * zone as a tab strip. Users can re-dock any tab to another zone (tab right-click / "move" menu);
 * that override is remembered per preset in localStorage.
 *
 *   id        stable unique id (used by step navigation, the tour, tests: data-testid="tab-<id>")
 *   title     tab label (short, plain English)
 *   icon      Blueprint icon name
 *   component React component (default export, lazy is fine); rendered inside a full-height pane
 *   presets   which layout presets show it, and in which zone: left | center | right | bottom
 *   order     sort key inside a zone (lower first; default 50)
 *   help      optional key into src/content/help.ts (tooltip on the tab)
 *   expertOnly only shown when Expert mode is on
 *
 * Presets: planner (map + builder), analyst (results + sensitivity), spaceew (globe + timelines),
 * briefing (clean full-screen map for screenshots).
 */
import type { IconName } from "@blueprintjs/icons";
import { lazy, type ComponentType } from "react";

export type PresetId = "planner" | "analyst" | "spaceew" | "briefing";
export type Zone = "left" | "center" | "right" | "bottom";

export interface PanelDef {
  id: string;
  title: string;
  icon: IconName;
  component: ComponentType;
  presets: Partial<Record<PresetId, Zone>>;
  order?: number;
  help?: string;
  expertOnly?: boolean;
}

export interface PresetDef {
  id: PresetId;
  title: string;
  icon: IconName;
  description: string;
}

export const PRESETS: PresetDef[] = [
  { id: "planner", title: "Planner", icon: "map", description: "Map + force builder + run controls" },
  { id: "analyst", title: "Analyst", icon: "chart", description: "Results, comparison, sensitivity, Pareto" },
  { id: "spaceew", title: "Space / EW", icon: "satellite", description: "Globe, space and EW timelines" },
  { id: "briefing", title: "Briefing", icon: "presentation", description: "Clean full-screen map for screenshots" },
];

const MapView = lazy(() => import("../components/map/MapView"));
// multi-view workspace (views agent): globe, side profile, Space & EW
const GlobeView = lazy(() => import("../components/globe/GlobeView"));
const ProfileView = lazy(() => import("../components/map/ProfileView"));
const SpaceEwPanel = lazy(() => import("../components/globe/SpaceEwPanel"));
const ForceBuilder = lazy(() => import("../components/builder/ForceBuilder"));
const RedCoaPanel = lazy(() => import("../components/RedCoaPanel"));
const GeorefPanel = lazy(() => import("../components/GeorefPanel"));
const MonteCarloPanel = lazy(() => import("../components/analysis/MonteCarloPanel"));
const SensitivityPanel = lazy(() => import("../components/analysis/SensitivityPanel"));
const OptimizerPanel = lazy(() => import("../components/analysis/OptimizerPanel"));
const DecisionSupportPanel = lazy(() => import("../components/analysis/DecisionSupportPanel"));
const ExportPanel = lazy(() => import("../components/analysis/ExportPanel"));
const EventLog = lazy(() => import("../components/EventLog"));
const AarPanel = lazy(() => import("../components/AarPanel"));
const StoryPanel = lazy(() => import("../components/StoryPanel"));
const ScenarioPanel = lazy(() => import("../components/panels/ScenarioPanel"));
const RunPanel = lazy(() => import("../components/panels/RunPanel"));
const ResultsPanel = lazy(() => import("../components/panels/ResultsPanel"));
const ComparePanel = lazy(() => import("../components/panels/ComparePanel"));
const WorstCaseRedPanel = lazy(() => import("../components/panels/WorstCaseRedPanel"));
const TranslationLossPanel = lazy(() => import("../components/panels/TranslationLossPanel"));
const FinalProductsPanel = lazy(() => import("../components/panels/FinalProductsPanel"));
const ExpertParamsPanel = lazy(() => import("../components/panels/ExpertParamsPanel"));

export const PANELS: PanelDef[] = [
  // ---- left
  { id: "scenario", title: "Scenario", icon: "globe-network", component: ScenarioPanel, presets: { planner: "left" }, order: 10, help: "step_scenario" },
  { id: "builder", title: "Force Builder", icon: "build", component: ForceBuilder, presets: { planner: "left" }, order: 20, help: "step_builder" },
  { id: "georef", title: "Georeference", icon: "map-create", component: GeorefPanel, presets: { planner: "left" }, order: 90, help: "georef", expertOnly: true },
  { id: "run", title: "Run", icon: "play", component: RunPanel, presets: { planner: "right", analyst: "left" }, order: 10, help: "step_run" },
  { id: "params", title: "Model Parameters", icon: "settings", component: ExpertParamsPanel, presets: { analyst: "left", planner: "right" }, order: 80, help: "expert_mode", expertOnly: true },
  // ---- center
  { id: "map", title: "Map", icon: "map", component: MapView, presets: { planner: "center", spaceew: "center", briefing: "center" }, order: 10, help: "map" },
  { id: "results", title: "Results", icon: "timeline-bar-chart", component: ResultsPanel, presets: { analyst: "center", planner: "right" }, order: 10, help: "step_results" },
  { id: "compare", title: "Compare", icon: "comparison", component: ComparePanel, presets: { analyst: "center" }, order: 20, help: "step_compare" },
  { id: "sens", title: "Sensitivity", icon: "horizontal-bar-chart", component: SensitivityPanel, presets: { analyst: "center" }, order: 30, help: "sensitivity" },
  { id: "pareto", title: "Pareto / Optimizer", icon: "scatter-plot", component: OptimizerPanel, presets: { analyst: "center" }, order: 40, help: "pareto" },
  { id: "worstred", title: "Worst-case Red", icon: "warning-sign", component: WorstCaseRedPanel, presets: { analyst: "center" }, order: 50, help: "worst_case_red" },
  { id: "translation", title: "Translation Loss", icon: "translate", component: TranslationLossPanel, presets: { analyst: "center" }, order: 60, help: "translation_loss" },
  { id: "products", title: "Final products", icon: "box", component: FinalProductsPanel, presets: { analyst: "center" }, order: 70, help: "step_products" },
  // ---- right
  { id: "redcoa", title: "Red COAs", icon: "flag", component: RedCoaPanel, presets: { planner: "right" }, order: 30, help: "coa" },
  { id: "mc", title: "Monte Carlo detail", icon: "grouped-bar-chart", component: MonteCarloPanel, presets: { analyst: "right" }, order: 10, help: "mc" },
  { id: "dsm", title: "Decisions", icon: "flow-branch", component: DecisionSupportPanel, presets: { analyst: "right" }, order: 20, help: "decision_matrix" },
  { id: "export", title: "Export", icon: "export", component: ExportPanel, presets: { analyst: "right", planner: "right" }, order: 30, help: "step_export" },
  // ---- multi-view workspace (globe / side profile / Space & EW)
  { id: "globe", title: "3D Globe", icon: "globe", component: GlobeView, presets: { spaceew: "right", planner: "right" }, order: 60, help: "globe" },
  { id: "space-ew", title: "Space & EW", icon: "satellite", component: SpaceEwPanel, presets: { spaceew: "bottom" }, order: 5, help: "space_ew" },
  { id: "profile", title: "Side Profile", icon: "timeline-area-chart", component: ProfileView, presets: { spaceew: "bottom", planner: "bottom" }, order: 15, help: "side_profile" },
  // ---- bottom
  { id: "events", title: "Event Log", icon: "list", component: EventLog, presets: { planner: "bottom", spaceew: "bottom" }, order: 10, help: "event_log" },
  { id: "story", title: "What happened", icon: "book", component: StoryPanel, presets: { planner: "bottom" }, order: 12, help: "story" },
  { id: "aar", title: "AAR", icon: "manual", component: AarPanel, presets: { planner: "bottom" }, order: 20, help: "aar" },
];

export function panelById(id: string): PanelDef | undefined {
  return PANELS.find((p) => p.id === id);
}
