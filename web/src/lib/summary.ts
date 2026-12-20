/**
 * Plain-English results summary generated from Monte Carlo statistics (MCResults / DesignMCStats).
 * Pure functions: no store access, unit-tested in summary.test.ts.
 *
 * "Won" against a Red plan = P(win) >= 50% in that plan's runs (win = the scenario's win condition:
 * key terrain held and no Red breakthrough).
 */
import type { DesignMCStats, MCResults, ObjectiveDict, RedCOA } from "../api/types";
import { CYCLE2_NAMES, CYCLE2_WEIGHTS } from "../api/types";
import { SUBMETRIC_LABEL } from "../content/help";

export type Verdict = "strong" | "mixed" | "weak";

export interface CoaRow {
  id: string;
  name: string;
  mean: number;
  pWin: number;
  n: number;
  criteria: Record<string, number>;
}

export interface Summary {
  verdict: Verdict;
  headline: string;
  sentences: string[];
  coaRows: CoaRow[];
  held: number;
  nCoa: number;
  weakest: CoaRow | null;
  weakestCriterion: { key: string; name: string; score: number; sub?: string } | null;
}

const CRIT_KEYS = Object.keys(CYCLE2_WEIGHTS);

const CRIT_HINT: Record<string, string> = {
  mission_accomplishment: "Red got too close to, or took, the key terrain",
  human_risk_survivability: "too many people or crewed platforms were lost",
  resource_efficiency: "the force is expensive for the effect it achieves",
  speed_responsiveness: "detection-to-strike timelines are slow",
  resilience: "performance drops when comms, command posts or sensors are degraded",
  force_efficiency_scalability: "the effect per unit of force and cost is low",
};

export function lower(s: string): string {
  return s.charAt(0).toLowerCase() + s.slice(1);
}

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

export function keyTerrainPhrase(objectives: ObjectiveDict[] | undefined): string {
  const key = (objectives ?? []).filter((o) => o.kind === "camp" || o.kind === "port").map((o) => o.name);
  if (!key.length) return "the key terrain";
  if (key.length === 1) return key[0];
  return `${key.slice(0, -1).join(", ")} and ${key[key.length - 1]}`;
}

export function coaRows(d: DesignMCStats, coas: RedCOA[]): CoaRow[] {
  const names = new Map(coas.map((c) => [c.id, c.name]));
  return Object.entries(d.by_coa ?? {})
    .map(([id, cell]) => ({
      id,
      name: names.get(id) ?? id.replace(/_/g, " "),
      mean: num(cell.mean_total) ?? 0,
      pWin: num(cell.p_win) ?? 0,
      n: num(cell.n) ?? 0,
      criteria: Object.fromEntries(CRIT_KEYS.map((k) => [k, num(cell[k]) ?? NaN])),
    }))
    .sort((a, b) => b.mean - a.mean);
}

/** The criterion whose weighted score fell the most in `row` relative to the design average. */
export function biggestDrop(row: CoaRow, d: DesignMCStats): { key: string; from: number; to: number } | null {
  let best: { key: string; from: number; to: number; w: number } | null = null;
  for (const k of CRIT_KEYS) {
    const to = row.criteria[k];
    const from = d.criteria_mean?.[k];
    if (!Number.isFinite(to) || typeof from !== "number") continue;
    const w = (from - to) * CYCLE2_WEIGHTS[k];
    if (w > 0 && (!best || w > best.w)) best = { key: k, from, to, w };
  }
  return best ? { key: best.key, from: best.from, to: best.to } : null;
}

export function weakestCriterion(d: DesignMCStats): Summary["weakestCriterion"] {
  let k: string | null = null;
  for (const c of CRIT_KEYS) {
    const v = d.criteria_mean?.[c];
    if (typeof v !== "number") continue;
    if (k === null || v < (d.criteria_mean[k] ?? Infinity)) k = c;
  }
  if (!k) return null;
  const subs = (d.extras?.submetrics_mean ?? {}) as Record<string, number>;
  let sub: string | undefined;
  let subV = Infinity;
  for (const [sk, v] of Object.entries(subs)) {
    const [crit, name] = sk.split("__");
    if (crit === k && typeof v === "number" && v < subV) {
      subV = v;
      sub = SUBMETRIC_LABEL[name] ?? name.replace(/_/g, " ");
    }
  }
  return { key: k, name: CYCLE2_NAMES[k] ?? k, score: d.criteria_mean[k], sub };
}

export function verdictOf(d: DesignMCStats): Verdict {
  if (d.p_win >= 0.8 && d.mean_total >= 65) return "strong";
  if (d.p_win >= 0.5) return "mixed";
  return "weak";
}

