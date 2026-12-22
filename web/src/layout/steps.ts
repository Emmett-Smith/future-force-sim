/**
 * The top-level step flow. Each step picks a layout preset and brings specific panels to the front
 * (zone -> panel id). Panels live in src/layout/panels.tsx.
 */
import type { IconName } from "@blueprintjs/icons";
import type { PresetId, Zone } from "./panels";

export type StepId = "scenario" | "builder" | "map" | "run" | "results" | "compare" | "export" | "products";

export interface StepDef {
  id: StepId;
  n: number;
  label: string;
  icon: IconName;
  help: string;
  preset: PresetId;
  focus: Partial<Record<Zone, string>>;
}

export const STEPS: StepDef[] = [
  { id: "scenario", n: 1, label: "Scenario", icon: "globe-network", help: "step_scenario", preset: "planner", focus: { left: "scenario", center: "map", right: "run" } },
  { id: "builder", n: 2, label: "Force Builder", icon: "build", help: "step_builder", preset: "planner", focus: { left: "builder", center: "map" } },
  { id: "map", n: 3, label: "Plan on Map", icon: "map", help: "step_map", preset: "planner", focus: { left: "builder", center: "map", bottom: "events" } },
  { id: "run", n: 4, label: "Run", icon: "play", help: "step_run", preset: "planner", focus: { right: "run", center: "map" } },
  { id: "results", n: 5, label: "Results", icon: "timeline-bar-chart", help: "step_results", preset: "analyst", focus: { center: "results", left: "run", right: "mc" } },
  { id: "compare", n: 6, label: "Compare", icon: "comparison", help: "step_compare", preset: "analyst", focus: { center: "compare" } },
  { id: "export", n: 7, label: "Export", icon: "export", help: "step_export", preset: "analyst", focus: { right: "export", center: "results" } },
  { id: "products", n: 8, label: "Final products", icon: "box", help: "step_products", preset: "analyst", focus: { center: "products" } },
];

export function stepById(id: StepId): StepDef {
  return STEPS.find((s) => s.id === id) ?? STEPS[0];
}
