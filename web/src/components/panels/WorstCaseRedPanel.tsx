import { HTMLTable, Icon, SegmentedControl, Spinner, Tag } from "@blueprintjs/core";
import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { AdaptiveResult } from "../../api/types";
import { INK, SERIES, STATUS } from "../../lib/colors";
import { fmtNum, fmtPct } from "../../lib/format";
import { useStore } from "../../store";
import { NeedsBackend } from "../common";
import { FigureCard } from "../help/ExportPng";
import { HelpTip } from "../help/HelpTip";
import { axisProps, tooltipStyle } from "./chartStyle";

function CoaFacts({ r }: { r: AdaptiveResult }) {
  const c = r.worst_coa;
  if (!c) return <div className="ffs-muted">No worst-case plan recorded.</div>;
  return (
    <div className="ffs-coa-grid num ffs-worst-facts">
      <span>Main axis</span>
      <span>{c.main_axis}</span>
      <span>Force split</span>
      <span>
        {Object.entries(c.force_split)
          .map(([k, v]) => `${k.replace("AA_", "")} ${fmtPct(v)}`)
          .join(" · ")}
        {c.reserve_fraction !== undefined && ` · reserve ${fmtPct(c.reserve_fraction)}`}
      </span>
      <span>Timing</span>
      <span>
        H+{c.h_hour_h}h · {c.attack_type} · prep fires {c.prep_fires_h ?? 0}h
      </span>
      <span>EW / UAS / cyber</span>
      <span>
        {fmtPct(c.ew_intensity)} / {fmtPct(c.uas_intensity)} / {fmtPct(c.cyber_intensity)}
      </span>
      {c.feint && (
        <>
          <span>Feint</span>
          <span>
            {c.feint.route} ({fmtPct(c.feint.fraction)})
          </span>
        </>
      )}
    </div>
  );
}

/** results/adaptive -> notional scenario; results/adaptive_official -> official package scenario. */
function adaptiveSetLabel(set: string): string {
  if (set === "adaptive") return "Notional scenario";
  if (set === "adaptive_official") return "Official scenario";
  return set.replace(/^adaptive_/, "").replace(/_/g, " ");
}

