/** deck.gl layer builders for the operational map (all geometry in scenario metres -> lon/lat). */
import { IconLayer, LineLayer, PathLayer, PolygonLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import type { Layer } from "@deck.gl/core";
import type { EffectDict, EntityFrame, Frame, ScenarioOut, XY } from "../../api/types";
import { AFFIL, EFFECT_COLORS, hexToRgb, linkQualityColor, type RGBA } from "../../lib/colors";
import { dashify, polygonCentroid, type Projector } from "../../lib/geo";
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
}

const ctrlColor = (side: string | undefined): RGBA =>
  side === "red" ? hexToRgb(AFFIL.red) : side === "blue" ? hexToRgb(AFFIL.blue) : [200, 200, 200, 255];

export function buildStaticLayers(c: StaticCtx): Layer[] {
  const { scenario: s, proj, layers: on } = c;
  const ll = (p: XY) => proj.toLonLat(p[0], p[1]);
  const out: Layer[] = [];

  if (on.sectors) {
    const sectors = s.sectors.filter((x) => !["EA_EAST", "DEEP"].includes(x.id));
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
    if (on.labels)
      out.push(
        new TextLayer({
          id: "sector-labels",
          data: sectors,
          getPosition: (d) => ll(polygonCentroid(d.polygon)),
          getText: (d) => d.name.toUpperCase(),
          getColor: [200, 210, 220, 110],
          ...textCommon,
          getSize: 10,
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
    if (on.labels)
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
    const dashed = s.routes.flatMap((r) =>
      dashify(r.points, 700, 450).map((seg) => ({ id: r.id, name: r.name, path: seg, main: c.highlightRoutes.has(r.id) })),
    );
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
    );
    if (on.labels)
      out.push(
        new TextLayer({
          id: "route-labels",
          data: s.routes,
          getPosition: (d) => ll(d.points[Math.min(2, d.points.length - 1)]),
          getText: (d) => d.id.replace(/^AA_/, "AoA "),
          getColor: [231, 106, 110, 220],
          ...textCommon,
          getSize: 10,
          getPixelOffset: [0, -10],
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
    if (on.labels)
      out.push(
        new TextLayer({
          id: "objective-labels",
          data: s.objectives,
          getPosition: (d) => ll([d.pos[0], d.pos[1] - d.radius_m]),
          getText: (d) => d.name,
          getColor: [240, 240, 240, 230],
          getPixelOffset: [0, 10],
          ...textCommon,
        }),
      );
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

  if (on.units) {
    const alive = entities.filter((e) => e.count > 0 && e.status !== "destroyed");
    const dead = entities.filter((e) => e.count <= 0 || e.status === "destroyed");
    out.push(
      new IconLayer<EntityFrame>({
        id: "units-dead",
        data: dead,
        getPosition: (d) => proj.toLonLat(d.x, d.y),
        getIcon: (d) => iconFor(d),
        getSize: 14,
        sizeUnits: "pixels",
        getColor: [255, 255, 255, 70],
      }),
      new IconLayer<EntityFrame>({
        id: "units",
        data: alive,
        getPosition: (d) => proj.toLonLat(d.x, d.y),
        getIcon: (d) => iconFor(d),
        getSize: (d) => (d.id === c.selectedId ? 28 : 20),
        sizeUnits: "pixels",
        getColor: (d) => [255, 255, 255, d.connected === false ? 150 : 255],
        pickable: true,
        updateTriggers: { getSize: [c.selectedId] },
      }),
    );
    const sel = entities.find((e) => e.id === c.selectedId);
    if (sel)
      out.push(
        new ScatterplotLayer({
          id: "selection",
          data: [sel],
          getPosition: (d) => proj.toLonLat(d.x, d.y),
          getRadius: 22,
          radiusUnits: "pixels",
          filled: false,
          stroked: true,
          getLineColor: [255, 210, 80, 230],
          getLineWidth: 2,
          lineWidthUnits: "pixels",
        }),
      );
    if (on.labels)
      out.push(
        new TextLayer<EntityFrame>({
          id: "unit-labels",
          data: alive.length <= 40 ? alive : [],
          getPosition: (d) => proj.toLonLat(d.x, d.y),
          getText: (d) => (d.count > 1 ? `${d.name} ×${d.count}` : d.name),
          getColor: (d) => (d.side === "red" ? [255, 170, 170, 200] : [175, 210, 255, 200]),
          getPixelOffset: [0, 20],
          ...textCommon,
          getSize: 9,
        }),
      );
  }
  return out;
}

/** Tooltip HTML for picked objects. */
export function tooltipFor(layerId: string, o: Record<string, unknown>): string | null {
  const esc = (v: unknown) => String(v ?? "").replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[ch]!);
  switch (layerId) {
    case "units": {
      const e = o as unknown as EntityFrame;
      return `<b>${esc(e.name)}</b><br/>${esc(e.platform)} · ${esc(e.side)}<br/>${e.count}/${e.initial} · ${esc(e.status)}${
        e.autonomy ? `<br/>autonomy: ${esc(e.autonomy)}` : ""
      }${e.connected === false ? "<br/><span style='color:#fab219'>link lost</span>" : ""}`;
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
