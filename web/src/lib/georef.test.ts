import { describe, expect, it } from "vitest";
import { applyTransform, cornersXY, fitTransform, fitWarnings, GeorefError, type ControlPoint } from "./georef";

// ground truth: 50 m/pixel, rotated 10 degrees, image top-left at (1000, 9000)
const th = (10 * Math.PI) / 180;
const truth = (px: number, py: number): [number, number] => [
  1000 + 50 * (Math.cos(th) * px + Math.sin(th) * py),
  9000 + 50 * (Math.sin(th) * px - Math.cos(th) * py),
];
const cp = (px: number, py: number, dx = 0, dy = 0): ControlPoint => {
  const [x, y] = truth(px, py);
  return { px, py, x: x + dx, y: y + dy };
};

describe("georef fit", () => {
  it("affine is exact for 3 points and recovers the transform", () => {
    const fit = fitTransform([cp(0, 0), cp(1650, 0), cp(0, 1275)]);
    expect(fit.rms_m).toBeLessThan(1e-6);
    const [x, y] = applyTransform("affine", fit.coeffs, 800, 600);
    const [tx, ty] = truth(800, 600);
    expect(x).toBeCloseTo(tx, 5);
    expect(y).toBeCloseTo(ty, 5);
    expect(fitWarnings(fit, 1650, 1275).some((w) => w.includes("Exactly determined"))).toBe(true);
  });

  it("least squares reports RMS of the noise and flags a mis-clicked point", () => {
    const pts: [number, number][] = [[0, 0], [1650, 0], [1650, 1275], [0, 1275], [800, 600]];
    const noise: [number, number][] = [[10, 0], [-10, 0], [0, 10], [0, -10], [0, 0]];
    const fit = fitTransform(pts.map(([px, py], i) => cp(px, py, ...noise[i])));
    expect(fit.rms_m).toBeGreaterThan(0);
    expect(fit.rms_m).toBeLessThan(10);
    expect(fitWarnings(fit, 1650, 1275)).toEqual([]);
    const bad = fitTransform(pts.map(([px, py], i) => cp(px, py, i === 4 ? 5000 : 0, 0)));
    expect(fitWarnings(bad, 1650, 1275)[0]).toMatch(/Point 5 is worst/);
  });

  it("projective recovers an affine truth and matches corners", () => {
    const pts: [number, number][] = [[0, 0], [1650, 0], [1650, 1275], [0, 1275], [400, 900]];
    const fit = fitTransform(pts.map(([px, py]) => cp(px, py)), "projective");
    expect(fit.rms_m).toBeLessThan(1e-3);
    const c = cornersXY(fit, 1650, 1275);
    expect(c[2][0]).toBeCloseTo(truth(1650, 1275)[0], 2);
    expect(c[2][1]).toBeCloseTo(truth(1650, 1275)[1], 2);
  });

  it("rejects too few and collinear points with plain-English errors", () => {
    expect(() => fitTransform([cp(0, 0), cp(10, 10)])).toThrow(/at least 3/);
    expect(() => fitTransform([cp(0, 0), cp(10, 10), cp(20, 20)])).toThrow(GeorefError);
    expect(() => fitTransform([cp(0, 0), cp(10, 10), cp(20, 20)])).toThrow(/straight line/);
    expect(() => fitTransform([cp(0, 0), cp(10, 0), cp(0, 10)], "projective")).toThrow(/at least 4/);
  });

  it("detects a mirrored pairing", () => {
    // swap y direction: map y increases with pixel y
    const fit = fitTransform([{ px: 0, py: 0, x: 0, y: 0 }, { px: 10, py: 0, x: 100, y: 0 }, { px: 0, py: 10, x: 0, y: 100 }]);
    expect(fitWarnings(fit, 10, 10).some((w) => w.includes("mirrored"))).toBe(true);
  });

  it("invariant: translating all map points translates the fit and keeps RMS", () => {
    const pts: [number, number][] = [[0, 0], [1650, 0], [1650, 1275], [0, 1275], [300, 700]];
    const cps = pts.map(([px, py], i) => cp(px, py, (i * 37) % 23, (i * 11) % 17));
    const a = fitTransform(cps);
    const b = fitTransform(cps.map((c) => ({ ...c, x: c.x + 500, y: c.y - 300 })));
    expect(b.rms_m).toBeCloseTo(a.rms_m, 6);
    expect(b.coeffs[2]).toBeCloseTo(a.coeffs[2] + 500, 4);
    expect(b.coeffs[5]).toBeCloseTo(a.coeffs[5] - 300, 4);
  });
});
