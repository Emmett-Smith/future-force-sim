import { describe, expect, it } from "vitest";
import { dashify, makeProjector, polylineLength } from "./geo";
import { fmtDPlus, fmtLocalClock } from "./format";
import { parseMarkdown, renderInline } from "./markdown";
import { entitiesAt, frameIndexAt } from "./replay";
import { sidcFor } from "./sidc";
import type { Frame } from "../api/types";
import scenario from "../../tests/fixtures/scenario_min.json";

describe("geo", () => {
  it("matches the backend formula (sim/api/schema.py) and round-trips", () => {
    const p = makeProjector(scenario);
    const lat0 = 56.9 + 36000 / 2 / 110540;
    const [lon, lat] = p.toLonLat(48000, 36000);
    expect(lon).toBeCloseTo(20 + 48000 / (111320 * Math.cos((lat0 * Math.PI) / 180)), 9);
    expect(lat).toBeCloseTo(56.9 + 36000 / 110540, 9);
    const [x, y] = p.toXY(lon, lat);
    expect(x).toBeCloseTo(48000, 6);
    expect(y).toBeCloseTo(36000, 6);
  });
  it("dashify keeps total dash length ~ dash/(dash+gap) of the line", () => {
    const line: [number, number][] = [[0, 0], [10000, 0], [10000, 5000]];
    const dashes = dashify(line, 700, 300);
    const drawn = dashes.reduce((s, d) => s + polylineLength(d), 0);
    expect(drawn / polylineLength(line)).toBeGreaterThan(0.65);
    expect(drawn / polylineLength(line)).toBeLessThan(0.75);
  });
});

describe("format", () => {
  it("D+HH:MM and local clock in the scenario offset", () => {
    expect(fmtDPlus(0)).toBe("D+00:00");
    expect(fmtDPlus(30 * 3600 + 15 * 60)).toBe("D+30:15");
    expect(fmtLocalClock("2026-11-18T00:00:00+01:00", 6.5 * 3600)).toBe("18 Nov 06:30");
  });
});

describe("sidc", () => {
  it("maps affiliation, dimension and uncrewed flag", () => {
    const mbt = sidcFor({ side: "blue", domain: "land", category: "maneuver", mobility_class: "tracked", crewed: true, platform: "blue_mbt" });
    expect(mbt.sidc).toHaveLength(15);
    expect(mbt.sidc.slice(0, 4)).toBe("SFGP");
    expect(mbt.fn).toBe("UCA---");
    const uas = sidcFor({ side: "red", domain: "air", category: "isr", mobility_class: "uas", crewed: false });
    expect(uas.sidc.slice(0, 3)).toBe("SHA");
    expect(uas.uncrewed).toBe(true);
  });
});

describe("markdown", () => {
  it("parses blocks and keeps identifiers with underscores", () => {
    const b = parseMarkdown("# T\n\n- a\n- b\n\n| x | y |\n|---|---|\n| 1 | 2 |\n\ntext **bold**");
    expect(b.map((x) => x.kind)).toEqual(["h", "ul", "table", "p"]);
    const parts = renderInline("OBJ_CAMP: blue, OBJ_PORT: red **x** _it_");
    expect(parts[0]).toBe("OBJ_CAMP: blue, OBJ_PORT: red ");
    expect(parts.length).toBe(4);
  });
});

describe("replay", () => {
  const e = (x: number) => ({ id: "a", unit_id: "a", name: "a", side: "blue", platform: "p", domain: "land", category: "maneuver", mobility_class: "tracked", crewed: true, x, y: 0, z: 0, heading: 0, count: 1, initial: 1, status: "moving", autonomy: null, connected: true });
  const fr = (t: number, x: number): Frame => ({ t, entities: [e(x)], effects: [], links: [], objectives: {}, engagements: [], tracks: {}, sensor_footprints: [] });
  it("finds frames and interpolates positions", () => {
    const frames = [fr(0, 0), fr(60, 600), fr(120, 1200)];
    expect(frameIndexAt(frames, 90)).toBe(1);
    expect(entitiesAt(frames, 90)[0].x).toBeCloseTo(900);
    expect(entitiesAt(frames, 500)[0].x).toBe(1200);
  });
});
