/**
 * Multi-scale map layers (deck.gl) added on top of the operational layers in layers.ts:
 *  - scale bands from the map zoom (tactical / operational / theater) and per-band layer visibility;
 *  - Natural Earth reference places + airfields (operational/theater context);
 *  - range rings from Camp Oland (great-circle circles), AD / sensor range rings from the catalog;
 *  - kill boxes (engagement-area sectors gridded into 10 km boxes) and NAIs / TAIs (named positions);
 *  - theater-scale AO marker with per-side unit counts;
 *  - the side-profile line; perceived-picture (COP) tracks with uncertainty rings.
 */
import type { Layer } from "@deck.gl/core";
import { IconLayer, PathLayer, PolygonLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import type { EntityFrame, EventRecord, Frame, PlatformOut, ScenarioOut, XY } from "../../api/types";
import { AFFIL, hexToRgb, type RGBA } from "../../lib/colors";
import { pointInPolygon, polygonCentroid, type Projector } from "../../lib/geo";
import { iconFor } from "../../lib/symbols";
import type { LayerKey } from "../../store/types";
import type { CopMode, MapExtent, ViewLayerKey } from "../../store/viewsStore";

export type Band = MapExtent;

/** Zoom thresholds: >= 8 tactical (tens of km), 5.6-8 operational (~300 km), < 5.6 theater. */
export function bandOf(zoom: number): Band {
  return zoom >= 8 ? "tactical" : zoom >= 5.6 ? "operational" : "theater";
}

/** Which of the base layers stay visible in each scale band (zoom-dependent visibility). */
const BAND_HIDE: Record<Band, LayerKey[]> = {
  tactical: [],
  operational: ["trails", "sensors", "links", "positions", "roads"],
  // Red avenues stay on at theater scale (small arrowheads show the attack direction on the AO marker)
  theater: ["trails", "sensors", "links", "positions", "roads", "engagements", "sectors", "labels", "units", "phaseLines", "objectives"],
};

export function layersForBand(layers: Record<LayerKey, boolean>, band: Band): Record<LayerKey, boolean> {
  const out = { ...layers };
  for (const k of BAND_HIDE[band]) out[k] = false;
  return out;
}

const FONT = "Menlo, Consolas, monospace";
const text = {
  fontFamily: FONT,
  fontWeight: 600,
  outlineWidth: 3,
  outlineColor: [10, 13, 16, 230] as RGBA,
  fontSettings: { sdf: true },
  characterSet: "auto" as const,
  sizeUnits: "pixels" as const,
  billboard: true,
};

// ---- geodesy (spherical) -------------------------------------------------------------
const R = 6371008.8;
export function destination(lon: number, lat: number, bearingDeg: number, distM: number): [number, number] {
  const d = distM / R;
  const b = (bearingDeg * Math.PI) / 180;
  const p1 = (lat * Math.PI) / 180;
  const l1 = (lon * Math.PI) / 180;
  const p2 = Math.asin(Math.sin(p1) * Math.cos(d) + Math.cos(p1) * Math.sin(d) * Math.cos(b));
  const l2 = l1 + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(p1), Math.cos(d) - Math.sin(p1) * Math.sin(p2));
  return [(l2 * 180) / Math.PI, (p2 * 180) / Math.PI];
}

export function circleLonLat(lon: number, lat: number, radiusM: number, n = 128): [number, number][] {
  const pts: [number, number][] = [];
  for (let i = 0; i <= n; i++) pts.push(destination(lon, lat, (360 * i) / n, radiusM));
  return pts;
}

/** Bounding box [[w,s],[e,n]] of a square of side `sizeM` centred on lon/lat. */
export function boxAround(lon: number, lat: number, sizeM: number): [[number, number], [number, number]] {
  const h = sizeM / 2;
  const n = destination(lon, lat, 0, h)[1];
  const s = destination(lon, lat, 180, h)[1];
  const e = destination(lon, lat, 90, h)[0];
  const w = destination(lon, lat, 270, h)[0];
  return [
    [w, s],
    [e, n],
  ];
}

/** Reference point for the AO: Camp objective if present, else the scenario centre. */
export function campXY(s: ScenarioOut): XY {
  const camp = s.objectives.find((o) => /camp/i.test(o.id) || /camp/i.test(o.name));
  if (camp) return camp.pos;
  return [s.extent.width_m / 2, s.extent.height_m / 2];
}

