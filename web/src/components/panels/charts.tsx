/** Shared analyst charts (Recharts), styled to the workstation tokens. Each is exportable via FigureCard. */
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { DesignMCStats } from "../../api/types";
import { CYCLE2_NAMES, CYCLE2_WEIGHTS } from "../../api/types";
import { INK, SERIES, STATUS } from "../../lib/colors";
import type { CoaRow } from "../../lib/summary";
import { axisProps, tooltipStyle } from "./chartStyle";

export function ScoreHistogram({ d, height = 200 }: { d: DesignMCStats; height?: number }) {
  const edges = d.histogram?.bins ?? d.histogram?.edges ?? [];
  const counts = d.histogram?.counts ?? [];
  const data = counts.map((c, i) => ({
    x: edges.length > i + 1 ? (edges[i] + edges[i + 1]) / 2 : i,
    range: edges.length > i + 1 ? `${edges[i].toFixed(0)}–${edges[i + 1].toFixed(0)}` : String(i),
    count: c,
  }));
  if (!data.length) return <div className="ffs-muted">No distribution in this result.</div>;
  const p10 = d.three_run_avg_p10;
  const p90 = (d.extras?.three_run_avg_p90 as number | undefined) ?? undefined;
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 18, right: 12, bottom: 18, left: -8 }} barCategoryGap={1}>
        <CartesianGrid vertical={false} stroke={INK.grid} />
        <XAxis dataKey="x" type="number" domain={[0, 100]} ticks={[0, 20, 40, 60, 80, 100]} {...axisProps} label={{ value: "Cycle 2 total score (one battle)", position: "insideBottom", offset: -10, fill: INK.muted, fontSize: 11 }} />
        <YAxis allowDecimals={false} {...axisProps} label={{ value: "battles", angle: -90, position: "insideLeft", offset: 18, fill: INK.muted, fontSize: 11 }} />
        <Tooltip {...tooltipStyle} labelFormatter={(_, p) => `score ${p?.[0]?.payload?.range ?? ""}`} formatter={(v) => [v, "battles"]} />
        {typeof p10 === "number" && typeof p90 === "number" && (
          <ReferenceArea x1={p10} x2={p90} fill={SERIES[0]} fillOpacity={0.08} stroke="none" label={{ value: "3-run average P10–P90", fill: INK.muted, fontSize: 10, position: "insideTop" }} />
        )}
        <Bar dataKey="count" fill={SERIES[0]} radius={[2, 2, 0, 0]} isAnimationActive={false} />
        <ReferenceLine x={d.mean_total} stroke={INK.primary} strokeDasharray="4 3" label={{ value: `mean ${d.mean_total.toFixed(1)}`, fill: INK.primary, fontSize: 11, position: "top" }} />
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Per-criterion scores (0-100) with the published weight in the label. */
export function CriteriaBars({ d, height = 230 }: { d: DesignMCStats; height?: number }) {
  const data = Object.keys(CYCLE2_WEIGHTS).map((k) => ({
    k,
    label: `${CYCLE2_NAMES[k]} · ${Math.round(CYCLE2_WEIGHTS[k] * 100)}%`,
    score: d.criteria_mean?.[k] ?? 0,
    weighted: (d.criteria_mean?.[k] ?? 0) * CYCLE2_WEIGHTS[k],
  }));
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} layout="vertical" margin={{ top: 4, right: 70, bottom: 4, left: 8 }}>
        <CartesianGrid horizontal={false} stroke={INK.grid} />
        <XAxis type="number" domain={[0, 100]} {...axisProps} />
        <YAxis type="category" dataKey="label" width={230} {...axisProps} tick={{ fill: INK.secondary, fontSize: 11 }} />
        <Tooltip {...tooltipStyle} formatter={(v, _n, p) => [`${Number(v).toFixed(1)} / 100 (adds ${Number(p.payload.weighted).toFixed(1)} pts)`, "score"]} />
        <Bar dataKey="score" isAnimationActive={false} radius={[0, 2, 2, 0]} barSize={16}>
          {data.map((r) => (
            <Cell key={r.k} fill={r.score >= 70 ? SERIES[0] : r.score >= 45 ? SERIES[3] : SERIES[1]} />
          ))}
          <LabelList dataKey="weighted" position="right" formatter={(v: number) => `+${v.toFixed(1)} pts`} fill={INK.muted} fontSize={11} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Mean score per Red plan, coloured by whether Blue won (P(win) >= 50%). */
export function CoaBars({ rows, height }: { rows: CoaRow[]; height?: number }) {
  const data = rows.map((r) => ({ ...r, label: r.name.length > 34 ? `${r.name.slice(0, 33)}…` : r.name }));
  return (
    <ResponsiveContainer width="100%" height={height ?? Math.max(120, 30 * data.length + 30)}>
      <BarChart data={data} layout="vertical" margin={{ top: 4, right: 80, bottom: 4, left: 8 }}>
        <CartesianGrid horizontal={false} stroke={INK.grid} />
        <XAxis type="number" domain={[0, 100]} {...axisProps} />
        <YAxis type="category" dataKey="label" width={210} {...axisProps} tick={{ fill: INK.secondary, fontSize: 11 }} />
        <Tooltip {...tooltipStyle} formatter={(v, _n, p) => [`${Number(v).toFixed(1)} · won ${Math.round(p.payload.pWin * 100)}% of ${p.payload.n} runs`, "mean score"]} />
        <Bar dataKey="mean" isAnimationActive={false} radius={[0, 2, 2, 0]} barSize={16}>
          {data.map((r) => (
            <Cell key={r.id} fill={r.pWin >= 0.5 ? STATUS.good : STATUS.critical} fillOpacity={0.85} />
          ))}
          <LabelList dataKey="pWin" position="right" formatter={(v: number) => `won ${Math.round(v * 100)}%`} fill={INK.muted} fontSize={11} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}
