import { defineConfig, devices } from "@playwright/test";

/**
 * Smoke test for the Quick Start flow against the REAL backend.
 * Starts (or reuses) the FastAPI backend on :8000 and the Vite dev server on :5173.
 */
// PW_BASE_URL=http://127.0.0.1:5180 runs against servers you started yourself (no webServer).
const EXTERNAL = process.env.PW_BASE_URL;

export default defineConfig({
  testDir: "./tests",
  testMatch: /.*\.spec\.ts/,
  timeout: 15 * 60_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: EXTERNAL ?? "http://127.0.0.1:5173",
    acceptDownloads: true,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    viewport: { width: 1600, height: 950 },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1600, height: 950 } } }],
  webServer: EXTERNAL ? undefined : [
    {
      command: "../.venv/bin/python -m uvicorn sim.api.app:app --host 127.0.0.1 --port 8000",
      cwd: "..",
      url: "http://127.0.0.1:8000/api/health",
      reuseExistingServer: true,
      timeout: 120_000,
    },
    {
      command: "npm run dev -- --port 5173 --strictPort",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: true,
      timeout: 120_000,
    },
  ],
});
