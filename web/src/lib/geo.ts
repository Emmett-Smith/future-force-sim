/**
 * Local metres <-> lon/lat. MUST match the backend formula (sim/api/schema.py docstring):
 *   lat0 = georef.sw_lat + extent.height_m / 2 / 110540
 *   lon  = georef.sw_lon + x / (111320 * cos(radians(lat0)))
 *   lat  = georef.sw_lat + y / 110540
 */
import type { XY } from "../api/types";

export interface GeoRefLike {
  georef: { sw_lon: number; sw_lat: number };
  extent: { width_m: number; height_m: number };
}

export interface Projector {
  toLonLat: (x: number, y: number) => [number, number];
  toXY: (lon: number, lat: number) => [number, number];
  /** metres per degree of longitude at the reference latitude */
  mPerDegLon: number;
}

export function makeProjector(s: GeoRefLike): Projector {
  const { sw_lon, sw_lat } = s.georef;
  const lat0 = sw_lat + s.extent.height_m / 2 / 110540;
  const mPerDegLon = 111320 * Math.cos((lat0 * Math.PI) / 180);
  return {
    mPerDegLon,
    toLonLat: (x, y) => [sw_lon + x / mPerDegLon, sw_lat + y / 110540],
    toXY: (lon, lat) => [(lon - sw_lon) * mPerDegLon, (lat - sw_lat) * 110540],
  };
}

/** Splits a polyline (metres) into dash segments of `dash` metres separated by `gap` metres. */
export function dashify(points: XY[], dash: number, gap: number): XY[][] {
  const out: XY[][] = [];
  let drawing = true;
  let remaining = dash;
  let current: XY[] = points.length ? [points[0]] : [];
  for (let i = 1; i < points.length; i++) {
    let [x0, y0] = points[i - 1];
    const [x1, y1] = points[i];
    let segLen = Math.hypot(x1 - x0, y1 - y0);
    while (segLen > 1e-9) {
      const step = Math.min(segLen, remaining);
      const f = step / segLen;
      const nx = x0 + (x1 - x0) * f;
      const ny = y0 + (y1 - y0) * f;
      if (drawing) current.push([nx, ny]);
      x0 = nx;
      y0 = ny;
      segLen -= step;
      remaining -= step;
      if (remaining <= 1e-9) {
        if (drawing && current.length > 1) out.push(current);
        drawing = !drawing;
        remaining = drawing ? dash : gap;
        current = drawing ? [[x0, y0]] : [];
      }
    }
  }
  if (drawing && current.length > 1) out.push(current);
  return out;
}

export function polylineLength(points: XY[]): number {
  let s = 0;
  for (let i = 1; i < points.length; i++) {
    s += Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]);
  }
  return s;
}

/** Point-in-polygon (ray casting) for sector lookups. */
export function pointInPolygon(x: number, y: number, poly: XY[]): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

export function polygonCentroid(poly: XY[]): XY {
  let x = 0;
  let y = 0;
  poly.forEach((p) => {
    x += p[0];
    y += p[1];
  });
  return [x / Math.max(1, poly.length), y / Math.max(1, poly.length)];
}
