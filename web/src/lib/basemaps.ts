/**
 * Basemap catalogue (free, no-key raster tiles + a bundled offline fallback) and the official
 * Scenario Package map pages as georeferenced image overlays.
 *
 * Tile usage: MapLibre only requests the tiles covering the visible viewport (it has no prefetch
 * option); there is no bulk download, and the attribution is shown in the map's attribution control
 * and the legend (OSM tile usage policy: https://operations.osmfoundation.org/policies/tiles/).
 */
import type { XY } from "../api/types";

export type BasemapId = "imagery" | "topo" | "streets" | "offline" | "none";

export interface TileBasemap {
  id: Exclude<BasemapId, "offline" | "none">;
  label: string;
  tiles: string[];
  tileSize: number;
  maxzoom: number;
  attribution: string;
  /** plain-text attribution for the legend */
  credit: string;
}

export const TILE_BASEMAPS: TileBasemap[] = [
  {
    id: "imagery",
    label: "Imagery",
    tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
    tileSize: 256,
    maxzoom: 19,
    attribution: "Imagery: Esri, Maxar, Earthstar Geographics, and the GIS User Community",
    credit: "Esri World Imagery: Esri, Maxar, Earthstar Geographics, and the GIS User Community",
  },
  {
    id: "topo",
    label: "Topo",
    tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}"],
    tileSize: 256,
    maxzoom: 19,
    attribution:
      "Tiles © Esri: Esri, HERE, Garmin, Intermap, USGS, FAO, NPS, NRCAN, GeoBase, IGN, Kadaster NL, Ordnance Survey, METI, © OpenStreetMap contributors, and the GIS User Community",
    credit: "Esri World Topo Map: Esri, HERE, Garmin, USGS, FAO, © OpenStreetMap contributors, and the GIS User Community",
  },
  {
    id: "streets",
    label: "Streets",
    tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
    tileSize: 256,
    maxzoom: 19,
    attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors',
    credit: "© OpenStreetMap contributors (openstreetmap.org/copyright)",
  },
];

export const BASEMAP_OPTIONS: { id: BasemapId; label: string; tip: string }[] = [
  { id: "imagery", label: "Imagery", tip: "Esri World Imagery (satellite / aerial)" },
  { id: "topo", label: "Topo", tip: "Esri World Topographic Map" },
  { id: "streets", label: "Streets", tip: "OpenStreetMap standard tiles" },
  { id: "offline", label: "Offline", tip: "Bundled Natural Earth land / coast / borders (no network needed)" },
  { id: "none", label: "None", tip: "Dark background only" },
];

export const OFFLINE_CREDIT = "Natural Earth (public domain), bundled offline";

export function tileBasemap(id: BasemapId): TileBasemap | null {
  return TILE_BASEMAPS.find((b) => b.id === id) ?? null;
}

/** Source / layer id used for a tile basemap in the MapLibre style. */
export const bmSourceId = (id: string) => `bm-${id}`;

/**
 * Tile health from MapLibre tile events since the basemap was (re)selected: a basemap is declared
 * unreachable after `minErrors` tile errors with no tile loaded, or after `timeoutMs` with no tile
 * loaded at all; one loaded tile marks it OK again.
 */
export function tileHealth(
  loaded: number,
  errors: number,
  elapsedMs: number,
  minErrors = 3,
  timeoutMs = 12_000,
): "loading" | "ok" | "failed" {
  if (loaded > 0) return "ok";
  if (errors >= minErrors) return "failed";
  if (elapsedMs >= timeoutMs) return "failed";
  return "loading";
}

// ---- official Scenario Package map pages ------------------------------------------------------

/**
 * The package's map pages share one framing; the official scenario was digitised from the 150-dpi
 * render of p-10 (SITTEMP) with x_m = (px - 380) * 86, y_m = (822 - py) * 86 (header of
 * scenario/oland_official.yaml). The bundled JPEGs in web/public/package_maps are those pages
 * cropped to the imagery frame: page pixels [CROP.left, CROP.right) x [CROP.top, CROP.bottom).
 */
export const PACKAGE_FRAME = { px0: 380, py0: 822, mPerPx: 86 };
export const PACKAGE_CROP = { left: 254, top: 75, right: 1395, bottom: 823 };

export interface PackageMap {
  id: string;
  page: number;
  title: string;
  url: string;
}

export const PACKAGE_MAPS: PackageMap[] = [
  { page: 10, title: "Enemy SITTEMP" },
  { page: 11, title: "Main Effort" },
  { page: 12, title: "Supporting Effort 1 (Supporting Attack)" },
  { page: 13, title: "Supporting Effort 2 (Reserve)" },
  { page: 14, title: "Supporting Effort 3 (Signal Support)" },
  { page: 15, title: "Supporting Effort 4 (Recon)" },
  { page: 16, title: "Supporting Effort 5 (HQ)" },
  { page: 19, title: "Enabler 3 (UUV company)" },
  { page: 20, title: "Enabler 4 (Autonomous assault vessel company)" },
  { page: 21, title: "Enabler 5 (Self-propelled artillery company)" },
].map((p) => ({ ...p, id: `p-${p.page}`, url: `${import.meta.env.BASE_URL}package_maps/p-${p.page}.jpg` }));

/** Page pixel -> official-scenario local metres (x east, y north from the SW corner). */
export function packagePxToXY(px: number, py: number): XY {
  const f = PACKAGE_FRAME;
  return [(px - f.px0) * f.mPerPx, (f.py0 - py) * f.mPerPx];
}

/** Corners of the cropped package image in local metres, MapLibre order: TL, TR, BR, BL. */
export function packageCornersXY(): [XY, XY, XY, XY] {
  const c = PACKAGE_CROP;
  return [packagePxToXY(c.left, c.top), packagePxToXY(c.right, c.top), packagePxToXY(c.right, c.bottom), packagePxToXY(c.left, c.bottom)];
}

/** The package maps are only valid in the official scenario's frame (same georef anchor). */
export function packageMapsApply(s: { id: string; georef: { sw_lon: number; sw_lat: number } } | null): boolean {
  if (!s) return false;
  return /official/i.test(s.id) && Math.abs(s.georef.sw_lon - 11.47) < 1e-6 && Math.abs(s.georef.sw_lat - 57.63) < 1e-6;
}

/** Metres per screen pixel at a MapLibre zoom (512-px world tiles) and latitude. */
export function metresPerPixel(zoom: number, latDeg: number): number {
  return (40075016.686 * Math.cos((latDeg * Math.PI) / 180)) / (512 * 2 ** zoom);
}
