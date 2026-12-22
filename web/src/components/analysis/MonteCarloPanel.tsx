import { Button, Checkbox, Collapse, FormGroup, HTMLSelect, HTMLTable, NumericInput, Switch, Tag, Tooltip as BpTooltip } from "@blueprintjs/core";
import { useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { DesignMCStats, Fidelity, MCResults } from "../../api/types";
import { CYCLE2_NAMES, CYCLE2_WEIGHTS } from "../../api/types";
import { heatColor, heatInk, INK, SERIES } from "../../lib/colors";
import { csvEscape, downloadText, fmtDateTime, fmtNum, fmtPct, fmtUsd } from "../../lib/format";
import { useStore } from "../../store";
import { Empty, NeedsBackend, Section, Stat } from "../common";
import { FigureCard } from "../help/ExportPng";
import { JobProgress } from "./JobProgress";
import { ViewerLock } from "../shell/ViewerMode";

const axisProps = { stroke: INK.axis, tick: { fill: INK.muted, fontSize: 10 }, tickLine: false };
const tooltipStyle = {
  contentStyle: { background: "#252a31", border: "1px solid #404854", fontSize: 11 },
  labelStyle: { color: INK.secondary },
  itemStyle: { color: INK.primary },
};

function LaunchForm() {
  const designs = useStore((s) => s.designs);
  const coas = useStore((s) => s.coas);
  const variants = useStore((s) => s.variants);
  const builderSourceId = useStore((s) => s.builderSourceId);
  const launch = useStore((s) => s.launchMc);
  const [open, setOpen] = useState(false);
  const [sel, setSel] = useState<string[]>([]);
  const [coaMode, setCoaMode] = useState<"standard" | "all" | "pick">("standard");
  const [coaPick, setCoaPick] = useState<string[]>([]);
  const [varMode, setVarMode] = useState<"all" | "pick">("all");
  const [varPick, setVarPick] = useState<string[]>([]);
  const [n, setN] = useState(20);
  const [fid, setFid] = useState<Fidelity>("aggregate");
  const [resil, setResil] = useState(false);
  const [busy, setBusy] = useState(false);
  const chosen = sel.length ? sel : builderSourceId ? [builderSourceId] : designs.slice(0, 1).map((d) => d.id);
  const nCoa = coaMode === "standard" ? 1 : coaMode === "all" ? coas.length : coaPick.length;
  const nEns = variants.filter((v) => !v.excursion).length;
  const nVar = varMode === "all" ? nEns : varPick.length;
  const total = chosen.length * nCoa * nVar * n;
  const toggle = (arr: string[], v: string) => (arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v]);

  return (
    <Section
      title="Launch Monte Carlo"
      right={<Button small minimal icon={open ? "chevron-up" : "chevron-down"} onClick={() => setOpen(!open)} />}
    >
      <Collapse isOpen={open}>
        <FormGroup label="Designs" className="ffs-fg">
          <div className="ffs-checklist">
            {designs.map((d) => (
              <Checkbox key={d.id} checked={chosen.includes(d.id)} label={d.name} onChange={() => setSel(toggle(chosen, d.id))} />
            ))}
          </div>
        </FormGroup>
        <div className="ffs-row">
          <FormGroup label="Red COAs" className="ffs-fg">
            <HTMLSelect value={coaMode} onChange={(e) => setCoaMode(e.target.value as typeof coaMode)}>
              <option value="standard">standard</option>
              <option value="all">all ({coas.length})</option>
              <option value="pick">pick…</option>
            </HTMLSelect>
          </FormGroup>
          <FormGroup label="Variants" className="ffs-fg">
            <HTMLSelect value={varMode} onChange={(e) => setVarMode(e.target.value as typeof varMode)}>
              <option value="all">all ({nEns})</option>
              <option value="pick">pick…</option>
            </HTMLSelect>
          </FormGroup>
          <FormGroup label="Seeds / cell" className="ffs-fg">
            <NumericInput value={n} min={1} max={500} onValueChange={(v) => setN(Math.max(1, v || 1))} style={{ width: 60 }} />
          </FormGroup>
          <FormGroup label="Fidelity" className="ffs-fg">
            <HTMLSelect value={fid} onChange={(e) => setFid(e.target.value as Fidelity)}>
              <option value="aggregate">aggregate</option>
              <option value="entity">entity</option>
            </HTMLSelect>
          </FormGroup>
        </div>
        {coaMode === "pick" && (
          <div className="ffs-checklist">
            {coas.map((c) => (
              <Checkbox key={c.id} checked={coaPick.includes(c.id)} label={c.name} onChange={() => setCoaPick(toggle(coaPick, c.id))} />
            ))}
          </div>
        )}
        {varMode === "pick" && (
          <div className="ffs-checklist">
            {variants.map((v) => (
              <Checkbox key={v.id} checked={varPick.includes(v.id)} label={v.name} onChange={() => setVarPick(toggle(varPick, v.id))} />
            ))}
          </div>
        )}
        <Switch checked={resil} label="Include resilience & scalability runs (criteria 5 & 6; adds runs)" onChange={() => setResil(!resil)} />
        <ViewerLock>
          <Button
            intent="primary"
            icon="play"
            text={`Launch ${total} runs`}
            disabled={!chosen.length || !nCoa || !nVar || busy}
            loading={busy}
            onClick={async () => {
              setBusy(true);
              await launch({
                design_ids: chosen,
                coa_ids: coaMode === "pick" ? coaPick : coaMode,
                variants: varMode === "pick" ? varPick : "all",
                n_runs: n,
                fidelity: fid,
                include_resilience: resil,
              });
              setBusy(false);
            }}
            data-testid="mc-launch"
          />
        </ViewerLock>
      </Collapse>
    </Section>
  );
}

