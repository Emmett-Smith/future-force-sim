import { Button, FormGroup, HTMLSelect, HTMLTable, NumericInput } from "@blueprintjs/core";
import { useCallback, useEffect, useRef, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../../api/client";
import type { SensitivityParam, SensitivityResults, SensitivitySaved } from "../../api/types";
import { INK, SERIES } from "../../lib/colors";
import { fmtNum, fmtWhen } from "../../lib/format";
import { useStore } from "../../store";
import { Empty, NeedsBackend, Section, Stat } from "../common";
import { FigureCard } from "../help/ExportPng";
import { HelpTip } from "../help/HelpTip";
import { JobProgress } from "./JobProgress";
import { ViewerLock } from "../shell/ViewerMode";

const LOW = SERIES[1]; // param at low bound
const HIGH = SERIES[0]; // param at high bound

/** Tornado: bars from baseline to score_low / score_high per parameter (sorted by swing). */
function Tornado({ r }: { r: SensitivityResults }) {
  const ps = [...r.params].sort((a, b) => Math.abs(b.swing) - Math.abs(a.swing)).slice(0, 15);
  const all = ps.flatMap((p) => [p.score_low, p.score_high]).concat(r.baseline_score);
  const lo = Math.min(...all);
  const hi = Math.max(...all);
  const pad = (hi - lo) * 0.05 || 1;
  const x0 = lo - pad;
  const x1 = hi + pad;
  const W = 100;
  const sx = (v: number) => ((v - x0) / (x1 - x0)) * W;
  const rowH = 18;
  const H = ps.length * rowH + 22;
  return (
    <div className="ffs-tornado" data-testid="tornado">
      <svg width="100%" height={H} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none">
        {ps.map((p, i) => {
          const y = i * rowH + 3;
          const bar = (v: number, c: string) => {
            const a = sx(Math.min(v, r.baseline_score));
            const b = sx(Math.max(v, r.baseline_score));
            return <rect x={a} y={y} width={Math.max(0.3, b - a)} height={rowH - 6} fill={c} rx={0.6} />;
          };
          return (
            <g key={p.param}>
              <title>{`${p.assumption} ${p.param}: low ${p.low} → ${fmtNum(p.score_low)}, high ${p.high} → ${fmtNum(p.score_high)}`}</title>
              {bar(p.score_low, LOW)}
              {bar(p.score_high, HIGH)}
            </g>
          );
        })}
        <line x1={sx(r.baseline_score)} x2={sx(r.baseline_score)} y1={0} y2={H - 18} stroke={INK.secondary} strokeWidth={0.3} />
      </svg>
      <div className="ffs-tornado-labels" style={{ height: H }}>
        {ps.map((p, i) => (
          <div key={p.param} style={{ top: i * rowH, height: rowH }} title={`${p.assumption} · ${p.description} (${p.param})`}>
            <span className="num">{p.assumption}</span> <span className="ffs-muted">{p.description || p.param}</span>
          </div>
        ))}
      </div>
      <div className="ffs-tornado-axis num ffs-muted">
        <span>{fmtNum(x0)}</span>
        <span>baseline {fmtNum(r.baseline_score)}</span>
        <span>{fmtNum(x1)}</span>
      </div>
      <div className="ffs-legend-inline">
        <span>
          <i style={{ background: LOW }} /> parameter at low bound
        </span>
        <span>
          <i style={{ background: HIGH }} /> parameter at high bound
        </span>
      </div>
    </div>
  );
}

function hasSobol(r: SensitivityResults | null | undefined): boolean {
  return !!r && r.params.some((p) => p.S1 !== null && p.S1 !== undefined);
}

/** Saved sensitivity results + a loader cache (newest first). */
function useSavedSensitivity() {
  const [list, setList] = useState<SensitivitySaved[]>([]);
  const [cache, setCache] = useState<Record<string, SensitivityResults>>({});
  useEffect(() => {
    void api.sensitivitySaved().then(setList).catch(() => setList([]));
  }, []);
  const asked = useRef(new Set<string>());
  const load = useCallback((name: string) => {
    if (asked.current.has(name)) return;
    asked.current.add(name);
    void api
      .sensitivitySavedOne(name)
      .then((r) => setCache((c) => ({ ...c, [name]: r })))
      .catch(() => asked.current.delete(name));
  }, []);
  return { list, cache, load };
}

function SobolBars({ ps }: { ps: SensitivityParam[] }) {
  const data = ps.filter((p) => p.S1 !== null || p.ST !== null).slice(0, 15).map((p) => ({ name: p.assumption || p.param, S1: p.S1 ?? 0, ST: p.ST ?? 0 }));
  if (!data.length) return <div className="ffs-muted ffs-small">Sobol indices appear when the study uses method = sobol.</div>;
  return (
    <ResponsiveContainer width="100%" height={Math.max(140, data.length * 20 + 40)}>
      <BarChart data={data} layout="vertical" margin={{ top: 4, right: 12, bottom: 0, left: 10 }} barGap={2}>
        <CartesianGrid horizontal={false} stroke={INK.grid} />
        <XAxis type="number" domain={[0, "auto"]} stroke={INK.axis} tick={{ fill: INK.muted, fontSize: 10 }} />
        <YAxis type="category" dataKey="name" width={70} stroke={INK.axis} tick={{ fill: INK.secondary, fontSize: 10 }} />
        <Tooltip contentStyle={{ background: "#252a31", border: "1px solid #404854", fontSize: 11 }} formatter={(v) => fmtNum(Number(v), 3)} />
        <Legend wrapperStyle={{ fontSize: 10 }} />
        <Bar dataKey="S1" fill={SERIES[0]} radius={[0, 3, 3, 0]} isAnimationActive={false} />
        <Bar dataKey="ST" fill={SERIES[2]} radius={[0, 3, 3, 0]} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export default function SensitivityPanel() {
  const r = useStore((s) => s.sens);
  const designs = useStore((s) => s.designs);
  const launch = useStore((s) => s.launchSensitivity);
  const sourceId = useStore((s) => s.builderSourceId);
  const [design, setDesign] = useState("");
  const [method, setMethod] = useState<"oat" | "sobol">("oat");
  const [nBase, setNBase] = useState(64);
  const [rpp, setRpp] = useState(2);
  const d = design || sourceId || designs[0]?.id || "";
  const saved = useSavedSensitivity();
  const [src, setSrc] = useState("latest");
  const shown: SensitivityResults | null = src === "latest" ? r : saved.cache[src] ?? null;
  // Sobol card: the shown result's own indices, else the newest saved Sobol study (same design first)
  const sobolSrc = hasSobol(shown)
    ? null
    : (saved.list.find((x) => x.method === "sobol" && x.design_id === shown?.design_id) ?? saved.list.find((x) => x.method === "sobol")) ?? null;
  const { load } = saved;
  useEffect(() => {
    if (src !== "latest") load(src);
    if (sobolSrc) load(sobolSrc.name);
  }, [src, sobolSrc, load]);
  const sobolData = hasSobol(shown) ? shown : sobolSrc ? saved.cache[sobolSrc.name] ?? null : null;
  return (
    <NeedsBackend>
      <div className="ffs-scroll ffs-pad">
        <Section title="Launch sensitivity study">
          <div className="ffs-row">
            <FormGroup label="Design" className="ffs-fg ffs-grow">
              <HTMLSelect fill value={d} onChange={(e) => setDesign(e.target.value)}>
                {designs.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.name}
                  </option>
                ))}
              </HTMLSelect>
            </FormGroup>
            <FormGroup label="Method" className="ffs-fg">
              <HTMLSelect value={method} onChange={(e) => setMethod(e.target.value as "oat" | "sobol")}>
                <option value="oat">OAT (tornado)</option>
                <option value="sobol">Sobol</option>
              </HTMLSelect>
            </FormGroup>
            {method === "sobol" && (
              <FormGroup label="N base" className="ffs-fg">
                <NumericInput value={nBase} min={8} onValueChange={(v) => setNBase(v || 64)} style={{ width: 60 }} />
              </FormGroup>
            )}
            <FormGroup label="Runs/pt" className="ffs-fg">
              <NumericInput value={rpp} min={1} onValueChange={(v) => setRpp(v || 1)} style={{ width: 50 }} />
            </FormGroup>
          </div>
          <ViewerLock>
            <Button intent="primary" icon="play" text="Launch" disabled={!d} onClick={() => void launch({ design_id: d, method, n_base: nBase, runs_per_point: rpp, coa_ids: "standard" })} />
          </ViewerLock>
        </Section>
        <JobProgress kind="sensitivity" />
        {(r || saved.list.length > 0) && (
          <div className="ffs-results-bar" style={{ marginTop: 8 }}>
            <label className="ffs-inline-label">
              Result
              <HTMLSelect value={src} onChange={(e) => setSrc(e.target.value)} data-testid="sens-source">
                <option value="latest">Newest study{r ? ` (${r.design_id} · ${r.method.toUpperCase()})` : ""}</option>
                {saved.list.map((x) => (
                  <option key={x.name} value={x.name}>
                    {x.design_id} · {x.method.toUpperCase()} · {x.n_params} assumptions · {fmtWhen(x.modified)}
                  </option>
                ))}
              </HTMLSelect>
            </label>
            <HelpTip k="sensitivity" />
          </div>
        )}
        {!shown ? (
          <Empty title="No sensitivity results yet" icon="horizontal-bar-chart">
            Pick a design above and press Launch: it varies each uncertain assumption between its bounds to show which ones move the score.
          </Empty>
        ) : (
          <>
            <div className="ffs-stats">
              <Stat label="Baseline score" value={fmtNum(shown.baseline_score)} sub={`${shown.design_id} · ${shown.method}`} />
              <Stat label="Parameters" value={shown.params.length} sub={`top swing ${fmtNum(shown.params[0]?.swing)}`} />
            </div>
            <FigureCard title="Tornado: score at each assumption's low / high value" subtitle="Widest bars = the assumptions the result depends on most" help="oat" testId="fig-tornado">
              <Tornado r={shown} />
            </FigureCard>
            <FigureCard
              title="Sobol indices"
              subtitle={`S1 = share of score variance from this assumption alone; ST = including interactions${sobolData && sobolData !== shown ? ` · from the ${sobolData.design_id} Sobol study` : ""}`}
              help="sobol"
              testId="fig-sobol"
            >
              <SobolBars ps={[...(sobolData ?? shown).params].sort((a, b) => (b.ST ?? 0) - (a.ST ?? 0))} />
            </FigureCard>
            <Section title="Assumptions ranked by impact">
              <div className="ffs-table-wrap">
                <HTMLTable compact striped className="ffs-table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>ID</th>
                      <th>assumption</th>
                      <th>range</th>
                      <th>swing</th>
                    </tr>
                  </thead>
                  <tbody>
                    {shown.params.map((p, i) => (
                      <tr key={p.param}>
                        <td className="num">{i + 1}</td>
                        <td className="num">{p.assumption}</td>
                        <td>
                          {p.description} <span className="ffs-muted num">({p.param})</span>
                        </td>
                        <td className="num">
                          {p.low}–{p.high}
                        </td>
                        <td className="num">{fmtNum(p.swing)}</td>
                      </tr>
                    ))}
                  </tbody>
                </HTMLTable>
              </div>
            </Section>
          </>
        )}
      </div>
    </NeedsBackend>
  );
}