// ---- basemap features ------------------------------------------------------------------
export interface BasemapFeature {
  type: "Feature";
  properties: { layer: string; name?: string; type?: string; iata_code?: string; pop_max?: number; scalerank?: number };
  geometry: { type: string; coordinates: unknown };
}
export interface BasemapFC {
  type: "FeatureCollection";
  features: BasemapFeature[];
}

const RINGS_KM: Record<Band, number[]> = {
  tactical: [10, 25, 50],
  operational: [25, 50, 100, 150],
  theater: [100, 250, 500, 750, 1000],
};

const KILLBOX_M = 10000;

export interface ViewCtx {
  scenario: ScenarioOut;
  proj: Projector;
  band: Band;
  on: Record<ViewLayerKey, boolean>;
  entities: EntityFrame[];
  catalogById: Record<string, PlatformOut>;
  selectedId: string | null;
  basemap: { region: BasemapFC | null; theater: BasemapFC | null };
}

function maxRange(list: Record<string, unknown>[] | undefined): number {
  let m = 0;
  for (const w of list ?? []) m = Math.max(m, Number(w.range_m ?? 0) || 0);
  return m;
}

function isKillBoxSector(id: string, name: string): boolean {
  return /^EA|^DEEP|^KB/i.test(id) || /engagement area|deep area|kill box/i.test(name);
}

export function killBoxes(s: ScenarioOut): { id: string; poly: XY[]; sector: string }[] {
  const out: { id: string; poly: XY[]; sector: string }[] = [];
  const cols = Math.ceil(s.extent.width_m / KILLBOX_M);
  const rows = Math.ceil(s.extent.height_m / KILLBOX_M);
  const secs = s.sectors.filter((x) => isKillBoxSector(x.id, x.name));
  for (let c = 0; c < cols; c++) {
    for (let r = 0; r < rows; r++) {
      const cx = (c + 0.5) * KILLBOX_M;
      const cy = (r + 0.5) * KILLBOX_M;
      const sec = secs.find((x) => pointInPolygon(cx, cy, x.polygon));
      if (!sec) continue;
      const x0 = c * KILLBOX_M;
      const y0 = r * KILLBOX_M;
      out.push({
        id: `KB ${String.fromCharCode(65 + c)}${rows - r}`,
        sector: sec.id,
        poly: [
          [x0, y0],
          [x0 + KILLBOX_M, y0],
          [x0 + KILLBOX_M, y0 + KILLBOX_M],
          [x0, y0 + KILLBOX_M],
        ],
      });
    }
  }
  return out;
}

const NAI_KINDS = new Set(["observation_post", "assembly_area", "launch_site", "berth", "relay"]);
const TAI_KINDS = new Set(["obstacle_site", "firing_point"]);

export function namedAreas(s: ScenarioOut): { id: string; label: string; pos: XY; radius: number; kind: "NAI" | "TAI"; name: string }[] {
  let n = 0;
  let t = 0;
  const out: { id: string; label: string; pos: XY; radius: number; kind: "NAI" | "TAI"; name: string }[] = [];
  for (const p of s.named_positions) {
    const k = String(p.kind ?? "");
    if (TAI_KINDS.has(k)) out.push({ id: p.id, label: `TAI ${++t}`, pos: p.pos, radius: Math.max(1200, Number(p.radius_m ?? 0)), kind: "TAI", name: p.name });
    else if (NAI_KINDS.has(k) || /^AA_RED/.test(p.id))
      out.push({ id: p.id, label: `NAI ${++n}`, pos: p.pos, radius: Math.max(1500, Number(p.radius_m ?? 0)), kind: "NAI", name: p.name });
  }
  return out;
}

