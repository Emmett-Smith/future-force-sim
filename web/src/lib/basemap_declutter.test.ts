import { describe, expect, it } from "vitest";
import { PACKAGE_MAPS, metresPerPixel, packageCornersXY, packageMapsApply, packagePxToXY, tileHealth } from "./basemaps";
import { clusterUnits, iconPixels, labelSize, placeLabels, pointAlong, segmentAngleDeg } from "./declutter";
import { makeProjector } from "./geo";

const official = { id: "oland_official", georef: { sw_lon: 11.47, sw_lat: 57.63 }, extent: { width_m: 73000, height_m: 63000 } };

describe("package map georeference", () => {
  it("uses the digitisation transform x=(px-380)*86, y=(822-py)*86", () => {
    expect(packagePxToXY(380, 822)).toEqual([0, 0]);
    expect(packagePxToXY(1229, 89)).toEqual([849 * 86, 733 * 86]);
  });
  it("image corners enclose the whole AO and come in TL, TR, BR, BL order", () => {
    const [tl, tr, br, bl] = packageCornersXY();
    expect(tl[0]).toBeLessThan(0);
    expect(tl[1]).toBeGreaterThan(official.extent.height_m);
    expect(tr[0]).toBeGreaterThan(official.extent.width_m);
    expect(br[1]).toBeLessThanOrEqual(0);
    expect(tl[1]).toBe(tr[1]);
    expect(bl[1]).toBe(br[1]);
    expect(tl[0]).toBe(bl[0]);
    // aspect of the crop (1141 x 748 px) is preserved in metres
    expect((tr[0] - tl[0]) / (tl[1] - bl[1])).toBeCloseTo(1141 / 748, 6);
  });
  it("corners land around Gothenburg via the app's projector", () => {
    const p = makeProjector(official);
    const [tl, , br] = packageCornersXY().map(([x, y]) => p.toLonLat(x, y));
    expect(tl[0]).toBeGreaterThan(11);
    expect(br[0]).toBeLessThan(13.2);
    expect(br[1]).toBeGreaterThan(57.6);
    expect(tl[1]).toBeLessThan(58.3);
  });
  it("only applies to the official scenario frame", () => {
    expect(packageMapsApply(official)).toBe(true);
    expect(packageMapsApply({ ...official, id: "oland_notional" })).toBe(false);
    expect(packageMapsApply({ ...official, georef: { sw_lon: 10, sw_lat: 57.63 } })).toBe(false);
    expect(packageMapsApply(null)).toBe(false);
    expect(PACKAGE_MAPS.map((m) => m.page)).toEqual([10, 11, 12, 13, 14, 15, 16, 19, 20, 21]);
  });
});

describe("tile health", () => {
  it("ok after one tile, failed after errors or timeout, else loading", () => {
    expect(tileHealth(1, 10, 99_999)).toBe("ok");
    expect(tileHealth(0, 3, 10)).toBe("failed");
    expect(tileHealth(0, 0, 13_000)).toBe("failed");
    expect(tileHealth(0, 2, 1_000)).toBe("loading");
  });
  it("metres per pixel halves per zoom level", () => {
    expect(metresPerPixel(9, 57.9) / metresPerPixel(10, 57.9)).toBeCloseTo(2, 9);
    expect(metresPerPixel(0, 0)).toBeCloseTo(78271.5, 0);
  });
});

