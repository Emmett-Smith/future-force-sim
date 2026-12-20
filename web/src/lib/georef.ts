/**
 * Image georeferencing: fit a transform from image pixels (origin top-left, y down) to scenario local
 * metres (x east, y north, origin SW). Mirrors sim/api/routes_georef.py (the server re-fits on save).
 *
 *   affine      x = a*px + b*py + c,  y = d*px + e*py + f          exact for 3 points, least squares for more
 *   projective  x = (h0*px + h1*py + h2) / (h6*px + h7*py + 1)     (y likewise), 4+ points
 *
 * Points are normalised (centred, scaled) before solving for numerical stability.
 */

export type GeorefMethod = "affine" | "projective";

export interface ControlPoint {
  px: number;
  py: number;
  x: number;
  y: number;
  label?: string;
}

export interface GeorefFit {
  method: GeorefMethod;
  /** affine: [a,b,c,d,e,f]; projective: [h0..h7] (h8 = 1) */
  coeffs: number[];
  residuals_m: number[];
  rms_m: number;
  max_residual_m: number;
}

export class GeorefError extends Error {}

type Mat3 = number[][];

/** Solves A x = b (n x n) by Gaussian elimination with partial pivoting; throws if singular. */
export function solve(A: number[][], b: number[]): number[] {
  const n = b.length;
  const M = A.map((r, i) => [...r, b[i]]);
  for (let c = 0; c < n; c++) {
    let p = c;
    for (let r = c + 1; r < n; r++) if (Math.abs(M[r][c]) > Math.abs(M[p][c])) p = r;
    if (Math.abs(M[p][c]) < 1e-12) throw new GeorefError("control points do not determine a unique transform");
    [M[c], M[p]] = [M[p], M[c]];
    for (let r = c + 1; r < n; r++) {
      const f = M[r][c] / M[c][c];
      for (let k = c; k <= n; k++) M[r][k] -= f * M[c][k];
    }
  }
  const x = new Array<number>(n).fill(0);
  for (let r = n - 1; r >= 0; r--) {
    let s = M[r][n];
    for (let k = r + 1; k < n; k++) s -= M[r][k] * x[k];
    x[r] = s / M[r][r];
  }
  return x;
}

/** Least squares min |A x - b| via the normal equations (fine for the small, normalised systems here). */
function lstsq(A: number[][], b: number[]): number[] {
  const m = A[0].length;
  const AtA = Array.from({ length: m }, () => new Array<number>(m).fill(0));
  const Atb = new Array<number>(m).fill(0);
  A.forEach((row, i) => {
    for (let j = 0; j < m; j++) {
      Atb[j] += row[j] * b[i];
      for (let k = 0; k < m; k++) AtA[j][k] += row[j] * row[k];
    }
  });
  return solve(AtA, Atb);
}

/** Similarity normalisation T: centre at origin, mean distance sqrt(2). */
function normaliser(pts: [number, number][]): Mat3 {
  const n = pts.length;
  const mx = pts.reduce((s, p) => s + p[0], 0) / n;
  const my = pts.reduce((s, p) => s + p[1], 0) / n;
  const d = pts.reduce((s, p) => s + Math.hypot(p[0] - mx, p[1] - my), 0) / n || 1;
  const k = Math.SQRT2 / d;
  return [
    [k, 0, -k * mx],
    [0, k, -k * my],
    [0, 0, 1],
  ];
}

const mul = (A: Mat3, B: Mat3): Mat3 => A.map((r) => [0, 1, 2].map((j) => r[0] * B[0][j] + r[1] * B[1][j] + r[2] * B[2][j]));
const invSim = (T: Mat3): Mat3 => {
  const k = T[0][0];
  return [
    [1 / k, 0, -T[0][2] / k],
    [0, 1 / k, -T[1][2] / k],
    [0, 0, 1],
  ];
};
const app = (T: Mat3, p: [number, number]): [number, number] => [
  T[0][0] * p[0] + T[0][1] * p[1] + T[0][2],
  T[1][0] * p[0] + T[1][1] * p[1] + T[1][2],
];

/** Ratio of smallest to largest singular value of the centred 2-D point set (0 = collinear). */
export function spreadRatio(pts: [number, number][]): number {
  const n = pts.length;
  const mx = pts.reduce((s, p) => s + p[0], 0) / n;
  const my = pts.reduce((s, p) => s + p[1], 0) / n;
  let sxx = 0, syy = 0, sxy = 0;
  pts.forEach(([x, y]) => {
    sxx += (x - mx) ** 2;
    syy += (y - my) ** 2;
    sxy += (x - mx) * (y - my);
  });
  const tr = sxx + syy;
  const det = sxx * syy - sxy * sxy;
  const disc = Math.sqrt(Math.max(0, (tr * tr) / 4 - det));
  const l1 = tr / 2 + disc;
  const l2 = Math.max(0, tr / 2 - disc);
  return l1 <= 1e-18 ? 0 : Math.sqrt(l2 / l1);
}

