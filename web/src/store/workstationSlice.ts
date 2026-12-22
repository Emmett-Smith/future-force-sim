/**
 * Workstation shell state: step flow, layout preset + docking, expert mode, guided tour, help drawer,
 * scenario switching, MC study cache (Compare), model parameters / overrides (Expert mode),
 * worst-case Red results and the one-click "Run analysis".
 */
import type { StateCreator } from "zustand";
import { api, errMsg } from "../api/client";
import { VIEWER, VIEWER_TIP } from "../api/viewer";
import type { MCResults } from "../api/types";
import { PANELS, type PresetId, type Zone } from "../layout/panels";
import { stepById, type StepId } from "../layout/steps";
import { toastError, toastSuccess, toastWarn } from "../lib/toast";
import { SAMPLE_DESIGN_ID } from "./designsSlice";
import type { AppState, WorkstationSlice } from "./types";

const LS = {
  preset: "ffs.preset",
  expert: "ffs.expert",
  dock: "ffs.dock",
  tour: "ffs.tour.done",
};

function lsGet(k: string): string | null {
  try {
    return localStorage.getItem(k);
  } catch {
    return null;
  }
}
function lsSet(k: string, v: string) {
  try {
    localStorage.setItem(k, v);
  } catch {
    /* private mode */
  }
}

function loadDock(): Partial<Record<PresetId, Record<string, Zone>>> {
  try {
    return JSON.parse(lsGet(LS.dock) || "{}");
  } catch {
    return {};
  }
}

export const ANALYSIS_DEFAULTS = { seeds: 5, coas: "all" as const, variants: ["baseline"] };

