/**
 * Multi-view workspace state (map extents, COP mode, extra overlay layers, side-profile line,
 * constellations, preview clock). A separate small Zustand store so it never collides with the
 * app-shell store; the shared replay clock stays in the main store (`playhead`), see useSimTime().
 */
import { create } from "zustand";
import { apiUrl } from "../api/client";
import type { XY } from "../api/types";
import { VIEWER } from "../api/viewer";
import type { ConstellationsOut, TerrainProfileOut } from "../components/globe/spaceTypes";
import type { BasemapId } from "../lib/basemaps";
import { useStore } from "./index";

export type MapExtent = "tactical" | "operational" | "theater";
export type CopMode = "truth" | "blue" | "red";

export const VIEW_LAYER_KEYS = [
  "basemap",
  "places",
  "airfields",
  "rangeRings",
  "weaponRings",
  "killBoxes",
  "nais",
] as const;
export type ViewLayerKey = (typeof VIEW_LAYER_KEYS)[number];

export const VIEW_LAYER_LABEL: Record<ViewLayerKey, string> = {
  basemap: "Coast & borders (Natural Earth)",
  places: "Reference places",
  airfields: "Airfields",
  rangeRings: "Range rings (from Camp)",
  weaponRings: "AD / sensor rings",
  killBoxes: "Kill boxes",
  nais: "NAIs / TAIs",
};

type Status = "idle" | "loading" | "ready" | "error";

export interface ProfileState {
  a: XY | null;
  b: XY | null;
  /** 0 = not drawing, 1 = waiting for first click, 2 = waiting for second click */
  drawing: 0 | 1 | 2;
  /** entity id used as the radar / observer position (null = start point of the line) */
  sensorId: string | null;
  sensorMastM: number;
  data: TerrainProfileOut | null;
  /** hovered point on the profile chart (scenario metres) mirrored as a marker on the 2D map */
  hover: XY | null;
  status: Status;
  error: string | null;
}

export type TileStatus = "loading" | "ok" | "failed";

interface ViewsState {
  /** raster basemap under everything (tiles), the bundled offline fallback, or none */
  basemapId: BasemapId;
  /** health of the selected tile basemap; "failed" switches the map to the offline fallback */
  tileStatus: TileStatus;
  /** bumped by "Retry tiles" to re-create the tile source */
  tileRetry: number;
  /** opacity of the synthetic terrain grid drawn over the basemap */
  terrainOpacity: number;
  /** official Scenario Package map page shown as a georeferenced overlay (null = none) */
  packageMapId: string | null;
  packageOpacity: number;
  setBasemap: (b: BasemapId) => void;
  setTileStatus: (s: TileStatus) => void;
  retryTiles: () => void;
  setTerrainOpacity: (o: number) => void;
  setPackageMap: (id: string | null) => void;
  setPackageOpacity: (o: number) => void;
  extent: MapExtent;
  /** bumped on every extent button click so the map flies even if the extent is unchanged */
  extentNonce: number;
  zoom: number;
  copMode: CopMode;
  viewLayers: Record<ViewLayerKey, boolean>;
  profile: ProfileState;
  constellations: ConstellationsOut | null;
  constStatus: Status;
  constError: string | null;
  /** free-running clock (s after scenario start) used only while no replay is loaded */
  previewT: number;
  previewPlaying: boolean;
  previewSpeed: number;
  setExtent: (e: MapExtent) => void;
  setZoom: (z: number) => void;
  setCopMode: (m: CopMode) => void;
  toggleViewLayer: (k: ViewLayerKey) => void;
  startProfileDraw: () => void;
  profileClick: (p: XY) => void;
  setProfileLine: (a: XY, b: XY) => void;
  clearProfile: () => void;
  patchProfile: (p: Partial<ProfileState>) => void;
  loadProfile: () => Promise<void>;
  loadConstellations: () => Promise<void>;
  setPreviewT: (t: number) => void;
  setPreviewPlaying: (p: boolean) => void;
  setPreviewSpeed: (s: number) => void;
}

const DEFAULT_OFF: ViewLayerKey[] = ["weaponRings", "killBoxes", "nais"];

async function getJson<T>(path: string): Promise<T> {
  if (VIEWER && path.includes("?")) {
    // computed on demand by the backend (e.g. terrain profiles): not part of the static export
    throw new Error("Viewer mode: this view is computed by the simulator. Run it on your computer to use it.");
  }
  const r = await fetch(apiUrl(path), { headers: { Accept: "application/json" } });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try {
      const j = (await r.json()) as { detail?: string };
      if (j.detail) msg = `${r.status}: ${j.detail}`;
    } catch {
      /* ignore */
    }
    if (r.status === 404 && /Not Found/i.test(msg)) msg = "endpoint missing — restart the API (make api) to load sim/api/routes_views.py";
    throw new Error(msg);
  }
  return (await r.json()) as T;
}

const LS_BASEMAP = "ffs.map.basemap";
const BASEMAP_IDS: BasemapId[] = ["imagery", "topo", "streets", "offline", "none"];
function initialBasemap(): BasemapId {
  try {
    const v = globalThis.localStorage?.getItem(LS_BASEMAP) as BasemapId | null;
    if (v && BASEMAP_IDS.includes(v)) return v;
  } catch {
    /* no storage */
  }
  return "imagery";
}

