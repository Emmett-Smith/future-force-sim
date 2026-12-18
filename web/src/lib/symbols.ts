/**
 * milsymbol -> icon atlas cache for deck.gl IconLayer (auto-packing mode).
 * Each distinct (SIDC, uncrewed) pair is rendered once to an SVG data URL and reused.
 */
import ms from "milsymbol";
import { fallbackSidc, sidcFor, type SymbolSubject } from "./sidc";

export interface IconDef {
  id: string;
  url: string;
  width: number;
  height: number;
  anchorX: number;
  anchorY: number;
  mask: false;
}

const cache = new Map<string, IconDef>();
const BASE_SIZE = 22;
const BADGE_PAD = 6;

function render(sidc: string, side: string, dim: string, uncrewed: boolean): IconDef {
  const key = `${sidc}|${uncrewed ? "u" : "c"}`;
  const hit = cache.get(key);
  if (hit) return hit;
  const opts = { size: BASE_SIZE, outlineWidth: 2, outlineColor: "rgba(8,11,14,0.9)", colorMode: "Light" };
  let sym = new ms.Symbol(sidc, opts);
  if (!sym.isValid()) sym = new ms.Symbol(fallbackSidc(side, dim as "G"), opts);
  const svg = sym.asSVG();
  const { width, height } = sym.getSize();
  const anchor = sym.getAnchor();
  let out: string;
  let w = Math.ceil(width);
  let h = Math.ceil(height);
  const ax = anchor.x;
  let ay = anchor.y;
  if (uncrewed) {
    // distinguishing modifier: small "U" badge at the upper-right of the frame
    w = Math.ceil(width + BADGE_PAD);
    h = Math.ceil(height + BADGE_PAD);
    ay = anchor.y + BADGE_PAD;
    const cx = width - 1;
    const cy = BADGE_PAD + 1;
    out =
      `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">` +
      `<g transform="translate(0,${BADGE_PAD})">${svg}</g>` +
      `<circle cx="${cx}" cy="${cy}" r="6" fill="#111418" stroke="#f0efec" stroke-width="1.3"/>` +
      `<text x="${cx}" y="${cy + 3}" font-family="Arial,Helvetica,sans-serif" font-size="8.5" font-weight="700" ` +
      `text-anchor="middle" fill="#f0efec">U</text></svg>`;
  } else {
    out = svg;
  }
  const def: IconDef = {
    id: key,
    url: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(out)}`,
    width: w,
    height: h,
    anchorX: ax,
    anchorY: ay,
    mask: false,
  };
  cache.set(key, def);
  return def;
}

/** Icon for a frame entity / platform. */
export function iconFor(s: SymbolSubject): IconDef {
  const r = sidcFor(s);
  return render(r.sidc, s.side, r.dimension, r.uncrewed);
}

/** Data URL suitable for an <img> (drawer, catalog list, legend). */
export function symbolUrl(s: SymbolSubject): string {
  return iconFor(s).url;
}

export function iconCacheSize(): number {
  return cache.size;
}
