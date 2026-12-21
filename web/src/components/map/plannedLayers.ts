/**
 * "Plan on Map" layer: before any replay is streamed, draw the Force Builder's units where the
 * design places them (named position, explicit x/y, or the centre of a sector), so a new user sees
 * their plan on the map immediately. Several units at the same spot are fanned out in a small ring;
 * when zoomed out so far that neighbouring rings would overlap, those spots are aggregated into one
 * symbol with a count badge (same declutter rule as the replay units).
 */
import { IconLayer, TextLayer } from "@deck.gl/layers";
import type { Layer } from "@deck.gl/core";
import { clusterUnits } from "../../lib/declutter";
import type { Projector } from "../../lib/geo";
import { iconFor } from "../../lib/symbols";
import type { PlannedUnit } from "./plannedUnits";

interface PlannedCluster {
  id: string;
  x: number;
  y: number;
  members: PlannedUnit[];
}

export function buildPlannedLayers(proj: Projector, units: PlannedUnit[], showLabels: boolean, iconPx = 20, mpp = 0): Layer[] {
  if (!units.length) return [];
  // fan-out offsets were laid out for 20 px icons; scale them with the zoom-dependent icon size
  const k = iconPx / 20;
  const all = units.filter((u) => u.platform);
  // aggregate spots whose fans (~2.5 icons across) would overlap at this zoom
  const spots = new Map<string, { id: string; side: string; x: number; y: number; members: PlannedUnit[] }>();
  for (const u of all) {
    const key = `${u.anchor[0]}|${u.anchor[1]}`;
    const sp = spots.get(key) ?? { id: key, side: "blue", x: u.anchor[0], y: u.anchor[1], members: [] };
    sp.members.push(u);
    spots.set(key, sp);
  }
  const { singles, clusters: raw } = mpp > 0 ? clusterUnits([...spots.values()], iconPx * 2.5 * mpp) : { singles: [...spots.values()], clusters: [] };
  const withPlatform = singles.flatMap((s) => s.members);
  const clusters: PlannedCluster[] = raw.map((c) => ({ id: c.id, x: c.x, y: c.y, members: c.members.flatMap((m) => m.members) }));
  const layers: Layer[] = [
    new IconLayer<PlannedCluster>({
      id: "planned-clusters",
      data: clusters,
      getPosition: (d) => proj.toLonLat(d.x, d.y),
      getIcon: (d) => iconFor({ ...d.members[0].platform!, side: "blue" }),
      getSize: iconPx,
      sizeUnits: "pixels",
      pickable: true,
    }),
    new TextLayer<PlannedCluster>({
      id: "planned-cluster-badges",
      data: clusters,
      getPosition: (d) => proj.toLonLat(d.x, d.y),
      getText: (d) => String(d.members.length),
      getPixelOffset: [iconPx * 0.55, -iconPx * 0.5],
      getColor: [255, 255, 255, 255],
      background: true,
      getBackgroundColor: [45, 111, 208, 240],
      getBorderColor: [10, 13, 16, 255],
      getBorderWidth: 1,
      backgroundPadding: [3, 1, 3, 1],
      fontFamily: "Menlo, Consolas, monospace",
      fontWeight: 700,
      characterSet: "0123456789",
      getSize: 10,
      sizeUnits: "pixels",
    }),
    new IconLayer<PlannedUnit>({
      id: "planned-units",
      data: withPlatform,
      getPosition: (d) => proj.toLonLat(d.anchor[0], d.anchor[1]),
      getIcon: (d) => iconFor({ ...d.platform!, side: "blue" }),
      getPixelOffset: (d) => [d.offset[0] * k, d.offset[1] * k],
      getSize: iconPx,
      sizeUnits: "pixels",
      getColor: [255, 255, 255, 235],
      pickable: true,
      updateTriggers: { getPixelOffset: [k] },
    }),
  ];
  if (showLabels)
    layers.push(
      new TextLayer<PlannedUnit>({
        id: "planned-qty",
        data: withPlatform.filter((u) => u.qty > 1),
        getPosition: (d) => proj.toLonLat(d.anchor[0], d.anchor[1]),
        getPixelOffset: (d) => [d.offset[0] * k + iconPx * 0.55, d.offset[1] * k + iconPx * 0.45],
        getText: (d) => `×${d.qty}`,
        getSize: 9,
        sizeUnits: "pixels",
        getColor: [200, 225, 255, 255],
        fontFamily: "Menlo, Consolas, monospace",
        fontWeight: 700,
        outlineWidth: 3,
        outlineColor: [10, 13, 16, 230],
        fontSettings: { sdf: true },
        characterSet: "auto",
        getTextAnchor: "start",
        getAlignmentBaseline: "center",
      }),
    );
  return layers;
}