export function buildViewLayers(c: ViewCtx): Layer[] {
  const { scenario: s, proj, band, on } = c;
  const ll = (p: XY) => proj.toLonLat(p[0], p[1]);
  const out: Layer[] = [];
  const camp = campXY(s);
  const [clon, clat] = ll(camp);

  // reference places / airfields from Natural Earth
  const fc = band === "theater" ? c.basemap.theater : c.basemap.region;
  if (fc && band !== "tactical") {
    if (on.places) {
      const places = fc.features.filter(
        (f) => f.properties.layer === "place" && (band === "theater" ? (f.properties.scalerank ?? 9) <= 3 : true),
      );
      out.push(
        new ScatterplotLayer<BasemapFeature>({
          id: "ne-places",
          data: places,
          getPosition: (f) => f.geometry.coordinates as [number, number],
          getRadius: 2.5,
          radiusUnits: "pixels",
          getFillColor: [200, 205, 210, 160],
        }),
        new TextLayer<BasemapFeature>({
          id: "ne-place-labels",
          data: places,
          getPosition: (f) => f.geometry.coordinates as [number, number],
          getText: (f) => f.properties.name ?? "",
          getSize: 10,
          getColor: [170, 180, 190, 170],
          getPixelOffset: [0, -9],
          ...text,
          fontWeight: 400,
        }),
      );
    }
    if (on.airfields) {
      const af = fc.features.filter((f) => f.properties.layer === "airport");
      out.push(
        new ScatterplotLayer<BasemapFeature>({
          id: "ne-airfields",
          data: af,
          getPosition: (f) => f.geometry.coordinates as [number, number],
          getRadius: 4,
          radiusUnits: "pixels",
          stroked: true,
          filled: true,
          getFillColor: [16, 20, 25, 220],
          getLineColor: (f) => (/military/.test(f.properties.type ?? "") ? [250, 178, 25, 230] : [120, 200, 230, 220]),
          getLineWidth: 1.5,
          lineWidthUnits: "pixels",
          pickable: true,
        }),
        new TextLayer<BasemapFeature>({
          id: "ne-airfield-labels",
          data: af,
          getPosition: (f) => f.geometry.coordinates as [number, number],
          getText: (f) => (f.properties.iata_code ? `✈ ${f.properties.iata_code}` : "✈"),
          getSize: 9,
          getColor: [150, 210, 235, 200],
          getPixelOffset: [0, 11],
          ...text,
        }),
      );
    }
  }

  if (on.rangeRings) {
    const rings = RINGS_KM[band].map((km) => ({ km, path: circleLonLat(clon, clat, km * 1000, band === "theater" ? 180 : 128) }));
    out.push(
      new PathLayer<(typeof rings)[number]>({
        id: "range-rings",
        data: rings,
        getPath: (d) => d.path,
        getColor: [250, 220, 140, 110],
        getWidth: 1,
        widthUnits: "pixels",
      }),
      new TextLayer<(typeof rings)[number]>({
        id: "range-ring-labels",
        data: rings,
        getPosition: (d) => destination(clon, clat, 45, d.km * 1000),
        getText: (d) => `${d.km} km`,
        getSize: 10,
        getColor: [250, 220, 140, 200],
        ...text,
      }),
    );
  }

  if (on.weaponRings && band !== "theater") {
    const rings: { id: string; side: string; r: number; kind: "weapon" | "sensor"; pos: [number, number]; name: string }[] = [];
    for (const e of c.entities) {
      if (e.count <= 0 || e.status === "destroyed") continue;
      const p = c.catalogById[e.platform];
      if (!p) continue;
      const isAd = e.category === "air_defense" || e.category === "c_uas";
      const sel = e.id === c.selectedId;
      if (!isAd && !sel) continue;
      const w = maxRange(p.weapons);
      const sr = maxRange(p.sensors);
      const pos = proj.toLonLat(e.x, e.y);
      if (w > 0) rings.push({ id: e.id, side: e.side, r: w, kind: "weapon", pos, name: e.name });
      if (sr > 0 && (sel || isAd)) rings.push({ id: e.id + ":s", side: e.side, r: sr, kind: "sensor", pos, name: e.name });
    }
    out.push(
      new ScatterplotLayer<(typeof rings)[number]>({
        id: "weapon-rings",
        data: rings,
        getPosition: (d) => d.pos,
        getRadius: (d) => d.r,
        radiusUnits: "meters",
        filled: true,
        stroked: true,
        getFillColor: (d) => (d.kind === "weapon" ? hexToRgb(AFFIL[d.side] ?? "#aaa", 14) : [0, 0, 0, 0]),
        getLineColor: (d) => hexToRgb(AFFIL[d.side] ?? "#aaa", d.kind === "weapon" ? 170 : 90),
        getLineWidth: (d) => (d.kind === "weapon" ? 1.5 : 1),
        lineWidthUnits: "pixels",
        pickable: true,
      }),
    );
  }

  if (on.killBoxes && band !== "theater") {
    const kb = killBoxes(s);
    out.push(
      new PolygonLayer<(typeof kb)[number]>({
        id: "kill-boxes",
        data: kb,
        getPolygon: (d) => d.poly.map(ll),
        filled: true,
        stroked: true,
        getFillColor: [230, 90, 60, 18],
        getLineColor: [240, 120, 80, 150],
        getLineWidth: 1,
        lineWidthUnits: "pixels",
        pickable: true,
      }),
    );
    if (band === "tactical")
      out.push(
        new TextLayer<(typeof kb)[number]>({
          id: "kill-box-labels",
          data: kb,
          getPosition: (d) => ll([d.poly[3][0] + 900, d.poly[3][1] - 700]),
          getText: (d) => d.id,
          getSize: 9,
          getColor: [240, 140, 100, 190],
          getTextAnchor: "start",
          ...text,
        }),
      );
  }

  if (on.nais && band === "tactical") {
    const na = namedAreas(s);
    out.push(
      new ScatterplotLayer<(typeof na)[number]>({
        id: "nais",
        data: na,
        getPosition: (d) => ll(d.pos),
        getRadius: (d) => d.radius,
        radiusUnits: "meters",
        filled: true,
        stroked: true,
        getFillColor: (d) => (d.kind === "TAI" ? [240, 120, 80, 22] : [250, 210, 90, 18]),
        getLineColor: (d) => (d.kind === "TAI" ? [240, 120, 80, 200] : [250, 210, 90, 190]),
        getLineWidth: 1.2,
        lineWidthUnits: "pixels",
        pickable: true,
      }),
      new TextLayer<(typeof na)[number]>({
        id: "nai-labels",
        data: na,
        getPosition: (d) => ll([d.pos[0], d.pos[1] + d.radius]),
        getText: (d) => d.label,
        getSize: 9,
        getColor: (d) => (d.kind === "TAI" ? [250, 150, 110, 220] : [250, 215, 110, 220]),
        getPixelOffset: [0, -6],
        ...text,
      }),
    );
  }

  // theater: aggregate the whole AO into one marker with per-side live unit counts
  if (band === "theater") {
    const [[w, so], [e, n]] = s.bounds_lonlat;
    const blue = c.entities.filter((x) => x.side === "blue" && x.count > 0).length;
    const red = c.entities.filter((x) => x.side === "red" && x.count > 0).length;
    out.push(
      new PolygonLayer({
        id: "ao-box",
        data: [{ poly: [[w, so], [e, so], [e, n], [w, n]] }],
        getPolygon: (d: { poly: [number, number][] }) => d.poly,
        filled: true,
        getFillColor: [250, 210, 90, 40],
        stroked: true,
        getLineColor: [250, 210, 90, 230],
        getLineWidth: 2,
        lineWidthUnits: "pixels",
      }),
      new TextLayer({
        id: "ao-label",
        // NW corner (range-ring labels sit to the NE of the camp)
        data: [{ pos: [w, n] as [number, number] }],
        getPosition: (d: { pos: [number, number] }) => d.pos,
        getText: () => `AO ${s.name.split(" ")[0].toUpperCase()}${blue || red ? `  B${blue} R${red}` : ""}`,
        getSize: 11,
        getColor: [250, 215, 110, 240],
        getTextAnchor: "end",
        getPixelOffset: [-6, -6],
        ...text,
      }),
    );
  }
  return out;
}

