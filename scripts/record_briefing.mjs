#!/usr/bin/env node
// Record the briefing video mode of the viewer (web/src/components/BriefingPlayer.tsx) to a 720p video.
//
//   node scripts/record_briefing.mjs segments <base-url> <replay-run-id>             -> prints the segments JSON
//   node scripts/record_briefing.mjs record <base-url> <replay-run-id> <out.webm> [durations comma-separated]
//        -> records the page; prints {"lead_in_s": ..., "seconds": ...} (lead_in = time before the briefing starts)
//
// <base-url> is a served viewer build, e.g. http://127.0.0.1:8791/future-force-sim/ (scripts/build_viewer.sh).
// scripts/make_briefing_video.sh wraps this with the voiceover and ffmpeg.
import { createRequire } from "node:module";
import { mkdtempSync, readdirSync, renameSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

const require = createRequire(new URL("../web/package.json", import.meta.url));
const { chromium } = require("playwright");

const [mode, base, runId, out, dursArg] = process.argv.slice(2);
if (!mode || !base || !runId || (mode === "record" && !out)) {
  console.error("usage: record_briefing.mjs segments|record <base-url> <run-id> [out.webm] [durations]");
  process.exit(2);
}
const W = 1280;
const H = 720;

async function main() {
  const browser = await chromium.launch();
  if (mode === "segments") {
    const page = await browser.newPage({ viewport: { width: W, height: H } });
    await page.goto(`${base}?briefing=${encodeURIComponent(runId)}&durs=0.2,0.2,0.2,0.2,0.2,0.2,0.2,0.2`);
    await page.waitForFunction(() => window.__ffsBriefingSegments, null, { timeout: 120000 });
    const segs = await page.evaluate(() => window.__ffsBriefingSegments);
    process.stdout.write(JSON.stringify(segs, null, 1));
    await browser.close();
    return;
  }
  const dir = mkdtempSync(path.join(tmpdir(), "ffs_brief_"));
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, recordVideo: { dir, size: { width: W, height: H } } });
  const page = await ctx.newPage();
  const t0 = Date.now();
  const q = dursArg ? `&durs=${dursArg}` : "";
  await page.goto(`${base}?briefing=${encodeURIComponent(runId)}${q}`);
  await page.waitForFunction(() => document.body.dataset.briefing === "playing", null, { timeout: 180000 });
  const lead = (Date.now() - t0) / 1000;
  await page.waitForFunction(() => document.body.dataset.briefing === "done", null, { timeout: 600000, polling: 250 });
  await page.waitForTimeout(1500);
  const secs = (Date.now() - t0) / 1000;
  await ctx.close();
  await browser.close();
  const f = readdirSync(dir).find((x) => x.endsWith(".webm"));
  renameSync(path.join(dir, f), out);
  process.stdout.write(JSON.stringify({ lead_in_s: lead, seconds: secs, out }) + "\n");
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
