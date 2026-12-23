import { defineConfig, devices } from "@playwright/test";

/**
 * Browser specs (Quick Start, first-time user, expert features) against the REAL backend.
 * Starts (or reuses) a FastAPI backend on :8010 and a Vite dev server on :5180 proxied to it.
 * Ports 8000/5173 are deliberately NOT used (they are reserved for live demos).
 */
// PW_BASE_URL=http://127.0.0.1:5180 runs against servers you started yourself (no webServer).
const EXTERNAL = process.env.PW_BASE_URL;

export default defineConfig({
  testDir: "./tests",
  testMatch: /.*\.spec\.ts/,
  // the WebGL-heavy map/globe specs have their own configs (software GL flags): tests/views.config.ts,
  // tests/basemap.config.ts; viewer.spec.ts needs the static viewer build (tests/viewer.config.ts)
  testIgnore: /(views|basemap|viewer)\.spec\.ts/,
  timeout: 15 * 60_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: EXTERNAL ?? "http://127.0.0.1:5180",
    acceptDownloads: true,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    viewport: { width: 1600, height: 950 },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1600, height: 950 } } }],
  webServer: EXTERNAL ? undefined : [
    {
      command: ".venv/bin/python -m uvicorn sim.api.app:app --host 127.0.0.1 --port 8010",
      cwd: "..",
      url: "http://127.0.0.1:8010/api/health",
      reuseExistingServer: true,
      timeout: 120_000,
    },
    {
      command: "npm run dev -- --port 5180 --strictPort",
      env: { FFS_API_URL: "http://127.0.0.1:8010" },
      url: "http://127.0.0.1:5180",
      reuseExistingServer: true,
      timeout: 120_000,
    },
  ],
});
