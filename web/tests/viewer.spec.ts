import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

/**
 * Read-only GitHub Pages viewer (VITE_VIEWER=1): banner, disabled Run, results summary + run picker,
 * compare, map, a precomputed replay, the "Run on your computer" page, and zero requests to a live
 * backend (/api or /ws). Config: tests/viewer.config.ts (local static server or FFS_VIEWER_URL).
 * Screenshots go to docs/screenshots/viewer_*.png (viewer_live_*.png against FFS_VIEWER_URL).
 */
const HERE = dirname(fileURLToPath(import.meta.url));
const SHOTS = join(HERE, "..", "..", "docs", "screenshots");
const PREFIX = process.env.FFS_VIEWER_URL ? "viewer_live_" : "viewer_";

async function shot(page: Page, name: string) {
  mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: join(SHOTS, `${PREFIX}${name}.png`) });
}

test("viewer mode works from static data only", async ({ page, baseURL }) => {
  const base = new URL(baseURL!);
  const liveApi: string[] = [];
  const failed: string[] = [];
  page.on("request", (r) => {
    const u = new URL(r.url());
    if (u.origin !== base.origin) return; // basemap tiles etc.
    // anything under the site but outside data/ that looks like the live API or a websocket
    const rel = u.pathname.startsWith(base.pathname) ? u.pathname.slice(base.pathname.length) : u.pathname;
    if (/^\/?(api|ws)\//.test(rel) || /^\/(api|ws)\//.test(u.pathname)) liveApi.push(`${r.method()} ${u.pathname}`);
  });
  page.on("websocket", (ws) => liveApi.push(`WS ${ws.url()}`));
  page.on("response", (r) => {
    const u = new URL(r.url());
    if (u.origin === base.origin && r.status() >= 400) failed.push(`${r.status()} ${u.pathname}`);
  });
  page.on("requestfailed", (r) => {
    const u = new URL(r.url());
    if (u.origin === base.origin) failed.push(`FAILED ${u.pathname} ${r.failure()?.errorText ?? ""}`);
  });
  await page.addInitScript(() => {
    localStorage.setItem("ffs.tour.done", "1");
    localStorage.setItem("ffs.quickstart.seen", "1");
  });

  await page.goto("./");
  // 1. banner + status
  const banner = page.getByTestId("viewer-banner");
  await expect(banner).toBeVisible();
  await expect(banner).toContainText("Viewer mode — run the full simulator locally to launch new runs");
  await expect(page.getByTestId("backend-status")).toHaveAttribute("data-status", "online");
  await expect(page.getByTestId("scenario-name")).toContainText(/Oland/i);
  await expect(page.getByTestId("scenario-chip").locator(".ffs-class-tag.official")).toBeVisible();

  // 2. Run is disabled with an explanation
  await page.getByTestId("step-run").click();
  const run = page.getByTestId("run-analysis");
  await expect(run).toBeVisible();
  await expect(run).toBeDisabled();
  await run.hover({ force: true });
  await expect(page.locator(".bp5-tooltip").filter({ hasText: "Viewer mode" }).first()).toBeVisible();

  // 3. results summary + run picker (saved official study)
  await page.getByTestId("step-results").click();
  await expect(page.getByTestId("results-panel")).toBeVisible();
  await expect(page.getByTestId("results-headline")).toBeVisible();
  await expect(page.getByTestId("run-meta").first()).toBeVisible();
  await page.waitForTimeout(1500);
  await shot(page, "results");

  // 4. compare
  await page.getByTestId("step-compare").click();
  await expect(page.getByTestId("compare-panel")).toBeVisible();
  await expect(page.getByTestId("compare-table")).toBeVisible();
  await shot(page, "compare");

  // 5. a precomputed replay on the map + timeline + event log
  await page.getByTestId("step-run").click();
  await expect(page.getByTestId("saved-replays")).toBeVisible();
  await page.locator('[data-testid^="saved-replay-"]').first().click();
  await expect(page.getByTestId("run-status")).toHaveAttribute("data-phase", "done", { timeout: 120_000 });
  await expect(page.getByTestId("timeline")).toContainText(/\d+ frames · \d+ events/);
  await expect(page.getByTestId("map")).toBeVisible();
  await expect(page.locator('[data-testid="map"] canvas').first()).toBeVisible();
  // jump to the middle of the battle
  await page.getByTestId("step-map").click();
  const track = page.locator(".ffs-track");
  const box = await track.boundingBox();
  if (box) await page.mouse.click(box.x + box.width * 0.45, box.y + box.height / 2);
  await page.waitForTimeout(4000);
  await shot(page, "map_replay");
  await expect(page.getByTestId("event-log")).toBeVisible();

  // 6. 3D globe (Space / EW preset)
  await page.getByTestId("preset-spaceew").click();
  await expect(page.getByTestId("globe")).toBeVisible();
  await page.waitForTimeout(3000);
  await shot(page, "globe");

  // 7. glossary + the in-app "Run on your computer" page
  await page.getByTestId("help-button").click();
  await page.getByTestId("help-glossary").click();
  await expect(page.getByTestId("glossary")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByTestId("viewer-run-locally").click();
  const rl = page.getByTestId("run-locally-page");
  await expect(rl).toBeVisible();
  await expect(page.getByTestId("install-one-liner")).toHaveText(
    "curl -fsSL https://emmett-smith.github.io/future-force-sim/install.sh | bash",
  );
  await expect(rl).toContainText("Run the simulator on your own computer");
  await page.waitForTimeout(1000); // dialog transition
  await shot(page, "run_locally");
  await page.keyboard.press("Escape");

  // 8. Save in the builder is disabled too
  await page.getByTestId("preset-planner").click();
  await page.getByTestId("step-builder").click();
  await expect(page.getByTestId("design-save")).toBeDisabled();
  await expect(page.getByTestId("design-save-as")).toBeDisabled();

  expect(liveApi, `requests to a live backend: ${liveApi.join(", ")}`).toEqual([]);
  expect(failed, `failed same-origin requests: ${failed.join(", ")}`).toEqual([]);
});

test("the shared #final link opens our pick, its drafts and its battle", async ({ page }) => {
  await page.goto("./#final");
  await expect(page.getByTestId("final-pick")).toBeVisible();
  const doc = page.getByTestId("product-doc");
  await expect(doc).toContainText("Team to-do");
  await expect(doc).toContainText("Nothing here has been submitted");
  await page.waitForTimeout(1500);
  await shot(page, "final");
  for (const [id, text] of [
    ["product-thesis", "The mission and the problem"],
    ["product-abstract", "Joint Force Next must hold"],
    ["product-script", "Recording notes"],
  ]) {
    await page.getByTestId(id).click();
    await expect(doc).toContainText(text);
  }
  for (const id of ["product-pdf", "product-conops", "product-dsm"]) {
    const href = await page.getByTestId(id).getAttribute("href");
    const r = await page.request.get(new URL(href!, page.url()).href);
    expect(r.status(), `${id} ${href}`).toBe(200);
    expect((await r.body()).length).toBeGreaterThan(5000);
  }
  // an earlier design is labelled as such
  await page.getByTestId("products-design").selectOption("hybrid_resilient");
  await expect(page.getByTestId("earlier-design")).toBeVisible();
  await page.getByTestId("products-design").selectOption("layered_v1");
  // its saved battle plays on the map
  await page.getByTestId("final-watch").click();
  await expect(page.getByTestId("run-status")).toHaveAttribute("data-phase", "done", { timeout: 180_000 });
  await expect(page.getByTestId("timeline")).toContainText(/\d+ frames · \d+ events/);
  await expect(page.locator('[data-testid="map"] canvas').first()).toBeVisible();
  const track = page.locator(".ffs-track");
  const box = await track.boundingBox();
  if (box) await page.mouse.click(box.x + box.width * 0.4, box.y + box.height / 2);
  await page.waitForTimeout(4000);
  await shot(page, "final_battle");
});

test("the final page is readable on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("./#final");
  await expect(page.getByTestId("product-doc")).toContainText("Team to-do");
  await page.waitForTimeout(1500);
  await shot(page, "final_phone");
});
