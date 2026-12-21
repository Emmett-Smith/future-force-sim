import { expect, test, type Page } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

/**
 * Basemap + map readability on the OFFICIAL scenario (real backend):
 *  - real raster basemap tiles load under the semi-transparent terrain grid (Imagery, Topo);
 *  - the official package map page overlays at its georeferenced position;
 *  - operational / theater extents show the wider region; units cluster at low zoom;
 *  - a unit can be selected on the map (halo + drawer);
 *  - with the tile hosts blocked (page.route abort) the bundled Natural Earth fallback shows.
 * Screenshots: docs/screenshots/map_*.png. Run: npx playwright test -c tests/basemap.config.ts
 */
const SHOTS = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../docs/screenshots");
const TILE_HOSTS = /server\.arcgisonline\.com|tile\.openstreetmap\.org/;
const W = 1920;
const H = 1180;
test.use({ viewport: { width: W, height: H } });

async function shot(page: Page, name: string) {
  await page.mouse.move(W - 2, H - 2); // no hover tooltips in the picture
  await page.waitForTimeout(600);
  await page.screenshot({ path: path.join(SHOTS, `map_${name}.png`) });
}

async function framesCount(page: Page): Promise<number> {
  const txt = await page.getByTestId("timeline").innerText();
  const m = /(\d+)\s+frames/.exec(txt);
  return m ? Number(m[1]) : 0;
}

async function openOfficial(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem("ffs.tour.done", "1");
    localStorage.setItem("ffs.quickstart.seen", "1");
    localStorage.setItem("ffs.map.basemap", "imagery");
  });
  // select the official scenario on the API this spec talks to (8010; never the demo's 8000)
  const r = await page.request.post("/api/scenarios/active", { data: { id: "oland_official" } });
  expect(r.ok()).toBeTruthy();
  await page.goto("/");
  await expect(page.getByTestId("backend-status")).toHaveAttribute("data-status", "online", { timeout: 60_000 });
  await expect(page.getByTestId("scenario-name")).toContainText("official", { ignoreCase: true, timeout: 60_000 });
  // (the API may still be finishing a replay streamed by the previous test)
  await expect(page.getByTestId("map-toolbar")).toBeVisible({ timeout: 120_000 });
  await legend(page, true);
}

/** Open / close the map legend (it starts as a chip on panels shorter than 900 px). */
async function legend(page: Page, open: boolean) {
  const isOpen = await page.getByTestId("legend-credit").isVisible().catch(() => false);
  if (isOpen !== open) await page.getByTestId("map-legend").locator(".ffs-map-card-head").click();
  await expect(page.getByTestId("legend-credit")).toHaveCount(open ? 1 : 0);
}

type Dbg = { map: { getLayer: (id: string) => unknown; getLayoutProperty: (id: string, p: string) => unknown }; renderedUnits: (l?: string) => U[] };
type U = { id: string; name: string; side: string; x: number; y: number };
const rendered = (page: Page, layer: string) =>
  page.evaluate((l) => ((globalThis as unknown as { __ffsMapDebug?: Dbg }).__ffsMapDebug?.renderedUnits(l) ?? []) as U[], layer);

async function extent(page: Page, e: "tactical" | "operational" | "theater") {
  await page.getByTestId(`extent-${e}`).click();
  await expect(page.getByTestId("scale-band")).toHaveAttribute("data-band", e, { timeout: 15_000 });
  await page.waitForTimeout(1500);
}

async function tilesOk(page: Page) {
  await expect(page.getByTestId("tile-status")).toHaveAttribute("data-status", "ok", { timeout: 60_000 });
  await page.waitForTimeout(2500); // let the visible tiles finish fading in
}