export function summarize(d: DesignMCStats, mc: MCResults, coas: RedCOA[], objectives?: ObjectiveDict[]): Summary {
  const rows = coaRows(d, coas);
  const nCoa = rows.length;
  const held = rows.filter((r) => r.pWin >= 0.5).length;
  const terrain = keyTerrainPhrase(objectives);
  const weakest = nCoa ? rows[rows.length - 1] : null;
  const wc = weakestCriterion(d);
  const verdict = verdictOf(d);
  const sentences: string[] = [];

  let headline: string;
  if (nCoa > 1) {
    headline =
      held === nCoa
        ? `This design held ${terrain} against all ${nCoa} Red plans.`
        : held === 0
          ? `This design failed to hold ${terrain} in any of the ${nCoa} Red plans.`
          : `This design held ${terrain} in ${held} of ${nCoa} Red plans.`;
  } else {
    headline = `This design won ${Math.round(d.p_win * 100)}% of its simulated battles${nCoa === 1 ? ` against ${rows[0].name}` : ""}.`;
  }

  if (weakest && nCoa > 1) {
    const drop = biggestDrop(weakest, d);
    let s = `It is weakest against ${weakest.name} (average score ${weakest.mean.toFixed(0)}, won ${Math.round(weakest.pWin * 100)}% of runs)`;
    if (drop) {
      s += `, mainly because ${CYCLE2_NAMES[drop.key]} fell from ${drop.from.toFixed(0)} to ${drop.to.toFixed(0)}: ${CRIT_HINT[drop.key]}`;
    }
    sentences.push(`${s}.`);
    const best = rows[0];
    if (best.id !== weakest.id) sentences.push(`It does best against ${best.name} (average ${best.mean.toFixed(0)}).`);
  }

  const ci = d.ci95?.length === 2 ? ` (95% confidence ${d.ci95[0].toFixed(0)}-${d.ci95[1].toFixed(0)})` : "";
  sentences.push(
    `Across ${d.n} simulated battles the average Cycle 2 score is ${d.mean_total.toFixed(1)}${ci} and Blue won ${Math.round(d.p_win * 100)}% of the time.`,
  );
  if (num(d.three_run_avg_p10) !== null) {
    sentences.push(
      `The judges average only 3 runs: expect about ${d.three_run_avg_mean.toFixed(0)}, but an unlucky draw (1 in 10) could give ${d.three_run_avg_p10.toFixed(0)} or less.`,
    );
  }
  if (wc) {
    sentences.push(
      `Its weakest criterion is ${wc.name} at ${wc.score.toFixed(0)}/100${wc.sub ? ` (lowest sub-score: ${lower(wc.sub)})` : ""}: ${CRIT_HINT[wc.key]}.`,
    );
  }
  if ((mc.variants?.length ?? 0) > 1 && d.worst_variant) {
    sentences.push(
      d.robust
        ? `It stays robust under model uncertainty: even in its worst variant (${d.worst_variant.replace(/_/g, " ")}) it averages ${d.worst_variant_mean.toFixed(0)}.`
        : `Under model uncertainty it is fragile: in the ${d.worst_variant.replace(/_/g, " ")} variant it averages only ${d.worst_variant_mean.toFixed(0)}.`,
    );
  }
  return { verdict, headline, sentences, coaRows: rows, held, nCoa, weakest, weakestCriterion: wc };
}

/** The four Mission Accomplishment conditions (Evaluation Framework §4) and the model sub-metric proxies for each. */
export const MISSION_CONDITIONS: { key: string; help: string; label: string; subs: string[] }[] = [
  { key: "terrain", help: "cond_terrain", label: "Retain key terrain", subs: ["mission_accomplishment__objective_control"] },
  { key: "defeat", help: "cond_defeat", label: "Defeat the Red offensive", subs: ["mission_accomplishment__red_culmination", "mission_accomplishment__red_penetration"] },
  { key: "power", help: "cond_power", label: "Preserve Blue combat power", subs: ["human_risk_survivability__combat_power_retained"] },
  { key: "infra", help: "cond_infra", label: "Preserve critical infrastructure", subs: ["mission_accomplishment__friendly_access", "mission_accomplishment__end_state"] },
];

/** Mean of the available proxy sub-metrics (0..1), or null when the MC result has none. */
export function conditionScore(d: DesignMCStats, subs: string[]): number | null {
  const sm = (d.extras?.submetrics_mean ?? {}) as Record<string, number>;
  const vals = subs.map((k) => sm[k]).filter((v): v is number => typeof v === "number" && Number.isFinite(v));
  if (!vals.length) return null;
  return vals.reduce((a, b) => a + b, 0) / vals.length;
}
