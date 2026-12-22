/// <reference types="vitest/config" />
import { defineConfig, searchForWorkspaceRoot } from "vite";
import react from "@vitejs/plugin-react";
import cesiumAssets from "./vite.cesium";

const API_TARGET = process.env.FFS_API_URL ?? "http://127.0.0.1:8000";
// Static read-only viewer for GitHub Pages (scripts/build_viewer.sh): VITE_VIEWER=1 makes the app read
// precomputed JSON under <base>data/ (src/api/viewer.ts) and serves it under /future-force-sim/.
const VIEWER = process.env.VITE_VIEWER === "1";
const BASE = VIEWER ? (process.env.FFS_VIEWER_BASE ?? "/future-force-sim/") : "/";

// https://vite.dev/config/
export default defineConfig({
  base: BASE,
  plugins: [react(), cesiumAssets()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    // the viewer's "Run on your computer" page imports ../docs/RUN_LOCALLY.md
    fs: { allow: [searchForWorkspaceRoot(process.cwd()), "../docs"] },
    proxy: {
      "/api": { target: API_TARGET, changeOrigin: true },
      "/ws": { target: API_TARGET.replace(/^http/, "ws"), ws: true, changeOrigin: true },
    },
  },
  preview: {
    host: "127.0.0.1",
    port: 4173,
    proxy: {
      "/api": { target: API_TARGET, changeOrigin: true },
      "/ws": { target: API_TARGET.replace(/^http/, "ws"), ws: true, changeOrigin: true },
    },
  },
  build: {
    chunkSizeWarningLimit: 1600,
    rollupOptions: {
      output: {
        manualChunks: {
          react: ["react", "react-dom", "zustand"],
          blueprint: ["@blueprintjs/core", "@blueprintjs/select"],
          map: ["maplibre-gl"],
          deck: ["@deck.gl/core", "@deck.gl/layers", "@deck.gl/mapbox"],
          charts: ["recharts"],
        },
      },
    },
  },
  test: {
    include: ["src/**/*.test.ts", "src/**/*.test.tsx"],
    environment: "node",
  },
});