function Histogram({ d }: { d: DesignMCStats }) {
  const edges = d.histogram?.bins ?? d.histogram?.edges ?? [];
  const counts = d.histogram?.counts ?? [];
  const data = counts.map((c, i) => ({
    x: edges.length > i + 1 ? (edges[i] + edges[i + 1]) / 2 : i,
    range: edges.length > i + 1 ? `${edges[i].toFixed(1)}–${edges[i + 1].toFixed(1)}` : String(i),
    count: c,
  }));
  if (!data.length) return <Empty title="No histogram" />;
  return (
    <ResponsiveContainer width="100%" height={150}>
      <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -18 }} barCategoryGap={2}>
        <CartesianGrid vertical={false} stroke={INK.grid} />
        <XAxis dataKey="x" type="number" domain={["dataMin", "dataMax"]} tickFormatter={(v) => Number(v).toFixed(0)} {...axisProps} />
        <YAxis allowDecimals={false} {...axisProps} />
        <Tooltip {...tooltipStyle} labelFormatter={(_, p) => `score ${p?.[0]?.payload?.range ?? ""}`} formatter={(v) => [v, "runs"]} />
        <ReferenceLine x={d.mean_total} stroke={INK.secondary} strokeDasharray="3 3" label={{ value: "mean", fill: INK.muted, fontSize: 10, position: "top" }} />
        <Bar dataKey="count" fill={SERIES[0]} radius={[3, 3, 0, 0]} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}

function CriteriaRadar({ designs }: { designs: DesignMCStats[] }) {
  const shown = designs.slice(0, 3); // categorical cap for overlapping marks
  const data = Object.keys(CYCLE2_WEIGHTS).map((k) => {
    const row: Record<string, number | string> = { crit: `${CYCLE2_NAMES[k].split(" ")[0]} ${Math.round(CYCLE2_WEIGHTS[k] * 100)}%` };
    shown.forEach((d) => (row[d.design_id] = d.criteria_mean?.[k] ?? 0));
    return row;
  });
  return (
    <ResponsiveContainer width="100%" height={230}>
      <RadarChart data={data} outerRadius="70%" margin={{ top: 4, right: 24, bottom: 4, left: 24 }}>
        <PolarGrid stroke={INK.grid} />
        <PolarAngleAxis dataKey="crit" tick={{ fill: INK.secondary, fontSize: 10 }} />
        <PolarRadiusAxis domain={[0, 100]} tick={{ fill: INK.muted, fontSize: 9 }} axisLine={false} tickCount={3} />
        {shown.map((d, i) => (
          <Radar key={d.design_id} name={d.design_id} dataKey={d.design_id} stroke={SERIES[i]} fill={SERIES[i]} fillOpacity={0.12} strokeWidth={2} isAnimationActive={false} />
        ))}
        <Legend wrapperStyle={{ fontSize: 10, color: INK.secondary }} />
        <Tooltip {...tooltipStyle} formatter={(v) => fmtNum(Number(v))} />
      </RadarChart>
    </ResponsiveContainer>
  );
}

