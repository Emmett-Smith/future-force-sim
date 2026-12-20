/**
 * Space & EW timeline data shared by the globe strip and the Space & EW panel.
 *
 * Two sources, always labelled in the UI:
 *  - "replay": effect zones carried by the loaded replay frames (what the engine actually did:
 *    SPACE_ISR_PASS windows, SATCOM_OUTAGE, JAMMING_COMMS / JAMMING_GNSS, PNT_DEGRADED).
 *  - "orbits": SGP4 propagation of the NOTIONAL constellations in data/space/constellations.yaml
 *    over the AO centre (geometric access only; not used by the engine).
 *
 * PNT display model (NOTIONAL, display only): sigma = UERE * PDOP / max(0.05, 1 - g), where
 * g = 1 - (1 - I_jam)(1 - I_pnt) combines GNSS jamming affecting Blue at the AO with wide-area PNT
 * degradation (the same combination rule the engine's GNSS modifiers use, see sim/domains/space/pnt.py).
 */
import { useMemo } from "react";
import type { Frame, ScenarioOut } from "../../api/types";
import { makeProjector } from "../../lib/geo";
import { useStore } from "../../store";
import { useViews, viewDuration } from "../../store/viewsStore";
import { accessWindows, buildSats, lookFrom, pdopAt, satState, unionWindows, type Sat, type Window } from "./orbits";
import type { ConstellationsOut } from "./spaceTypes";

export interface Interval {
  start: number;
  end: number;
  intensity: number;
  owner: string;
  label?: string;
}

export interface SeriesPoint {
  t: number;
  [k: string]: number | null;
}

export interface SpaceTimeline {
  duration: number;
  aoLonLat: [number, number];
  /** per constellation id: access windows over the AO centre (propagated) */
  access: Record<string, Window[]>;
  accessUnion: Record<string, { start: number; end: number }[]>;
  /** replay effect intervals by kind (theatre-wide or local) */
  replay: Record<string, Interval[]>;
  hasReplay: boolean;
  /** 5-minute series: pdop, pnt_sigma_m, gnss_vis, satcom_vis, satcom_avail, gnss_degr, jam_comms */
  series: SeriesPoint[];
}

export function aoCenter(s: ScenarioOut): [number, number] {
  const [[w, so], [e, n]] = s.bounds_lonlat;
  return [(w + e) / 2, (so + n) / 2];
}

const satCache = new WeakMap<ConstellationsOut, Sat[]>();
export function satsOf(c: ConstellationsOut): Sat[] {
  let s = satCache.get(c);
  if (!s) {
    s = buildSats(c);
    satCache.set(c, s);
  }
  return s;
}

/** Effect intervals from frames: consecutive frames where a zone id is active. */
export function replayIntervals(frames: Frame[]): Record<string, Interval[]> {
  const out: Record<string, Interval[]> = {};
  if (!frames.length) return out;
  const open = new Map<string, Interval & { kind: string }>();
  const dtLast = frames.length > 1 ? frames[frames.length - 1].t - frames[frames.length - 2].t : 60;
  for (let i = 0; i < frames.length; i++) {
    const f = frames[i];
    const seen = new Set<string>();
    for (const e of f.effects ?? []) {
      seen.add(e.id);
      const cur = open.get(e.id);
      if (cur) {
        cur.end = f.t;
        cur.intensity = Math.max(cur.intensity, e.intensity ?? 0);
      } else {
        const local = e.x !== null && e.x !== undefined && (e.radius_m ?? 0) > 0;
        open.set(e.id, {
          kind: e.kind,
          start: f.t,
          end: f.t,
          intensity: e.intensity ?? 0,
          owner: e.owner,
          label: local ? `${e.id} (r ${Math.round(Number(e.radius_m) / 1000)} km)` : `${e.id} (theatre)`,
        });
      }
    }
    for (const [id, iv] of open) {
      if (!seen.has(id)) {
        (out[iv.kind] ??= []).push({ start: iv.start, end: f.t, intensity: iv.intensity, owner: iv.owner, label: iv.label });
        open.delete(id);
      }
    }
  }
  for (const iv of open.values()) {
    (out[iv.kind] ??= []).push({ start: iv.start, end: iv.end + dtLast, intensity: iv.intensity, owner: iv.owner, label: iv.label });
  }
  return out;
}

