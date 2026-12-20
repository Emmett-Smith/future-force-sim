/**
 * Side-profile geometry (same equations as sim/core/los.py, applied along one line):
 *
 *   earth drop below the sensor's horizontal at range d:   drop(d) = d^2 / (2 k R),  k = 4/3
 *   obstacle "angle" seen from the sensor:                  a_j = (g_j + o_j - drop(d_j) - h_s) / d_j
 *   lowest visible altitude (ASL) at range d_i:             h_min(d_i) = h_s + max_{j<i} a_j * d_i + drop(d_i)
 *
 * with h_s = ground at the sensor + mast height, g = ground elevation, o = land-cover obstruction
 * height (forest, urban). Anything below h_min is masked (radar shadow); anything above is in line of
 * sight. The smooth-earth 4/3 radar horizon (no terrain) is d_h = sqrt(2 k R h_s) and
 * h_smooth(d) = max(0, d - d_h)^2 / (2 k R).
 */
import type { TerrainProfileOut } from "../globe/spaceTypes";

export interface ProfileCalc {
  d: number[];
  ground: number[];
  top: number[]; // ground + obstruction
  hMin: number[]; // lowest visible altitude ASL (terrain + curvature masking)
  hSmooth: number[]; // smooth-earth 4/3 horizon (ASL)
  sensorH: number;
  horizonM: number;
}

export function computeProfile(p: TerrainProfileOut, mastM: number): ProfileCalc {
  const kR = p.k_factor * p.earth_radius_m;
  const d = p.distance_m;
  const ground = p.ground_m.map((g) => g ?? 0);
  const top = ground.map((g, i) => g + (i === 0 ? 0 : p.obstruction_m[i] ?? 0));
  const hs = ground[0] + mastM;
  const drop = (x: number) => (x * x) / (2 * kR);
  const hMin: number[] = [];
  let maxA = -Infinity;
  for (let i = 0; i < d.length; i++) {
    if (i === 0) {
      hMin.push(ground[0]);
      continue;
    }
    // visibility at sample i is limited by obstacles strictly between the sensor and i
    const hv = maxA === -Infinity ? -Infinity : hs + maxA * d[i] + drop(d[i]);
    hMin.push(Math.max(ground[i], hv));
    const a = (top[i] - drop(d[i]) - hs) / d[i];
    if (a > maxA) maxA = a;
  }
  const dh = Math.sqrt(2 * kR * Math.max(0, hs));
  const hSmooth = d.map((x) => (x > dh ? ((x - dh) * (x - dh)) / (2 * kR) : 0));
  return { d, ground, top, hMin, hSmooth, sensorH: hs, horizonM: dh };
}

/** Fraction of the line (by samples) where a target at `aglM` above ground is masked. */
export function maskedFraction(c: ProfileCalc, aglM: number): number {
  let n = 0;
  for (let i = 1; i < c.d.length; i++) if (c.ground[i] + aglM < c.hMin[i]) n++;
  return c.d.length > 1 ? n / (c.d.length - 1) : 0;
}

/** Interpolate h_min at range x. */
export function hMinAt(c: ProfileCalc, x: number): number {
  const { d, hMin } = c;
  if (x <= d[0]) return hMin[0];
  for (let i = 1; i < d.length; i++) {
    if (d[i] >= x) {
      const f = (x - d[i - 1]) / Math.max(1e-9, d[i] - d[i - 1]);
      return hMin[i - 1] + (hMin[i] - hMin[i - 1]) * f;
    }
  }
  return hMin[hMin.length - 1];
}

export function groundAt(c: ProfileCalc, x: number): number {
  const { d, ground } = c;
  if (x <= d[0]) return ground[0];
  for (let i = 1; i < d.length; i++) {
    if (d[i] >= x) {
      const f = (x - d[i - 1]) / Math.max(1e-9, d[i] - d[i - 1]);
      return ground[i - 1] + (ground[i] - ground[i - 1]) * f;
    }
  }
  return ground[ground.length - 1];
}

/** Project point P onto segment AB: returns along-track distance and cross-track offset (metres). */
export function projectOnLine(a: [number, number], b: [number, number], p: [number, number]): { along: number; cross: number; len: number } {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const len = Math.hypot(dx, dy);
  if (len < 1e-6) return { along: 0, cross: Math.hypot(p[0] - a[0], p[1] - a[1]), len };
  const ux = dx / len;
  const uy = dy / len;
  const px = p[0] - a[0];
  const py = p[1] - a[1];
  return { along: px * ux + py * uy, cross: Math.abs(-px * uy + py * ux), len };
}
