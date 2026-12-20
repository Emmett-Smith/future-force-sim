/**
 * Tiny Vite plugin for CesiumJS static assets (Workers, Assets, Widgets, ThirdParty).
 * Dev: serves node_modules/cesium/Build/Cesium/* at /cesium/*. Build: copies them to <outDir>/cesium.
 * The globe sets window.CESIUM_BASE_URL = "/cesium/" before importing cesium (src/components/globe/cesiumBase.ts).
 * No Cesium ion token is used anywhere (imagery: bundled Natural Earth II tiles; terrain: ellipsoid).
 */
import { createReadStream, existsSync, statSync } from "node:fs";
import { cp } from "node:fs/promises";
import { extname, join, normalize, resolve } from "node:path";
import type { Plugin } from "vite";

const SRC = resolve(__dirname, "node_modules/cesium/Build/Cesium");
const DIRS = ["Workers", "Assets", "Widgets", "ThirdParty"];
const MIME: Record<string, string> = {
  ".js": "text/javascript",
  ".json": "application/json",
  ".css": "text/css",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".xml": "application/xml",
  ".wasm": "application/wasm",
  ".svg": "image/svg+xml",
};

export default function cesiumAssets(): Plugin {
  let outDir = "dist";
  return {
    name: "ffs-cesium-assets",
    configResolved(c) {
      outDir = resolve(c.root, c.build.outDir);
    },
    configureServer(server) {
      server.middlewares.use("/cesium", (req, res, next) => {
        const url = decodeURIComponent((req.url ?? "/").split("?")[0]);
        const file = normalize(join(SRC, url));
        if (!file.startsWith(SRC) || !existsSync(file) || !statSync(file).isFile()) return next();
        res.setHeader("Content-Type", MIME[extname(file)] ?? "application/octet-stream");
        res.setHeader("Cache-Control", "public, max-age=86400");
        createReadStream(file).pipe(res);
      });
    },
    async writeBundle() {
      for (const d of DIRS) await cp(join(SRC, d), join(outDir, "cesium", d), { recursive: true });
    },
  };
}
