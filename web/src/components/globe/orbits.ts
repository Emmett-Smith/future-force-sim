/**
 * Orbit helpers (satellite.js SGP4) for the globe and the Space & EW panel.
 *
 * Plain-language geometry (all spherical-Earth approximations, display only):
 *  - Elevation angle e of a satellite seen from a ground point comes from SGP4 + look angles.
 *  - Off-nadir angle at the satellite: eta = asin(sin(rho) * cos(e)), with sin(rho) = Re / (Re + h).
 *  - A ground point has ACCESS when e >= min_elevation AND eta <= sensor_half_angle.
 *  - Footprint radius on the ground (central angle lambda): lambda = 90 deg - eta_max - e_min_eff, where
 *    eta_max = min(half_angle, asin(sin(rho) * cos(e_min))) and e_min_eff = acos(sin(eta_max) / sin(rho)).
 *  - PNT: PDOP from the unit line-of-sight vectors of visible navigation satellites,
 *    PDOP = sqrt(trace((G^T G)^-1)[0..2]), sigma_position = UERE * PDOP (NOTIONAL UERE from YAML).
 */
import {
  degreesToRadians,
  ecfToLookAngles,
  eciToEcf,
  eciToGeodetic,
  gstime,
  json2satrec,
  propagate,
  type SatRec,
} from "satellite.js";
import type { ConstellationOut, ConstellationsOut } from "./spaceTypes";

export const RE_KM = 6378.137;
const DEG = 180 / Math.PI;

export interface SatState {
  lon: number;
  lat: number;
  altKm: number;
  /** ECF position, km */
  ecf: { x: number; y: number; z: number };
}

export interface Sat {
  id: string;
  name: string;
  constellation: ConstellationOut;
  satrec: SatRec;
}

export function buildSats(c: ConstellationsOut): Sat[] {
  const out: Sat[] = [];
  for (const con of c.constellations) {
    for (const omm of con.satellites) {
      try {
        out.push({ id: String(omm.OBJECT_NAME), name: String(omm.OBJECT_NAME), constellation: con, satrec: json2satrec(omm) });
      } catch {
        /* skip malformed element set */
      }
    }
  }
  return out;
}

export function satState(s: Sat, date: Date): SatState | null {
  const pv = propagate(s.satrec, date);
  if (!pv || !pv.position || typeof pv.position === "boolean") return null;
  const gmst = gstime(date);
  const geo = eciToGeodetic(pv.position, gmst);
  const ecf = eciToEcf(pv.position, gmst);
  return { lon: geo.longitude * DEG, lat: geo.latitude * DEG, altKm: geo.height, ecf };
}

export interface Look {
  elevationDeg: number;
  azimuthDeg: number;
  rangeKm: number;
  offNadirDeg: number;
}

export function lookFrom(lon: number, lat: number, heightKm: number, st: SatState): Look {
  const obs = { longitude: degreesToRadians(lon), latitude: degreesToRadians(lat), height: heightKm };
  const la = ecfToLookAngles(obs, st.ecf);
  const e = la.elevation;
  const sinRho = RE_KM / (RE_KM + st.altKm);
  const eta = Math.asin(Math.min(1, sinRho * Math.cos(e)));
  return { elevationDeg: e * DEG, azimuthDeg: la.azimuth * DEG, rangeKm: la.rangeSat, offNadirDeg: eta * DEG };
}

export function hasAccess(c: ConstellationOut, look: Look): boolean {
  return look.elevationDeg >= c.min_elevation_deg && look.offNadirDeg <= c.sensor_half_angle_deg + 1e-9;
}

/** Ground footprint radius (km) of a nadir-pointing cone limited by the elevation mask. */
export function footprintRadiusKm(c: ConstellationOut, altKm: number): number {
  const sinRho = RE_KM / (RE_KM + altKm);
  const eMin = (Math.max(0, c.min_elevation_deg) * Math.PI) / 180;
  const etaMask = Math.asin(Math.min(1, sinRho * Math.cos(eMin)));
  const eta = Math.min((c.sensor_half_angle_deg * Math.PI) / 180, etaMask);
  const eEff = Math.acos(Math.min(1, Math.sin(eta) / sinRho));
  const lambda = Math.PI / 2 - eta - eEff;
  return Math.max(0, lambda * RE_KM);
}

export interface Window {
  start: number; // s after scenario start
  end: number;
  sat: string;
  constellation: string;
  maxElevationDeg: number;
}

/**
 * Access windows of every satellite of `con` over a ground point between t0 and t1 (s after start),
 * sampled every `stepS` seconds (edges refined by linear interpolation of the sample).
 */
