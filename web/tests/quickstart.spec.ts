import { expect, test } from "@playwright/test";

/**
 * Quick Start: load scenario -> sample design -> ~100-run Monte Carlo -> results, in <= 5 clicks.
 * Runs against the real backend (see playwright.config.ts webServer).
 */
test("Quick Start runs a 100-run Monte Carlo and shows results", async ({ page }) => {
  let clicks = 0;
  // the guided tour is covered by first_time_user.spec.ts; mark it done so it does not overlay
  await page.addInitScript(() => localStorage.setItem("ffs.tour.done", "1"));
  await page.goto("/");
  await expect(page.getByTestId("backend-status")).toHaveAttribute("data-status", "online", { timeout: 60_000 });

  // first-run dialog opens automatically; otherwise use the navbar button
  const dialog = page.getByTestId("quickstart-dialog");
  await page.waitForTimeout(1000);
  if (!(await dialog.isVisible().catch(() => false))) {
    await page.getByTestId("quickstart-button").click();
    clicks++;
  }
  await expect(page.getByTestId("quickstart-run")).toBeEnabled();
  await page.getByTestId("quickstart-run").click();
  clicks++;

  // 1. scenario + 2. design
  await expect(page.getByTestId("qs-step-0")).toHaveAttribute("data-state", "done", { timeout: 60_000 });
  await expect(page.getByTestId("qs-step-1")).toHaveAttribute("data-state", "done", { timeout: 60_000 });
  await expect(page.getByTestId("scenario-name")).toContainText("Oland");
  // 3. Monte Carlo finishes
  await expect(page.getByTestId("qs-step-2")).toHaveAttribute("data-state", "done", { timeout: 12 * 60_000 });
  await expect(page.getByTestId("qs-step-3")).toHaveAttribute("data-state", "done");
  await page.getByTestId("quickstart-close").click();
  clicks++;

  // 4. results visible: plain-English verdict (Results step) + Monte Carlo detail
  await expect(page.getByTestId("results-summary")).toBeVisible();
  await expect(page.getByTestId("mc-results")).toBeVisible();
  await expect(page.getByTestId("mc-pwin")).toContainText("%");
  await expect(page.getByTestId("mc-compare")).toBeVisible();
  expect(clicks).toBeLessThanOrEqual(5);
  // the sample design is in the builder and the map rendered (step 2)
  await page.getByTestId("step-builder").click();
  await expect(page.getByTestId("force-builder")).toBeVisible();
  await expect(page.getByTestId("map")).toBeVisible();
});
