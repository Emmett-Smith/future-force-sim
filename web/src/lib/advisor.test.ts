import { describe, expect, it } from "vitest";
import type { DesignMCStats } from "../api/types";
import { adviseDesign } from "./advisor";

const base = (over: Partial<DesignMCStats>): DesignMCStats =>
  ({
    design_id: "d",
    n: 100,
    mean_total: 74,
    ci95: [73, 75],
    std_total: 8,
    worst_variant: "attrition_heavy",
    worst_variant_mean: 67,
    p_win: 0.98,
    robust: true,
    three_run_avg_mean: 72.5,
    three_run_avg_std: 5,
    three_run_avg_p10: 64.8,
    criteria_mean: { mission_accomplishment: 88, human_risk_survivability: 33, resource_efficiency: 50, speed_responsiveness: 86, resilience: 93, force_efficiency_scalability: 80 },
    by_variant: { attrition_heavy: { p_win: 0.94, mean_total: 67 } },
    by_coa: {
      a: { n: 42, mean_total: 80, p_win: 1, mission_accomplishment: 90, human_risk_survivability: 50 },
      b: { n: 42, mean_total: 62, p_win: 0.8, mission_accomplishment: 70, human_risk_survivability: 20 },
    },
    histogram: {},
    cost_usd: 1.38e9,
    converged: true,
    ...over,
  }) as DesignMCStats;

describe("adviseDesign", () => {
  it("leads with the biggest weighted gap and names the hardest Red plan", () => {
    const tips = adviseDesign(base({}), []);
    expect(tips.length).toBeGreaterThan(2);
    expect(tips[0].severity).toBe(3);
    expect(tips.map((t) => t.title).join(" | ")).toMatch(/Human Risk/);
    expect(tips.map((t) => t.title).join(" | ")).toMatch(/Shore up against b/);
    expect(tips.map((t) => t.title).join(" | ")).toMatch(/luck/);
  });
  it("says nothing stands out for a strong, robust design", () => {
    const strong = base({
      mean_total: 92,
      worst_variant_mean: 90.8,
      three_run_avg_mean: 92,
      three_run_avg_p10: 91,
      criteria_mean: { mission_accomplishment: 96, human_risk_survivability: 90, resource_efficiency: 79, speed_responsiveness: 88, resilience: 92, force_efficiency_scalability: 81 },
      by_coa: { a: { n: 42, mean_total: 92, p_win: 1 }, b: { n: 42, mean_total: 90, p_win: 0.98 } },
    });
    expect(adviseDesign(strong, [])[0].title).toBe("No weak spot stands out");
  });
});
