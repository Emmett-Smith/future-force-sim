/**
 * Map declutter helpers (pure, deterministic, unit-tested):
 *  - unit icon size from zoom (icons grow as you zoom in, within [min, max] pixels);
 *  - screen-space clustering of same-side units that would overlap at the current zoom;
 *  - greedy label placement that keeps labels from overlapping each other or other icons.
 *
 * All positions are scenario metres (x east, y north). With a north-up conformal (Web Mercator) map,
 * screen pixels are metres / metresPerPixel, so overlap tests can be done in metres.
 */

export interface Positioned {
  id: string;
  side: string;
  x: number;
  y: number;
}

/** Unit icon size in pixels: ICON_M metres on the ground, clamped to [minPx, maxPx]. */
export const ICON_M = 1500;
export function iconPixels(mpp: number, minPx = 16, maxPx = 40): number {
  if (!(mpp > 0)) return minPx;
  return Math.max(minPx, Math.min(maxPx, ICON_M / mpp));
}

export interface Cluster<T extends Positioned> {
  id: string;
  side: string;
  x: number;
  y: number;
  members: T[];
}

/**
 * Greedy same-side clustering: walk units in a stable order (by id), and gather every not-yet-assigned
 * unit of the same side within `radiusM` of the seed. Groups of >= 2 become clusters (at the members'
 * centroid); the rest stay single. Units in `keep` (e.g. the selected one) are never clustered.
 * Uses a uniform grid hash so the cost is ~O(n).
 */
export function clusterUnits<T extends Positioned>(
  items: T[],
  radiusM: number,
  keep: Set<string> = new Set(),
): { singles: T[]; clusters: Cluster<T>[] } {
  const singles: T[] = [];
  const clusters: Cluster<T>[] = [];
  if (!(radiusM > 0)) return { singles: [...items], clusters };
  const sorted = [...items].sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  const cell = radiusM;
  const grid = new Map<string, T[]>();
  const key = (cx: number, cy: number) => `${cx}|${cy}`;
  for (const it of sorted) {
    if (keep.has(it.id)) continue;
    const k = key(Math.floor(it.x / cell), Math.floor(it.y / cell));
    let b = grid.get(k);
    if (!b) grid.set(k, (b = []));
    b.push(it);
  }
  const used = new Set<string>();
  const r2 = radiusM * radiusM;
  for (const seed of sorted) {
    if (keep.has(seed.id)) {
      singles.push(seed);
      continue;
    }
    if (used.has(seed.id)) continue;
    used.add(seed.id);
    const members = [seed];
    const cx = Math.floor(seed.x / cell);
    const cy = Math.floor(seed.y / cell);
    for (let dx = -1; dx <= 1; dx++) {
      for (let dy = -1; dy <= 1; dy++) {
        for (const o of grid.get(key(cx + dx, cy + dy)) ?? []) {
          if (used.has(o.id) || o.side !== seed.side) continue;
          const ex = o.x - seed.x;
          const ey = o.y - seed.y;
          if (ex * ex + ey * ey <= r2) {
            used.add(o.id);
            members.push(o);
          }
        }
      }
    }
    if (members.length === 1) singles.push(seed);
    else {
      const x = members.reduce((s, m) => s + m.x, 0) / members.length;
      const y = members.reduce((s, m) => s + m.y, 0) / members.length;
      clusters.push({ id: `cluster:${seed.id}`, side: seed.side, x, y, members });
    }
  }
  return { singles, clusters };
}

// ---- label placement ------------------------------------------------------------------------

export interface LabelCandidate {
  id: string;
  x: number;
  y: number;
  text: string;
  /** higher = placed first */
  priority: number;
  /** font size in px (default: the call's fontPx) */
  size?: number;
  /** half-size of the anchor's own symbol in px (default iconPx / 2) ... */
  r?: number;
  /** ... or in metres (e.g. an objective circle); the larger of the two is used */
  rM?: number;
  /** may overlap unit icons (still never another label), e.g. objective names */
  overIcons?: boolean;
}

