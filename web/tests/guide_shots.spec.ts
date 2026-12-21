import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

/**
 * Screenshots for docs/TEAM_GUIDE.md (guide_*.png): the design template, the Force Builder with a
 * validation error, and the Georeference tab with three control points. Real backend; nothing is
 * written on the server (the broken design is imported locally and never saved; the overlay is not saved).
 */
const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, "../..");
async function shot(page: Page, name: string) {
  await page.mouse.move(1598, 948); // no hover tooltips in the picture
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(REPO, "docs/screenshots", `guide_${name}.png`) });
}

async function open(page: Page) {
  await page.addInitScript(() => localStorage.setItem("ffs.tour.done", "1"));
  await page.goto("/");
  await expect(page.getByTestId("backend-status")).toHaveAttribute("data-status", "online", { timeout: 60_000 });
  await expect(page.getByTestId("scenario-name")).toContainText("Oland");
}

test("guide: the design template with the id line highlighted", async ({ page }) => {
  // the teammate's copy: same file with the id already changed to the new file name
  const text = fs
    .readFileSync(path.join(REPO, "data/designs/_TEMPLATE.yaml"), "utf8")
    .replace(/^(\s*id:\s*)_TEMPLATE(\s*)/m, "$1my_design$2")
    .split("\n");
  const idLine = text.findIndex((l) => /^\s*id:\s/.test(l));
  const from = Math.max(0, idLine - 18);
  const rows = text.slice(from, from + 44).map((l, i) => {
    const n = from + i + 1;
    const esc = l.replace(/&/g, "&amp;").replace(/</g, "&lt;");
    const cls = n === idLine + 1 ? "hl" : /^\s*#/.test(l) ? "c" : "";
    return `<div class="${cls}"><span class="n">${n}</span>${esc || " "}</div>`;
  });
  await page.setViewportSize({ width: 1100, height: 760 });
  await page.setContent(`<html><body><div class="bar">data/designs/my_design.yaml  (copied from _TEMPLATE.yaml)</div><pre>${rows.join("")}</pre></body>
  <style>
    body{margin:0;background:#0d1117;color:#e6edf3;font:13px/1.55 Menlo,Consolas,monospace}
    .bar{background:#161b22;border-bottom:1px solid #30363d;padding:8px 14px;color:#9da7b3;font-family:-apple-system,Segoe UI,sans-serif}
    pre{margin:0;padding:10px 0} pre div{padding:0 14px;white-space:pre} .n{display:inline-block;width:36px;color:#59636e;user-select:none}
    .c{color:#7d8590} .hl{background:rgba(76,166,255,.22);outline:1px solid #4ca6ff;color:#fff}
  </style></html>`);
  await shot(page, "template_id");
});

test("guide: Force Builder live summary with an error message", async ({ page, request }) => {
  await open(page);
  // a teammate's design with a typo in a position name (imported locally, never saved)
  const yaml = await (await request.get("/api/designs/baseline_balanced/yaml")).text();
  const broken = yaml.replace(/named:\s*([A-Z_0-9]+)/, "named: BP_X").replace(/^(\s*)id:\s*baseline_balanced/m, "$1id: my_design");
  await page.getByTestId("step-builder").click();
  await expect(page.getByTestId("force-builder")).toBeVisible();
  await page.locator('[data-testid="force-builder"] input[type=file]').setInputFiles({ name: "my_design.yaml", mimeType: "text/yaml", buffer: Buffer.from(broken) });
  await expect(page.getByTestId("force-builder")).toContainText("BP_X", { timeout: 30_000 });
  await page.waitForTimeout(800);
  await shot(page, "builder_error");
});

test("guide: Georeference tab with three control points and the preview", async ({ page }) => {
  await open(page);
  await page.getByTestId("expert-toggle").click({ force: true });
  await page.getByTestId("step-scenario").click();
  await page.getByTestId("tab-georef").click();
  await expect(page.getByTestId("georef-panel")).toBeVisible();
  await page.getByTestId("georef-file").setInputFiles(path.join(REPO, "scenario/official/maps/p-10.png"));
  await expect(page.getByTestId("georef-add-point")).toBeVisible({ timeout: 30_000 });
  const img = page.getByTestId("georef-image");
  const map = page.getByTestId("map");
  // image pixel (fraction) -> map point (fraction of the map pane); spread out, as the panel advises
  const pts: [number, number, number, number][] = [
    [0.2, 0.25, 0.3, 0.3],
    [0.8, 0.3, 0.7, 0.32],
    [0.5, 0.8, 0.52, 0.75],
  ];
  for (const [ix, iy, mx, my] of pts) {
    await page.getByTestId("georef-add-point").click();
    await expect(img).toBeVisible({ timeout: 30_000 });
    const ib = (await img.boundingBox())!;
    await page.mouse.click(ib.x + ib.width * ix, ib.y + ib.height * iy);
    await expect(page.getByTestId("georef-pick-hint")).toBeVisible({ timeout: 10_000 });
    // let the image dialog's closing backdrop fade out, or it swallows the map click
    await expect(img).toHaveCount(0, { timeout: 10_000 });
    await page.waitForTimeout(700);
    const mb = (await map.boundingBox())!;
    await page.mouse.click(mb.x + mb.width * mx, mb.y + mb.height * my);
    await page.waitForTimeout(500);
  }
  await expect(page.getByTestId("georef-points")).toBeVisible();
  await expect(page.getByTestId("georef-fit")).toBeVisible({ timeout: 15_000 }); // all 3 points complete -> fit + residuals
  // "Preview on map" is on by default once 3 points exist
  await page.waitForTimeout(1500);
  await shot(page, "georef");
});