export const useViews = create<ViewsState>()((set, get) => ({
  basemapId: initialBasemap(),
  tileStatus: "loading",
  tileRetry: 0,
  terrainOpacity: 0.35,
  packageMapId: null,
  packageOpacity: 0.75,
  setBasemap: (b) => {
    try {
      globalThis.localStorage?.setItem(LS_BASEMAP, b);
    } catch {
      /* no storage */
    }
    set({ basemapId: b, tileStatus: "loading" });
  },
  setTileStatus: (s) => {
    if (get().tileStatus !== s) set({ tileStatus: s });
  },
  retryTiles: () => set({ tileRetry: get().tileRetry + 1, tileStatus: "loading" }),
  setTerrainOpacity: (o) => set({ terrainOpacity: Math.max(0, Math.min(1, o)) }),
  setPackageMap: (id) => set({ packageMapId: id }),
  setPackageOpacity: (o) => set({ packageOpacity: Math.max(0, Math.min(1, o)) }),
  extent: "tactical",
  extentNonce: 0,
  zoom: 9,
  copMode: "truth",
  viewLayers: Object.fromEntries(VIEW_LAYER_KEYS.map((k) => [k, !DEFAULT_OFF.includes(k)])) as Record<ViewLayerKey, boolean>,
  profile: { a: null, b: null, drawing: 0, sensorId: null, sensorMastM: 10, data: null, hover: null, status: "idle", error: null },
  constellations: null,
  constStatus: "idle",
  constError: null,
  previewT: 0,
  previewPlaying: false,
  previewSpeed: 120,

  setExtent: (e) => set({ extent: e, extentNonce: get().extentNonce + 1 }),
  setZoom: (z) => set({ zoom: z }),
  setCopMode: (m) => set({ copMode: m }),
  toggleViewLayer: (k) => set({ viewLayers: { ...get().viewLayers, [k]: !get().viewLayers[k] } }),
  startProfileDraw: () => set({ profile: { ...get().profile, drawing: 1, a: null, b: null, data: null, status: "idle" } }),
  profileClick: (p) => {
    const pr = get().profile;
    if (pr.drawing === 1) set({ profile: { ...pr, a: p, drawing: 2 } });
    else if (pr.drawing === 2) {
      set({ profile: { ...pr, b: p, drawing: 0 } });
      void get().loadProfile();
    }
  },
  setProfileLine: (a, b) => {
    set({ profile: { ...get().profile, a, b, drawing: 0 } });
    void get().loadProfile();
  },
  clearProfile: () => set({ profile: { ...get().profile, a: null, b: null, drawing: 0, data: null, status: "idle", error: null } }),
  patchProfile: (p) => set({ profile: { ...get().profile, ...p } }),
  loadProfile: async () => {
    const { a, b } = get().profile;
    if (!a || !b) return;
    set({ profile: { ...get().profile, status: "loading", error: null } });
    try {
      const q = new URLSearchParams({ x0: String(a[0]), y0: String(a[1]), x1: String(b[0]), y1: String(b[1]), n: "400" });
      const data = await getJson<TerrainProfileOut>(`/api/views/terrain_profile?${q}`);
      set({ profile: { ...get().profile, data, status: "ready" } });
    } catch (e) {
      set({ profile: { ...get().profile, status: "error", error: e instanceof Error ? e.message : String(e) } });
    }
  },
  loadConstellations: async () => {
    if (get().constStatus === "loading") return;
    set({ constStatus: "loading", constError: null });
    try {
      const c = await getJson<ConstellationsOut>("/api/views/constellations");
      set({ constellations: c, constStatus: "ready" });
    } catch (e) {
      set({ constStatus: "error", constError: e instanceof Error ? e.message : String(e) });
    }
  },
  setPreviewT: (t) => set({ previewT: Math.max(0, t) }),
  setPreviewPlaying: (p) => {
    if (p === get().previewPlaying) return;
    set({ previewPlaying: p });
    if (!p) return;
    // preview clock loop (only while no replay is loaded; a replay hands the clock to the timeline)
    let last = performance.now();
    const loop = (now: number) => {
      const v = get();
      if (!v.previewPlaying) return;
      if (useStore.getState().frames.length) return set({ previewPlaying: false });
      const dt = Math.min(0.25, (now - last) / 1000);
      last = now;
      const dur = viewDuration();
      const t = v.previewT + dt * v.previewSpeed;
      set({ previewT: t >= dur ? 0 : t });
      requestAnimationFrame(loop);
    };
    requestAnimationFrame(loop);
  },
  setPreviewSpeed: (s) => set({ previewSpeed: s }),
}));

/** Scenario duration (s) for timelines: replay duration when a run is loaded, else scenario length. */
export function viewDuration(): number {
  const st = useStore.getState();
  if (st.frames.length) return st.runDuration();
  return (st.scenario?.duration_h ?? 36) * 3600;
}

/**
 * The shared clock: seconds after scenario start. Uses the replay playhead when frames are loaded
 * (so the globe, profile, Space & EW panel and 2D map stay in lock-step with the timeline),
 * otherwise the views store's preview clock.
 */
export function useSimTime(): { t: number; source: "replay" | "preview" } {
  const hasFrames = useStore((s) => s.frames.length > 0);
  const playhead = useStore((s) => s.playhead);
  const previewT = useViews((s) => s.previewT);
  return hasFrames ? { t: playhead, source: "replay" } : { t: previewT, source: "preview" };
}

/** Seek the shared clock (replay playhead if a replay is loaded, else the preview clock). */
export function seekSimTime(t: number) {
  const st = useStore.getState();
  if (st.frames.length) st.setPlayhead(t);
  else useViews.getState().setPreviewT(Math.min(t, viewDuration()));
}
