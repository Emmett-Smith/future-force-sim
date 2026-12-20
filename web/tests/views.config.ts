import { defineConfig, devices } from "@playwright/test";

/**
 * Multi-view workspace spec (tests/views.spec.ts) against the REAL backend.
 * Default: reuse/start the API on :8000 and Vite on :5173 (like playwright.config.ts).
 * To run against other ports (e.g. while :8000 is busy): FFS_WEB_URL=http://127.0.0.1:5191 npx playwright test -c tests/views.config.ts
 * (start Vite yourself with FFS_API_URL pointing at your API).
 */
const external = process.env.FFS_WEB_URL;
export default defineConfig({
  testDir: ".",
  testMatch: /views\.spec\.ts/,
  timeout: 10 * 60_000,
  expect: { timeout: 30_000 },
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: external ?? "http://127.0.0.1:5173",
    trace: "retain-on-failure",
    viewport: { width: 1600, height: 950 },
    launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1600, height: 950 } } }],
  webServer: external
    ? undefined
    : [
        {
          command: "../.venv/bin/python -m uvicorn sim.api.app:app --host 127.0.0.1 --port 8000",
          cwd: "../..",
          url: "http://127.0.0.1:8000/api/health",
          reuseExistingServer: true,
          timeout: 120_000,
        },
        { command: "npm run dev -- --port 5173 --strictPort", cwd: "..", url: "http://127.0.0.1:5173", reuseExistingServer: true, timeout: 120_000 },
      ],
});
