import { describe, expect, it } from "vitest";
import type { DesignElement, ForceDesign, PlatformOut, ScenarioOut } from "../api/types";
import { plannedUnits } from "../components/map/plannedUnits";
import { HELP } from "../content/help";
import { designIdProblem } from "../store/designsSlice";
import { fmtWhen } from "./format";

const el = (id: string, position: DesignElement["position"], quantity = 1): DesignElement =>
  ({ id, name: id, platform: "p1", quantity, position, parent: null, relationship: "OPCON", reserve: false, autonomy: null, mission: "defend" }) as unknown as DesignElement;

const scenario = {
  named_positions: [
    { id: "BP_A", name: "Battle position A", kind: "battle_position", pos: [1000, 2000], sector: null, radius_m: 300 },
    { id: "BP_B", name: "Battle position B", kind: "battle_position", pos: [5000, 5000], sector: null, radius_m: 300 },
  ],
  sectors: [{ id: "NORTH", name: "Northern", polygon: [[0, 0], [10, 0], [10, 10], [0, 10]] }],
} as unknown as ScenarioOut;
const catalog = { p1: { id: "p1", name: "Platform 1" } as PlatformOut };
const design = (elements: DesignElement[]) => ({ id: "d", name: "d", elements, c2_nodes: [], decision_points: [] }) as unknown as ForceDesign;

describe("plannedUnits (Plan on Map)", () => {
  it("resolves named, xy and sector positions and skips unknown ones", () => {
    const u = plannedUnits(design([el("a", { named: "BP_A" }), el("b", { xy: [7, 8] }), el("c", { sector: "NORTH" }), el("x", { named: "BP_X" })]), scenario, catalog);
    expect(u.map((x) => x.id)).toEqual(["a", "b", "c"]);
    expect(u[0].anchor).toEqual([1000, 2000]);
    expect(u[0].where).toBe("Battle position A");
    expect(u[1].anchor).toEqual([7, 8]);
    expect(u[2].where).toContain("Northern");
  });

  it("property: co-located units never share a pixel offset; the first sits on the anchor", () => {
    for (const n of [1, 2, 8, 9, 23, 60]) {
      const els = Array.from({ length: n }, (_, i) => el(`e${i}`, { named: "BP_B" }));
      const u = plannedUnits(design(els), scenario, catalog);
      expect(u).toHaveLength(n);
      expect(u[0].offset).toEqual([0, 0]);
      const keys = new Set(u.map((x) => `${x.offset[0].toFixed(2)}:${x.offset[1].toFixed(2)}`));
      expect(keys.size).toBe(n);
      // rings grow outward but stay compact (<= 5 rings for 60 units)
      expect(Math.max(...u.map((x) => Math.hypot(x.offset[0], x.offset[1])))).toBeLessThanOrEqual(22 * 5 + 1e-6);
    }
  });
});

describe("design ids for Save / Save As", () => {
  it("rejects reserved, empty and unsafe ids with a plain-English reason", () => {
    expect(designIdProblem("_TEMPLATE")).toMatch(/reserved/);
    expect(designIdProblem("")).toMatch(/ID/);
    expect(designIdProblem("my design")).toMatch(/letters/);
    expect(designIdProblem("../evil")).toMatch(/letters/);
    expect(designIdProblem("my_design-2")).toBeNull();
    // no more forced user_ prefix: any safe id is accepted as-is
    expect(designIdProblem("baseline_balanced")).toBeNull();
  });
  it("has tooltip help for the new controls", () => {
    for (const k of ["run_picker", "design_save", "design_save_as"]) expect(HELP[k]?.what.length).toBeGreaterThan(20);
  });
});

describe("fmtWhen (result picker)", () => {
  it("formats server timestamps compactly and tolerates junk", () => {
    expect(fmtWhen("2026-12-20T14:31:17")).toBe("20 Dec 14:31");
    expect(fmtWhen("2026-01-05 09:07:00")).toBe("5 Jan 09:07");
    expect(fmtWhen(undefined)).toBe("unknown time");
    expect(fmtWhen("yesterday")).toBe("yesterday");
  });
});
