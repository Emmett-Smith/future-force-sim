/**
 * "Plan on Map" layer: before any replay is streamed, draw the Force Builder's units where the
 * design places them (named position, explicit x/y, or the centre of a sector), so a new user sees
 * their plan on the map immediately. Several units at the same spot are fanned out in a small ring.
 */
import { IconLayer, TextLayer } from "@deck.gl/layers";
import type { Layer } from "@deck.gl/core";
import type { Projector } from "../../lib/geo";
import { iconFor } from "../../lib/symbols";
import type { PlannedUnit } from "./plannedUnits";

export function buildPlannedLayers(proj: Projector, units: PlannedUnit[], showLabels: boolean): Layer[] {
  if (!units.length) return [];
  const withPlatform = units.filter((u) => u.platform);
  const layers: Layer[] = [
    new IconLayer<PlannedUnit>({
      id: "planned-units",
      data: withPlatform,
      getPosition: (d) => proj.toLonLat(d.anchor[0], d.anchor[1]),
      getIcon: (d) => iconFor({ ...d.platform!, side: "blue" }),
      getPixelOffset: (d) => d.offset,
      getSize: 20,
      sizeUnits: "pixels",
      getColor: [255, 255, 255, 235],
      pickable: true,
    }),
  ];
  if (showLabels)
    layers.push(
      new TextLayer<PlannedUnit>({
        id: "planned-qty",
        data: withPlatform.filter((u) => u.qty > 1),
        getPosition: (d) => proj.toLonLat(d.anchor[0], d.anchor[1]),
        getPixelOffset: (d) => [d.offset[0] + 11, d.offset[1] + 9],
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
