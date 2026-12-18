/** Replay helpers: frame lookup, interpolation, trails, density, events of interest. */
import type { EntityFrame, EventRecord, Frame } from "../api/types";

/** Index of the last frame with frame.t <= t (0 if t precedes the first frame, -1 if none). */
export function frameIndexAt(frames: Frame[], t: number): number {
  if (!frames.length) return -1;
  let lo = 0;
  let hi = frames.length - 1;
  if (t <= frames[0].t) return 0;
  if (t >= frames[hi].t) return hi;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (frames[mid].t <= t) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}

/**
 * Entities at time t, linearly interpolating positions between the bracketing frames.
 * Attributes (count, status, ...) come from the earlier frame.
 */
export function entitiesAt(frames: Frame[], t: number): EntityFrame[] {
  const i = frameIndexAt(frames, t);
  if (i < 0) return [];
  const a = frames[i];
  const b = frames[i + 1];
  if (!b || b.t <= a.t || t <= a.t) return a.entities;
  const f = Math.min(1, (t - a.t) / (b.t - a.t));
  const next = new Map<string, EntityFrame>();
  b.entities.forEach((e) => next.set(e.id, e));
  return a.entities.map((e) => {
    const n = next.get(e.id);
    if (!n) return e;
    return { ...e, x: e.x + (n.x - e.x) * f, y: e.y + (n.y - e.y) * f, z: e.z + (n.z - e.z) * f };
  });
}

/** Per-entity positional trails over the `n` frames up to and including frame index `i`. */
export function trailsAt(frames: Frame[], i: number, n: number): { id: string; side: string; path: [number, number][] }[] {
  if (i < 0) return [];
  const start = Math.max(0, i - n + 1);
  const acc = new Map<string, { id: string; side: string; path: [number, number][] }>();
  for (let k = start; k <= i; k++) {
    for (const e of frames[k].entities) {
      if (e.count <= 0) continue;
      let tr = acc.get(e.id);
      if (!tr) {
        tr = { id: e.id, side: e.side, path: [] };
        acc.set(e.id, tr);
      }
      const last = tr.path[tr.path.length - 1];
      if (!last || last[0] !== e.x || last[1] !== e.y) tr.path.push([e.x, e.y]);
    }
  }
  return [...acc.values()].filter((t) => t.path.length > 1);
}

/** Engagement counts binned over [0, duration] (for the timeline sparkline). */
export function engagementDensity(frames: Frame[], duration: number, bins: number, events?: EventRecord[]): number[] {
  const out = new Array<number>(bins).fill(0);
  if (duration <= 0) return out;
  let any = false;
  for (const f of frames) {
    if (f.engagements?.length) {
      any = true;
      const b = Math.min(bins - 1, Math.max(0, Math.floor((f.t / duration) * bins)));
      out[b] += f.engagements.length;
    }
  }
  if (!any && events) {
    for (const ev of events) {
      if (ev.type !== "Engaged") continue;
      const b = Math.min(bins - 1, Math.max(0, Math.floor((ev.t / duration) * bins)));
      out[b] += 1;
    }
  }
  return out;
}

export const EVENTS_OF_INTEREST = new Set([
  "Destroyed",
  "DecisionPoint",
  "ObjectiveStatus",
  "PhaseLineCrossed",
  "UnitCulminated",
  "CommsLost",
  "EffectStarted",
  "ScenarioEnd",
]);

export function interestingTimes(events: EventRecord[], aarMoments: { t: number }[] = []): number[] {
  const ts = new Set<number>();
  events.forEach((e) => EVENTS_OF_INTEREST.has(e.type) && ts.add(e.t));
  aarMoments.forEach((m) => ts.add(m.t));
  return [...ts].sort((a, b) => a - b);
}

export function nextTime(times: number[], t: number): number | undefined {
  return times.find((x) => x > t + 0.5);
}

export function prevTime(times: number[], t: number): number | undefined {
  for (let i = times.length - 1; i >= 0; i--) if (times[i] < t - 0.5) return times[i];
  return undefined;
}

/** Frame interval estimate (s) from the stream. */
export function frameInterval(frames: Frame[], fallback = 60): number {
  if (frames.length < 2) return fallback;
  const d = frames[1].t - frames[0].t;
  return d > 0 ? d : fallback;
}

/** Short human summary of an event's data payload. */
export function eventSummary(e: EventRecord): string {
  const d = e.data ?? {};
  const pick = (k: string) => (d[k] === undefined || d[k] === null ? undefined : d[k]);
  switch (e.type) {
    case "Engaged":
      return `${pick("weapon") ?? pick("kind") ?? "weapon"} · ${pick("shots") ?? "?"} shots · Pk ${pick("pk") ?? "?"} · ${Math.round(Number(pick("range_m") ?? 0))} m`;
    case "Damaged":
      return `−${pick("killed")} (rem ${pick("remaining")}) · pers −${pick("personnel_lost") ?? 0} · ${pick("cause") ?? ""}`;
    case "Destroyed":
      return `−${pick("killed")} · pers −${pick("personnel_lost") ?? 0} · ${pick("cause") ?? ""}`;
    case "DecisionPoint":
      return `${pick("decision_point")} → ${pick("option")} (${pick("authority")})`;
    case "ObjectiveStatus":
      return `${pick("objective")} → ${pick("controller")}`;
    case "PhaseLineCrossed":
      return `${pick("phase_line")}`;
    case "Detected":
      return `${pick("sensor")} · q ${pick("quality")}`;
    case "OrderIssued":
    case "OrderReceived":
      return `${pick("mission")} ${pick("latency_s") !== undefined ? `· ${pick("latency_s")} s` : ""}`;
    case "CommsLost":
      return `${pick("cause") ?? ""}`;
    case "EffectStarted":
    case "EffectEnded":
      return `${pick("kind")} ${pick("effect") ?? ""}`;
    case "Weather":
      return typeof d.state === "object" ? JSON.stringify(d.state) : String(d.state ?? "");
    case "Note":
      return String(pick("text") ?? "");
    default: {
      const s = Object.entries(d)
        .slice(0, 4)
        .map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
        .join(" ");
      return s;
    }
  }
}
