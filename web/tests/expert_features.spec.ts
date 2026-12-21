import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

/** Expert features: model parameters + overrides, provenance, scenario switch, Compare, Pareto, PNG export. */
const SHOTS = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../docs/screenshots");
const shot = (name: string) => path.join(SHOTS, name);

async function open(page: Page) {
  await page.addInitScript(() => localStorage.setItem("ffs.tour.done", "1"));
  await page.goto("/");
  await expect(page.getByTestId("backend-status")).toHaveAttribute("data-status", "online", { timeout: 60_000 });
  await expect(page.getByTestId("scenario-name")).toContainText("Oland");
}

test("expert mode exposes parameters, provenance and per-run overrides", async ({ page }) => {
  await open(page);
  await page.getByTestId("expert-toggle").click({ force: true });
  // scenario provenance (expert only)
  await page.getByTestId("step-scenario").click();
  await expect(page.getByTestId("provenance-table")).toBeVisible();
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("10_expert_scenario_provenance.png") });

  // the official scenario: switch, check provenance tags with page refs, switch back
  const useOfficial = page.getByTestId("scenario-use-oland_official");
  if (await useOfficial.isVisible()) {
    await useOfficial.click();
    await expect(page.getByTestId("scenario-card-oland_official")).toHaveAttribute("data-active", "true", { timeout: 30_000 });
    await expect(page.getByTestId("scenario-name")).toContainText("official");
    await expect(page.getByTestId("provenance-table")).toContainText("p.");
    await page.waitForTimeout(1500);
    await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("11_official_scenario.png") });
    await page.getByTestId("scenario-use-oland_notional").click();
    await expect(page.getByTestId("scenario-card-oland_notional")).toHaveAttribute("data-active", "true", { timeout: 30_000 });
  }

  // model parameters with assumption ids, bounds and source/notional, and an override
  await page.getByTestId("step-results").click();
  await page.getByTestId("tab-params").click();
  const table = page.getByTestId("params-table");
  await expect(table).toBeVisible();
  await expect(table).toContainText("A-DET-01");
  await expect(table).toContainText("notional");
  await page.getByTestId("param-pd_mult").fill("1.2");
  await expect(page.getByTestId("override-count")).toContainText("1 override");
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("12_expert_params.png") });
  // the override is announced where replays are launched
  await page.getByTestId("tab-run").click();
  await expect(page.getByTestId("replay-overrides")).toContainText("1 model-parameter override");
});

test("compare, Pareto click-to-load, worst-case Red and high-res PNG export", async ({ page }) => {
  await open(page);

  // Compare 2-4 designs from a production study
  await page.getByTestId("step-compare").click();
  await expect(page.getByTestId("compare-table")).toBeVisible({ timeout: 30_000 });
  const cols = await page.getByTestId("compare-table").locator("thead th").count();
  expect(cols - 1).toBeGreaterThanOrEqual(2);
  expect(cols - 1).toBeLessThanOrEqual(4);
  await expect(page.getByTestId("compare-composition")).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(800);
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("13_compare.png") });

  // PNG export at 2x of the comparison figure
  const dl = page.waitForEvent("download");
  await page.getByTestId("fig-compare-png").click();
  await page.getByTestId("fig-compare-png-2x").click();
  const file = await dl;
  expect(file.suggestedFilename()).toMatch(/@2x\.png$/);
  const p = await file.path();
  expect(p && fs.statSync(p).size).toBeGreaterThan(10_000);
  const head = fs.readFileSync(p!).subarray(0, 8).toString("hex");
  expect(head).toBe("89504e470d0a1a0a"); // PNG signature
  // dismiss the "saved" toast so it does not sit on the next screenshots
  await page.locator(".bp5-toast .bp5-button").first().click({ timeout: 5_000 }).catch(() => undefined);

  // Pareto front: click a point that is a saved design -> loaded into the builder
  await page.getByTestId("tab-pareto").click();
  const fig = page.getByTestId("fig-pareto");
  if (await fig.isVisible({ timeout: 15_000 }).catch(() => false)) {
    await page.waitForTimeout(800);
    await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("14_pareto.png") });
    const dots = fig.locator(".recharts-scatter-symbol");
    const n = await dots.count();
    expect(n).toBeGreaterThan(0);
    await dots.nth(n - 1).click({ force: true });
    await expect(page.getByTestId("pareto-picked")).toBeVisible();
  }

  // worst-case Red
  await page.getByTestId("tab-worstred").click();
  await expect(page.getByTestId("worstred-panel")).toBeVisible();
  await page.waitForTimeout(1000);
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("15_worst_case_red.png") });

  // sensitivity + translation-loss slot
  await page.getByTestId("tab-sens").click();
  await page.waitForTimeout(1000);
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("16_sensitivity.png") });
  await page.getByTestId("tab-translation").click();
  await expect(page.getByTestId("translation-panel")).toBeVisible();
  // either results (chart + loss table) or a clear "not run yet" state
  await expect(page.getByTestId("translation-table").or(page.getByTestId("translation-empty"))).toBeVisible({ timeout: 30_000 });
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(800);
  await page.screenshot({ path: shot("21_translation_loss.png") });

  // Briefing preset: clean full-screen map for slides
  await page.getByTestId("preset-briefing").click();
  await expect(page.getByTestId("workspace")).toHaveAttribute("data-preset", "briefing");
  await page.waitForTimeout(2500);
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("17_briefing_map.png") });
});

test("result picker shows who/when/scenario; Save asks before overwriting; Save As checks the name", async ({ page }) => {
  await open(page);

  // every Monte Carlo result is kept: the picker lists saved runs with who / when / scenario
  await page.getByTestId("step-results").click();
  const pick = page.getByTestId("results-source");
  await expect(pick).toBeVisible();
  const opts = await pick.locator("option").allTextContents();
  expect(opts[0]).toContain("Newest");
  await expect(page.getByTestId("run-meta")).toBeVisible({ timeout: 30_000 });
  if (opts.length > 1) {
    await pick.selectOption({ index: 1 });
    await expect(page.getByTestId("run-meta")).toContainText(/Saved run|Study/);
    await expect(page.getByTestId("results-summary")).toBeVisible({ timeout: 30_000 });
  }
  await page.waitForTimeout(600);
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("18_result_picker.png") });

  // Save keeps the chosen id: an existing id -> the server answers 409 -> we ask before overwriting
  await page.getByTestId("step-builder").click();
  await page.getByTestId("design-select").selectOption("baseline_balanced");
  await expect(page.getByTestId("design-save")).toBeEnabled();
  await page.getByTestId("design-save").click();
  await expect(page.getByTestId("save-conflict")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("save-conflict")).toContainText("baseline_balanced");
  await page.waitForTimeout(400);
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("19_save_overwrite_confirm.png") });

  // ... or save a copy: reserved "_" ids are explained before anything is written
  await page.getByTestId("save-to-saveas").click();
  await expect(page.getByTestId("save-as-dialog")).toBeVisible();
  await expect(page.getByTestId("save-as-id")).toHaveValue(/baseline_balanced_copy/);
  await page.getByTestId("save-as-id").fill("_template_copy");
  await expect(page.getByTestId("save-as-dialog")).toContainText("reserved");
  await page.waitForTimeout(300);
  await page.mouse.move(1598, 948);
  await page.waitForTimeout(250);
  await page.screenshot({ path: shot("20_save_as.png") });
  await page.getByTestId("save-cancel").click();
  await expect(page.getByTestId("save-as-dialog")).toHaveCount(0);
});
