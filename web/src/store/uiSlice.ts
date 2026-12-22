import type { StateCreator } from "zustand";
import { errMsg } from "../api/client";
import { VIEWER } from "../api/viewer";
import { toastError } from "../lib/toast";
import { SAMPLE_DESIGN_ID } from "./designsSlice";
import { LAYER_KEYS, type AppState, type LayerKey, type QsStepState, type UiSlice } from "./types";

const DEFAULT_OFF: LayerKey[] = ["roads", "sensors"];
const QS_TOTAL_RUNS = 100;

export const QS_STEPS = [
  "Load Oland scenario",
  "Load sample Blue design",
  VIEWER ? "Load the saved official Monte Carlo study (viewer mode)" : `Run ~${QS_TOTAL_RUNS} Monte Carlo runs (standard COA × all variants)`,
  "Show results",
];

export const createUiSlice: StateCreator<AppState, [], [], UiSlice> = (set, get) => {
  const setStep = (i: number, s: QsStepState, message?: string) => {
    const steps = [...get().quickStart.steps];
    steps[i] = s;
    set({ quickStart: { ...get().quickStart, steps, message: message ?? get().quickStart.message } });
  };

  return {
    leftTab: "builder",
    rightTab: "mc",
    bottomTab: "events",
    layers: Object.fromEntries(LAYER_KEYS.map((k) => [k, !DEFAULT_OFF.includes(k)])) as Record<LayerKey, boolean>,
    quickStartOpen: false,
    quickStart: { running: false, steps: QS_STEPS.map(() => "pending"), message: "", error: null, jobId: null },
    mcFocus: null,

    setLeftTab: (t) => set({ leftTab: t }),
    setRightTab: (t) => set({ rightTab: t }),
    setBottomTab: (t) => set({ bottomTab: t }),
    toggleLayer: (k) => set({ layers: { ...get().layers, [k]: !get().layers[k] } }),
    setQuickStartOpen: (o) => {
      set({ quickStartOpen: o });
      if (!o) localStorage.setItem("ffs.quickstart.seen", "1");
    },
    setMcFocus: (id) => set({ mcFocus: id }),

    runQuickStart: async () => {
      if (get().quickStart.running) return;
      set({
        quickStart: { running: true, steps: QS_STEPS.map(() => "pending"), message: "", error: null, jobId: null },
      });
      const fail = (i: number, msg: string) => {
        setStep(i, "error");
        set({ quickStart: { ...get().quickStart, running: false, error: msg } });
        toastError(`Quick Start: ${msg}`);
      };
      try {
        if (get().backend !== "online" && !(await get().checkHealth())) return fail(0, "Backend offline — run `make api`");
        // 1. scenario (+ reference data)
        setStep(0, "running", "Loading scenario…");
        const sc = get().scenario ?? (await get().loadScenario());
        if (!sc) return fail(0, get().scenarioError ?? "scenario failed to load");
        if (!get().variants.length || !get().coas.length) await get().loadReference();
        if (!get().catalog.length) await get().loadCatalog();
        setStep(0, "done");
        // 2. sample design
        setStep(1, "running", "Loading sample design…");
        const designs = get().designs.length ? get().designs : await get().loadDesigns();
        if (!designs.length) return fail(1, "no designs found in data/designs");
        const id = designs.find((d) => d.id === SAMPLE_DESIGN_ID)?.id ?? designs[0].id;
        const d = await get().loadDesignIntoBuilder(id);
        if (!d) return fail(1, `could not load design ${id}`);
        set({ leftTab: "builder" });
        setStep(1, "done");
        if (VIEWER) {
          // 3'. viewer mode: no runs; show the precomputed production study instead
          setStep(2, "running", "Loading the saved Monte Carlo study…");
          if (!get().mc) await get().loadLatest();
          const mc = get().mc;
          if (!mc) return fail(2, "the viewer's saved results did not load");
          const focus = mc.designs.some((x) => x.design_id === id) ? id : mc.designs[0]?.design_id ?? id;
          set({ rightTab: "mc", mcFocus: focus });
          setStep(2, "done");
          setStep(3, "running");
          get().goStep("results");
          setStep(3, "done", "Done: the Results step shows the saved official study. Run the simulator locally to launch new runs.");
          set({ quickStart: { ...get().quickStart, running: false } });
          localStorage.setItem("ffs.quickstart.seen", "1");
          return;
        }
        // 3. Monte Carlo: standard COA x all variants, n so total ~= 100
        const nVar = Math.max(1, get().variants.length);
        const nRuns = Math.max(1, Math.round(QS_TOTAL_RUNS / nVar));
        setStep(2, "running", `Launching ${nRuns} seeds × ${nVar} variants…`);
        const jobId = await get().launchMc({
          design_ids: [id],
          coa_ids: "standard",
          variants: "all",
          n_runs: nRuns,
          fidelity: "aggregate",
          include_resilience: false,
        });
        if (!jobId) return fail(2, "Monte Carlo launch failed");
        set({ quickStart: { ...get().quickStart, jobId }, rightTab: "mc", mcFocus: id });
        const job = await get().waitForJob(jobId);
        if (job.status !== "done") return fail(2, job.message || `job ${job.status}`);
        setStep(2, "done");
        // 4. results
        setStep(3, "running");
        set({ rightTab: "mc", mcFocus: id });
        get().goStep("results");
        setStep(3, "done", "Done: the Results step now shows the verdict and charts.");
        set({ quickStart: { ...get().quickStart, running: false } });
        localStorage.setItem("ffs.quickstart.seen", "1");
      } catch (e) {
        const i = get().quickStart.steps.findIndex((s) => s === "running");
        fail(Math.max(0, i), errMsg(e));
      }
    },
  };
};