// ---- side-profile line ---------------------------------------------------------------
export function buildProfileLayers(proj: Projector, a: XY | null, b: XY | null, hover: XY | null): Layer[] {
  if (!a) return [];
  const pts = [a, b ?? a].map((p) => proj.toLonLat(p[0], p[1]));
  const ends = [
    { p: pts[0], t: "A" },
    ...(b ? [{ p: pts[1], t: "B" }] : []),
  ];
  return [
    new PathLayer({
      id: "profile-line",
      data: b ? [{ path: pts }] : [],
      getPath: (d: { path: [number, number][] }) => d.path,
      getColor: [255, 220, 80, 230],
      getWidth: 2.5,
      widthUnits: "pixels",
    }),
    new ScatterplotLayer({
      id: "profile-ends",
      data: ends,
      getPosition: (d: { p: [number, number] }) => d.p,
      getRadius: 5,
      radiusUnits: "pixels",
      getFillColor: [255, 220, 80, 255],
      getLineColor: [10, 13, 16, 255],
      stroked: true,
      lineWidthUnits: "pixels",
      getLineWidth: 1.5,
    }),
    new TextLayer({
      id: "profile-end-labels",
      data: ends,
      getPosition: (d: { p: [number, number] }) => d.p,
      getText: (d: { t: string }) => d.t,
      getSize: 12,
      getColor: [255, 225, 110, 255],
      getPixelOffset: [10, -8],
      ...text,
      fontWeight: 700,
    }),
    new ScatterplotLayer({
      id: "profile-hover",
      data: hover ? [{ p: proj.toLonLat(hover[0], hover[1]) }] : [],
      getPosition: (d: { p: [number, number] }) => d.p,
      getRadius: 6,
      radiusUnits: "pixels",
      filled: false,
      stroked: true,
      getLineColor: [255, 255, 255, 255],
      getLineWidth: 2,
      lineWidthUnits: "pixels",
    }),
  ];
}

