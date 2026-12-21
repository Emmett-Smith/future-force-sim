/**
 * Planned positions of the Force Builder's units (pure; drawn by plannedLayers.ts on the map before any
 * replay). Position = named position, explicit x/y, or the centre of a sector; several units at the same
 * spot are fanned out on rings (pixel offsets) so each symbol stays visible.
 */
import type { ForceDesign, PlatformOut, ScenarioOut, XY } from "../../api/types";
import { polygonCentroid } from "../../lib/geo";

export interface PlannedUnit {
  id: string;
  name: string;
  qty: number;
  anchor: XY;
  /** pixel offset inside the ring around the anchor */
  offset: [number, number];
  platform: PlatformOut | undefined;
  where: string;
}

/** Resolves each element's planned position; elements whose position cannot be resolved are skipped. */
export function plannedUnits(design: ForceDesign, scenario: ScenarioOut, catalogById: Record<string, PlatformOut>): PlannedUnit[] {
  const named = new Map(scenario.named_positions.map((n) => [n.id, n]));
  const sectors = new Map(scenario.sectors.map((s) => [s.id, s]));
  const groups = new Map<string, { anchor: XY; where: string; ids: number[] }>();
  const out: PlannedUnit[] = [];
  design.elements.forEach((e) => {
    const p = e.position ?? {};
    let anchor: XY | null = null;
    let where = "";
    if (p.named && named.has(p.named)) {
      anchor = named.get(p.named)!.pos;
      where = named.get(p.named)!.name;
    } else if (p.xy) {
      anchor = p.xy;
      where = `x ${Math.round(p.xy[0])} m, y ${Math.round(p.xy[1])} m`;
    } else if (p.sector && sectors.has(p.sector)) {
      anchor = polygonCentroid(sectors.get(p.sector)!.polygon);
      where = `${sectors.get(p.sector)!.name} sector`;
    }
    if (!anchor) return;
    const key = `${Math.round(anchor[0])}:${Math.round(anchor[1])}`;
    const g = groups.get(key) ?? { anchor, where, ids: [] };
    g.ids.push(out.length);
    groups.set(key, g);
    out.push({ id: e.id, name: e.name || e.id, qty: e.quantity, anchor, offset: [0, 0], platform: catalogById[e.platform], where });
  });
  // fan out co-located units: first one in the centre, the rest on rings of 8 / 14 / 20 ...
  groups.forEach((g) => {
    g.ids.forEach((idx, k) => {
      if (k === 0) return;
      let ring = 1;
      let slot = k - 1;
      let cap = 8;
      while (slot >= cap) {
        slot -= cap;
        ring += 1;
        cap = 6 * ring + 2;
      }
      const ang = (slot / cap) * Math.PI * 2 - Math.PI / 2;
      const r = 22 * ring;
      out[idx].offset = [Math.cos(ang) * r, Math.sin(ang) * r];
    });
  });
  return out;
}