export default function WorstCaseRedPanel() {
  const allRows = useStore((s) => s.adaptive);
  const status = useStore((s) => s.adaptiveStatus);
  const load = useStore((s) => s.loadAdaptive);
  const official = useStore((s) => !!s.scenario && !s.scenario.notional);
  const [sel, setSel] = useState<string | null>(null);
  const [setPick, setSetPick] = useState<string | null>(null);
  useEffect(() => {
    if (status === "idle") void load();
  }, [status, load]);
  const sets = useMemo(() => [...new Set(allRows.map((r) => r.set))].sort((a, b) => Number(b.includes("official")) - Number(a.includes("official"))), [allRows]);
  // default: the search for the scenario that is active (official -> adaptive_official)
  const activeSet = setPick && sets.includes(setPick) ? setPick : sets.find((x) => x.includes("official") === official) ?? sets[0] ?? "";
  const rows = useMemo(() => allRows.filter((r) => r.set === activeSet), [allRows, activeSet]);
  const data = useMemo(
    () =>
      [...rows]
        .sort((a, b) => b.worst_score - a.worst_score)
        .map((r) => ({ key: `${r.set}/${r.design}`, design: r.design, standard: r.standard_score, worst: r.worst_score, drop: r.standard_score - r.worst_score })),
    [rows],
  );
  const cur = rows.find((r) => `${r.set}/${r.design}` === sel) ?? rows.find((r) => `${r.set}/${r.design}` === data[0]?.key);

  return (
    <NeedsBackend>
      <div className="ffs-scroll ffs-pad" data-testid="worstred-panel">
        <div className="ffs-panel-intro">
          <Icon icon="warning-sign" /> An automated search tries many Red plans (axis, timing, EW, drones) to find the one that hurts each
          design most. <HelpTip k="worst_case_red" />
        </div>
        {sets.length > 1 && (
          <div className="ffs-results-bar">
            <span className="ffs-inline-label">Searched on</span>
            <SegmentedControl
              small
              value={activeSet}
              onValueChange={(v) => {
                setSetPick(v);
                setSel(null);
              }}
              options={sets.map((x) => ({ value: x, label: adaptiveSetLabel(x) }))}
              data-testid="worstred-set"
            />
            <span className="ffs-muted ffs-small">results/{activeSet}/ · {rows.length} designs</span>
          </div>
        )}
        {status === "loading" && <Spinner size={20} />}
        {status !== "loading" && !rows.length && (
          <div className="ffs-empty-cta">
            <Icon icon="search" size={32} />
            <h3>No worst-case Red searches yet</h3>
            <p>
              Run <code>scripts/adaptive_red.py</code> (or <code>make</code> production) to search for each design&apos;s worst Red plan; results land in{" "}
              <code>results/adaptive/</code> and appear here.
            </p>
          </div>
        )}
        {rows.length > 0 && (
          <>
            <FigureCard title={`Standard vs worst-case Red · ${adaptiveSetLabel(activeSet)}`} subtitle="Mean Cycle 2 score against the standard Red plan and against the worst plan the search found" testId="fig-worstred">
              <ResponsiveContainer width="100%" height={Math.max(160, 34 * data.length + 40)}>
                <BarChart data={data} layout="vertical" margin={{ top: 4, right: 30, bottom: 4, left: 8 }} onClick={(e) => e?.activeLabel && setSel(data.find((d) => d.design === e.activeLabel)?.key ?? null)}>
                  <CartesianGrid horizontal={false} stroke={INK.grid} />
                  <XAxis type="number" domain={[0, 100]} {...axisProps} />
                  <YAxis type="category" dataKey="design" width={170} {...axisProps} tick={{ fill: INK.secondary, fontSize: 11 }} />
                  <Tooltip {...tooltipStyle} formatter={(v) => fmtNum(Number(v))} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar dataKey="standard" name="vs standard Red" fill={SERIES[0]} isAnimationActive={false} barSize={10} />
                  <Bar dataKey="worst" name="vs worst-case Red" fill={STATUS.critical} isAnimationActive={false} barSize={10} />
                </BarChart>
              </ResponsiveContainer>
            </FigureCard>
            <HTMLTable compact interactive className="ffs-table" data-testid="worstred-table">
              <thead>
                <tr>
                  <th>design</th>
                  <th>standard</th>
                  <th>worst</th>
                  <th>drop</th>
                  <th>worst plan</th>
                </tr>
              </thead>
              <tbody>
                {data.map((d) => {
                  const r = rows.find((x) => `${x.set}/${x.design}` === d.key)!;
                  return (
                    <tr key={d.key} onClick={() => setSel(d.key)} className={cur && `${cur.set}/${cur.design}` === d.key ? "ffs-row-sel" : ""}>
                      <td>{d.design}</td>
                      <td className="num">{fmtNum(d.standard)}</td>
                      <td className="num">{fmtNum(d.worst)}</td>
                      <td className="num">
                        <Tag minimal intent={d.drop > 15 ? "danger" : d.drop > 7 ? "warning" : "success"}>−{fmtNum(d.drop)}</Tag>
                      </td>
                      <td className="ffs-small">
                        {r.worst_coa ? `${r.worst_coa.main_axis.replace("AA_", "")} · ${r.worst_coa.attack_type} · H+${r.worst_coa.h_hour_h}h` : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </HTMLTable>
            {cur && (
              <FigureCard title={`Worst-case search · ${cur.design}`} subtitle={`${cur.evaluations} Red plans tried × ${cur.seeds_per_eval} seeds; line = lowest score found so far`} testId="fig-worstred-search">
                <div className="ffs-fig-grid">
                  <ResponsiveContainer width="100%" height={200}>
                    <LineChart data={cur.history} margin={{ top: 8, right: 12, bottom: 16, left: -10 }}>
                      <CartesianGrid stroke={INK.grid} />
                      <XAxis dataKey="eval" {...axisProps} label={{ value: "Red plan tried", position: "insideBottom", offset: -8, fill: INK.muted, fontSize: 11 }} />
                      <YAxis domain={["auto", "auto"]} {...axisProps} />
                      <Tooltip {...tooltipStyle} formatter={(v) => fmtNum(Number(v))} labelFormatter={(l, p) => `#${l} ${p?.[0]?.payload?.coa_id ?? ""}`} />
                      <Line dataKey="score" stroke={SERIES[0]} dot={{ r: 2 }} strokeWidth={1} isAnimationActive={false} name="score" />
                      <Line dataKey="best" stroke={STATUS.critical} dot={false} strokeWidth={2} type="stepAfter" isAnimationActive={false} name="worst so far" />
                    </LineChart>
                  </ResponsiveContainer>
                  <div>
                    <div className="ffs-figure-sub" style={{ marginBottom: 6 }}>
                      The plan that hurt this design most:
                    </div>
                    <CoaFacts r={cur} />
                  </div>
                </div>
              </FigureCard>
            )}
          </>
        )}
      </div>
    </NeedsBackend>
  );
}