function HeatTable({ title, mc, axis }: { title: string; mc: MCResults; axis: "by_variant" | "by_coa" }) {
  const cols = axis === "by_variant" ? mc.variants : mc.coas;
  const vals = mc.designs.flatMap((d) => cols.map((c) => d[axis]?.[c]?.mean_total).filter((v): v is number => typeof v === "number"));
  if (!cols.length || !vals.length) return null;
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  const norm = (v: number) => (hi > lo ? (v - lo) / (hi - lo) : 0.5);
  return (
    <FigureCard title={title} subtitle={`mean score per cell · colour scale ${lo.toFixed(0)}–${hi.toFixed(0)}`}>
      <div className="ffs-table-wrap">
        <HTMLTable compact className="ffs-table ffs-heat">
          <thead>
            <tr>
              <th>design</th>
              {cols.map((c) => (
                <th key={c} title={c}>
                  {c.length > 12 ? `${c.slice(0, 11)}…` : c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {mc.designs.map((d) => (
              <tr key={d.design_id}>
                <td>{d.design_id}</td>
                {cols.map((c) => {
                  const cell = d[axis]?.[c];
                  const v = cell?.mean_total;
                  if (typeof v !== "number") return <td key={c}>—</td>;
                  const t = norm(v);
                  return (
                    <td key={c} className="num" style={{ background: heatColor(t), color: heatInk(t) }} title={`P(win) ${fmtPct(cell?.p_win)}`}>
                      {v.toFixed(1)}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </HTMLTable>
      </div>
    </FigureCard>
  );
}

function exportCsv(mc: MCResults) {
  const head = ["design_id", "n", "mean_total", "ci95_lo", "ci95_hi", "std_total", "p_win", "worst_variant", "worst_variant_mean", "robust", "three_run_avg_mean", "three_run_avg_std", "three_run_avg_p10", "cost_usd", "converged", ...Object.keys(CYCLE2_WEIGHTS)];
  const rows = mc.designs.map((d) =>
    [d.design_id, d.n, d.mean_total, d.ci95?.[0], d.ci95?.[1], d.std_total, d.p_win, d.worst_variant, d.worst_variant_mean, d.robust, d.three_run_avg_mean, d.three_run_avg_std, d.three_run_avg_p10, d.cost_usd, d.converged, ...Object.keys(CYCLE2_WEIGHTS).map((k) => d.criteria_mean?.[k])].map(csvEscape).join(","),
  );
  downloadText(`mc_${mc.job_id}.csv`, [head.join(","), ...rows].join("\n"), "text/csv");
}

function Results({ mc }: { mc: MCResults }) {
  const focusId = useStore((s) => s.mcFocus);
  const setFocus = useStore((s) => s.setMcFocus);
  const d = mc.designs.find((x) => x.design_id === focusId) ?? mc.designs[0];
  const sorted = useMemo(() => [...mc.designs].sort((a, b) => b.mean_total - a.mean_total), [mc]);
  if (!d) return <Empty title="Results contain no designs" />;
  const pwinCi = (d.extras?.p_win_ci95 as number[] | undefined) ?? undefined;
  return (
    <div data-testid="mc-results">
      <div className="ffs-row ffs-results-head">
        <HTMLSelect value={d.design_id} onChange={(e) => setFocus(e.target.value)} data-testid="mc-focus">
          {mc.designs.map((x) => (
            <option key={x.design_id} value={x.design_id}>
              {x.design_id}
            </option>
          ))}
        </HTMLSelect>
        <span className="ffs-muted ffs-small num">
          job {mc.job_id} · {mc.n_runs_total} runs · {fmtDateTime(mc.created)}
        </span>
        <BpTooltip content="Download comparison table (CSV)" compact>
          <Button small minimal icon="download" onClick={() => exportCsv(mc)} />
        </BpTooltip>
      </div>
      <div className="ffs-stats">
        <Stat label="P(win)" value={fmtPct(d.p_win)} sub={pwinCi ? `95% CI ${fmtPct(pwinCi[0])}–${fmtPct(pwinCi[1])}` : `${d.n} runs`} testId="mc-pwin" />
        <Stat label="Mean score" value={fmtNum(d.mean_total)} sub={`CI ${fmtNum(d.ci95?.[0])}–${fmtNum(d.ci95?.[1])} · σ ${fmtNum(d.std_total)}`} />
        <Stat
          label="3-run average"
          value={fmtNum(d.three_run_avg_mean)}
          sub={`σ ${fmtNum(d.three_run_avg_std)} · P10 ${fmtNum(d.three_run_avg_p10)}`}
          tip="Judges average 3 runs: distribution of 3-run means (σ and 10th percentile = unlucky draw)"
        />
        <Stat label="Worst variant" value={fmtNum(d.worst_variant_mean)} sub={d.worst_variant} />
      </div>
      <div className="ffs-tags">
        <Tag minimal intent={d.robust ? "success" : "warning"} icon={d.robust ? "shield" : "warning-sign"}>
          {d.robust ? "robust: wins worst variant" : "not robust in worst variant"}
        </Tag>
        <Tag minimal intent={d.converged ? "success" : "none"}>{d.converged ? "converged" : "not converged"}</Tag>
        <Tag minimal className="num">cost {fmtUsd(d.cost_usd)}</Tag>
      </div>
      <FigureCard title={`Score distribution · ${d.design_id}`} subtitle="Cycle 2 total score of every simulated battle" help="mc" testId="fig-mc-hist">
        <Histogram d={d} />
      </FigureCard>
      <FigureCard title="Criteria vs Cycle 2 weights" subtitle="0–100 per criterion; radar overlays the other designs in this result" help="mission_accomplishment" testId="fig-mc-radar">
        <CriteriaRadar designs={[d, ...sorted.filter((x) => x.design_id !== d.design_id)]} />
        <HTMLTable compact className="ffs-table">
          <thead>
            <tr>
              <th>criterion</th>
              <th>weight</th>
              <th>score</th>
              <th>weighted</th>
            </tr>
          </thead>
          <tbody>
            {Object.keys(CYCLE2_WEIGHTS).map((k) => (
              <tr key={k}>
                <td>{CYCLE2_NAMES[k]}</td>
                <td className="num">{Math.round(CYCLE2_WEIGHTS[k] * 100)}%</td>
                <td className="num">{fmtNum(d.criteria_mean?.[k])}</td>
                <td className="num">{fmtNum((d.criteria_mean?.[k] ?? 0) * CYCLE2_WEIGHTS[k])}</td>
              </tr>
            ))}
          </tbody>
        </HTMLTable>
      </FigureCard>
      <Section title="Design comparison">
        <div className="ffs-table-wrap">
          <HTMLTable compact interactive className="ffs-table" data-testid="mc-compare">
            <thead>
              <tr>
                <th>design</th>
                <th>mean</th>
                <th>95% CI</th>
                <th>worst var.</th>
                <th>P(win)</th>
                <th>3-avg μ</th>
                <th>3-avg σ</th>
                <th>3-avg P10</th>
                <th>cost</th>
              </tr>
            </thead>
            <tbody>
              {sorted.map((x) => (
                <tr key={x.design_id} onClick={() => setFocus(x.design_id)} className={x.design_id === d.design_id ? "ffs-row-sel" : ""}>
                  <td>
                    {x.design_id} {x.robust && <span title="robust">◆</span>}
                  </td>
                  <td className="num">{fmtNum(x.mean_total)}</td>
                  <td className="num">
                    {fmtNum(x.ci95?.[0])}–{fmtNum(x.ci95?.[1])}
                  </td>
                  <td className="num" title={x.worst_variant}>
                    {fmtNum(x.worst_variant_mean)}
                  </td>
                  <td className="num">{fmtPct(x.p_win)}</td>
                  <td className="num">{fmtNum(x.three_run_avg_mean)}</td>
                  <td className="num">{fmtNum(x.three_run_avg_std)}</td>
                  <td className="num">{fmtNum(x.three_run_avg_p10)}</td>
                  <td className="num">{fmtUsd(x.cost_usd)}</td>
                </tr>
              ))}
            </tbody>
          </HTMLTable>
        </div>
      </Section>
      <HeatTable title="By variant" mc={mc} axis="by_variant" />
      <HeatTable title="By Red COA" mc={mc} axis="by_coa" />
    </div>
  );
}

export default function MonteCarloPanel() {
  const mc = useStore((s) => s.mc);
  const status = useStore((s) => s.latestStatus);
  return (
    <NeedsBackend>
      <div className="ffs-scroll ffs-pad">
        <LaunchForm />
        <JobProgress kind="mc" />
        {mc ? (
          <Results mc={mc} />
        ) : (
          <Empty title={status === "loading" ? "Loading results…" : "No Monte Carlo results yet"} icon="chart">
            Use <b>Quick Start</b> or launch a study above.
          </Empty>
        )}
      </div>
    </NeedsBackend>
  );
}