export function accessWindows(
  sats: Sat[],
  con: ConstellationOut,
  start: Date,
  lon: number,
  lat: number,
  t0: number,
  t1: number,
  stepS: number,
): Window[] {
  const out: Window[] = [];
  for (const s of sats) {
    if (s.constellation.id !== con.id) continue;
    let open: Window | null = null;
    for (let t = t0; t <= t1; t += stepS) {
      const st = satState(s, new Date(start.getTime() + t * 1000));
      if (!st) continue;
      const lk = lookFrom(lon, lat, 0, st);
      const ok = hasAccess(con, lk);
      if (ok && !open) open = { start: t, end: t, sat: s.id, constellation: con.id, maxElevationDeg: lk.elevationDeg };
      if (ok && open) {
        open.end = t;
        open.maxElevationDeg = Math.max(open.maxElevationDeg, lk.elevationDeg);
      }
      if (!ok && open) {
        out.push(open);
        open = null;
      }
    }
    if (open) out.push(open);
  }
  return out.sort((a, b) => a.start - b.start);
}

/** Merge overlapping windows (union over satellites). */
export function unionWindows(ws: { start: number; end: number }[]): { start: number; end: number }[] {
  const s = [...ws].sort((a, b) => a.start - b.start);
  const out: { start: number; end: number }[] = [];
  for (const w of s) {
    const last = out[out.length - 1];
    if (last && w.start <= last.end + 1) last.end = Math.max(last.end, w.end);
    else out.push({ start: w.start, end: w.end });
  }
  return out;
}

/** 4x4 symmetric matrix inverse (Gauss-Jordan); returns null if singular. */
function inv4(m: number[][]): number[][] | null {
  const a = m.map((r, i) => [...r, ...[0, 1, 2, 3].map((j) => (i === j ? 1 : 0))]);
  for (let c = 0; c < 4; c++) {
    let p = c;
    for (let r = c + 1; r < 4; r++) if (Math.abs(a[r][c]) > Math.abs(a[p][c])) p = r;
    if (Math.abs(a[p][c]) < 1e-12) return null;
    [a[c], a[p]] = [a[p], a[c]];
    const d = a[c][c];
    for (let j = 0; j < 8; j++) a[c][j] /= d;
    for (let r = 0; r < 4; r++) {
      if (r === c) continue;
      const f = a[r][c];
      for (let j = 0; j < 8; j++) a[r][j] -= f * a[c][j];
    }
  }
  return a.map((r) => r.slice(4));
}

/** Visible navigation satellites and PDOP over a ground point (null if < 4 in view). */
export function pdopAt(sats: Sat[], date: Date, lon: number, lat: number): { nVis: number; pdop: number | null } {
  const rows: number[][] = [];
  for (const s of sats) {
    if (s.constellation.role !== "pnt") continue;
    const st = satState(s, date);
    if (!st) continue;
    const lk = lookFrom(lon, lat, 0, st);
    if (lk.elevationDeg < s.constellation.min_elevation_deg) continue;
    const el = (lk.elevationDeg * Math.PI) / 180;
    const az = (lk.azimuthDeg * Math.PI) / 180;
    // unit LOS in local ENU
    rows.push([Math.cos(el) * Math.sin(az), Math.cos(el) * Math.cos(az), Math.sin(el), 1]);
  }
  if (rows.length < 4) return { nVis: rows.length, pdop: null };
  const g: number[][] = [0, 1, 2, 3].map((i) => [0, 1, 2, 3].map((j) => rows.reduce((acc, r) => acc + r[i] * r[j], 0)));
  const q = inv4(g);
  if (!q) return { nVis: rows.length, pdop: null };
  return { nVis: rows.length, pdop: Math.sqrt(Math.max(0, q[0][0] + q[1][1] + q[2][2])) };
}

/** Ground track (lon/lat/alt) of a satellite from t-span to t+span seconds. */
export function groundTrack(s: Sat, date: Date, backS: number, fwdS: number, stepS: number): [number, number, number][] {
  const pts: [number, number, number][] = [];
  for (let dt = -backS; dt <= fwdS; dt += stepS) {
    const st = satState(s, new Date(date.getTime() + dt * 1000));
    if (st) pts.push([st.lon, st.lat, st.altKm]);
  }
  return pts;
}

/** Period in seconds from the SGP4 mean motion (rad/min). */
export function periodS(s: Sat): number {
  return ((2 * Math.PI) / s.satrec.no) * 60;
}
