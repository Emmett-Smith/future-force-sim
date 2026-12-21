import { expect, test, type Page } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

/**
 * Multi-view workspace: map extents (tactical / operational / theater), Truth vs Blue/Red COP,
 * side profile, 3D globe with satellites moving, Space & EW panel. Real backend; screenshots go to
 * docs/screenshots/views_*.png.
 */
const SHOTS = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../docs/screenshots");
async function shot(page: Page, name: string) {
  await page.mouse.move(1598, 948); // no hover tooltips in the picture
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(SHOTS, `views_${name}.png`) });
}

async function framesCount(page: Page): Promise<number> {
  const txt = await page.getByTestId("timeline").innerText();
  const m = /(\d+)\s+frames/.exec(txt);
  return m ? Number(m[1]) : 0;
}

test("multi-view workspace: extents, COP, profile, globe, Space & EW", async ({ page }) => {
  // the guided tour is covered by first_time_user.spec.ts; mark it done so it never overlays the views
  await page.addInitScript(() => localStorage.setItem("ffs.tour.done", "1"));
  await page.goto("/");
  await expect(page.getByTestId("backend-status")).toHaveAttribute("data-status", "online", { timeout: 60_000 });
  await expect(page.getByTestId("map-toolbar")).toBeVisible();

  // --- stream one replay (needed for COP, air tracks, EW volumes); wait until frames stop growing
  await page.getByTestId("tab-run").click().catch(() => undefined);
  await page.getByTestId("watch-replay").click();
  await expect.poll(() => framesCount(page), { timeout: 120_000 }).toBeGreaterThan(5);
  // wait for the whole replay (the top bar shows the final score when streaming is done)
  await expect(page.getByTestId("run-status")).toHaveAttribute("data-phase", "done", { timeout: 15 * 60_000 });
  // scrub to ~H+8 (Red attack under way)
  const tl = page.locator("[data-testid=timeline] .ffs-track").first(); // the scrub track (not the control icons)
  if (await tl.count()) {
    const bb = await tl.boundingBox();
    if (bb) await page.mouse.click(bb.x + bb.width * 0.25, bb.y + bb.height / 2);
  }
  await page.waitForTimeout(1000);

  // --- tactical with kill boxes + NAIs + AD rings
  for (const k of ["killBoxes", "nais", "weaponRings"]) await page.getByTestId(`vlayer-${k}`).click({ force: true }); // Blueprint checkbox: the indicator overlays the input
  await page.getByTestId("extent-tactical").click();
  await page.waitForTimeout(2500);
  await expect(page.getByTestId("scale-band")).toHaveAttribute("data-band", "tactical");
  await shot(page, "tactical");

  await page.getByTestId("extent-operational").click();
  await page.waitForTimeout(2500);
  await expect(page.getByTestId("scale-band")).toHaveAttribute("data-band", "operational");
  await shot(page, "operational");

  await page.getByTestId("extent-theater").click();
  await page.waitForTimeout(2500);
  await expect(page.getByTestId("scale-band")).toHaveAttribute("data-band", "theater");
  await shot(page, "theater");

  // --- Truth vs Blue COP vs Red COP
  for (const k of ["killBoxes", "nais", "weaponRings"]) await page.getByTestId(`vlayer-${k}`).click({ force: true }); // Blueprint checkbox: the indicator overlays the input
  await page.getByTestId("extent-tactical").click();
  await page.waitForTimeout(2000);
  await shot(page, "cop_truth");
  await page.getByTestId("cop-blue").click();
  await expect(page.getByTestId("cop-legend")).toContainText("Blue COP");
  await page.waitForTimeout(1000);
  await shot(page, "cop_blue");
  await page.getByTestId("cop-red").click();
  await expect(page.getByTestId("cop-legend")).toContainText("Red COP");
  await page.waitForTimeout(1000);
  await shot(page, "cop_red");
  await page.getByTestId("cop-truth").click();

  // --- side profile: draw a line across the AO, then open the Side Profile tab
  await page.getByTestId("profile-draw").click();
  const map = page.getByTestId("map");
  const mb = (await map.boundingBox())!;
  await page.mouse.click(mb.x + mb.width * 0.36, mb.y + mb.height * 0.82);
  await page.waitForTimeout(300);
  await page.mouse.click(mb.x + mb.width * 0.62, mb.y + mb.height * 0.22);
  await page.getByTestId("tab-profile").click();
  await expect(page.getByTestId("profile-svg")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("profile-masked")).toContainText("%");
  await page.waitForTimeout(800);
  await shot(page, "profile");

  // --- Space / EW preset: globe + Space & EW panel; satellites move with the shared clock
  await page.getByTestId("preset-spaceew").click();
  await expect(page.getByTestId("globe")).toBeVisible({ timeout: 60_000 });
  await expect(page.locator(".ffv-globe canvas").first()).toBeVisible({ timeout: 60_000 });
  await page.getByTestId("globe-cam-theater").click();
  await page.waitForTimeout(4000);
  const t0 = Number(await page.getByTestId("globe-clock").getAttribute("data-t"));
  await shot(page, "globe_t0");
  await page.getByTestId("globe-play").click();
  await page.waitForTimeout(5000);
  await page.getByTestId("globe-play").click();
  const t1 = Number(await page.getByTestId("globe-clock").getAttribute("data-t"));
  expect(t1).toBeGreaterThan(t0);
  await page.waitForTimeout(1500);
  await shot(page, "globe_t1");
  await page.getByTestId("globe-cam-ao").click();
  await page.waitForTimeout(4000);
  await shot(page, "globe_ao");

  await page.getByTestId("tab-space-ew").click();
  await expect(page.getByTestId("space-ew-panel")).toBeVisible();
  await expect(page.getByTestId("access-gantt")).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(1500);
  await shot(page, "space_ew");
});
