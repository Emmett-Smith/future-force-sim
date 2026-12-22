import { describe, expect, it } from "vitest";
import { expandEvents, expandFrames, filterEvents, staticDataPath, type CompactEvents, type CompactFrames } from "./viewer";

describe("viewer static data mapping", () => {
  it("mirrors export_static.static_path", () => {
    expect(staticDataPath("/api/designs")).toBe("data/api/designs/index.json");
    expect(staticDataPath("/api/designs/autonomy_max/yaml")).toBe("data/api/designs/autonomy_max/yaml/index.json");
    expect(staticDataPath("/api/scenario/terrain.png")).toBe("data/api/scenario/terrain.png");
    expect(staticDataPath("/api/runs/r1/events?limit=10&offset=0")).toBe("data/api/runs/r1/events/index.json");
    expect(staticDataPath("/api/export/figures/pareto_front.svg")).toBe("data/api/export/figures/pareto_front.svg");
    expect(staticDataPath("/api/designs/a%20b")).toBe("data/api/designs/a b/index.json");
  });
});

describe("compact replay formats", () => {
  // hand-encoded like compact_frames: entity u1 static side, dynamic x; u2 appears in frame 1, u1 leaves in frame 2
  const c: CompactFrames = {
    format: "ffs-replay-v1",
    n: 3,
    t: [0, 300, 600],
    lists: {
      entities: {
        key: ["id"],
        dyn: ["x"],
        items: [
          { id: "u1", side: "blue" },
          { id: "u2", side: "red" },
        ],
        frames: [
          [[[0, 10]], []],
          [[[0, 20], [1, 5]], []],
          [[[1, 6]], [0]],
        ],
      },
    },
    changes: { phase: [[0, "A"], [2, "B"]] },
  };
  it("expands frames", () => {
    const f = expandFrames(c);
    expect(f).toEqual([
      { t: 0, entities: [{ id: "u1", side: "blue", x: 10 }], phase: "A" },
      {
        t: 300,
        entities: [
          { id: "u1", side: "blue", x: 20 },
          { id: "u2", side: "red", x: 5 },
        ],
        phase: "A",
      },
      { t: 600, entities: [{ id: "u2", side: "red", x: 6 }], phase: "B" },
    ]);
  });
  it("expands and filters events like the API", () => {
    const ce: CompactEvents = {
      format: "ffs-events-v1",
      cols: ["seq", "side", "t"],
      types: ["detect", "engage"],
      rows: [
        [0, 1, "blue", 0],
        [1, 2, "red", 5],
        [0, 3, "red", 9],
      ],
    };
    const ev = expandEvents(ce) as { type: string; side: string; seq: number }[];
    expect(ev[1]).toEqual({ type: "engage", seq: 2, side: "red", t: 5 });
    expect(filterEvents(ev, "type=detect").map((e) => e.seq)).toEqual([1, 3]);
    expect(filterEvents(ev, "side=red&limit=1&offset=1").map((e) => e.seq)).toEqual([3]);
  });
});