/** Max intensity of zones of `kinds` affecting `side` at the AO point (x, y metres) in a frame. */
export function zoneIntensityAt(f: Frame | null, kinds: string[], side: string, x: number, y: number): number {
  if (!f) return 0;
  let m = 0;
  for (const e of f.effects ?? []) {
    if (!kinds.includes(e.kind)) continue;
    if (e.affects && e.affects !== side && e.affects !== "all" && e.affects !== "both") continue;
    const local = e.x !== null && e.x !== undefined && (e.radius_m ?? 0) > 0;
    if (local && Math.hypot(Number(e.x) - x, Number(e.y) - y) > Number(e.radius_m)) continue;
    m = Math.max(m, e.intensity ?? 0);
  }
  return m;
}

export function useSpaceTimeline(): SpaceTimeline | null {
  const scenario = useStore((s) => s.scenario);
  const frames = useStore((s) => s.frames);
  const constellations = useViews((s) => s.constellations);
  const runId = useStore((s) => s.runId);
  return useMemo(() => {
    if (!scenario) return null;
    const duration = viewDuration();
    const ao = aoCenter(scenario);
    const start = new Date(scenario.start_time);
    const access: Record<string, Window[]> = {};
    const accessUnion: Record<string, { start: number; end: number }[]> = {};
    const sats = constellations ? satsOf(constellations) : [];
    if (constellations) {
      for (const con of constellations.constellations) {
        if (con.role !== "isr_eo" && con.role !== "isr_sar") continue;
        access[con.id] = accessWindows(sats, con, start, ao[0], ao[1], 0, duration, 30);
        accessUnion[con.id] = unionWindows(access[con.id]);
      }
    }
    const replay = replayIntervals(frames);
    const proj = makeProjector(scenario);
    const [ax, ay] = proj.toXY(ao[0], ao[1]);
    // index frames for series lookup
    const series: SeriesPoint[] = [];
    const step = 300;
    let fi = 0;
    const uere = constellations?.pnt_uere_m ?? 4;
    const satcomSats = sats.filter((s) => s.constellation.role === "satcom");
    for (let t = 0; t <= duration; t += step) {
      while (fi + 1 < frames.length && frames[fi + 1].t <= t) fi++;
      const f = frames.length ? frames[fi] : null;
      const date = new Date(start.getTime() + t * 1000);
      const p: SeriesPoint = { t };
      const iJam = zoneIntensityAt(f, ["jamming_gnss"], "blue", ax, ay);
      const iPnt = zoneIntensityAt(f, ["pnt_degraded"], "blue", ax, ay);
      const g = 1 - (1 - iJam) * (1 - iPnt);
      p.gnss_degr = frames.length ? g : null;
      p.jam_comms = frames.length ? zoneIntensityAt(f, ["jamming_comms"], "blue", ax, ay) : null;
      p.satcom_avail = frames.length ? 1 - zoneIntensityAt(f, ["satcom_outage"], "blue", ax, ay) : null;
      if (constellations) {
        const pd = pdopAt(sats, date, ao[0], ao[1]);
        p.gnss_vis = pd.nVis;
        p.pdop = pd.pdop;
        p.pnt_sigma_m = pd.pdop !== null ? (uere * pd.pdop) / Math.max(0.05, 1 - (frames.length ? g : 0)) : null;
        let vis = 0;
        for (const s of satcomSats) {
          const st = satState(s, date);
          if (st && lookFrom(ao[0], ao[1], 0, st).elevationDeg >= s.constellation.min_elevation_deg) vis++;
        }
        p.satcom_vis = vis;
      }
      series.push(p);
    }
    return { duration, aoLonLat: ao, access, accessUnion, replay, hasReplay: frames.length > 0, series };
    // runId/frames.length capture replay changes; frames array identity changes while streaming
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scenario, constellations, runId, frames.length]);
}