export interface PlacedLabel extends LabelCandidate {
  /** pixel offset of the label centre from the anchor (screen y down) */
  offset: [number, number];
}

interface Box {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

const overlaps = (a: Box, b: Box) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;

/** Approximate rendered label size in pixels (monospace font). */
export function labelSize(text: string, fontPx: number): [number, number] {
  return [text.length * fontPx * 0.62 + 6, fontPx + 4];
}

/**
 * Greedy label placement. Candidates are tried in priority order at four slots around their icon
 * (below, above, right, left); a slot is accepted when its box overlaps no placed label and no other
 * icon. Labels that fit nowhere are dropped (the icon still shows; hover gives the name).
 * `icons` are the drawn icon centres (metres) of everything on the map, each `iconPx` square.
 */
export function placeLabels(
  cands: LabelCandidate[],
  icons: { id: string; x: number; y: number }[],
  mpp: number,
  iconPx: number,
  fontPx = 9,
  maxLabels = 400,
): PlacedLabel[] {
  if (!(mpp > 0)) return [];
  const toPx = (x: number, y: number): [number, number] => [x / mpp, -y / mpp];
  const ih = iconPx / 2;
  const iconBoxes = icons.map((i) => {
    const [px, py] = toPx(i.x, i.y);
    return { id: i.id, box: { x0: px - ih, y0: py - ih, x1: px + ih, y1: py + ih } };
  });
  const placed: Box[] = [];
  const out: PlacedLabel[] = [];
  const order = [...cands].sort((a, b) => b.priority - a.priority || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  for (const c of order) {
    if (out.length >= maxLabels) break;
    const [w, hh] = labelSize(c.text, c.size ?? fontPx);
    const [px, py] = toPx(c.x, c.y);
    const gap = 2;
    const h = Math.max(c.r ?? iconPx / 2, (c.rM ?? 0) / mpp);
    const slots: [number, number][] = [
      [0, h + gap + hh / 2],
      [0, -(h + gap + hh / 2)],
      [h + gap + w / 2, 0],
      [-(h + gap + w / 2), 0],
    ];
    for (const [ox, oy] of slots) {
      const box = { x0: px + ox - w / 2, y0: py + oy - hh / 2, x1: px + ox + w / 2, y1: py + oy + hh / 2 };
      if (placed.some((p) => overlaps(p, box))) continue;
      if (!c.overIcons && iconBoxes.some((ib) => ib.id !== c.id && overlaps(ib.box, box))) continue;
      placed.push(box);
      out.push({ ...c, offset: [ox, oy] });
      break;
    }
  }
  return out;
}

/** Bearing-free screen angle (degrees, counter-clockwise from east) of the segment a -> b in metres. */
export function segmentAngleDeg(a: [number, number], b: [number, number]): number {
  return (Math.atan2(b[1] - a[1], b[0] - a[0]) * 180) / Math.PI;
}

/** Point and direction at fraction `f` (0..1) of a polyline's length (metres). */
export function pointAlong(points: [number, number][], f: number): { p: [number, number]; angle: number } | null {
  if (points.length < 2) return null;
  const segs: number[] = [];
  let total = 0;
  for (let i = 1; i < points.length; i++) {
    const d = Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]);
    segs.push(d);
    total += d;
  }
  if (total <= 0) return null;
  let target = Math.max(0, Math.min(1, f)) * total;
  // zero-length segments carry no direction: skip them (the last real segment ends the line)
  let last = segs.length - 1;
  while (last > 0 && segs[last] === 0) last--;
  for (let i = 0; i <= last; i++) {
    if (segs[i] === 0) continue;
    if (target <= segs[i] || i === last) {
      const t = Math.min(1, target / segs[i]);
      const a = points[i];
      const b = points[i + 1];
      return { p: [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t], angle: segmentAngleDeg(a, b) };
    }
    target -= segs[i];
  }
  return null;
}