// ---- perceived pictures (COP) --------------------------------------------------------
export interface PerceivedTrack {
  entity: EntityFrame;
  quality: number;
  /** 1-sigma location uncertainty, metres (NOTIONAL display mapping from quality) */
  sigmaM: number;
  ageS: number;
  sensor: string;
}

/** NOTIONAL display mapping: sigma = 50 m + (1 - quality) * 950 m (quality 1 -> 50 m, 0 -> 1 km). */
export function sigmaFromQuality(q: number): number {
  return 50 + (1 - Math.max(0, Math.min(1, q))) * 950;
}

/**
 * The picture one side holds: its own forces (truth) plus enemy entities it currently tracks
 * (`frame.tracks[side]`), with track quality / sensor from the latest DETECTED event for that
 * (side, target) at or before the frame time.
 */
export function perceivedPicture(
  side: "blue" | "red",
  entities: EntityFrame[],
  frame: Frame | null,
  detections: Map<string, EventRecord[]>,
): { own: EntityFrame[]; tracks: PerceivedTrack[]; hiddenEnemy: number } {
  const own = entities.filter((e) => e.side === side);
  const tracked = new Set(frame?.tracks?.[side] ?? []);
  const t = frame?.t ?? 0;
  const tracks: PerceivedTrack[] = [];
  let hidden = 0;
  for (const e of entities) {
    if (e.side === side || e.side === "neutral") continue;
    if (!tracked.has(e.id)) {
      if (e.count > 0) hidden++;
      continue;
    }
    const evs = detections.get(`${side}|${e.id}`) ?? [];
    let last: EventRecord | undefined;
    for (const ev of evs) {
      if (ev.t <= t) last = ev;
      else break;
    }
    const q = Number(last?.data?.quality ?? 0.5);
    tracks.push({ entity: e, quality: q, sigmaM: sigmaFromQuality(q), ageS: last ? t - last.t : 0, sensor: String(last?.data?.sensor ?? "network") });
  }
  return { own, tracks, hiddenEnemy: hidden };
}

export function detectionsIndex(events: EventRecord[]): Map<string, EventRecord[]> {
  const m = new Map<string, EventRecord[]>();
  for (const ev of events) {
    if (ev.type !== "Detected" || !ev.side || !ev.target) continue;
    const k = `${ev.side}|${ev.target}`;
    let a = m.get(k);
    if (!a) m.set(k, (a = []));
    a.push(ev);
  }
  for (const a of m.values()) a.sort((x, y) => x.t - y.t);
  return m;
}

export function buildCopLayers(proj: Projector, mode: CopMode, tracks: PerceivedTrack[], band: Band): Layer[] {
  if (mode === "truth" || band === "theater") return [];
  return [
    new ScatterplotLayer<PerceivedTrack>({
      id: "cop-uncertainty",
      data: tracks,
      getPosition: (d) => proj.toLonLat(d.entity.x, d.entity.y),
      getRadius: (d) => d.sigmaM * 2,
      radiusUnits: "meters",
      filled: true,
      stroked: true,
      getFillColor: (d) => (d.quality < 0.4 ? [250, 210, 90, 25] : [231, 106, 110, 22]),
      getLineColor: (d) => (d.quality < 0.4 ? [250, 210, 90, 160] : [231, 106, 110, 150]),
      getLineWidth: 1,
      lineWidthUnits: "pixels",
    }),
    new IconLayer<PerceivedTrack>({
      id: "cop-tracks",
      data: tracks,
      getPosition: (d) => proj.toLonLat(d.entity.x, d.entity.y),
      // low-confidence tracks are drawn with an UNKNOWN (yellow) frame: identity not established
      getIcon: (d) => iconFor(d.quality < 0.4 ? { ...d.entity, side: "unknown" } : d.entity),
      getSize: 18,
      sizeUnits: "pixels",
      getColor: (d) => [255, 255, 255, Math.round(140 + 115 * d.quality)],
      pickable: true,
    }),
  ];
}

export function polygonCenterLonLat(poly: XY[], proj: Projector): [number, number] {
  const c = polygonCentroid(poly);
  return proj.toLonLat(c[0], c[1]);
}
