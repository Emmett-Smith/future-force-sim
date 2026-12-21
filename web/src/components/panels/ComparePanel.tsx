import { Button, Checkbox, HTMLTable, Icon, Spinner, Tag } from "@blueprintjs/core";
import { useEffect, useMemo, useRef, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../../api/client";
import type { DesignMCStats, DesignOut } from "../../api/types";
import { CYCLE2_NAMES, CYCLE2_WEIGHTS } from "../../api/types";
import { INK, SERIES } from "../../lib/colors";
import { fmtNum, fmtPct, fmtUsd } from "../../lib/format";
import { verdictOf } from "../../lib/summary";
import { useStore } from "../../store";
import { NeedsBackend } from "../common";
import { FigureCard } from "../help/ExportPng";
import { HelpTip } from "../help/HelpTip";
import { axisProps, tooltipStyle } from "./chartStyle";
import { McSourcePicker, RunMetaLine } from "./McSourcePicker";
import { studyLabel, useMcSource } from "./useMcSource";

type Row = { label: string; help?: string; get: (d: DesignMCStats) => number | undefined; fmt: (v: number | undefined) => string; better: "high" | "low" };

const ROWS: Row[] = [
  { label: "P(win)", help: "pwin", get: (d) => d.p_win, fmt: (v) => fmtPct(v), better: "high" },
  { label: "Mean Cycle 2 score", help: "mean_score", get: (d) => d.mean_total, fmt: (v) => fmtNum(v), better: "high" },
  { label: "Judges' 3-run avg", help: "three_run_avg", get: (d) => d.three_run_avg_mean, fmt: (v) => fmtNum(v), better: "high" },
  { label: "Unlucky 3-run (P10)", help: "three_run_avg", get: (d) => d.three_run_avg_p10, fmt: (v) => fmtNum(v), better: "high" },
  { label: "Worst-variant mean", help: "worst_variant", get: (d) => d.worst_variant_mean, fmt: (v) => fmtNum(v), better: "high" },
  ...Object.keys(CYCLE2_WEIGHTS).map<Row>((k) => ({
    label: `${CYCLE2_NAMES[k]} (${Math.round(CYCLE2_WEIGHTS[k] * 100)}%)`,
    help: k,
    get: (d) => d.criteria_mean?.[k],
    fmt: (v) => fmtNum(v),
    better: "high",
  })),
  { label: "Personnel casualties (mean)", help: "human_risk_survivability", get: (d) => d.extras?.mean_personnel_cas as number | undefined, fmt: (v) => fmtNum(v), better: "low" },
  { label: "Force cost", help: "cost", get: (d) => d.cost_usd, fmt: (v) => fmtUsd(v), better: "low" },
];

function useDesignDetails(ids: string[]): Record<string, DesignOut | null> {
  const [m, setM] = useState<Record<string, DesignOut | null>>({});
  const requested = useRef(new Set<string>());
  useEffect(() => {
    ids.filter((id) => !requested.current.has(id)).forEach((id) => {
      requested.current.add(id);
      api
        .design(id)
        .then((d) => setM((o) => ({ ...o, [id]: d })))
        .catch(() => setM((o) => ({ ...o, [id]: null })));
    });
  }, [ids]);
  return m;
}

function CompositionDiff({ ids }: { ids: string[] }) {
  const details = useDesignDetails(ids);
  const catalogById = useStore((s) => s.catalogById);
  const rows = useMemo(() => {
    const qty: Record<string, Record<string, number>> = {};
    ids.forEach((id) => {
      (details[id]?.design.elements ?? []).forEach((e) => {
        qty[e.platform] = qty[e.platform] ?? {};
        qty[e.platform][id] = (qty[e.platform][id] ?? 0) + e.quantity;
      });
    });
    return Object.entries(qty)
      .map(([p, q]) => {
        const vals = ids.map((id) => q[id] ?? 0);
        return { p, q, differs: new Set(vals).size > 1, spread: Math.max(...vals) - Math.min(...vals) };
      })
      .sort((a, b) => Number(b.differs) - Number(a.differs) || b.spread - a.spread || a.p.localeCompare(b.p));
  }, [ids, details]);
  const [all, setAll] = useState(false);
  const missing = ids.filter((id) => details[id] === null);
  if (ids.some((id) => !(id in details))) return <Spinner size={16} />;
  const shown = all ? rows : rows.filter((r) => r.differs);
  return (
    <>
      {missing.length > 0 && <div className="ffs-muted ffs-small">Composition not available for {missing.join(", ")} (generated design without a saved file).</div>}
      <div className="ffs-table-wrap">
        <HTMLTable compact className="ffs-table" data-testid="compare-composition">
          <thead>
            <tr>
              <th>platform</th>
              {ids.map((id, i) => (
                <th key={id} style={{ color: SERIES[i] }}>{id}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.p} className={r.differs ? "ffs-diff-row" : ""}>
                <td>
                  {catalogById[r.p]?.name ?? r.p}
                  {catalogById[r.p] && !catalogById[r.p].crewed && <Tag minimal className="ffs-tag-xs">uncrewed</Tag>}
                </td>
                {ids.map((id) => (
                  <td key={id} className="num">{r.q[id] ?? "·"}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </HTMLTable>
      </div>
      <Button small minimal text={all ? "Show only differences" : `Show all ${rows.length} platforms`} onClick={() => setAll(!all)} />
    </>
  );
}

export default function ComparePanel() {
  const studies = useStore((s) => s.studies);
  const compareIds = useStore((s) => s.compareIds);
  const compareSource = useStore((s) => s.compareSource);
  const setCompare = useStore((s) => s.setCompare);
  const goStep = useStore((s) => s.goStep);
  const loadIntoBuilder = useStore((s) => s.loadDesignIntoBuilder);
  const officialActive = useStore((s) => !!s.scenario && !s.scenario.notional);
  // default source: a multi-design study for the active scenario (official studies are named
  // *official*), the one with the most designs (newest on ties); else the newest result
  const defaultSource = useMemo(() => {
    const multi = studies.filter((s) => s.designs.length > 1);
    const forScenario = multi.filter((s) => s.study.includes("official") === officialActive);
    const pool = forScenario.length ? forScenario : multi;
    const best = [...pool].sort((a, b) => b.designs.length - a.designs.length)[0];
    return best ? best.study : "latest";
  }, [studies, officialActive]);
  const source = compareSource === "latest" && defaultSource !== "latest" && !compareIds.length ? defaultSource : compareSource;
  const { data: mc, loading } = useMcSource(source);
  const avail = mc?.designs ?? [];
  const ids = compareIds.filter((id) => avail.some((d) => d.design_id === id));
  const chosen = ids.length ? ids : [...avail].sort((a, b) => b.mean_total - a.mean_total).slice(0, Math.min(3, avail.length)).map((d) => d.design_id);
  const ds = chosen.map((id) => avail.find((d) => d.design_id === id)!).filter(Boolean);
  const toggle = (id: string) => {
    const next = chosen.includes(id) ? chosen.filter((x) => x !== id) : [...chosen, id];
    if (next.length <= 4) setCompare(next, source);
  };
  const critData = Object.keys(CYCLE2_WEIGHTS).map((k) => {
    const row: Record<string, string | number> = { crit: `${CYCLE2_NAMES[k].split(" ")[0]} ${Math.round(CYCLE2_WEIGHTS[k] * 100)}%` };
    ds.forEach((d) => (row[d.design_id] = d.criteria_mean?.[k] ?? 0));
    return row;
  });

  return (
    <NeedsBackend>
      <div className="ffs-scroll ffs-pad" data-testid="compare-panel">
        <div className="ffs-results-bar">
          <div className="ffs-step-intro" style={{ margin: 0 }}>
            <span className="ffs-step-badge">STEP 6</span>
            <div className="ffs-step-title">Compare designs</div>
          </div>
          <span className="ffs-spacer" />
          <McSourcePicker value={source} onChange={(v) => setCompare([], v)} testId="compare-source" />
        </div>
        <RunMetaLine source={source} mc={mc} />
        {loading ? (
          <Spinner size={20} />
        ) : avail.length < 2 ? (
          <div className="ffs-empty-cta">
            <Icon icon="comparison" size={36} />
            <h3>Need at least two designs</h3>
            <p>Pick a data source with several designs above (e.g. a production study), or run the Monte Carlo detail panel with several designs selected.</p>
            <Button icon="play" text="Go to Run" onClick={() => goStep("run")} />
          </div>
        ) : (
          <>
            <div className="ffs-chips" data-testid="compare-picker">
              <span className="ffs-muted ffs-small">Pick 2–4:</span>
              {avail.map((d) => (
                <Checkbox
                  key={d.design_id}
                  inline
                  checked={chosen.includes(d.design_id)}
                  label={d.design_id}
                  onChange={() => toggle(d.design_id)}
                  disabled={!chosen.includes(d.design_id) && chosen.length >= 4}
                  data-testid={`compare-pick-${d.design_id}`}
                />
              ))}
            </div>
            <FigureCard title="Design comparison" subtitle={`${studyLabel(source)} · best value in each row highlighted`} testId="fig-compare">
              <div className="ffs-table-wrap">
                <HTMLTable compact className="ffs-table ffs-compare-table" data-testid="compare-table">
                  <thead>
                    <tr>
                      <th />
                      {ds.map((d, i) => (
                        <th key={d.design_id}>
                          <span className="ffs-swatch" style={{ background: SERIES[i] }} />
                          {d.design_id}
                          <Tag minimal className="ffs-tag-xs" intent={verdictOf(d) === "strong" ? "success" : verdictOf(d) === "mixed" ? "warning" : "danger"}>
                            {verdictOf(d)}
                          </Tag>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {ROWS.map((r) => {
                      const vals = ds.map((d) => r.get(d));
                      const nums = vals.filter((v): v is number => typeof v === "number");
                      const best = nums.length ? (r.better === "high" ? Math.max(...nums) : Math.min(...nums)) : undefined;
                      return (
                        <tr key={r.label}>
                          <td>
                            {r.label} {r.help && <HelpTip k={r.help} />}
                          </td>
                          {vals.map((v, i) => (
                            <td key={i} className={`num ${v !== undefined && v === best && ds.length > 1 ? "ffs-best" : ""}`}>
                              {r.fmt(v)}
                            </td>
                          ))}
                        </tr>
                      );
                    })}
                    <tr>
                      <td />
                      {ds.map((d) => (
                        <td key={d.design_id} data-no-export="1">
                          <Button
                            small
                            minimal
                            icon="build"
                            text="Open in builder"
                            onClick={() => {
                              void loadIntoBuilder(d.design_id).then((x) => x && goStep("builder"));
                            }}
                          />
                        </td>
                      ))}
                    </tr>
                  </tbody>
                </HTMLTable>
              </div>
            </FigureCard>
            <FigureCard title="Criteria side by side" subtitle="Cycle 2 criterion scores (0–100)" testId="fig-compare-criteria">
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={critData} margin={{ top: 8, right: 12, bottom: 4, left: -10 }} barGap={2}>
                  <CartesianGrid vertical={false} stroke={INK.grid} />
                  <XAxis dataKey="crit" {...axisProps} interval={0} />
                  <YAxis domain={[0, 100]} {...axisProps} />
                  <Tooltip {...tooltipStyle} formatter={(v) => fmtNum(Number(v))} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  {ds.map((d, i) => (
                    <Bar key={d.design_id} dataKey={d.design_id} fill={SERIES[i]} isAnimationActive={false} radius={[2, 2, 0, 0]} />
                  ))}
                </BarChart>
              </ResponsiveContainer>
            </FigureCard>
            <FigureCard title="Composition differences" subtitle="Platform quantities; rows that differ first" testId="fig-compare-composition">
              <CompositionDiff ids={chosen} />
            </FigureCard>
          </>
        )}
      </div>
    </NeedsBackend>
  );
}
