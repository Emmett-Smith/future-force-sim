import type { StateCreator } from "zustand";
import { api, ApiError, errMsg } from "../api/client";
import type { ForceDesign } from "../api/types";
import { cleanDesign } from "../lib/designYaml";
import { VIEWER, VIEWER_TIP } from "../api/viewer";
import { toastError, toastSuccess, toastWarn } from "../lib/toast";
import type { AppState, DesignsSlice, SaveDialogState } from "./types";

let validateTimer: ReturnType<typeof setTimeout> | null = null;
let validateSeq = 0;

function scheduleValidate(get: () => AppState) {
  if (validateTimer) clearTimeout(validateTimer);
  validateTimer = setTimeout(() => void get().validateBuilder(), 400);
}

export const SAMPLE_DESIGN_ID = "baseline_balanced";

/** Same rule as the backend (sim.core.design_tools._ID_RE); "_" ids are reserved templates. */
export const DESIGN_ID_RE = /^[A-Za-z0-9][A-Za-z0-9_-]*$/;
export function designIdProblem(id: string): string | null {
  if (!id) return "Give the design an ID.";
  if (id.startsWith("_")) return "IDs starting with “_” are reserved for templates. Choose another name.";
  if (!/^[A-Za-z0-9_-]+$/.test(id)) return "Use only letters, digits, “_” or “-” (no spaces).";
  return null;
}

// the pending interactive save (one at a time): resolved by answerSaveDialog
let pendingSave: ((id: string | null) => void) | null = null;

export const createDesignsSlice: StateCreator<AppState, [], [], DesignsSlice> = (set, get) => {
  useStoreRef.get = get;
  useStoreRef.set = set;
  return {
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
      // the id is the file name on the server (data/designs/<id>.yaml); the user can rename it
      id: `design_${new Date().toISOString().slice(0, 16).replace(/[-:T]/g, "")}`,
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
    if (VIEWER) {
      // no backend to validate against: keep the saved design's summary, flag edits as unchecked
      const prev = get().validation;
      const note = "Viewer mode: edits are not re-validated or re-costed (run the simulator locally for live checks).";
      if (get().builderDirty && !prev?.warnings.includes(note))
        set({ validation: { valid: prev?.valid ?? true, errors: prev?.errors ?? [], warnings: [...(prev?.warnings ?? []), note], summary: prev?.summary ?? null } });
      return;
    }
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

  saveDialog: null,

  saveBuilder: async () => (await get().saveDesignInteractive("save")) !== null,

  saveDesignInteractive: async (mode) => {
    const b = get().builder;
    if (!b) return null;
    if (VIEWER) {
      toastWarn(VIEWER_TIP);
      return null;
    }
    if (pendingSave) pendingSave(null); // a stale dialog is superseded
    const done = new Promise<string | null>((resolve) => (pendingSave = resolve));
    const openSaveAs = (error?: string) =>
      set({ saveDialog: { kind: "saveAs", suggestedId: suggestCopyId(b.id, get().designs.map((d) => d.id)), suggestedName: `${b.name} (copy)`, error } });
    if (mode === "saveAs") openSaveAs();
    else {
      const problem = designIdProblem(b.id);
      if (problem) openSaveAs(problem);
      else void attemptSave(b.id, false, false);
    }
    return done;
  },

  answerSaveDialog: async (a) => {
    const dlg = get().saveDialog;
    if (!dlg) return;
    if (a.action === "cancel") return finish(null);
    if (a.action === "toSaveAs") {
      const b = get().builder;
      set({ saveDialog: { kind: "saveAs", suggestedId: suggestCopyId(b?.id ?? "design", get().designs.map((d) => d.id)), suggestedName: `${b?.name ?? "Design"} (copy)` } });
      return;
    }
    if (a.action === "overwrite" && dlg.kind === "conflict") {
      set({ saveDialog: { ...dlg, busy: true, error: undefined } });
      await attemptSave(dlg.id, dlg.saveAs, true);
      return;
    }
    if (a.action === "submitSaveAs" && dlg.kind === "saveAs") {
      const problem = designIdProblem(a.id);
      if (problem) {
        set({ saveDialog: { ...dlg, error: problem } });
        return;
      }
      const b = get().builder;
      if (b && a.name.trim() && a.name !== b.name) set({ builder: { ...b, name: a.name.trim() } });
      set({ saveDialog: { ...dlg, busy: true, error: undefined } });
      await attemptSave(a.id, true, false);
    }
  },
  };
};

function suggestCopyId(id: string, taken: string[]): string {
  const base = (id.replace(/^_+/, "") || "design").replace(/_copy\d*$/, "");
  let cand = `${base}_copy`;
  for (let i = 2; taken.includes(cand); i++) cand = `${base}_copy${i}`;
  return cand;
}

function finish(id: string | null) {
  useStoreRef.set?.({ saveDialog: null });
  const r = pendingSave;
  pendingSave = null;
  r?.(id);
}

/** POST the builder design; 409 opens the overwrite question, 403/422 explain what to change. */
async function attemptSave(id: string, asCopy: boolean, overwrite: boolean) {
  const st = useStoreRef.get?.();
  const set = useStoreRef.set;
  if (!st || !set) return;
  const b = st.builder;
  if (!b) return finish(null);
  try {
    const body = cleanDesign(asCopy ? b : { ...b, id });
    const summary = await api.saveDesign(body, { overwrite, saveAs: asCopy ? id : undefined });
    toastSuccess(`Saved design “${summary.name}” as ${summary.id}`);
    const cur = useStoreRef.get?.().builder ?? b;
    set({ builder: { ...cur, id: summary.id }, builderSourceId: summary.id, builderDirty: false });
    await useStoreRef.get?.().loadDesigns();
    finish(summary.id);
  } catch (e) {
    const dlg: SaveDialogState | null = useStoreRef.get?.().saveDialog ?? null;
    if (e instanceof ApiError && e.status === 409) {
      set({ saveDialog: { kind: "conflict", id, saveAs: asCopy } });
    } else if (e instanceof ApiError && (e.status === 403 || e.status === 422) && dlg?.kind === "saveAs") {
      set({ saveDialog: { ...dlg, busy: false, error: e.detail } });
    } else if (e instanceof ApiError && e.status === 403) {
      set({ saveDialog: { kind: "saveAs", suggestedId: suggestCopyId(id, []), suggestedName: b.name, error: e.detail } });
    } else {
      toastError(`Save failed: ${errMsg(e)}`);
      finish(null);
    }
  }
}

/** set/get handles for the module-level helpers above (filled by createDesignsSlice). */
const useStoreRef: { get?: () => AppState; set?: (p: Partial<AppState>) => void } = {};
