import type { StateCreator } from "zustand";
import { api, errMsg } from "../api/client";
import { fitTransform, minPoints, type ControlPoint } from "../lib/georef";
import { toastError, toastSuccess } from "../lib/toast";
import type { AppState, DraftPoint, GeorefDraft, GeorefSlice, OverlayView } from "./types";

const VIEW_KEY = "ffs.georef.view";

function loadViews(): Record<string, OverlayView> {
  try {
    return JSON.parse(localStorage.getItem(VIEW_KEY) ?? "{}") as Record<string, OverlayView>;
  } catch {
    return {};
  }
}

export function completePoints(points: DraftPoint[]): ControlPoint[] {
  return points.filter(
    (p): p is ControlPoint => [p.px, p.py, p.x, p.y].every((v) => typeof v === "number" && Number.isFinite(v)),
  );
}

function readImageSize(url: string): Promise<{ width: number; height: number }> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve({ width: img.naturalWidth, height: img.naturalHeight });
    img.onerror = () => reject(new Error("could not read image (use PNG or JPEG)"));
    img.src = url;
  });
}

export const createGeorefSlice: StateCreator<AppState, [], [], GeorefSlice> = (set, get) => {
  const patchDraft = (p: Partial<GeorefDraft>) => {
    const d = get().georefDraft;
    if (d) set({ georefDraft: { ...d, ...p } });
  };
  const persistViews = () => localStorage.setItem(VIEW_KEY, JSON.stringify(get().overlayViews));

  return {
    overlays: [],
    overlaysStatus: "idle",
    overlayViews: loadViews(),
    georefDraft: null,
    mapPick: null,

    loadOverlays: async () => {
      set({ overlaysStatus: "loading" });
      try {
        set({ overlays: await api.georefOverlays(), overlaysStatus: "ready" });
      } catch (e) {
        set({ overlaysStatus: "error" });
        toastError(`Overlays: ${errMsg(e)}`);
      }
    },
    overlayView: (id) => get().overlayViews[id] ?? { visible: true, opacity: get().overlays.find((o) => o.id === id)?.opacity ?? 0.6 },
    setOverlayView: (id, p) => {
      set({ overlayViews: { ...get().overlayViews, [id]: { ...get().overlayView(id), ...p } } });
      persistViews();
    },
    deleteOverlay: async (id) => {
      try {
        await api.deleteGeorefOverlay(id);
        const views = { ...get().overlayViews };
        delete views[id];
        set({ overlays: get().overlays.filter((o) => o.id !== id), overlayViews: views });
        persistViews();
      } catch (e) {
        toastError(`Delete overlay: ${errMsg(e)}`);
      }
    },

    startDraft: async (file) => {
      if (!/^image\/(png|jpeg)$/.test(file.type)) {
        toastError("Map image must be a PNG or JPEG file.");
        return;
      }
      const url = URL.createObjectURL(file);
      try {
        const { width, height } = await readImageSize(url);
        const old = get().georefDraft;
        if (old) URL.revokeObjectURL(old.imageUrl);
        set({
          georefDraft: {
            file,
            imageUrl: url,
            filename: file.name,
            name: file.name.replace(/\.[^.]+$/, ""),
            width,
            height,
            method: "affine",
            points: [],
            preview: true,
            opacity: 0.6,
            saving: false,
          },
          mapPick: null,
        });
      } catch (e) {
        URL.revokeObjectURL(url);
        toastError(errMsg(e));
      }
    },
    patchDraft,
    setDraftPoint: (i, p) => {
      const d = get().georefDraft;
      if (!d) return;
      const points = d.points.map((q, k) => (k === i ? { ...q, ...p } : q));
      set({ georefDraft: { ...d, points } });
    },
    addDraftPoint: (p = {}) => {
      const d = get().georefDraft;
      if (!d) return -1;
      set({ georefDraft: { ...d, points: [...d.points, p] } });
      return d.points.length;
    },
    removeDraftPoint: (i) => {
      const d = get().georefDraft;
      if (!d) return;
      set({ georefDraft: { ...d, points: d.points.filter((_, k) => k !== i) }, mapPick: null });
    },
    clearDraft: () => {
      const d = get().georefDraft;
      if (d) URL.revokeObjectURL(d.imageUrl);
      set({ georefDraft: null, mapPick: null });
    },
    saveDraft: async () => {
      const d = get().georefDraft;
      if (!d) return false;
      const cps = completePoints(d.points);
      try {
        if (cps.length < minPoints(d.method)) throw new Error(`need at least ${minPoints(d.method)} complete control points`);
        fitTransform(cps, d.method); // client-side validation; the server re-fits authoritatively
      } catch (e) {
        toastError(`Cannot save overlay: ${errMsg(e)}`);
        return false;
      }
      patchDraft({ saving: true });
      try {
        const rec = await api.createGeorefOverlay(d.file, d.filename, {
          name: d.name || d.filename,
          method: d.method,
          control_points: cps,
          opacity: d.opacity,
        });
        set({
          overlays: [...get().overlays, rec],
          overlayViews: { ...get().overlayViews, [rec.id]: { visible: true, opacity: d.opacity } },
        });
        persistViews();
        get().clearDraft();
        toastSuccess(`Saved overlay "${rec.name}" (RMS ${rec.rms_m.toFixed(1)} m)`);
        return true;
      } catch (e) {
        patchDraft({ saving: false });
        toastError(`Save overlay: ${errMsg(e)}`);
        return false;
      }
    },
    setMapPick: (i) => set({ mapPick: i }),
  };
};
