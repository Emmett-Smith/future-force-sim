import { create } from "zustand";
import { createCatalogSlice } from "./catalogSlice";
import { createDesignsSlice } from "./designsSlice";
import { createGeorefSlice } from "./georefSlice";
import { createJobsSlice } from "./jobsSlice";
import { createRunSlice } from "./runSlice";
import { createScenarioSlice } from "./scenarioSlice";
import type { AppState } from "./types";
import { createUiSlice } from "./uiSlice";
import { createWorkstationSlice } from "./workstationSlice";

export const useStore = create<AppState>()((...a) => ({
  ...createScenarioSlice(...a),
  ...createCatalogSlice(...a),
  ...createDesignsSlice(...a),
  ...createRunSlice(...a),
  ...createJobsSlice(...a),
  ...createUiSlice(...a),
  ...createGeorefSlice(...a),
  ...createWorkstationSlice(...a),
}));

export type { AppState } from "./types";