export const createWorkstationSlice: StateCreator<AppState, [], [], WorkstationSlice> = (set, get) => ({
  step: "scenario",
  visited: ["scenario"],
  preset: ((lsGet(LS.preset) as PresetId) || "planner") as PresetId,
  activeTabs: {},
  dock: loadDock(),
  expertMode: lsGet(LS.expert) === "1",
  tourOpen: false,
  tourStep: 0,
  helpDrawer: null,
  scenarios: [],
  scenariosStatus: "idle",
  switchingScenario: false,
  provenance: null,
  params: [],
  paramOverrides: {},
  studies: [],
  mcRuns: [],
  studyCache: {},
  compareIds: [],
  compareSource: "latest",
  adaptive: [],
  adaptiveStatus: "idle",
  analysis: (() => {
    try {
      return JSON.parse(sessionStorage.getItem("ffs.analysis") || "null");
    } catch {
      return null;
    }
  })(),

  goStep: (id: StepId) => {
    const s = stepById(id);
    const activeTabs = { ...get().activeTabs };
    for (const [zone, pid] of Object.entries(s.focus)) activeTabs[`${s.preset}:${zone}`] = pid;
    const visited = get().visited.includes(id) ? get().visited : [...get().visited, id];
    set({ step: id, preset: s.preset, activeTabs, visited });
    lsSet(LS.preset, s.preset);
  },
  setPreset: (p) => {
    set({ preset: p });
    lsSet(LS.preset, p);
  },
  setActiveTab: (preset, zone, id) => set({ activeTabs: { ...get().activeTabs, [`${preset}:${zone}`]: id } }),
  focusPanel: (id) => {
    const preset = get().preset;
    const zone = get().zoneOf(id, preset);
    if (zone) get().setActiveTab(preset, zone, id);
    else {
      // panel not in this preset: switch to the first preset that has it
      const def = PANELS.find((p) => p.id === id);
      const other = def && (Object.keys(def.presets) as PresetId[])[0];
      if (other) {
        get().setPreset(other);
        const z = get().zoneOf(id, other);
        if (z) get().setActiveTab(other, z, id);
      }
    }
  },
  zoneOf: (id, preset) => {
    const o = get().dock[preset]?.[id];
    if (o) return o;
    return PANELS.find((p) => p.id === id)?.presets[preset] ?? null;
  },
  dockPanel: (preset, id, zone) => {
    const dock = { ...get().dock, [preset]: { ...(get().dock[preset] ?? {}), [id]: zone } };
    set({ dock });
    lsSet(LS.dock, JSON.stringify(dock));
    get().setActiveTab(preset, zone, id);
  },
  resetDock: () => {
    set({ dock: {} });
    lsSet(LS.dock, "{}");
  },
  setExpertMode: (on) => {
    set({ expertMode: on });
    lsSet(LS.expert, on ? "1" : "0");
    if (on && !get().params.length) void get().loadParams();
  },
  openTour: () => set({ tourOpen: true, tourStep: 0 }),
  setTourStep: (i) => set({ tourStep: i }),
  closeTour: (completed) => {
    set({ tourOpen: false });
    if (completed !== false) lsSet(LS.tour, "1");
  },
  tourDone: () => lsGet(LS.tour) === "1",
  setHelpDrawer: (d) => set({ helpDrawer: d }),

  loadScenarios: async () => {
    set({ scenariosStatus: "loading" });
    try {
      const rows = await api.scenarios();
      set({ scenarios: rows, scenariosStatus: "ready" });
    } catch (e) {
      // older backend without the workstation routes: fall back to the single active scenario
      set({ scenariosStatus: "error" });
      console.warn("scenarios", errMsg(e));
    }
  },
  selectScenario: async (id) => {
    if (get().switchingScenario) return false;
    if (VIEWER) {
      toastWarn(VIEWER_TIP);
      return false;
    }
    set({ switchingScenario: true });
    try {
      await api.selectScenario(id);
      get().stopStream();
      set({
        scenario: null,
        provenance: null,
        frames: [],
        events: [],
        runId: null,
        runOut: null,
        runPhase: "idle",
        aar: null,
        runSettings: { ...get().runSettings, coaId: "" },
      });
      await Promise.allSettled([get().loadScenario(), get().loadReference(), get().loadDesigns(), get().loadScenarios()]);
      if (get().expertMode) void get().loadProvenance();
      toastSuccess(`Active scenario: ${get().scenario?.name ?? id}`);
      return true;
    } catch (e) {
      toastError(`Switch scenario: ${errMsg(e)}`);
      return false;
    } finally {
      set({ switchingScenario: false });
    }
  },
  loadProvenance: async () => {
    try {
      set({ provenance: await api.provenance() });
    } catch (e) {
      console.warn("provenance", errMsg(e));
    }
  },
  loadParams: async () => {
    try {
      set({ params: await api.params() });
    } catch (e) {
      toastError(`Model parameters: ${errMsg(e)}`);
    }
  },
  setParamOverride: (k, v) => {
    const o = { ...get().paramOverrides };
    if (v === null) delete o[k];
    else o[k] = v;
    set({ paramOverrides: o });
  },
  clearParamOverrides: () => set({ paramOverrides: {} }),

  loadStudies: async () => {
    try {
      set({ studies: await api.studies() });
    } catch {
      /* optional route */
    }
  },
  loadMcRuns: async () => {
    try {
      // runs with no designs (e.g. an index entry written before the study finished) are not useful
      set({ mcRuns: (await api.mcRuns()).filter((r) => (r.designs?.length ?? 0) > 0) });
    } catch {
      /* optional route (older backends) */
    }
  },
  loadStudy: async (id) => {
    if (id === "latest") return get().mc;
    const hit = get().studyCache[id];
    if (hit) return hit;
    try {
      const r = id.startsWith("run:") ? await api.mcRun(id.slice(4)) : await api.study(id);
      set({ studyCache: { ...get().studyCache, [id]: r } });
      return r;
    } catch (e) {
      toastError(`Study ${id}: ${errMsg(e)}`);
      return null;
    }
  },
  setCompare: (ids, source) => set({ compareIds: ids.slice(0, 4), ...(source ? { compareSource: source } : {}) }),

  loadAdaptive: async () => {
    set({ adaptiveStatus: "loading" });
    try {
      set({ adaptive: await api.adaptive(), adaptiveStatus: "ready" });
    } catch {
      set({ adaptiveStatus: "error" });
    }
  },

  runAnalysis: async (opts = {}) => {
    if (VIEWER) {
      toastWarn(VIEWER_TIP);
      return null;
    }
    const st = get();
    if (st.backend !== "online") {
      toastError("Backend offline: start it with `make api`, then try again.");
      return null;
    }
    // which design? the one in the builder (saved first if it has unsaved edits), else the sample
    let designId = opts.designId ?? null;
    if (!designId) {
      if (st.builder && (st.builderDirty || !st.builderSourceId)) {
        const ok = await get().saveBuilder();
        if (!ok) return null;
        designId = get().builderSourceId;
      } else if (st.builderSourceId) designId = st.builderSourceId;
      else {
        const ds = st.designs.length ? st.designs : await get().loadDesigns();
        designId = ds.find((d) => d.id === SAMPLE_DESIGN_ID)?.id ?? ds[0]?.id ?? null;
        if (designId) await get().loadDesignIntoBuilder(designId);
      }
    }
    if (!designId) {
      toastError("No Blue design available: build one in the Force Builder first.");
      return null;
    }
    const seeds = opts.seeds ?? ANALYSIS_DEFAULTS.seeds;
    const coas = opts.coas ?? ANALYSIS_DEFAULTS.coas;
    const variants = opts.variants ?? ANALYSIS_DEFAULTS.variants;
    const jobId = await get().launchMc({
      design_ids: [designId],
      coa_ids: coas,
      variants,
      n_runs: seeds,
      fidelity: "aggregate",
      include_resilience: false,
    });
    if (!jobId) return null;
    const analysis = { jobId, designId, startedAt: Date.now() };
    set({ analysis, mcFocus: designId });
    try {
      sessionStorage.setItem("ffs.analysis", JSON.stringify(analysis));
    } catch {
      /* ignore */
    }
    get().followAnalysis(opts.goToResults !== false);
    return jobId;
  },

  followAnalysis: (goToResults = true) => {
    const a = get().analysis;
    if (!a || !get().trackedJobs[a.jobId]) return;
    void get()
      .waitForJob(a.jobId)
      .then((j) => {
        if (get().analysis?.jobId !== a.jobId) return;
        try {
          sessionStorage.removeItem("ffs.analysis");
        } catch {
          /* ignore */
        }
        if (j.status === "done") {
          set({ mcFocus: a.designId });
          if (goToResults) get().goStep("results");
        }
      });
  },
});

export function mcHasDesign(mc: MCResults | null, id: string | null): boolean {
  return !!mc && !!id && mc.designs.some((d) => d.design_id === id);
}
