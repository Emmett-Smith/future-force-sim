import { describe, expect, it } from "vitest";
import type { EventRecord } from "../api/types";
import { describeEvent, eventsByEntity, lastBefore, whyNow } from "./narrate";
import { buildStory } from "./story";

const ev = (seq: number, t: number, type: string, side: string | null, actor: string | null, target: string | null, data: Record<string, unknown> = {}): EventRecord => ({ seq, t, type, side, actor, target, data });
const nameOf = (id: string | null | undefined) => (id ? id.replace(/-\d+$/, "") : "unknown");

const EVENTS: EventRecord[] = [
  ev(1, 0, "Engaged", "blue", "LM-01", "R_TK-01", { shots: 1, weapon: "lm_large", range_m: 8000, kills: 1 }),
  ev(2, 0, "Destroyed", "red", "LM-01", "R_TK-01", { cause: "lm_large", killed: 1, personnel_lost: 3 }),
  ev(3, 3000, "DecisionPoint", "blue", null, null, { decision_point: "DP2", option_name: "Release autonomous engagement", trigger: "Comms degraded", authority: "Brigade commander" }),
  ev(4, 5000, "Destroyed", "red", "ATGM-02", "R_IFV-03", { cause: "atgm", killed: 1 }),
  ev(5, 6000, "Destroyed", "red", "ATGM-02", "R_IFV-04", { cause: "atgm", killed: 1 }),
  ev(6, 7000, "Destroyed", "blue", "R_ART-01", "IFV-07", { cause: "artillery", killed: 1, personnel_lost: 2 }),
  ev(7, 9000, "UnitCulminated", "red", "RED_FORCE", null, { strength: 0.68 }),
  ev(8, 12000, "Destroyed", "red", "ATGM-02", "R_IFV-05", { cause: "atgm", killed: 1 }),
];

describe("narrate", () => {
  it("describes engagements and kills in plain English", () => {
    expect(describeEvent(EVENTS[0], nameOf)).toBe("LM fired 1 × large loitering munition at R_TK from 8.0 km, 1 destroyed.");
    expect(describeEvent(EVENTS[1], nameOf, "R_TK-01")).toContain("It was destroyed");
  });
  it("indexes events per entity and finds the latest before a time", () => {
    const idx = eventsByEntity(EVENTS);
    expect(idx.get("ATGM-02")?.length).toBe(3);
    expect(lastBefore(idx.get("ATGM-02"), 6500, 5).map((e) => e.seq)).toEqual([5, 4]);
  });
  it("explains lost-link behaviour of uncrewed systems", () => {
    const why = whyNow({ side: "blue", status: "lost_link", connected: false, autonomy: "human_in_the_loop", crewed: false, count: 2, initial: 2 }, "strike", null);
    expect(why.join(" ")).toMatch(/cannot get permission to fire/);
  });
});

describe("buildStory", () => {
  it("splits into chapters at a quarter of Red losses and Red's culmination", () => {
    const s = buildStory(EVENTS, nameOf, { run_id: "r", markdown: "Objectives at end: OBJ_CAMP: blue, OBJ_PORT: blue\n- Red furthest penetration: 1.3 km (8% of the way to Camp Oland)", key_moments: [], red_culminated_t: 9000, decision_points: [], losses: {} }, null, 20000);
    expect(s.lede).toMatch(/Blue held every objective/);
    expect(s.lede).toMatch(/1\.3 km/);
    expect(s.chapters.map((c) => c.title)).toEqual(["Red's attack", "After Red culminates"]);
    expect(s.chapters[0].summary[0]).toMatch(/Blue destroyed 3 Red platforms/);
    expect(s.chapters[0].moments.some((m) => m.kind === "DecisionPoint")).toBe(true);
  });
});
