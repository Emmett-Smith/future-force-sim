import { defineConfig, devices } from "@playwright/test";

/**
 * Basemap / map readability spec (tests/basemap.spec.ts) against the REAL backend.
 * Default: reuse/start the API on :8010 and Vite on :5180 (like playwright.config.ts; 8000/5173 are
 * reserved for live demos). Against other servers: FFS_WEB_URL=http://127.0.0.1:5191 npx playwright test -c tests/basemap.config.ts
 * (start Vite yourself with FFS_API_URL pointing at your API).
 */
const external = process.env.FFS_WEB_URL;
export default defineConfig({
  testDir: ".",
  testMatch: /basemap\.spec\.ts/,
  timeout: 20 * 60_000,
  expect: { timeout: 30_000 },
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: external ?? "http://127.0.0.1:5180",
    trace: "retain-on-failure",
    viewport: { width: 1600, height: 950 },
    launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1600, height: 950 } } }],
  webServer: external
    ? undefined
    : [
        {
          command: "../.venv/bin/python -m uvicorn sim.api.app:app --host 127.0.0.1 --port 8010",
          cwd: "../..",
          url: "http://127.0.0.1:8010/api/health",
          reuseExistingServer: true,
          timeout: 120_000,
        },
        { command: "npm run dev -- --port 5180 --strictPort", cwd: "..", env: { FFS_API_URL: "http://127.0.0.1:8010" }, url: "http://127.0.0.1:5180", reuseExistingServer: true, timeout: 120_000 },
      ],
});
