import { expect, test } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

/**
 * First-time user: follows ONLY the on-screen guidance (guided tour -> Run analysis -> plain-English
 * summary). Saves what a new user sees to docs/screenshots/. Runs against the real backend.
 */
const SHOTS = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../docs/screenshots");
const shot = (name: string) => path.join(SHOTS, name);

test("a new user can go from first open to a plain-English result using only the tour", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("backend-status")).toHaveAttribute("data-status", "online", { timeout: 60_000 });

  // the tour opens by itself on first visit
  const tour = page.getByTestId("tour");
  await expect(tour).toBeVisible();
  await expect(page.getByTestId("tour-card")).toContainText("Welcome");
  await page.waitForTimeout(1500); // let the map and panels paint behind the overlay
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("01_first_open.png") });

  // walk the tour with its own Next button, screenshotting each step
  let step = 1;
  while (await page.getByTestId("tour-next").isVisible()) {
    await page.getByTestId("tour-next").click();
    step += 1;
    await page.waitForTimeout(700);
    await page.screenshot({ path: shot(`02_tour_step${step}.png`) });
  }
  // the last card tells the user to press Finish, then Run analysis
  await expect(page.getByTestId("tour-card")).toContainText("Run analysis");
  await page.getByTestId("tour-finish").click();
  await expect(tour).toHaveCount(0);

  // the tour left us on the Run step with a sample design ready
  await expect(page.getByTestId("step-run")).toHaveAttribute("aria-current", "step");
  const run = page.getByTestId("run-analysis");
  await expect(run).toBeVisible();
  await expect(page.getByTestId("run-panel")).toContainText("Baseline Balanced");
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("03_run_step.png") });
  await run.click();

  // prominent live progress
  await expect(page.getByTestId("job-banner")).toBeVisible({ timeout: 30_000 });
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("04_running.png") });

  // finishes and lands on Results with the plain-English verdict on top
  const summary = page.getByTestId("results-summary");
  await expect(summary).toBeVisible({ timeout: 12 * 60_000 });
  await expect(page.getByTestId("step-results")).toHaveAttribute("aria-current", "step");
  await expect(page.getByTestId("results-headline")).toContainText(/This design (held|failed|won)/);
  await expect(page.getByTestId("results-headline")).toContainText("Red plans");
  await expect(page.getByTestId("results-pwin")).toContainText("%");
  await page.waitForTimeout(1200);
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("05_results_summary.png") });

  // technical detail is one click deeper
  await page.getByTestId("results-tech-toggle").click();
  await expect(page.getByTestId("results-tech")).toBeVisible();
  await page.getByTestId("results-tech").scrollIntoViewIfNeeded();
  await page.waitForTimeout(400);

  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("05b_results_technical.png") });

  // the step bar leads on: Compare (2-4 designs) and Export for the CONOPS
  await page.getByTestId("step-next").click();
  await expect(page.getByTestId("step-compare")).toHaveAttribute("aria-current", "step");
  await expect(page.getByTestId("compare-panel")).toBeVisible();
  await expect(page.getByTestId("run-meta")).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(1200);
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("06_compare.png") });
  await page.getByTestId("step-next").click();
  await expect(page.getByTestId("step-export")).toHaveAttribute("aria-current", "step");
  await expect(page.getByTestId("export-panel")).toBeVisible();
  await expect(page.getByTestId("export-evidence")).toBeVisible();
  await page.waitForTimeout(800);
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("07_export.png") });

  // help is discoverable: glossary and the how-to page from the Help menu
  await page.getByTestId("help-button").click();
  await page.getByTestId("help-glossary").click();
  await expect(page.getByTestId("glossary")).toContainText("Sobol");
  await expect(page.getByTestId("glossary")).toContainText("Retain Key Terrain");
  await page.waitForTimeout(400);
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("08_glossary.png") });
  await page.keyboard.press("Escape");
  await page.waitForTimeout(400);
  await page.getByTestId("help-button").click();
  await page.getByTestId("help-page").click();
  await page.waitForTimeout(600);
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("09_help_page.png") });
  await page.keyboard.press("Escape");

  // the tour is remembered: a reload does not reopen it, the "?" menu replays it
  await page.reload();
  await expect(page.getByTestId("backend-status")).toHaveAttribute("data-status", "online", { timeout: 60_000 });
  await page.waitForTimeout(1000);
  await expect(page.getByTestId("tour")).toHaveCount(0);
  await page.getByTestId("help-button").click();
  await page.getByTestId("help-tour").click();
  await expect(page.getByTestId("tour")).toBeVisible();
});