describe("declutter", () => {
  it("icon size grows with zoom within bounds", () => {
    expect(iconPixels(1000)).toBe(16);
    expect(iconPixels(1)).toBe(40);
    expect(iconPixels(60)).toBeCloseTo(25, 6);
  });

  const units = [
    { id: "b1", side: "blue", x: 0, y: 0 },
    { id: "b2", side: "blue", x: 100, y: 0 },
    { id: "b3", side: "blue", x: 5000, y: 0 },
    { id: "r1", side: "red", x: 50, y: 0 },
    { id: "r2", side: "red", x: 80, y: 30 },
  ];

  it("clusters same-side neighbours only, conserving every unit", () => {
    const { singles, clusters } = clusterUnits(units, 500);
    expect(clusters.map((c) => c.members.map((m) => m.id).sort())).toEqual([["b1", "b2"], ["r1", "r2"]]);
    expect(singles.map((s) => s.id)).toEqual(["b3"]);
    const n = singles.length + clusters.reduce((s, c) => s + c.members.length, 0);
    expect(n).toBe(units.length);
    expect(clusters[0].x).toBeCloseTo(50);
  });

  it("never clusters kept (selected) units and is order independent", () => {
    const a = clusterUnits(units, 500, new Set(["b1"]));
    expect(a.singles.map((s) => s.id).sort()).toEqual(["b1", "b2", "b3"]);
    const b = clusterUnits([...units].reverse(), 500, new Set(["b1"]));
    expect(JSON.stringify(b)).toBe(JSON.stringify(a));
  });

  it("property: random layouts conserve units and keep clusters single-sided", () => {
    let seed = 7;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    for (let trial = 0; trial < 20; trial++) {
      const items = Array.from({ length: 120 }, (_, i) => ({ id: `u${i}`, side: rnd() < 0.5 ? "blue" : "red", x: rnd() * 60000, y: rnd() * 60000 }));
      const r = 300 + rnd() * 4000;
      const { singles, clusters } = clusterUnits(items, r);
      const ids = [...singles.map((s) => s.id), ...clusters.flatMap((c) => c.members.map((m) => m.id))].sort();
      expect(ids).toEqual(items.map((i) => i.id).sort());
      for (const c of clusters) {
        expect(new Set(c.members.map((m) => m.side)).size).toBe(1);
        expect(c.members.length).toBeGreaterThan(1);
        for (const m of c.members) expect(Math.hypot(m.x - c.members[0].x, m.y - c.members[0].y)).toBeLessThanOrEqual(r + 1e-9);
      }
    }
  });

  it("labels never overlap each other and the top-priority label is always placed", () => {
    const mpp = 50;
    const cands = Array.from({ length: 30 }, (_, i) => ({ id: `u${i}`, x: (i % 6) * 400, y: Math.floor(i / 6) * 300, text: `UNIT ${i}`, priority: i }));
    const placed = placeLabels(cands, cands, mpp, 20, 9);
    expect(placed.length).toBeGreaterThan(0);
    expect(placed.length).toBeLessThan(cands.length);
    expect(placed[0].id).toBe("u29");
    const boxes = placed.map((p) => {
      const [w, h] = labelSize(p.text, 9);
      const cx = p.x / mpp + p.offset[0];
      const cy = -p.y / mpp + p.offset[1];
      return [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2];
    });
    for (let i = 0; i < boxes.length; i++)
      for (let j = i + 1; j < boxes.length; j++) {
        const [a, b] = [boxes[i], boxes[j]];
        const ov = a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
        expect(ov).toBe(false);
      }
  });

  it("labels avoid other icons unless flagged overIcons (objective names)", () => {
    const icons = [{ id: "u1", x: 0, y: -1000 }, { id: "u2", x: 0, y: 1000 }, { id: "u3", x: 1000, y: 0 }, { id: "u4", x: -1000, y: 0 }];
    const cand = { id: "obj", x: 0, y: 0, text: "CAMP", priority: 1, r: 4 };
    // every slot around the anchor is covered by an icon at mpp=100 with 40 px icons
    expect(placeLabels([cand], icons, 100, 40)).toHaveLength(0);
    expect(placeLabels([{ ...cand, overIcons: true }], icons, 100, 40)).toHaveLength(1);
  });

  it("route geometry helpers", () => {
    expect(segmentAngleDeg([0, 0], [0, -10])).toBeCloseTo(-90);
    const m = pointAlong([[0, 0], [10, 0], [10, 10]], 0.75);
    expect(m?.p[0]).toBeCloseTo(10);
    expect(m?.p[1]).toBeCloseTo(5);
    expect(m?.angle).toBeCloseTo(90);
    expect(pointAlong([[0, 0], [0, -100], [0, -100]], 1)?.angle).toBeCloseTo(-90);
  });
});
