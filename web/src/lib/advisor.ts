/**
 * Design advisor (Wave 4 B10): plain-English tips from a design's weakest Monte Carlo results
 * (weakest Red plan, weakest model variant, weak criteria, spread of the judges' 3-run average,
 * resilience and scalability excursions). Pure; unit-tested in advisor.test.ts.
 */
import type { DesignMCStats, RedCOA } from "../api/types";
import { CYCLE2_NAMES, CYCLE2_WEIGHTS } from "../api/types";
import { biggestDrop, coaRows } from "./summary";

export interface Tip {
  severity: 3 | 2 | 1; // 3 = fix first
  title: string;
  why: string;
  try: string;
}

const FIX: Record<string, string> = {
  mission_accomplishment: "Put more depth on that approach: an obstacle belt, an armed-UGV or loitering-munition screen forward of it, or a reserve positioned to reach it fast.",
  human_risk_survivability: "Push uncrewed systems into first contact and pull crewed units back to depth positions; add counter-drone and short-range air defence over crewed positions.",
  resource_efficiency: "Cut expensive platforms that rarely engage and buy cheaper uncrewed mass in their place.",
  speed_responsiveness: "Shorten sensor-to-shooter: more ISR over the engagement areas, relays to keep tracks flowing, and pre-delegated engagement inside the rural areas.",
  resilience: "Add an alternate command post, mesh relays and pLEO SATCOM, and give every uncrewed system a lost-link rule.",
  force_efficiency_scalability: "Make the force work with fewer units: spread key capabilities across more, cheaper platforms so losing a few doesn't break the plan.",
};

const VARIANT: Record<string, { name: string; fix: string }> = {
  conservative_autonomy: {
    name: "conservative autonomy (drones less effective than we assume)",
    fix: "Don't let the plan depend on drone kill rates: keep enough crewed or indirect-fire killing power to hold if the drones underperform.",
  },
  attrition_heavy: { name: "heavy attrition", fix: "Add mass and a larger reserve so the defence survives heavier losses." },
  ew_contested: { name: "heavy electronic warfare", fix: "Harden the network (relays, alternate CPs, SATCOM) and pre-delegate engagement rules for when links drop." },
  translation_loss: {
    name: "translation loss (capabilities the judges' simulator may not model)",
    fix: "Lean less on capabilities the official simulator may not represent; make sure the core of the defence uses standard units.",
  },
  sensor_dominant: { name: "sensor-dominant fighting", fix: "Add decoys, dispersion and signature management so Red's sensors find less." },
  doctrine_generic: { name: "generic doctrine", fix: "Check the plan still works when units follow generic rather than tailored tactics." },
  baseline: { name: "our baseline assumptions", fix: "Revisit the overall scheme of manoeuvre." },
};

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const pct = (v: number) => `${Math.round(v * 100)}%`;

