import type { StateCreator } from "zustand";
import { api, errMsg } from "../api/client";
import { toastError } from "../lib/toast";
import type { AppState, CatalogSlice } from "./types";

export const createCatalogSlice: StateCreator<AppState, [], [], CatalogSlice> = (set) => ({
  catalog: [],
  catalogById: {},
  catalogStatus: "idle",
  loadCatalog: async () => {
    set({ catalogStatus: "loading" });
    try {
      const cat = await api.catalog();
      const byId: Record<string, (typeof cat)[number]> = {};
      cat.forEach((p) => (byId[p.id] = p));
      set({ catalog: cat, catalogById: byId, catalogStatus: "ready" });
    } catch (e) {
      set({ catalogStatus: "error" });
      toastError(`Catalog: ${errMsg(e)}`);
    }
  },
});