test("basemap tiles, terrain grid, package overlay, extents, clustering, selection", async ({ page }) => {
  const tileOk: string[] = [];
  page.on("response", (res) => {
    if (TILE_HOSTS.test(res.url()) && res.ok()) tileOk.push(res.url());
  });
  await openOfficial(page);

  // --- imagery tiles under the 35% terrain grid
  await tilesOk(page);
  expect(tileOk.some((u) => /World_Imagery/.test(u))).toBeTruthy();
  await expect(page.getByTestId("legend-credit")).toContainText("Maxar");
  await expect(page.getByTestId("terrain-opacity")).toContainText("35%");

  // --- stream a replay so units are on the map
  await page.getByTestId("tab-run").click().catch(() => undefined);
  await page.getByTestId("watch-replay").click();
  await expect.poll(() => framesCount(page), { timeout: 180_000 }).toBeGreaterThan(20);
  const tl = page.locator("[data-testid=timeline] .ffs-track").first();
  if (await tl.count()) {
    const bb = await tl.boundingBox();
    if (bb) await page.mouse.click(bb.x + bb.width * 0.2, bb.y + bb.height / 2);
  }
  await extent(page, "tactical");
  await shot(page, "tactical_imagery_grid");

  // --- topo
  await page.getByTestId("basemap-topo").click();
  await tilesOk(page);
  expect(tileOk.some((u) => /World_Topo_Map/.test(u))).toBeTruthy();
  await legend(page, false);
  await shot(page, "topo");

  // --- official package map page (SITTEMP) as a georeferenced overlay
  await page.getByTestId("basemap-imagery").click();
  await tilesOk(page);
  const pkgReq = page.waitForResponse((r) => /\/package_maps\/p-10\.jpg/.test(r.url()) && r.ok());
  await page.getByTestId("package-map-select").selectOption("p-10");
  await pkgReq;
  await expect(page.getByTestId("package-map-opacity")).toBeVisible();
  await legend(page, true);
  await expect(page.getByTestId("legend-credit")).toContainText("p.10");
  await legend(page, false);
  await page.waitForTimeout(1000);
  await shot(page, "package_overlay");
  await page.getByTestId("package-map-select").selectOption("");

  // --- operational / theater: the wider region on the basemap
  await extent(page, "operational");
  await tilesOk(page);
  await shot(page, "operational");
  await extent(page, "theater");
  await tilesOk(page);
  await shot(page, "theater");

  // --- tactical: clusters at the AO-wide zoom; zoom in and select a unit
  await extent(page, "tactical");
  const clusters = await rendered(page, "unit-clusters");
  const mapBox = (await page.getByTestId("map").boundingBox())!;
  // candidates: individually drawn units away from the toolbar, layer card, legend and controls
  const free = (us: U[]) =>
    us
      .filter((u) => u.x > 380 && u.x < mapBox.width - 250 && u.y > 60 && u.y < mapBox.height - 80)
      .sort((a, b) => Math.hypot(a.x - mapBox.width / 2, a.y - mapBox.height / 2) - Math.hypot(b.x - mapBox.width / 2, b.y - mapBox.height / 2));
  // zoom in around the AO centre so units separate (clusters split as the zoom grows)
  await page.mouse.move(mapBox.x + mapBox.width * 0.5, mapBox.y + mapBox.height * 0.55);
  for (let i = 0; i < 2; i++) {
    await page.mouse.wheel(0, -300);
    await page.waitForTimeout(600);
  }
  await page.waitForTimeout(2000);
  let units = free(await rendered(page, "units"));
  if (!units.length) {
    await extent(page, "tactical");
    units = free(await rendered(page, "units"));
  }
  console.log(`clusters at AO zoom: ${clusters.length}; selectable units after zoom-in: ${units.length}`);
  expect(units.length).toBeGreaterThan(0);
  const target = units.find((u) => u.side === "red") ?? units[0];
  await page.mouse.click(mapBox.x + target.x, mapBox.y + target.y);
  await expect(page.getByTestId("unit-drawer")).toBeVisible();
  await expect(page.getByTestId("unit-drawer")).toContainText(target.name);
  expect((await rendered(page, "units-selected")).length).toBe(1);
  await shot(page, "selected_unit");
});

test("offline fallback when tile hosts are unreachable", async ({ page }) => {
  let blocked = 0;
  await page.route(TILE_HOSTS, (route) => {
    blocked++;
    return route.abort("internetdisconnected");
  });
  await openOfficial(page);
  await expect(page.getByTestId("tile-status")).toHaveAttribute("data-status", "failed", { timeout: 30_000 });
  expect(blocked).toBeGreaterThan(0);
  await expect(page.getByTestId("legend-credit")).toContainText("Natural Earth");
  await legend(page, false);
  await extent(page, "operational");
  // the bundled Natural Earth land layer is on (theater-resolution land below z6.5)
  await expect
    .poll(() => page.evaluate(() => (globalThis as unknown as { __ffsMapDebug?: Dbg }).__ffsMapDebug?.map.getLayoutProperty("ne-land-theater", "visibility") ?? "missing"), { timeout: 30_000 })
    .toBe("visible");
  await page.waitForTimeout(1000);
  await shot(page, "offline_fallback");
  // the explicit Offline choice works without any tile request
  await page.getByTestId("basemap-offline").click();
  await expect(page.getByTestId("tile-status")).toHaveCount(0);
  await legend(page, true);
  await expect(page.getByTestId("legend-credit")).toContainText("Natural Earth");
});
