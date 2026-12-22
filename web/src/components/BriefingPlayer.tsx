/**
 * Briefing video mode: plays a saved battle as a narrated walkthrough (segments from lib/briefing.ts) on a
 * full-screen map with captions, hiding the workstation chrome so it can be screen-recorded.
 * Start it from the "What happened" tab, or open the site with ?briefing=<replay run id>[&durs=s1,s2,...]
 * (scripts/record_briefing.mjs does that and records the page). When it ends, <body data-briefing="done">.
 */
import { Button, ProgressBar } from "@blueprintjs/core";
import { useEffect, useRef } from "react";
import { create } from "zustand";
import { buildBriefing, type BriefingSegment } from "../lib/briefing";
import { nameIndex } from "../lib/narrate";
import { buildStory } from "../lib/story";
import { useStore } from "../store";

interface BriefingState {
  segments: BriefingSegment[];
  index: number;
  elapsed: number; // seconds into the current segment
  active: boolean;
  start: (durations?: number[]) => void;
  stop: () => void;
}

export const useBriefing = create<BriefingState>((set) => ({
  segments: [],
  index: 0,
  elapsed: 0,
  active: false,
  start: (durations) => {
    const st = useStore.getState();
    if (!st.frames.length) return;
    const story = buildStory(st.events, nameIndex(st.frames), st.aar, st.runOut, st.runDuration());
    const name = (st.runLabel ?? "").split(" vs ")[0].replace(/\s*\(.*$/, "").replace(/\s*\[.*$/, "") || "our design";
    const segs = buildBriefing(story, name, st.runDuration());
    durations?.forEach((d, i) => segs[i] && Number.isFinite(d) && d > 0 && (segs[i].seconds = d));
    st.setPlaying(false);
    st.setPlayhead(0);
    st.selectEntity(null);
    st.setPreset("briefing");
    document.body.classList.add("ffs-briefing-on");
    document.body.dataset.briefing = "playing";
    (window as unknown as Record<string, unknown>).__ffsBriefingSegments = segs; // for scripts/record_briefing.mjs
    set({ segments: segs, index: 0, elapsed: 0, active: true });
  },
  stop: () => {
    document.body.classList.remove("ffs-briefing-on");
    useStore.getState().setPreset("planner");
    set({ active: false });
  },
}));

/** Drives the playhead while a briefing is active. Mounted once in App. */
export function BriefingPlayer() {
  const active = useBriefing((s) => s.active);
  const seg = useBriefing((s) => s.segments[s.index]);
  const index = useBriefing((s) => s.index);
  const segments = useBriefing((s) => s.segments);
  const elapsed = useBriefing((s) => s.elapsed);
  const stop = useBriefing((s) => s.stop);
  const raf = useRef(0);

  useEffect(() => {
    if (!active) return;
    // wall-clock timing (not summed frame deltas), so the voiceover stays in sync on slow machines
    let segStart = performance.now() - useBriefing.getState().elapsed * 1000;
    let segIdx = useBriefing.getState().index;
    const loop = (now: number) => {
      const b = useBriefing.getState();
      if (b.index !== segIdx) {
        segIdx = b.index;
        segStart = now;
      }
      const s = b.segments[b.index];
      if (!s) return;
      const e = (now - segStart) / 1000;
      const f = Math.min(1, e / s.seconds);
      useStore.getState().setPlayhead(s.t0 + (s.t1 - s.t0) * f);
      if (e >= s.seconds) {
        if (b.index + 1 >= b.segments.length) {
          document.body.dataset.briefing = "done";
          useBriefing.setState({ elapsed: s.seconds });
          return;
        }
        segIdx = b.index + 1;
        segStart = segStart + s.seconds * 1000;
        useBriefing.setState({ index: segIdx, elapsed: 0 });
      } else useBriefing.setState({ elapsed: e });
      raf.current = requestAnimationFrame(loop);
    };
    raf.current = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf.current);
  }, [active]);

  // ?briefing=<run_id>&durs=...: load that replay and start automatically
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const runId = q.get("briefing");
    if (!runId) return;
    const durs = (q.get("durs") ?? "").split(",").filter(Boolean).map(Number);
    void (async () => {
      await useStore.getState().loadPrecomputedReplay(runId);
      for (let i = 0; i < 200 && (useStore.getState().aarStatus !== "ready" || !useStore.getState().events.length); i++) {
        await new Promise((r) => setTimeout(r, 100));
      }
      useStore.getState().closeTour?.();
      setTimeout(() => useBriefing.getState().start(durs.length ? durs : undefined), 1500);
    })();
  }, []);

  if (!active || !seg) return null;
  const total = segments.reduce((a, s) => a + s.seconds, 0);
  const done = segments.slice(0, index).reduce((a, s) => a + s.seconds, 0) + elapsed;
  return (
    <div className="ffs-brief" data-testid="briefing">
      <div className="ffs-brief-card">
        <div className="ffs-brief-kicker">
          {index + 1}/{segments.length} · {seg.title}
        </div>
        <div className="ffs-brief-text">{seg.narration}</div>
        <ProgressBar value={done / total} stripes={false} animate={false} intent="primary" className="ffs-brief-progress" />
      </div>
      <Button small minimal icon="cross" className="ffs-brief-close" onClick={stop} aria-label="Exit briefing" />
    </div>
  );
}