export function minPoints(method: GeorefMethod): number {
  return method === "projective" ? 4 : 3;
}

export function applyTransform(method: GeorefMethod, c: number[], px: number, py: number): [number, number] {
  if (method === "affine") return [c[0] * px + c[1] * py + c[2], c[3] * px + c[4] * py + c[5]];
  const w = c[6] * px + c[7] * py + 1;
  return [(c[0] * px + c[1] * py + c[2]) / w, (c[3] * px + c[4] * py + c[5]) / w];
}

/** Fits pixel -> local metres. Throws GeorefError with a plain-English message on bad input. */
export function fitTransform(cps: ControlPoint[], method: GeorefMethod = "affine"): GeorefFit {
  const need = minPoints(method);
  if (cps.length < need) throw new GeorefError(`${method === "affine" ? "Affine" : "Projective"} fit needs at least ${need} control points (have ${cps.length}).`);
  if (cps.some((c) => ![c.px, c.py, c.x, c.y].every(Number.isFinite))) throw new GeorefError("Every control point needs both an image point and a map point.");
  const P = cps.map((c) => [c.px, c.py] as [number, number]);
  const X = cps.map((c) => [c.x, c.y] as [number, number]);
  if (spreadRatio(P) < 1e-3) throw new GeorefError("The image points are (nearly) in a straight line. Spread them out, ideally near the image corners.");
  if (spreadRatio(X) < 1e-3) throw new GeorefError("The map points are (nearly) in a straight line. Spread them out.");
  const Tp = normaliser(P);
  const Tx = normaliser(X);
  const Pn = P.map((p) => app(Tp, p));
  const Xn = X.map((p) => app(Tx, p));
  let Hn: Mat3;
  if (method === "affine") {
    const A = Pn.map(([u, v]) => [u, v, 1]);
    const cx = lstsq(A, Xn.map((p) => p[0]));
    const cy = lstsq(A, Xn.map((p) => p[1]));
    Hn = [cx, cy, [0, 0, 1]];
  } else {
    const A: number[][] = [];
    const b: number[] = [];
    Pn.forEach(([u, v], i) => {
      const [x, y] = Xn[i];
      A.push([u, v, 1, 0, 0, 0, -u * x, -v * x]);
      b.push(x);
      A.push([0, 0, 0, u, v, 1, -u * y, -v * y]);
      b.push(y);
    });
    const h = lstsq(A, b);
    Hn = [h.slice(0, 3), h.slice(3, 6), [h[6], h[7], 1]];
  }
  const H = mul(mul(invSim(Tx), Hn), Tp);
  const s = H[2][2];
  const coeffs =
    method === "affine"
      ? [H[0][0], H[0][1], H[0][2], H[1][0], H[1][1], H[1][2]].map((v) => v / s)
      : [H[0][0], H[0][1], H[0][2], H[1][0], H[1][1], H[1][2], H[2][0], H[2][1]].map((v) => v / s);
  const residuals_m = cps.map((c) => {
    const [x, y] = applyTransform(method, coeffs, c.px, c.py);
    return Math.hypot(x - c.x, y - c.y);
  });
  const rms_m = Math.sqrt(residuals_m.reduce((t, r) => t + r * r, 0) / residuals_m.length);
  return { method, coeffs, residuals_m, rms_m, max_residual_m: Math.max(...residuals_m) };
}

/** Image corners TL, TR, BR, BL (pixel space) -> local metres. */
export function cornersXY(fit: Pick<GeorefFit, "method" | "coeffs">, width: number, height: number): [number, number][] {
  return ([[0, 0], [width, 0], [width, height], [0, height]] as const).map(([px, py]) => applyTransform(fit.method, fit.coeffs, px, py));
}

/** Plain-English advisories for a successful fit (empty when it looks fine). */
export function fitWarnings(fit: GeorefFit, width: number, height: number): string[] {
  const out: string[] = [];
  const c = cornersXY(fit, width, height);
  const diag = Math.max(1, Math.hypot(c[0][0] - c[2][0], c[0][1] - c[2][1]));
  if (fit.residuals_m.length <= minPoints(fit.method)) {
    out.push("Exactly determined: the residual is 0 by construction. Add another point to check accuracy.");
  } else if (fit.rms_m > Math.max(50, 0.005 * diag)) {
    const worst = fit.residuals_m.indexOf(fit.max_residual_m) + 1;
    out.push(
      `RMS residual ${fit.rms_m.toFixed(0)} m is large for a ${(diag / 1000).toFixed(1)} km image. ` +
        `Point ${worst} is worst (${fit.max_residual_m.toFixed(0)} m): it is probably mis-clicked or paired with the wrong map point.`,
    );
  }
  if (fit.method === "affine") {
    const [a, b, , d, e] = fit.coeffs;
    if (a * e - b * d > 0) out.push("The fitted image is mirrored. Check that each image point is paired with the right map point.");
  }
  return out;
}
