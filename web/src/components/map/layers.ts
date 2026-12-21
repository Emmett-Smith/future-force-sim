/** deck.gl layer builders for the operational map (all geometry in scenario metres -> lon/lat). */
import { IconLayer, LineLayer, PathLayer, PolygonLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import type { Layer } from "@deck.gl/core";
import type { EffectDict, EntityFrame, Frame, ScenarioOut, XY } from "../../api/types";
import { AFFIL, EFFECT_COLORS, hexToRgb, linkQualityColor, type RGBA } from "../../lib/colors";
import { clusterUnits, iconPixels, placeLabels, pointAlong, type Cluster, type LabelCandidate } from "../../lib/declutter";
import { dashify, polygonCentroid, type Projector } from "../../lib/geo";
import { sidcFor } from "../../lib/sidc";
import { iconFor } from "../../lib/symbols";
import type { LayerKey } from "../../store/types";

const FONT = "Menlo, Consolas, monospace";
const textCommon = {
  fontFamily: FONT,
  fontWeight: 600,
  outlineWidth: 3,
  outlineColor: [10, 13, 16, 230] as RGBA,
  fontSettings: { sdf: true },
  characterSet: "auto" as const,
  getSize: 11,
  sizeUnits: "pixels" as const,
  billboard: true,
};

export interface StaticCtx {
  scenario: ScenarioOut;
  proj: Projector;
  layers: Record<LayerKey, boolean>;
  objectiveControl: Record<string, string>;
  highlightRoutes: Set<string>;
  /** metres per screen pixel at the current zoom (dash pattern / arrow sizing in screen units) */
  mpp: number;
}

/** Arrowhead icon (points east; anchored at its tip so the tip sits on the route's end point). */
const ARROW_SVG =
  `<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">` +
  `<polygon points="4,4 30,16 4,28 10,16" fill="#fff"/></svg>`;
const ARROW_ICON = { id: "arrowhead", url: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(ARROW_SVG)}`, width: 32, height: 32, anchorX: 29, anchorY: 16, mask: true };
const CHEVRON_ICON = { ...ARROW_ICON, id: "chevron", anchorX: 16 };

interface RouteMark {
  id: string;
  name: string;
  pos: XY;
  angle: number;
  main: boolean;
  end: boolean;
}

/** Arrowheads at each avenue's end plus direction chevrons along it when it is long on screen. */
export function routeMarks(routes: { id: string; name: string; points: XY[] }[], highlight: Set<string>, mpp: number): RouteMark[] {
  const out: RouteMark[] = [];
  for (const r of routes) {
    const pts = r.points as [number, number][];
    const end = pointAlong(pts, 1);
    if (!end) continue;
    const main = highlight.has(r.id);
    out.push({ id: r.id, name: r.name, pos: pts[pts.length - 1], angle: end.angle, main, end: true });
    let len = 0;
    for (let i = 1; i < pts.length; i++) len += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
    const screenLen = len / Math.max(1e-9, mpp);
    const n = screenLen > 700 ? 3 : screenLen > 260 ? 1 : 0;
    for (let k = 1; k <= n; k++) {
      const m = pointAlong(pts, k / (n + 1));
      if (m) out.push({ id: r.id, name: r.name, pos: m.p, angle: m.angle, main, end: false });
    }
  }
  return out;
}

const ctrlColor = (side: string | undefined): RGBA =>
  side === "red" ? hexToRgb(AFFIL.red) : side === "blue" ? hexToRgb(AFFIL.blue) : [200, 200, 200, 255];

export function buildStaticLayers(c: StaticCtx): Layer[] {
  const { scenario: s, proj, layers: on } = c;
  const ll = (p: XY) => proj.toLonLat(p[0], p[1]);
  const out: Layer[] = [];

  if (on.sectors) {
    out.push(
      new PolygonLayer({
        id: "sectors",
        data: s.sectors,
        getPolygon: (d) => d.polygon.map(ll),
        filled: false,
        stroked: true,
        getLineColor: (d) => (["EA_EAST", "DEEP"].includes(d.id) ? [240, 180, 60, 90] : [200, 210, 220, 70]),
        getLineWidth: 1,
        lineWidthUnits: "pixels",
        pickable: true,
      }),
    );
  }

  if (on.roads) {
    out.push(
      new PathLayer({
        id: "roads",
        data: s.roads,
        getPath: (d) => d.points.map(ll),
        getColor: (d) => (d.road_class === "highway" ? [220, 200, 150, 160] : [190, 175, 140, 110]),
        getWidth: (d) => (d.road_class === "highway" ? 2.5 : 1.5),
        widthUnits: "pixels",
      }),
      new ScatterplotLayer({
        id: "bridges",
        data: s.bridges,
        getPosition: (d) => ll(d.pos),
        getRadius: 5,
        radiusUnits: "pixels",
        getFillColor: [230, 220, 180, 220],
        pickable: true,
      }),
    );
  }

  if (on.phaseLines) {
    out.push(
      new PathLayer({
        id: "phase-lines",
        data: s.phase_lines,
        getPath: (d) => d.points.map(ll),
        getColor: [235, 235, 235, 170],
        getWidth: 1.5,
        widthUnits: "pixels",
        pickable: true,
      }),
    );
    // vertical phase-line names only at tactical zoom (at ~300 km they pile up on the AO edge)
    if (on.labels && c.mpp < 150)
      out.push(
        new TextLayer({
          id: "phase-line-labels",
          data: s.phase_lines,
          getPosition: (d) => {
            const top = [...d.points].sort((a, b) => b[1] - a[1])[0];
            return proj.toLonLat(top[0], top[1] - 900);
          },
          getText: (d) => d.name.split(" (")[0],
          getColor: [240, 240, 240, 220],
          getAngle: 90,
          ...textCommon,
        }),
      );
  }

  if (on.routes) {
    // dash pattern fixed in screen pixels (12 px dash, 7 px gap) so avenues read the same at every zoom
    const mpp = Math.max(1, c.mpp);
    const dashed = s.routes.flatMap((r) =>
      dashify(r.points, 12 * mpp, 7 * mpp).map((seg) => ({ id: r.id, name: r.name, path: seg, main: c.highlightRoutes.has(r.id) })),
    );
    const marks = routeMarks(s.routes, c.highlightRoutes, mpp);
    const small = mpp > 600; // theater: the whole AO is a few dozen pixels
    out.push(
      new PathLayer({
        id: "routes",
        data: dashed,
        getPath: (d) => d.path.map(ll),
        getColor: (d) => (d.main ? [240, 90, 95, 230] : [231, 106, 110, 130]),
        getWidth: (d) => (d.main ? 3.5 : 2),
        widthUnits: "pixels",
        pickable: true,
        updateTriggers: { getColor: [...c.highlightRoutes], getWidth: [...c.highlightRoutes] },
      }),
      new IconLayer<RouteMark>({
        id: "route-arrows",
        data: marks,
        getPosition: (d) => ll(d.pos),
        getIcon: (d) => (d.end ? ARROW_ICON : CHEVRON_ICON),
        getAngle: (d) => d.angle,
        getSize: (d) => (small ? (d.end ? 10 : 0) : d.end ? (d.main ? 22 : 17) : d.main ? 13 : 11),
        sizeUnits: "pixels",
        billboard: true,
        getColor: (d) => (d.main ? [240, 90, 95, 245] : [231, 106, 110, d.end ? 215 : 170]),
        pickable: true,
        updateTriggers: { getSize: [small] },
      }),
    );
  }

  if (on.positions) {
    out.push(
      new ScatterplotLayer({
        id: "positions",
        data: s.named_positions,
        getPosition: (d) => ll(d.pos),
        getRadius: 3,
        radiusUnits: "pixels",
        getFillColor: (d) => (d.kind === "assembly_area" ? [231, 106, 110, 160] : [170, 185, 200, 180]),
        pickable: true,
      }),
    );
  }

  if (on.objectives) {
    out.push(
      new ScatterplotLayer({
        id: "objectives",
        data: s.objectives,
        getPosition: (d) => ll(d.pos),
        getRadius: (d) => d.radius_m,
        radiusUnits: "meters",
        filled: true,
        stroked: true,
        getFillColor: (d) => {
          const col = ctrlColor(c.objectiveControl[d.id] ?? "blue");
          return [col[0], col[1], col[2], 28];
        },
        getLineColor: (d) => ctrlColor(c.objectiveControl[d.id] ?? "blue"),
        getLineWidth: 2,
        lineWidthUnits: "pixels",
        pickable: true,
        updateTriggers: { getFillColor: [c.objectiveControl], getLineColor: [c.objectiveControl] },
      }),
    );
  }
  return out;
}

/** A map label placed by the shared declutter pass (static control-measure labels + unit labels). */
export interface MapLabel extends LabelCandidate {
  color: RGBA;
  size: number;
}

/** Objective / avenue / sector labels as declutter candidates (priority: objectives > avenues > sectors). */
export function staticLabels(s: ScenarioOut, on: Record<LayerKey, boolean>, highlight: Set<string>): MapLabel[] {
  if (!on.labels) return [];
  const out: MapLabel[] = [];
  if (on.objectives)
    for (const o of s.objectives)
      out.push({ id: `obj:${o.id}`, x: o.pos[0], y: o.pos[1], text: o.name, priority: 1e7 + Number(o.weight ?? 0), color: [240, 240, 240, 235], size: 11, r: 4, rM: o.radius_m, overIcons: true });
  if (on.routes)
    for (const r of s.routes) {
      const p = r.points[Math.min(2, r.points.length - 1)];
      if (p) out.push({ id: `route:${r.id}`, x: p[0], y: p[1], text: r.id.replace(/^AA_/, "AoA "), priority: highlight.has(r.id) ? 6e6 : 5e6, color: [240, 120, 125, 230], size: 10, r: 4 });
    }
  if (on.sectors)
    for (const x of s.sectors.filter((q) => !["EA_EAST", "DEEP"].includes(q.id))) {
      const c = polygonCentroid(x.polygon);
      out.push({ id: `sector:${x.id}`, x: c[0], y: c[1], text: x.name.toUpperCase(), priority: 1, color: [200, 210, 220, 130], size: 10, r: 0 });
    }
  return out;
}

export interface DynamicCtx {
  proj: Projector;
  layers: Record<LayerKey, boolean>;
  entities: EntityFrame[];
  frame: Frame | null;
  recentFrames: Frame[]; // engagement fade window (oldest first)
  trails: { id: string; side: string; path: [number, number][] }[];
  selectedId: string | null;
  /** current map zoom and metres per screen pixel (icon scaling, clustering, label declutter) */
  zoom: number;
  mpp: number;
  /** static labels (objectives, avenues, sectors) decluttered together with the unit labels */
  staticLabels: MapLabel[];
}

/** Above this zoom units are never aggregated. */
export const CLUSTER_MAX_ZOOM = 13;

type UnitCluster = Cluster<EntityFrame> & { rep: EntityFrame; summary: string };

function summarise(c: Cluster<EntityFrame>): UnitCluster {
  const byLabel = new Map<string, { n: number; first: EntityFrame }>();
  for (const m of c.members) {
    const l = sidcFor(m).label;
    const v = byLabel.get(l);
    if (v) v.n++;
    else byLabel.set(l, { n: 1, first: m });
  }
  const rows = [...byLabel.entries()].sort((a, b) => b[1].n - a[1].n || (a[0] < b[0] ? -1 : 1));
  return { ...c, rep: rows[0][1].first, summary: rows.map(([l, v]) => `${v.n}× ${l}`).join("<br/>") };
}

export function buildDynamicLayers(c: DynamicCtx): Layer[] {
  const { proj, layers: on, entities, frame } = c;
  const out: Layer[] = [];
  const pos = new Map<string, [number, number]>();
  const sideOf = new Map<string, string>();
  entities.forEach((e) => {
    pos.set(e.id, proj.toLonLat(e.x, e.y));
    sideOf.set(e.id, e.side);
    if (!sideOf.has(e.unit_id)) sideOf.set(e.unit_id, e.side);
    if (!pos.has(e.unit_id)) pos.set(e.unit_id, proj.toLonLat(e.x, e.y));
  });

  if (frame && on.effects) {
    const local = (frame.effects ?? []).filter((e) => e.x !== null && e.x !== undefined && (e.radius_m ?? 0) > 0);
    out.push(
      new ScatterplotLayer<EffectDict>({
        id: "effects",
        data: local,
        getPosition: (d) => proj.toLonLat(Number(d.x), Number(d.y)),
        getRadius: (d) => Number(d.radius_m),
        radiusUnits: "meters",
        stroked: true,
        getFillColor: (d) => hexToRgb(EFFECT_COLORS[d.kind] ?? "#8f99a8", Math.round(25 + 45 * Math.min(1, d.intensity ?? 0.5))),
        getLineColor: (d) => hexToRgb(EFFECT_COLORS[d.kind] ?? "#8f99a8", 170),
        getLineWidth: 1,
        lineWidthUnits: "pixels",
        pickable: true,
      }),
    );
  }

  if (frame && on.sensors) {
    out.push(
      new ScatterplotLayer({
        id: "sensors",
        data: frame.sensor_footprints ?? [],
        getPosition: (d) => proj.toLonLat(d.x, d.y),
        getRadius: (d) => d.radius_m,
        radiusUnits: "meters",
        stroked: true,
        getFillColor: hexToRgb(AFFIL.blue, 14),
        getLineColor: hexToRgb(AFFIL.blue, 70),
        getLineWidth: 1,
        lineWidthUnits: "pixels",
      }),
    );
  }

  if (frame && on.links) {
    const links = (frame.links ?? []).filter((l) => pos.has(l.a) && pos.has(l.b));
    out.push(
      new LineLayer({
        id: "links",
        data: links,
        getSourcePosition: (d) => pos.get(d.a)!,
        getTargetPosition: (d) => pos.get(d.b)!,
        getColor: (d) => hexToRgb(linkQualityColor(d.quality), 150),
        getWidth: 1.2,
        widthUnits: "pixels",
        pickable: true,
      }),
    );
  }

  if (on.trails && c.trails.length) {
    out.push(
      new PathLayer({
        id: "trails",
        data: c.trails,
        getPath: (d: { path: [number, number][] }) => d.path.map((p) => proj.toLonLat(p[0], p[1])),
        getColor: (d: { side: string }) => hexToRgb(d.side === "red" ? AFFIL.red : AFFIL.blue, 110),
        getWidth: 1.5,
        widthUnits: "pixels",
      }),
    );
  }

  if (on.engagements && c.recentFrames.length) {
    const n = c.recentFrames.length;
    const lines = c.recentFrames.flatMap((f, i) =>
      (f.engagements ?? [])
        .filter((e) => pos.has(e.shooter) && pos.has(e.target))
        .map((e) => ({ ...e, age: (n - 1 - i) / Math.max(1, n) })),
    );
    out.push(
      new LineLayer({
        id: "engagements",
        data: lines,
        getSourcePosition: (d) => pos.get(d.shooter)!,
        getTargetPosition: (d) => pos.get(d.target)!,
        getColor: (d) => {
          const base = sideOf.get(d.shooter) === "red" ? [255, 120, 110] : [120, 190, 255];
          return [base[0], base[1], base[2], Math.round(230 * (1 - d.age))] as RGBA;
        },
        getWidth: 1.8,
        widthUnits: "pixels",
      }),
    );
  }

  const labels: MapLabel[] = [...c.staticLabels];
  const obstacles: { id: string; x: number; y: number }[] = [];
  if (on.units) {
    const iconPx = iconPixels(c.mpp);
    const alive = entities.filter((e) => e.count > 0 && e.status !== "destroyed");
    const dead = entities.filter((e) => e.count <= 0 || e.status === "destroyed");
    const sel = alive.find((e) => e.id === c.selectedId) ?? null;
    const keep = new Set(sel ? [sel.id] : []);
    // aggregate same-side units whose icons would overlap at this zoom
    const { singles, clusters: raw } =
      c.zoom < CLUSTER_MAX_ZOOM ? clusterUnits(alive, iconPx * 0.85 * c.mpp, keep) : { singles: alive, clusters: [] };
    const clusters = raw.map(summarise);
    const plain = singles.filter((e) => e.id !== c.selectedId);
    if (c.zoom >= 9)
      out.push(
        new IconLayer<EntityFrame>({
          id: "units-dead",
          data: dead,
          getPosition: (d) => proj.toLonLat(d.x, d.y),
          getIcon: (d) => iconFor(d),
          getSize: iconPx * 0.7,
          sizeUnits: "pixels",
          getColor: [255, 255, 255, 70],
        }),
      );
    out.push(
      // stacked look: a second copy of the representative symbol peeks out behind each cluster
      new IconLayer<UnitCluster>({
        id: "unit-cluster-stack",
        data: clusters,
        getPosition: (d) => proj.toLonLat(d.x, d.y),
        getIcon: (d) => iconFor(d.rep),
        getSize: iconPx,
        sizeUnits: "pixels",
        getPixelOffset: [4, -4],
        getColor: [255, 255, 255, 120],
      }),
      new IconLayer<UnitCluster>({
        id: "unit-clusters",
        data: clusters,
        getPosition: (d) => proj.toLonLat(d.x, d.y),
        getIcon: (d) => iconFor(d.rep),
        getSize: iconPx,
        sizeUnits: "pixels",
        pickable: true,
      }),
      new IconLayer<EntityFrame>({
        id: "units",
        data: plain,
        getPosition: (d) => proj.toLonLat(d.x, d.y),
        getIcon: (d) => iconFor(d),
        getSize: iconPx,
        sizeUnits: "pixels",
        getColor: (d) => [255, 255, 255, d.connected === false ? 150 : 255],
        pickable: true,
      }),
      new TextLayer<UnitCluster>({
        id: "unit-cluster-badges",
        data: clusters,
        getPosition: (d) => proj.toLonLat(d.x, d.y),
        getText: (d) => String(d.members.length),
        getPixelOffset: [iconPx * 0.55, -iconPx * 0.5],
        getColor: [255, 255, 255, 255],
        background: true,
        getBackgroundColor: (d) => hexToRgb(d.side === "red" ? "#c23b40" : d.side === "blue" ? "#2d6fd0" : "#6b7280", 240),
        getBorderColor: [10, 13, 16, 255],
        getBorderWidth: 1,
        backgroundPadding: [3, 1, 3, 1],
        fontFamily: FONT,
        fontWeight: 700,
        fontSettings: { sdf: false },
        characterSet: "0123456789",
        getSize: 10,
        sizeUnits: "pixels",
        billboard: true,
      }),
    );
    if (sel)
      out.push(
        // halo + the selected unit drawn last so it is always on top
        new ScatterplotLayer<EntityFrame>({
          id: "selection",
          data: [sel],
          getPosition: (d) => proj.toLonLat(d.x, d.y),
          getRadius: iconPx * 0.95,
          radiusUnits: "pixels",
          filled: true,
          stroked: true,
          getFillColor: [255, 210, 80, 70],
          getLineColor: [255, 210, 80, 240],
          getLineWidth: 2.5,
          lineWidthUnits: "pixels",
        }),
        new IconLayer<EntityFrame>({
          id: "units-selected",
          data: [sel],
          getPosition: (d) => proj.toLonLat(d.x, d.y),
          getIcon: (d) => iconFor(d),
          getSize: iconPx * 1.3,
          sizeUnits: "pixels",
          pickable: true,
        }),
      );
    if (on.labels) {
      const shown = sel ? [...plain, sel] : plain;
      for (const e of shown)
        labels.push({
          id: e.id,
          x: e.x,
          y: e.y,
          text: e.count > 1 ? `${e.name} ×${e.count}` : e.name,
          priority: e.id === c.selectedId ? 1e9 : e.count,
          color: e.id === c.selectedId ? [255, 215, 100, 255] : e.side === "red" ? [255, 170, 170, 215] : [175, 210, 255, 215],
          size: 9,
        });
      obstacles.push(...shown, ...clusters);
    }
  }

  // one declutter pass for every label on the map: no label overlaps another label or a unit icon
  if (labels.length) {
    const placed = placeLabels(labels, obstacles, c.mpp, iconPixels(c.mpp), 9) as (MapLabel & { offset: [number, number] })[];
    out.push(
      new TextLayer<(typeof placed)[number]>({
        id: "map-labels",
        data: placed,
        getPosition: (d) => proj.toLonLat(d.x, d.y),
        getText: (d) => d.text,
        getPixelOffset: (d) => d.offset,
        getColor: (d) => d.color,
        ...textCommon,
        getSize: (d) => d.size,
      }),
    );
  }
  return out;
}

/** Tooltip HTML for picked objects. */
export function tooltipFor(layerId: string, o: Record<string, unknown>): string | null {
  const esc = (v: unknown) => String(v ?? "").replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[ch]!);
  switch (layerId) {
    case "unit-clusters": {
      const cl = o as unknown as UnitCluster;
      return `<b>${cl.members.length} ${esc(cl.side)} units</b> (aggregated at this zoom)<br/>${cl.summary}<br/><span style='color:#8abbff'>click to zoom in</span>`;
    }
    case "route-arrows":
      return `<b>${esc(o.name)}</b>${o.main ? "<br/>main effort" : ""}`;
    case "units":
    case "units-selected": {
      const e = o as unknown as EntityFrame;
      return `<b>${esc(e.name)}</b><br/>${esc(e.platform)} · ${esc(e.side)}<br/>${e.count}/${e.initial} · ${esc(e.status)}${
        e.autonomy ? `<br/>autonomy: ${esc(e.autonomy)}` : ""
      }${e.connected === false ? "<br/><span style='color:#fab219'>link lost</span>" : ""}`;
    }
    case "planned-clusters": {
      const ms = (o.members as { name: string; qty: number }[]) ?? [];
      return `<b>${ms.length} planned units</b> (aggregated at this zoom)<br/>${ms
        .slice(0, 8)
        .map((m) => `${esc(m.name)} ×${esc(m.qty)}`)
        .join("<br/>")}${ms.length > 8 ? "<br/>…" : ""}`;
    }
    case "planned-units":
      return `<b>${esc(o.name)}</b> ×${esc(o.qty)}<br/>${esc((o.platform as { name?: string } | undefined)?.name ?? "")}<br/>planned at ${esc(o.where)}<br/><span style='color:#8abbff'>from the Force Builder (before any replay)</span>`;
    case "objectives":
      return `<b>${esc(o.name)}</b><br/>${esc(o.kind)} · weight ${esc(o.weight)}<br/>${esc(o.description ?? "")}`;
    case "routes":
      return `<b>${esc(o.name)}</b>`;
    case "phase-lines":
    case "positions":
    case "sectors":
    case "bridges":
      return `<b>${esc(o.name)}</b>${o.kind ? `<br/>${esc(o.kind)}` : ""}`;
    case "effects":
      return `<b>${esc(o.kind)}</b><br/>owner ${esc(o.owner)} → affects ${esc(o.affects)}<br/>intensity ${Number(o.intensity ?? 0).toFixed(2)} · r ${Math.round(Number(o.radius_m ?? 0))} m`;
    case "links":
      return `link ${esc(o.a)} ↔ ${esc(o.b)}<br/>quality ${Number(o.quality ?? 0).toFixed(2)}`;
    case "cop-tracks": {
      const tr = o as unknown as { entity: EntityFrame; quality: number; sigmaM: number; ageS: number; sensor: string };
      return `<b>TRACK ${esc(tr.entity.name)}</b><br/>quality ${tr.quality.toFixed(2)} · σ≈${Math.round(tr.sigmaM)} m<br/>by ${esc(
        tr.sensor,
      )} · ${Math.round(tr.ageS / 60)} min since detection${tr.quality < 0.4 ? "<br/><span style='color:#fbb360'>identity unconfirmed</span>" : ""}`;
    }
    case "nais":
      return `<b>${esc(o.label)}</b> — ${esc(o.name)}<br/>r ${Math.round(Number(o.radius ?? 0))} m`;
    case "kill-boxes":
      return `<b>${esc(o.id)}</b><br/>10 km kill box in ${esc(o.sector)}`;
    case "weapon-rings":
      return `<b>${esc(o.name)}</b><br/>${o.kind === "weapon" ? "max weapon range" : "max sensor range"} ${(Number(o.r ?? 0) / 1000).toFixed(1)} km`;
    case "ne-airfields": {
      const p = (o.properties ?? {}) as Record<string, unknown>;
      return `<b>${esc(p.name)}</b> ${p.iata_code ? `(${esc(p.iata_code)})` : ""}<br/>${esc(p.type)} airfield · Natural Earth`;
    }
    default:
      return null;
  }
}
