import { describe, expect, it } from "vitest";
import type { TerrainProfileOut } from "../globe/spaceTypes";
import { computeProfile, maskedFraction, projectOnLine } from "./profileMath";

function prof(ground: number[], obst: number[] = ground.map(() => 0), step = 100): TerrainProfileOut {
  return {
    length_m: step * (ground.length - 1),
    cell_m: step,
    x: ground.map((_, i) => i * step),
    y: ground.map(() => 0),
    distance_m: ground.map((_, i) => i * step),
    ground_m: ground,
    obstruction_m: obst,
    landcover: ground.map(() => "open"),
    water: ground.map(() => false),
    k_factor: 4 / 3,
    earth_radius_m: 6371000,
  };
}

describe("profileMath", () => {
  it("flat short line: nothing masked, horizon matches sqrt(2kRh)", () => {
    const c = computeProfile(prof(new Array(21).fill(0)), 10);
    expect(maskedFraction(c, 1)).toBe(0);
    expect(c.horizonM).toBeCloseTo(Math.sqrt(2 * (4 / 3) * 6371000 * 10), 3);
  });
  it("a ridge masks the ground behind it", () => {
    const g = new Array(41).fill(0);
    g[10] = 100;
    const c = computeProfile(prof(g), 5);
    expect(c.hMin[30]).toBeGreaterThan(100);
    expect(maskedFraction(c, 10)).toBeGreaterThan(0.5);
  });
  it("lowest visible altitude never decreases below ground (invariant)", () => {
    const g = Array.from({ length: 60 }, (_, i) => 30 * Math.sin(i / 5) + 40);
    const c = computeProfile(prof(g, g.map((_, i) => (i % 7 === 0 ? 18 : 0))), 15);
    c.hMin.forEach((h, i) => expect(h).toBeGreaterThanOrEqual(c.ground[i] - 1e-9));
  });
  it("projects onto a line", () => {
    const r = projectOnLine([0, 0], [100, 0], [30, 40]);
    expect(r.along).toBeCloseTo(30);
    expect(r.cross).toBeCloseTo(40);
  });
});
