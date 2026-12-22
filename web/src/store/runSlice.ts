import type { StateCreator } from "zustand";
import { api, errMsg, fetchAllEvents, openWs, type WsHandle } from "../api/client";
import { loadReplayIndex, VIEWER } from "../api/viewer";
import type { EventRecord, Frame, RedCOA, RunRequest, WsMessage } from "../api/types";
import { cleanDesign } from "../lib/designYaml";
import { toastError, toastSuccess, toastWarn } from "../lib/toast";
import type { AppState, RunSlice } from "./types";

let ws: WsHandle | null = null;
let flushTimer: ReturnType<typeof setInterval> | null = null;
let pollTimer: ReturnType<typeof setTimeout> | null = null;
let pendingFrames: Frame[] = [];
let pendingEvents: EventRecord[] = [];

/** The adaptive worst-case Red COA, if the backend exposes one (tag or id contains "adaptive"). */
export function findAdaptiveCoa(coas: RedCOA[]): RedCOA | undefined {
  return coas.find((c) => (c.tags ?? []).includes("adaptive") || c.id.includes("adaptive"));
}

function num(v: unknown): number | undefined {
  return typeof v === "number" && Number.isFinite(v) ? v : undefined;
}

function stopTimers() {
  if (flushTimer) clearInterval(flushTimer);
  if (pollTimer) clearTimeout(pollTimer);
  flushTimer = null;
  pollTimer = null;
}

