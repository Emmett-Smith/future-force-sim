import { describe, expect, it } from "vitest";
import type { DesignMCStats, MCResults, ObjectiveDict, RedCOA } from "../api/types";
import { HELP } from "../content/help";
import { PANELS, PRESETS } from "../layout/panels";
import { STEPS } from "../layout/steps";
import { biggestDrop, coaRows, conditionScore, keyTerrainPhrase, MISSION_CONDITIONS, summarize, verdictOf } from "./summary";

const crit = (v: number) => ({
  mission_accomplishment: v,
  human_risk_survivability: v,
  resource_efficiency: 40,
  speed_responsiveness: v,
  resilience: v,
  force_efficiency_scalability: v,
});

function design(over: Partial<DesignMCStats> = {}): DesignMCStats {
  return {
    design_id: "d1",
    n: 80,
    mean_total: 72,
    ci95: [70, 74],
    std_total: 9,
    worst_variant: "ew_contested",
    worst_variant_mean: 61,
    p_win: 0.85,
    robust: true,
    three_run_avg_mean: 72,
    three_run_avg_std: 5,
    three_run_avg_p10: 64,
    criteria_mean: crit(80),
    by_variant: {},
    by_coa: {
      frontal: { n: 10, mean_total: 80, p_win: 1, ...crit(85) },
      hasty: { n: 10, mean_total: 48, p_win: 0.3, ...crit(85), mission_accomplishment: 40 },
      north: { n: 10, mean_total: 75, p_win: 0.9, ...crit(80) },
    },
    histogram: { bins: [0, 50, 100], counts: [10, 70] },
    cost_usd: 1e9,
    converged: true,
    extras: { submetrics_mean: { mission_accomplishment__objective_control: 0.9, resource_efficiency__force_cost: 0.1, resource_efficiency__loss_and_expenditure: 0.6 } },
    ...over,
  };
}
const mc = (d: DesignMCStats, variants = ["baseline"]): MCResults => ({ job_id: "j", created: "", designs: [d], n_runs_total: d.n, variants, coas: Object.keys(d.by_coa) });
const coas = [{ id: "hasty", name: "Hasty multi-axis attack" }] as RedCOA[];
const objectives = [
  { id: "c", name: "Camp Oland", kind: "camp" },
  { id: "p", name: "Port of Oland", kind: "port" },
  { id: "a", name: "Airfield", kind: "infrastructure" },
] as ObjectiveDict[];

describe("summarize", () => {
  it("counts Red plans held and names the weakest with its reason", () => {
    const s = summarize(design(), mc(design()), coas, objectives);
    expect(s.headline).toBe("This design held Camp Oland and Port of Oland in 2 of 3 Red plans.");
    expect(s.weakest?.name).toBe("Hasty multi-axis attack");
    expect(s.sentences[0]).toContain("weakest against Hasty multi-axis attack");
    expect(s.sentences[0]).toContain("Mission Accomplishment fell from 80 to 40");
    expect(s.sentences.join(" ")).toContain("unlucky draw");
    expect(s.weakestCriterion?.key).toBe("resource_efficiency");
    expect(s.weakestCriterion?.sub).toBe("Affordable force");
    expect(s.verdict).toBe("strong");
  });

  it("all-held and none-held headlines", () => {
    const allWin = design({ by_coa: { a: { n: 5, mean_total: 80, p_win: 0.9 }, b: { n: 5, mean_total: 70, p_win: 0.6 } } });
    expect(summarize(allWin, mc(allWin), [], objectives).headline).toContain("against all 2 Red plans");
    const noWin = design({ p_win: 0.1, by_coa: { a: { n: 5, mean_total: 30, p_win: 0.1 }, b: { n: 5, mean_total: 20, p_win: 0 } } });
    const s = summarize(noWin, mc(noWin), [], objectives);
    expect(s.headline).toContain("failed to hold");
    expect(s.verdict).toBe("weak");
  });

  it("single-COA results fall back to a P(win) headline", () => {
    const one = design({ by_coa: { frontal: { n: 10, mean_total: 80, p_win: 0.7 } } });
    expect(summarize(one, mc(one), [], objectives).headline).toMatch(/won 85% of its simulated battles/);
  });

  it("mentions robustness only when several variants were run", () => {
    expect(summarize(design(), mc(design()), [], objectives).sentences.join(" ")).not.toContain("variant");
    expect(summarize(design(), mc(design(), ["baseline", "ew_contested"]), [], objectives).sentences.join(" ")).toContain("robust");
  });

  it("coaRows sorted best first; biggestDrop is positive or null (invariant)", () => {
    const d = design();
    const rows = coaRows(d, coas);
    for (let i = 1; i < rows.length; i++) expect(rows[i - 1].mean).toBeGreaterThanOrEqual(rows[i].mean);
    for (const r of rows) {
      const drop = biggestDrop(r, d);
      if (drop) expect(drop.from).toBeGreaterThan(drop.to);
    }
  });

  it("verdict thresholds", () => {
    expect(verdictOf(design({ p_win: 0.6 }))).toBe("mixed");
    expect(verdictOf(design({ p_win: 0.9, mean_total: 50 }))).toBe("mixed");
  });

  it("key terrain phrase and conditions", () => {
    expect(keyTerrainPhrase([])).toBe("the key terrain");
    expect(conditionScore(design(), MISSION_CONDITIONS[0].subs)).toBeCloseTo(0.9);
    expect(conditionScore(design(), ["nope"])).toBeNull();
  });
});

describe("registry + help consistency", () => {
  it("every panel, step and preset help key exists in the help dictionary", () => {
    for (const p of PANELS) if (p.help) expect(HELP[p.help], `panel ${p.id} help ${p.help}`).toBeDefined();
    for (const s of STEPS) expect(HELP[s.help]).toBeDefined();
    for (const c of MISSION_CONDITIONS) expect(HELP[c.help]).toBeDefined();
  });
  it("panel ids are unique and every step focuses registered panels in its preset", () => {
    const ids = PANELS.map((p) => p.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const s of STEPS)
      for (const [zone, id] of Object.entries(s.focus)) {
        const p = PANELS.find((x) => x.id === id);
        expect(p, `step ${s.id} -> ${id}`).toBeDefined();
        expect(p!.presets[s.preset], `step ${s.id}: ${id} in ${s.preset}`).toBe(zone);
      }
    expect(PRESETS.map((p) => p.id)).toEqual(["planner", "analyst", "spaceew", "briefing"]);
  });
  it("glossary covers the required terms", () => {
    const terms = Object.values(HELP).filter((h) => h.glossary).map((h) => h.term).join(" | ");
    for (const t of ["COA", "OOB", "FLET", "PL", "MC", "P(win)", "CI", "Sobol", "OAT", "Pareto", "HITL", "EW", "ISR", "LM", "UGV", "C-UAS", "Kill chain"]) expect(terms).toContain(t);
    expect(Object.values(HELP).filter((h) => h.group === "Cycle 2 criteria")).toHaveLength(6);
    expect(Object.values(HELP).filter((h) => h.group === "Mission conditions")).toHaveLength(4);
  });
});
