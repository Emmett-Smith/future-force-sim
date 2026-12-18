import type { StateCreator } from "zustand";
import { api, errMsg } from "../api/client";
import type { ForceDesign } from "../api/types";
import { cleanDesign } from "../lib/designYaml";
import { toastError, toastSuccess } from "../lib/toast";
import type { AppState, DesignsSlice } from "./types";

let validateTimer: ReturnType<typeof setTimeout> | null = null;
let validateSeq = 0;

function scheduleValidate(get: () => AppState) {
  if (validateTimer) clearTimeout(validateTimer);
  validateTimer = setTimeout(() => void get().validateBuilder(), 400);
}

export const SAMPLE_DESIGN_ID = "baseline_balanced";

export const createDesignsSlice: StateCreator<AppState, [], [], DesignsSlice> = (set, get) => ({
  designs: [],
  designsStatus: "idle",
  builder: null,
  builderSourceId: null,
  builderDirty: false,
  validation: null,
  validating: false,
  selectedElementId: null,

  loadDesigns: async () => {
    set({ designsStatus: "loading" });
    try {
      const ds = await api.designs();
      set({ designs: ds, designsStatus: "ready" });
      return ds;
    } catch (e) {
      set({ designsStatus: "error" });
      toastError(`Designs: ${errMsg(e)}`);
      return [];
    }
  },

  loadDesignIntoBuilder: async (id) => {
    try {
      const out = await api.design(id);
      set({
        builder: out.design,
        builderSourceId: id,
        builderDirty: false,
        validation: { valid: true, errors: [], warnings: [], summary: out.summary },
        selectedElementId: null,
      });
      scheduleValidate(get);
      return out.design;
    } catch (e) {
      toastError(`Load design ${id}: ${errMsg(e)}`);
      return null;
    }
  },

  newDesign: () => {
    const d: ForceDesign = {
      id: `user_design_${new Date().toISOString().slice(0, 16).replace(/[-:T]/g, "")}`,
      name: "New design",
      description: "",
      author: "team",
      version: "0.1",
      concept: "",
      c2_nodes: [],
      elements: [],
      decision_points: [],
      tags: [],
    };
    set({ builder: d, builderSourceId: null, builderDirty: true, validation: null, selectedElementId: null });
  },

  setBuilder: (d, sourceId, dirty = true) => {
    set({ builder: d, builderSourceId: sourceId, builderDirty: dirty, selectedElementId: null });
    scheduleValidate(get);
  },

  patchBuilder: (p) => {
    const b = get().builder;
    if (!b) return;
    set({ builder: { ...b, ...p }, builderDirty: true });
    scheduleValidate(get);
  },

  upsertElement: (el, replaceId) => {
    const b = get().builder;
    if (!b) return;
    const key = replaceId ?? el.id;
    const idx = b.elements.findIndex((e) => e.id === key);
    const elements = [...b.elements];
    if (idx >= 0) elements[idx] = el;
    else elements.push(el);
    set({ builder: { ...b, elements }, builderDirty: true, selectedElementId: el.id });
    scheduleValidate(get);
  },

  removeElement: (id) => {
    const b = get().builder;
    if (!b) return;
    set({
      builder: { ...b, elements: b.elements.filter((e) => e.id !== id) },
      builderDirty: true,
      selectedElementId: get().selectedElementId === id ? null : get().selectedElementId,
    });
    scheduleValidate(get);
  },

  upsertC2Node: (n, replaceId) => {
    const b = get().builder;
    if (!b) return;
    const nodes = [...(b.c2_nodes ?? [])];
    const key = replaceId ?? n.id;
    const idx = nodes.findIndex((x) => x.id === key);
    if (idx >= 0) nodes[idx] = n;
    else nodes.push(n);
    // re-point children if the id changed
    const elements =
      replaceId && replaceId !== n.id
        ? b.elements.map((e) => (e.parent === replaceId ? { ...e, parent: n.id } : e))
        : b.elements;
    set({ builder: { ...b, c2_nodes: nodes, elements }, builderDirty: true });
    scheduleValidate(get);
  },

  removeC2Node: (id) => {
    const b = get().builder;
    if (!b) return;
    const nodes = (b.c2_nodes ?? [])
      .filter((n) => n.id !== id)
      .map((n) => (n.parent === id ? { ...n, parent: null } : n));
    const elements = b.elements.map((e) => (e.parent === id ? { ...e, parent: null } : e));
    set({ builder: { ...b, c2_nodes: nodes, elements }, builderDirty: true });
    scheduleValidate(get);
  },

  selectElement: (id) => set({ selectedElementId: id }),

  validateBuilder: async () => {
    const b = get().builder;
    if (!b || get().backend !== "online") return;
    const seq = ++validateSeq;
    set({ validating: true });
    try {
      const v = await api.validateDesign(cleanDesign(b));
      if (seq === validateSeq) set({ validation: v, validating: false });
    } catch (e) {
      if (seq === validateSeq)
        set({
          validation: { valid: false, errors: [errMsg(e)], warnings: [], summary: get().validation?.summary ?? null },
          validating: false,
        });
    }
  },

  saveBuilder: async () => {
    const b = get().builder;
    if (!b) return false;
    try {
      const summary = await api.saveDesign(cleanDesign(b));
      toastSuccess(`Saved design “${summary.name}” (${summary.id})`);
      // the backend may prefix saved ids (data/designs/user_<id>.yaml): keep its handle
      set({ builderSourceId: summary.id, builderDirty: false });
      await get().loadDesigns();
      return true;
    } catch (e) {
      toastError(`Save failed: ${errMsg(e)}`);
      return false;
    }
  },
});