export const createRunSlice: StateCreator<AppState, [], [], RunSlice> = (set, get) => {
  const flush = () => {
    if (!pendingFrames.length && !pendingEvents.length) return;
    const st = get();
    const patch: Partial<AppState> = {};
    if (pendingFrames.length) {
      const frames = st.frames.concat(pendingFrames);
      frames.sort((a, b) => a.t - b.t);
      patch.frames = frames;
      if (st.followLive) patch.playhead = frames[frames.length - 1].t;
      pendingFrames = [];
    }
    if (pendingEvents.length) {
      patch.events = st.events.concat(pendingEvents);
      pendingEvents = [];
    }
    set(patch);
  };

  const finish = async (runId: string) => {
    flush();
    stopTimers();
    if (get().runId !== runId) return;
    set({ runPhase: "done", runProgress: 1 });
    await get().loadRunArtifacts(runId);
  };

  const pollRun = (runId: string) => {
    const tick = async () => {
      if (get().runId !== runId) return;
      try {
        const r = await api.run(runId);
        set({ runOut: r, runProgress: r.progress });
        if (r.status === "done") {
          const frames = await api.runFrames(runId);
          set({ frames, playhead: get().followLive && frames.length ? frames[frames.length - 1].t : get().playhead });
          await finish(runId);
          return;
        }
        if (r.status === "error") {
          set({ runPhase: "error", runError: r.error ?? "run failed" });
          toastError(`Run failed: ${r.error ?? "unknown error"}`);
          return;
        }
      } catch (e) {
        set({ runPhase: "error", runError: errMsg(e) });
        toastError(`Run status: ${errMsg(e)}`);
        return;
      }
      pollTimer = setTimeout(tick, 1500);
    };
    void tick();
  };

  return {
    runSettings: { coaMode: "standard", coaId: "", variant: "baseline", seed: 1, fidelity: "entity", frameIntervalS: 60 },
    runId: null,
    runPhase: "idle",
    runError: null,
    runProgress: 0,
    runMeta: null,
    runOut: null,
    runLabel: "",
    frames: [],
    events: [],
    aar: null,
    aarStatus: "idle",
    playhead: 0,
    playing: false,
    speed: 4,
    followLive: true,
    selectedEntityId: null,

    setRunSettings: (p) => set({ runSettings: { ...get().runSettings, ...p } }),

    effectiveCoaId: () => {
      const { runSettings, scenario, coas } = get();
      if (runSettings.coaMode === "standard") return scenario?.standard_coa ?? runSettings.coaId ?? null;
      if (runSettings.coaMode === "adaptive") return findAdaptiveCoa(coas)?.id ?? null;
      return runSettings.coaId || scenario?.standard_coa || null;
    },

    loadPrecomputedReplay: async (wanted) => {
      const idx = await loadReplayIndex();
      const st = get();
      const rows = idx.replays;
      if (!rows.length) {
        toastWarn("No precomputed replays in this viewer build. Run the simulator locally to watch a battle.");
        return;
      }
      const designId = st.builderSourceId;
      const pick =
        rows.find((r) => r.run_id === wanted) ?? rows.find((r) => !wanted && r.design_id === designId) ?? rows[0];
      if (!wanted && designId && pick.design_id !== designId) {
        toastWarn(`Viewer mode: no saved replay for ${designId}; showing ${pick.design_name ?? pick.design_id}.`);
      }
      get().stopStream();
      const runId = pick.run_id;
      set({
        runPhase: "starting",
        runError: null,
        runId,
        runMeta: { frame_interval_s: pick.frame_interval_s },
        runOut: null,
        runProgress: 0,
        frames: [],
        events: [],
        aar: null,
        aarStatus: "idle",
        playhead: 0,
        playing: false,
        followLive: false,
        selectedEntityId: null,
        runLabel: `${pick.design_name ?? pick.design_id} vs ${pick.coa_id} · ${pick.variant} · seed ${pick.seed} (precomputed)`,
        runSettings: { ...st.runSettings, coaMode: "specific", coaId: pick.coa_id, seed: pick.seed, frameIntervalS: pick.frame_interval_s },
      });
      try {
        const frames = await api.runFrames(runId);
        if (get().runId !== runId) return;
        set({ frames, playhead: frames.length ? frames[0].t : 0, runPhase: "done", runProgress: 1 });
        get().setActiveTab("planner", "bottom", "story"); // show the "What happened" story of the saved battle
        await get().loadRunArtifacts(runId);
      } catch (e) {
        set({ runPhase: "error", runError: errMsg(e) });
        toastError(`Replay: ${errMsg(e)}`);
      }
    },

    startReplay: async () => {
      if (VIEWER) return get().loadPrecomputedReplay();
      const st = get();
      if (st.backend !== "online") {
        toastError("Backend offline — run `make api`");
        return;
      }
      const coa = st.effectiveCoaId();
      if (!coa) {
        toastError("Select a Red COA first");
        return;
      }
      const req: RunRequest = {
        coa_id: coa,
        variant: st.runSettings.variant || "baseline",
        seed: st.runSettings.seed,
        fidelity: st.runSettings.fidelity,
        frame_interval_s: st.runSettings.frameIntervalS,
        realtime_factor: 0,
      };
      let label = "";
      if (st.builder && (st.builderDirty || !st.builderSourceId)) {
        req.design = cleanDesign(st.builder);
        label = `${st.builder.name} (unsaved)`;
      } else if (st.builderSourceId) {
        req.design_id = st.builderSourceId;
        label = st.builder?.name ?? st.builderSourceId;
      } else if (st.designs.length) {
        req.design_id = st.designs[0].id;
        label = st.designs[0].name;
      } else {
        toastError("No Blue design loaded — load or build one in the Force Builder");
        return;
      }
      get().stopStream();
      set({
        runPhase: "starting",
        runError: null,
        runId: null,
        runMeta: null,
        runOut: null,
        runProgress: 0,
        frames: [],
        events: [],
        aar: null,
        aarStatus: "idle",
        playhead: 0,
        playing: false,
        followLive: true,
        selectedEntityId: null,
        runLabel: `${label} vs ${coa} · ${req.variant} · seed ${req.seed}${
          st.expertMode && Object.keys(st.paramOverrides).length ? ` · ${Object.keys(st.paramOverrides).length} param override(s)` : ""
        }`,
      });
      try {
        const ov = st.expertMode ? st.paramOverrides : {};
        const created = Object.keys(ov).length
          ? await api.createExpertRun({ ...req, param_overrides: ov })
          : await api.createRun(req);
        const runId = created.run_id;
        set({ runId, runPhase: "streaming" });
        pendingFrames = [];
        pendingEvents = [];
        flushTimer = setInterval(flush, 250);
        let gotAny = false;
        ws = openWs<WsMessage>(created.ws_url || `/ws/runs/${runId}`, {
          onMessage: (msg) => {
            if (get().runId !== runId) return;
            gotAny = true;
            const data = (msg.data ?? {}) as Record<string, unknown>;
            switch (msg.type) {
              case "meta":
                // a (re)connected stream restarts from the beginning
                pendingFrames = [];
                pendingEvents = [];
                set({ runMeta: data, frames: [], events: [] });
                break;
              case "frame":
                pendingFrames.push(((data.frame as Frame | undefined) ?? (data as unknown as Frame)) as Frame);
                break;
              case "events": {
                const evs = (data.events as EventRecord[] | undefined) ?? [];
                pendingEvents.push(...evs);
                break;
              }
              case "progress": {
                const p = num(data.progress);
                if (p !== undefined) set({ runProgress: p });
                break;
              }
              case "done":
                ws?.complete();
                void finish(runId);
                break;
              case "error": {
                ws?.complete();
                flush();
                stopTimers();
                const m = String(data.message ?? data.error ?? data.detail ?? "run failed");
                set({ runPhase: "error", runError: m });
                toastError(`Run failed: ${m}`);
                break;
              }
            }
          },
          onFinalClose: (reason) => {
            if (reason === "failed" && get().runId === runId && get().runPhase === "streaming") {
              if (!gotAny) toastWarn("Live stream unavailable — falling back to polling");
              flush();
              pollRun(runId);
            }
          },
        });
      } catch (e) {
        set({ runPhase: "error", runError: errMsg(e) });
        toastError(`Start run: ${errMsg(e)}`);
      }
    },

    stopStream: () => {
      ws?.close();
      ws = null;
      stopTimers();
      pendingFrames = [];
      pendingEvents = [];
    },

    loadRunArtifacts: async (runId) => {
      set({ aarStatus: "loading" });
      const [run, events, aar] = await Promise.allSettled([api.run(runId), fetchAllEvents(runId), api.runAar(runId)]);
      if (get().runId !== runId) return;
      if (run.status === "fulfilled") set({ runOut: run.value });
      if (events.status === "fulfilled" && events.value.length >= get().events.length) set({ events: events.value });
      else if (events.status === "rejected") toastWarn(`Events: ${errMsg(events.reason)}`);
      if (aar.status === "fulfilled") set({ aar: aar.value, aarStatus: "ready" });
      else set({ aarStatus: "error" });
      if (!get().frames.length) {
        try {
          const frames = await api.runFrames(runId);
          set({ frames });
        } catch (e) {
          toastWarn(`Frames: ${errMsg(e)}`);
        }
      }
      const r = get().runOut;
      if (r?.score) toastSuccess(`Replay complete — score ${r.score.total.toFixed(1)} (${r.score.win ? "WIN" : "LOSS"})`);
    },

    setPlayhead: (t) => {
      const frames = get().frames;
      const last = frames.length ? frames[frames.length - 1].t : 0;
      const clamped = Math.max(0, Math.min(t, Math.max(last, 0)));
      set({ playhead: clamped, followLive: get().runPhase === "streaming" ? clamped >= last : false });
    },
    setPlaying: (p) => {
      // like any media player: pressing play at the end restarts from the beginning
      const fr = get().frames;
      // (not while a replay is still streaming: then the end is the live edge)
      const atEnd = p && get().runPhase !== "streaming" && fr.length > 1 && get().playhead >= fr[fr.length - 1].t - 1e-6;
      set({ playing: p, followLive: p ? false : get().followLive, ...(atEnd ? { playhead: fr[0].t } : {}) });
    },
    setSpeed: (s) => set({ speed: s }),
    setFollowLive: (f) => {
      const frames = get().frames;
      set({ followLive: f, playhead: f && frames.length ? frames[frames.length - 1].t : get().playhead });
    },
    selectEntity: (id) => set({ selectedEntityId: id }),

    runDuration: () => {
      const { runMeta, runOut, scenario, frames } = get();
      const fromMeta =
        num(runMeta?.duration_s) ??
        (num(runMeta?.duration_h) !== undefined ? (num(runMeta?.duration_h) as number) * 3600 : undefined) ??
        (num(runOut?.spec?.duration_h) !== undefined ? (num(runOut?.spec?.duration_h) as number) * 3600 : undefined);
      const fromScenario = scenario ? scenario.duration_h * 3600 : undefined;
      const last = frames.length ? frames[frames.length - 1].t : 0;
      return Math.max(fromMeta ?? fromScenario ?? 0, last, 1);
    },
  };
};
