/**
 * What-if sliders (Wave 4 B9): move a model assumption and see a quick re-score. The estimate comes from the
 * design's one-at-a-time sensitivity study (each assumption run at its low and high value): each slider
 * interpolates its own effect linearly, and the effects are added together. Instant, no backend needed.
 */
import { Button, Callout, Slider, Tag } from "@blueprintjs/core";
import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import type { ParamMeta, SensitivityParam, SensitivityResults, SensitivitySaved } from "../../api/types";
import { FigureCard } from "../help/ExportPng";

/** Assumptions people ask about first, with plain names; the rest of the top swings fill the list. */
const CURATED: Record<string, string> = {
  autonomy_pk_mult: "Our drones' kill chance",
  red_force_breakpoint: "Red gives up at (fraction of strength left)",
  red_speed_mult: "Red movement speed",
  obstacle_attrition: "Obstacle belt losses to Red",
  autonomy_pd_mult: "Our drones' detection",
  uxs_reliability_mult: "Drone reliability (time between failures)",
  pd_mult: "Detection, all sensors",
  pk_mult: "Weapon kill chance, all weapons",
  red_uas_mult: "Red drone numbers / effectiveness",
};
const MAX_SLIDERS = 8;

function estimateScore(base: number, rows: { p: SensitivityParam; b: number; v: number }[]): number {
  let s = base;
  for (const { p, b, v } of rows) s += effectOf(p, b, v, base);
  return Math.max(0, Math.min(100, s));
}

function effectOf(p: SensitivityParam, b: number, v: number, base: number): number {
  if (v < b && b > p.low) return ((p.score_low - base) * (b - v)) / (b - p.low);
  if (v > b && p.high > b) return ((p.score_high - base) * (v - b)) / (p.high - b);
  return 0;
}

function fmtVal(v: number): string {
  return Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : v.toFixed(2);
}

export function WhatIf({ designId }: { designId: string }) {
  const [saved, setSaved] = useState<SensitivitySaved[] | null>(null);
  const [sens, setSens] = useState<SensitivityResults | null>(null);
  const [meta, setMeta] = useState<Record<string, ParamMeta>>({});
  const [vals, setVals] = useState<Record<string, number>>({});

  useEffect(() => {
    void api.sensitivitySaved().then(setSaved).catch(() => setSaved([]));
    void api
      .params()
      .then((ps) => setMeta(Object.fromEntries(ps.map((p) => [p.param, p]))))
      .catch(() => setMeta({}));
  }, []);
  const entry = useMemo(() => saved?.find((s) => s.design_id === designId && s.method === "oat") ?? null, [saved, designId]);
  useEffect(() => {
    setSens(null);
    setVals({});
    if (entry) void api.sensitivitySavedOne(entry.name).then(setSens).catch(() => setSens(null));
  }, [entry]);

  const rows = useMemo(() => {
    if (!sens) return [];
    const usable = sens.params.filter((p) => typeof meta[p.param]?.default === "number" && Number.isFinite(p.score_low) && Number.isFinite(p.score_high));
    const pick = [...usable.filter((p) => CURATED[p.param]), ...usable.filter((p) => !CURATED[p.param]).sort((a, b) => Math.abs(b.swing) - Math.abs(a.swing))];
    return pick.slice(0, MAX_SLIDERS).map((p) => ({ p, b: Number(meta[p.param].default) }));
  }, [sens, meta]);

  if (!saved) return null;
  if (!entry) {
    const have = [...new Set(saved.filter((s) => s.method === "oat").map((s) => s.design_id))];
    return (
      <FigureCard title="What-if sliders" subtitle="Quick re-score from a sensitivity study" help="what_if" testId="what-if">
        <div className="ffs-muted ffs-small">
          No sensitivity study for <b>{designId}</b> yet{have.length ? `; pick ${have.join(" or ")} in the Design menu to try the sliders` : ""}. Locally, run one from the
          Sensitivity tab.
        </div>
      </FigureCard>
    );
  }
  if (!sens) return null;
  const cur = rows.map((r) => ({ ...r, v: vals[r.p.param] ?? r.b }));
  const est = estimateScore(sens.baseline_score, cur);
  const delta = est - sens.baseline_score;
  const moved = cur.filter((r) => Math.abs(r.v - r.b) > 1e-9).length;

  return (
    <FigureCard
      title={`What-if sliders · ${designId}`}
      subtitle="Move an assumption and see the score estimate change; estimate from the one-at-a-time sensitivity study, effects added together"
      help="what_if"
      testId="what-if"
    >
      <div className="ffs-whatif-top">
        <div className="ffs-whatif-score">
          <div className="ffs-kpi-label">Estimated score</div>
          <div className="ffs-kpi-value num" data-testid="what-if-score">
            {est.toFixed(1)}
          </div>
          <Tag minimal intent={delta > 0.5 ? "success" : delta < -0.5 ? "danger" : "none"} className="num">
            {delta >= 0 ? "+" : ""}
            {delta.toFixed(1)} vs {sens.baseline_score.toFixed(1)}
          </Tag>
        </div>
        <div className="ffs-small ffs-muted ffs-grow">
          Baseline {sens.baseline_score.toFixed(1)} = this design against the standard Red plan in the sensitivity study (not the all-plans Monte Carlo average above).
          {moved > 1 && " Several sliders moved: effects are simply added, so treat the number as a rough guide and confirm with a full run."}
        </div>
        <Button small icon="reset" text="Reset" disabled={!moved} onClick={() => setVals({})} />
      </div>
      <div className="ffs-whatif-grid">
        {cur.map(({ p, b, v }) => {
          const eff = effectOf(p, b, v, sens.baseline_score);
          const step = (p.high - p.low) / 50;
          return (
            <div key={p.param} className="ffs-whatif-row" title={p.description}>
              <div className="ffs-whatif-label">
                <span>{CURATED[p.param] ?? p.description}</span>
                <span className="num ffs-muted">
                  {fmtVal(v)}
                  {Math.abs(v - b) > 1e-9 ? ` (was ${fmtVal(b)})` : ""}
                  {Math.abs(eff) >= 0.05 ? ` · ${eff > 0 ? "+" : ""}${eff.toFixed(1)}` : ""}
                </span>
              </div>
              <Slider
                min={p.low}
                max={p.high}
                stepSize={step}
                value={Math.min(p.high, Math.max(p.low, v))}
                labelRenderer={false}
                onChange={(x) => setVals((o) => ({ ...o, [p.param]: x }))}
              />
              <div className="ffs-whatif-ends num ffs-muted">
                <span>
                  {fmtVal(p.low)} → {p.score_low.toFixed(1)}
                </span>
                <span>
                  {fmtVal(p.high)} → {p.score_high.toFixed(1)}
                </span>
              </div>
            </div>
          );
        })}
      </div>
      {rows.length === 0 && <Callout compact>This sensitivity study has no numeric assumptions to slide.</Callout>}
    </FigureCard>
  );
}
