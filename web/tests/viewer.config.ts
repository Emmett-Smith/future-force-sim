import { defineConfig, devices } from "@playwright/test";

/**
 * Static GitHub Pages viewer (VITE_VIEWER=1) spec: tests/viewer.spec.ts.
 * Default: serves web/dist-viewer (build it first: bash scripts/build_viewer.sh) with `python3 -m http.server`
 * on :8811 so the site lives under /future-force-sim/ exactly like on Pages (ports 8000/5173 are reserved
 * for live demos). Against the live site:
 *   FFS_VIEWER_URL=https://emmett-smith.github.io/future-force-sim/ npx playwright test -c tests/viewer.config.ts
 */
const external = process.env.FFS_VIEWER_URL;
const PORT = Number(process.env.FFS_VIEWER_PORT ?? 8811);
export default defineConfig({
  testDir: ".",
  testMatch: /viewer\.spec\.ts/,
  timeout: 6 * 60_000,
  expect: { timeout: 45_000 },
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: external ?? `http://127.0.0.1:${PORT}/future-force-sim/`,
    trace: "retain-on-failure",
    viewport: { width: 1600, height: 950 },
    launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1600, height: 950 } } }],
  webServer: external
    ? undefined
    : {
        // a throwaway root whose /future-force-sim/ is the viewer build (symlink), like the Pages URL layout
        command: `mkdir -p .viewer-serve && ln -sfn ../dist-viewer .viewer-serve/future-force-sim && python3 -m http.server ${PORT} --bind 127.0.0.1 --directory .viewer-serve`,
        cwd: "..",
        url: `http://127.0.0.1:${PORT}/future-force-sim/data/api/health/index.json`,
        reuseExistingServer: false,
        timeout: 60_000,
      },
});