export function adviseDesign(d: DesignMCStats, coas: RedCOA[]): Tip[] {
  const tips: Tip[] = [];
  const rows = coaRows(d, coas);
  const crit = d.criteria_mean ?? {};

  // 1. weakest Red plan
  const weakest = rows.length > 1 ? rows[rows.length - 1] : null;
  if (weakest && (weakest.pWin < 0.9 || d.mean_total - weakest.mean > 6)) {
    const drop = biggestDrop(weakest, d);
    tips.push({
      severity: weakest.pWin < 0.5 ? 3 : 2,
      title: `Shore up against ${weakest.name}`,
      why: `This Red plan is the hardest: average ${weakest.mean.toFixed(0)} vs ${d.mean_total.toFixed(0)} overall, won ${pct(weakest.pWin)} of runs${
        drop ? `; ${CYCLE2_NAMES[drop.key]} drops from ${drop.from.toFixed(0)} to ${drop.to.toFixed(0)}` : ""
      }.`,
      try: drop ? FIX[drop.key] : FIX.mission_accomplishment,
    });
  }

  // 2. weakest model variant (robustness)
  const wv = d.worst_variant;
  const wvMean = num(d.worst_variant_mean);
  const wvWin = num(d.by_variant?.[wv]?.p_win);
  if (wv && wvMean !== null && (!d.robust || d.mean_total - wvMean > 5)) {
    const v = VARIANT[wv] ?? { name: wv.replace(/_/g, " "), fix: "Check which assumption this variant changes and reduce the design's dependence on it." };
    tips.push({
      severity: d.robust ? 2 : 3,
      title: d.robust ? `Watch the ${v.name} case` : `Not robust under ${v.name}`,
      why: `Under ${v.name} the average falls to ${wvMean.toFixed(0)}${wvWin !== null ? (wvWin >= 0.9 ? ` (Blue still wins ${pct(wvWin)} of runs, but with a lower score)` : ` and Blue wins only ${pct(wvWin)} of runs`) : ""}. The judges' simulator may behave this way.`,
      try: v.fix,
    });
  }

  // 3. weak criteria (weighted points left on the table)
  const W: Record<string, number> = CYCLE2_WEIGHTS;
  const gaps = Object.entries(W)
    .map(([k, w]) => ({ k, v: num(crit[k]), lost: (100 - (num(crit[k]) ?? 100)) * w }))
    .filter((g) => g.v !== null && g.v < 70)
    .sort((a, b) => b.lost - a.lost)
    .slice(0, 2);
  for (const g of gaps) {
    if (tips.some((t) => t.try === FIX[g.k])) continue;
    tips.push({
      severity: g.lost >= 6 ? 3 : g.lost >= 3 ? 2 : 1,
      title: `Raise ${CYCLE2_NAMES[g.k]}`,
      why: `It scores ${(g.v as number).toFixed(0)}/100, which costs about ${g.lost.toFixed(1)} points of the total.`,
      try: FIX[g.k],
    });
  }

  // 4. luck: spread of the judges' 3-run average
  const p10 = num(d.three_run_avg_p10);
  const m3 = num(d.three_run_avg_mean);
  if (p10 !== null && m3 !== null && m3 - p10 > 6) {
    tips.push({
      severity: m3 - p10 > 10 ? 2 : 1,
      title: "Reduce the luck factor",
      why: `Judges average only 3 runs: expect ${m3.toFixed(0)}, but 1 time in 10 it could be ${p10.toFixed(0)} or lower.`,
      try: "Remove single points of failure (one key relay, one strike package, one reserve route) so bad draws hurt less.",
    });
  }

  // 5. scalability excursion: thin margins
  const sc = (d.extras?.scalability ?? {}) as Record<string, number>;
  const m75 = num(sc["mission_at_0.75"]);
  const m100 = num(sc["mission_at_1.00"]);
  if (m75 !== null && m100 !== null && m100 - m75 > 8) {
    tips.push({
      severity: 1,
      title: "Thin margin if the force is smaller",
      why: `With 25% fewer units, Mission Accomplishment falls from ${m100.toFixed(0)} to ${m75.toFixed(0)}.`,
      try: FIX.force_efficiency_scalability,
    });
  }

  // 6. resilience excursion
  const deg = num(d.extras?.design_degraded_ratio);
  if (deg !== null && deg < 0.9 && !tips.some((t) => t.try === FIX.resilience)) {
    tips.push({ severity: 2, title: "Degrades when the network is hit", why: `Under jamming, command-post or sensor loss it keeps only ${pct(deg)} of its score.`, try: FIX.resilience });
  }

  tips.sort((a, b) => b.severity - a.severity);
  if (!tips.length)
    tips.push({
      severity: 1,
      title: "No weak spot stands out",
      why: `It wins ${pct(d.p_win)} of runs, holds up in every model variant and every criterion is above 70.`,
      try: "Spend the effort on the written argument and on cutting cost without losing robustness (try the optimizer with a lower budget).",
    });
  return tips.slice(0, 5);
}
