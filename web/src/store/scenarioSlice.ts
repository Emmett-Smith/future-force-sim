import type { StateCreator } from "zustand";
import { api, ApiError, errMsg } from "../api/client";
import { toastError } from "../lib/toast";
import type { AppState, ScenarioSlice } from "./types";

let bootstrapping: Promise<void> | null = null;

export const createScenarioSlice: StateCreator<AppState, [], [], ScenarioSlice> = (set, get) => ({
  backend: "unknown",
  health: null,
  scenario: null,
  scenarioStatus: "idle",
  scenarioError: null,
  coas: [],
  variants: [],
  redOob: null,
  refStatus: "idle",

  checkHealth: async () => {
    try {
      const h = await api.health();
      const wasOnline = get().backend === "online";
      set({ backend: "online", health: h });
      if (!wasOnline) void get().bootstrap();
      return true;
    } catch (e) {
      const offline = !(e instanceof ApiError) || e.offline || e.status === 404;
      set({ backend: offline ? "offline" : "online", health: null });
      return false;
    }
  },

  loadScenario: async () => {
    set({ scenarioStatus: "loading", scenarioError: null });
    try {
      const s = await api.scenario();
      set({ scenario: s, scenarioStatus: "ready" });
      // default the run COA to the scenario's standard COA
      if (!get().runSettings.coaId) get().setRunSettings({ coaId: s.standard_coa });
      return s;
    } catch (e) {
      set({ scenarioStatus: "error", scenarioError: errMsg(e) });
      toastError(`Scenario: ${errMsg(e)}`);
      return null;
    }
  },

  loadReference: async () => {
    set({ refStatus: "loading" });
    const [coas, variants, oob] = await Promise.allSettled([api.redCoas(), api.variants(), api.redOob()]);
    const errors: string[] = [];
    if (coas.status === "fulfilled") set({ coas: coas.value });
    else errors.push(`Red COAs: ${errMsg(coas.reason)}`);
    if (variants.status === "fulfilled") set({ variants: variants.value });
    else errors.push(`Variants: ${errMsg(variants.reason)}`);
    if (oob.status === "fulfilled") set({ redOob: oob.value });
    else errors.push(`Red OOB: ${errMsg(oob.reason)}`);
    set({ refStatus: errors.length === 3 ? "error" : "ready" });
    errors.forEach((m) => toastError(m));
  },

  bootstrap: async () => {
    if (bootstrapping) return bootstrapping;
    bootstrapping = (async () => {
      await Promise.allSettled([
        get().loadScenario(),
        get().loadReference(),
        get().loadCatalog(),
        get().loadDesigns(),
        get().loadLatest(),
        get().refreshJobs(),
        get().loadScenarios(),
        get().loadStudies(),
        get().loadMcRuns(),
      ]);
      get().followAnalysis();
      // a new user always has a design ready: load the sample into the builder
      if (!get().builder && get().designs.length) {
        const ds = get().designs;
        void get().loadDesignIntoBuilder(ds.find((d) => d.id === "baseline_balanced")?.id ?? ds[0].id);
      }
    })();
    try {
      await bootstrapping;
    } finally {
      bootstrapping = null;
    }
  },
});
