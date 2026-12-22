import type { StateCreator } from "zustand";
import { api, errMsg, openWs, type WsHandle } from "../api/client";
import { VIEWER, VIEWER_TIP } from "../api/viewer";
import type { JobKind, JobOut, MCResults, OptimizerResults, SensitivityResults } from "../api/types";
import { toastError, toastSuccess, toastWarn } from "../lib/toast";
import type { AppState, JobsSlice } from "./types";

const sockets = new Map<string, WsHandle>();
const polls = new Map<string, ReturnType<typeof setTimeout>>();

const TERMINAL = new Set(["done", "error", "cancelled"]);

const KIND_LABEL: Record<JobKind, string> = { mc: "Monte Carlo", sensitivity: "Sensitivity", optimize: "Optimizer" };

function isObj(v: unknown): v is Record<string, unknown> {
  return !!v && typeof v === "object" && !Array.isArray(v);
}

export const createJobsSlice: StateCreator<AppState, [], [], JobsSlice> = (set, get, store) => {
  const patchJob = (jobId: string, p: Partial<JobOut>) => {
    const cur = get().trackedJobs[jobId];
    if (!cur) return;
    set({ trackedJobs: { ...get().trackedJobs, [jobId]: { ...cur, ...p } } });
  };

  const applyResult = async (kind: JobKind, result: unknown) => {
    try {
      if (kind === "mc") {
        if (isObj(result) && Array.isArray(result.designs)) set({ mc: result as unknown as MCResults });
        // /api/mc/latest carries run_meta (who / when / scenario) -> prefer it when it is this job
        const r = await api.mcLatest().catch(() => null);
        const cur = get().mc;
        if (r && (!cur || !isObj(result) || r.job_id === cur.job_id || r.study === cur.study)) set({ mc: r });
        void get().loadMcRuns();
        void get().loadStudies();
      } else if (kind === "sensitivity") {
        if (isObj(result) && Array.isArray(result.params)) set({ sens: result as unknown as SensitivityResults });
        else {
          const r = await api.sensitivityLatest();
          if (r) set({ sens: r });
        }
      } else if (isObj(result) && Array.isArray(result.points)) set({ opt: result as unknown as OptimizerResults });
      else {
        const r = await api.optimizeLatest();
        if (r) set({ opt: r });
      }
    } catch (e) {
      toastError(`${KIND_LABEL[kind]} results: ${errMsg(e)}`);
    }
  };

  const onTerminal = async (jobId: string, kind: JobKind, status: string, result: unknown, message: string) => {
    sockets.get(jobId)?.complete();
    sockets.get(jobId)?.close();
    sockets.delete(jobId);
    const pt = polls.get(jobId);
    if (pt) clearTimeout(pt);
    polls.delete(jobId);
    if (status === "done") {
      await applyResult(kind, result);
      patchJob(jobId, { status: "done", result: isObj(result) ? result : null, message });
      toastSuccess(`${KIND_LABEL[kind]} job ${jobId} complete`);
    } else {
      patchJob(jobId, { status: status as JobOut["status"], message });
      if (status === "error") toastError(`${KIND_LABEL[kind]} job failed: ${message || "unknown error"}`);
    }
    void get().refreshJobs();
  };

  const poll = (jobId: string, kind: JobKind) => {
    const tick = async () => {
      try {
        const j = await api.job(jobId);
        patchJob(jobId, { status: j.status, done: j.done, total: j.total, message: j.message, created: j.created });
        if (TERMINAL.has(j.status)) {
          await onTerminal(jobId, kind, j.status, j.result, j.message);
          return;
        }
      } catch (e) {
        patchJob(jobId, { message: `poll: ${errMsg(e)}` });
      }
      polls.set(jobId, setTimeout(tick, 1500));
    };
    void tick();
  };

  const launch = async (kind: JobKind, fn: () => Promise<{ job_id: string; ws_url: string }>) => {
    if (VIEWER) {
      toastWarn(VIEWER_TIP);
      return null;
    }
    if (get().backend !== "online") {
      toastError("Backend offline — run `make api`");
      return null;
    }
    try {
      const created = await fn();
      const job: JobOut = {
        job_id: created.job_id,
        kind,
        status: "queued",
        done: 0,
        total: 0,
        message: "queued",
        result: null,
        created: new Date().toISOString(),
      };
      set({ trackedJobs: { ...get().trackedJobs, [job.job_id]: job } });
      get().watchJob(job.job_id, kind, created.ws_url);
      return job.job_id;
    } catch (e) {
      toastError(`Launch ${KIND_LABEL[kind]}: ${errMsg(e)}`);
      return null;
    }
  };

  return {
    trackedJobs: {},
    jobList: [],
    mc: null,
    sens: null,
    opt: null,
    latestStatus: "idle",

    launchMc: (r) => launch("mc", () => api.launchMc(r)),
    launchSensitivity: (r) => launch("sensitivity", () => api.launchSensitivity(r)),
    launchOptimize: (r) => launch("optimize", () => api.launchOptimize(r)),

    watchJob: (jobId, kind, wsPath) => {
      if (!get().trackedJobs[jobId]) {
        set({
          trackedJobs: {
            ...get().trackedJobs,
            [jobId]: { job_id: jobId, kind, status: "running", done: 0, total: 0, message: "", result: null, created: "" },
          },
        });
      }
      let terminal = false;
      const handle = openWs<Record<string, unknown>>(wsPath || `/ws/jobs/${jobId}`, {
        onMessage: (msg) => {
          // tolerate both {"type":..., "data":{...}} and flat {"type":..., done, total, ...}
          const d = isObj(msg.data) ? { ...msg, ...(msg.data as Record<string, unknown>) } : msg;
          const type = String(msg.type ?? "");
          if (type === "progress" || type === "meta") {
            const p: Partial<JobOut> = { status: "running" };
            if (typeof d.done === "number") p.done = d.done;
            if (typeof d.total === "number") p.total = d.total;
            if (typeof d.message === "string") p.message = d.message;
            if (typeof d.status === "string") p.status = d.status as JobOut["status"];
            patchJob(jobId, p);
          } else if (type === "done") {
            terminal = true;
            const result = d.result ?? (isObj(msg.data) && "designs" in msg.data ? msg.data : undefined);
            void onTerminal(jobId, kind, "done", result, String(d.message ?? ""));
          } else if (type === "error") {
            terminal = true;
            void onTerminal(jobId, kind, "error", null, String(d.message ?? d.error ?? d.detail ?? "error"));
          }
        },
        onFinalClose: (reason) => {
          if (!terminal && reason === "failed") poll(jobId, kind);
          else if (!terminal && reason === "closed" && sockets.has(jobId)) poll(jobId, kind);
        },
      });
      sockets.set(jobId, handle);
    },

    waitForJob: (jobId) =>
      new Promise<JobOut>((resolve) => {
        const check = (s: AppState) => {
          const j = s.trackedJobs[jobId];
          if (j && TERMINAL.has(j.status)) {
            unsub();
            resolve(j);
            return true;
          }
          return false;
        };
        const unsub = store.subscribe((s) => void check(s));
        check(get());
      }),

    refreshJobs: async () => {
      try {
        const jobs = await api.jobs();
        jobs.sort((a, b) => (a.created < b.created ? 1 : -1));
        set({ jobList: jobs });
        // resume watching jobs still running on the server (e.g. after a page reload)
        jobs
          .filter((j) => !TERMINAL.has(j.status) && !get().trackedJobs[j.job_id])
          .forEach((j) => {
            set({ trackedJobs: { ...get().trackedJobs, [j.job_id]: j } });
            get().watchJob(j.job_id, j.kind);
          });
      } catch {
        /* analytics routes may not be mounted yet: stay quiet */
      }
    },

    loadLatest: async () => {
      set({ latestStatus: "loading" });
      const [mc, sens, opt] = await Promise.allSettled([api.mcLatest(), api.sensitivityLatest(), api.optimizeLatest()]);
      set({
        mc: mc.status === "fulfilled" && mc.value ? mc.value : get().mc,
        sens: sens.status === "fulfilled" && sens.value ? sens.value : get().sens,
        opt: opt.status === "fulfilled" && opt.value ? opt.value : get().opt,
        latestStatus: "ready",
      });
    },

    activeJob: (kind) => {
      const js = Object.values(get().trackedJobs).filter((j) => j.kind === kind);
      if (!js.length) return null;
      const running = js.filter((j) => !TERMINAL.has(j.status));
      const pool = running.length ? running : js;
      return pool.sort((a, b) => (a.created < b.created ? 1 : -1))[0];
    },
  };
};
