import { Button, Collapse, HTMLSelect, HTMLTable, Icon, Spinner, Tag } from "@blueprintjs/core";
import { useMemo, useState } from "react";
import type { DesignMCStats, MCResults } from "../../api/types";
import { CYCLE2_NAMES } from "../../api/types";
import { SUBMETRIC_LABEL } from "../../content/help";
import { fmtNum, fmtPct, fmtUsd } from "../../lib/format";
import { adviseDesign } from "../../lib/advisor";
import { conditionScore, MISSION_CONDITIONS, summarize, type Summary } from "../../lib/summary";
import { useStore } from "../../store";
import { NeedsBackend } from "../common";
import { FigureCard } from "../help/ExportPng";
import { HelpTip } from "../help/HelpTip";
import { CoaBars, CriteriaBars, ScoreHistogram } from "./charts";
import { McSourcePicker, RunMetaLine } from "./McSourcePicker";
import { useMcSource } from "./useMcSource";
import { WhatIf } from "./WhatIf";

const VERDICT: Record<Summary["verdict"], { label: string; icon: "shield" | "warning-sign" | "error"; cls: string }> = {
  strong: { label: "Strong", icon: "shield", cls: "good" },
  mixed: { label: "Mixed", icon: "warning-sign", cls: "warn" },
  weak: { label: "At risk", icon: "error", cls: "bad" },
};

function Kpi({ label, value, sub, help, testId }: { label: string; value: string; sub?: string; help?: string; testId?: string }) {
  return (
    <div className="ffs-kpi" data-testid={testId}>
      <div className="ffs-kpi-label">
        {label} {help && <HelpTip k={help} />}
      </div>
      <div className="ffs-kpi-value num">{value}</div>
      {sub && <div className="ffs-kpi-sub num">{sub}</div>}
    </div>
  );
}

function Conditions({ d }: { d: DesignMCStats }) {
  return (
    <div className="ffs-conditions">
      {MISSION_CONDITIONS.map((c, i) => {
        const v = conditionScore(d, c.subs);
        const cls = v === null ? "" : v >= 0.8 ? "good" : v >= 0.5 ? "warn" : "bad";
        return (
          <div key={c.key} className={`ffs-cond ${cls}`} data-testid={`cond-${c.key}`}>
            <div className="ffs-cond-head">
              <span className="ffs-cond-n">{i + 1}</span>
              <span className="ffs-grow">{c.label}</span>
              <HelpTip k={c.help} />
            </div>
            <div className="ffs-cond-bar">
              <i style={{ width: `${Math.round((v ?? 0) * 100)}%` }} />
            </div>
            <div className="ffs-cond-v num">{v === null ? "not in this result" : `${Math.round(v * 100)}%`}</div>
          </div>
        );
      })}
    </div>
  );
}

function TechDetail({ d, mc }: { d: DesignMCStats; mc: MCResults }) {
  const focusPanel = useStore((s) => s.focusPanel);
  const subs = Object.entries((d.extras?.submetrics_mean ?? {}) as Record<string, number>);
  return (
    <div className="ffs-tech" data-testid="results-tech">
      <div className="ffs-tech-grid">
        <HTMLTable compact className="ffs-table">
          <tbody>
            <tr><td>runs (n)</td><td className="num">{d.n}</td></tr>
            <tr><td>mean total · σ</td><td className="num">{fmtNum(d.mean_total, 2)} · {fmtNum(d.std_total, 2)}</td></tr>
            <tr><td>95% CI of mean <HelpTip k="ci" /></td><td className="num">{fmtNum(d.ci95?.[0], 2)} – {fmtNum(d.ci95?.[1], 2)}</td></tr>
            <tr><td>P(win) 95% CI</td><td className="num">{(d.extras?.p_win_ci95 as number[] | undefined)?.map((x) => fmtPct(x, 1)).join(" – ") ?? "—"}</td></tr>
            <tr><td>3-run avg μ · σ · P10</td><td className="num">{fmtNum(d.three_run_avg_mean)} · {fmtNum(d.three_run_avg_std)} · {fmtNum(d.three_run_avg_p10)}</td></tr>
            <tr><td>worst variant</td><td className="num">{d.worst_variant} ({fmtNum(d.worst_variant_mean)})</td></tr>
            <tr><td>converged</td><td>{d.converged ? "yes" : "no (add repetitions)"}</td></tr>
            <tr><td>force cost</td><td className="num">{fmtUsd(d.cost_usd)}</td></tr>
            <tr><td>mean personnel casualties</td><td className="num">{fmtNum(d.extras?.mean_personnel_cas as number | undefined)}</td></tr>
            <tr><td>source</td><td className="num">{mc.study ?? mc.job_id} · {mc.variants.length} variant(s) · {mc.coas.length} COA(s)</td></tr>
          </tbody>
        </HTMLTable>
        <HTMLTable compact className="ffs-table">
          <thead>
            <tr><th>sub-metric (0–1, higher is better)</th><th>mean</th></tr>
          </thead>
          <tbody>
            {subs.map(([k, v]) => {
              const [crit, name] = k.split("__");
              return (
                <tr key={k}>
                  <td>
                    <span className="ffs-muted">{(CYCLE2_NAMES[crit] ?? crit).split(" ")[0]} · </span>
                    {SUBMETRIC_LABEL[name] ?? name}
                  </td>
                  <td className="num">{fmtNum(v, 2)}</td>
                </tr>
              );
            })}
          </tbody>
        </HTMLTable>
      </div>
      <Button small icon="grouped-bar-chart" text="Open the full Monte Carlo panel (heat maps, launch options, CSV)" onClick={() => focusPanel("mc")} />
    </div>
  );
}

const SEV = { 3: { label: "fix first", intent: "danger" }, 2: { label: "worth fixing", intent: "warning" }, 1: { label: "nice to have", intent: "none" } } as const;

function DesignTips({ d }: { d: DesignMCStats }) {
  const coas = useStore((s) => s.coas);
  const tips = useMemo(() => adviseDesign(d, coas), [d, coas]);
  return (
    <FigureCard title={`Design tips · ${d.design_id}`} subtitle="Plain-English suggestions from this design's weakest results (Red plans, model variants, criteria)" help="design_tips" testId="design-tips">
      <ol className="ffs-tips">
        {tips.map((t, i) => (
          <li key={i} className={`ffs-tip sev${t.severity}`}>
            <div className="ffs-tip-head">
              <b>{t.title}</b> <Tag minimal intent={SEV[t.severity].intent}>{SEV[t.severity].label}</Tag>
            </div>
            <div className="ffs-small ffs-muted">{t.why}</div>
            <div className="ffs-small">
              <b>Try:</b> {t.try}
            </div>
          </li>
        ))}
      </ol>
    </FigureCard>
  );
}

export function ResultsBody({ mc, designId }: { mc: MCResults; designId: string }) {
  const coas = useStore((s) => s.coas);
  const scenario = useStore((s) => s.scenario);
  const [tech, setTech] = useState(false);
  const d = mc.designs.find((x) => x.design_id === designId) ?? mc.designs[0];
  const sum = useMemo(() => (d ? summarize(d, mc, coas, scenario?.objectives) : null), [d, mc, coas, scenario]);
  if (!d || !sum) return null;
  const v = VERDICT[sum.verdict];
  return (
    <>
      <FigureCard title={`Verdict · ${d.design_id}`} testId="results-summary" className={`ffs-verdict ${v.cls}`}>
        <div className="ffs-verdict-row" data-tour="results-summary">
          <div className={`ffs-verdict-badge ${v.cls}`}>
            <Icon icon={v.icon} size={18} />
            <span>{v.label}</span>
          </div>
          <div className="ffs-grow">
            <div className="ffs-verdict-headline" data-testid="results-headline">
              {sum.headline}
            </div>
            <p className="ffs-verdict-text">{sum.sentences.join(" ")}</p>
          </div>
        </div>
        <div className="ffs-kpis">
          <Kpi label="P(win)" value={fmtPct(d.p_win)} sub={`${d.n} battles`} help="pwin" testId="results-pwin" />
          <Kpi label="Mean score" value={fmtNum(d.mean_total)} sub={`95% CI ${fmtNum(d.ci95?.[0], 0)}–${fmtNum(d.ci95?.[1], 0)}`} help="mean_score" />
          <Kpi label="Judges' 3-run avg" value={fmtNum(d.three_run_avg_mean)} sub={`unlucky (P10) ${fmtNum(d.three_run_avg_p10)}`} help="three_run_avg" />
          <Kpi label="Red plans held" value={sum.nCoa ? `${sum.held}/${sum.nCoa}` : "—"} sub={sum.weakest ? `weakest: ${sum.weakest.name}` : undefined} help="coa" />
          <Kpi label="Force cost" value={fmtUsd(d.cost_usd)} sub={d.robust && mc.variants.length > 1 ? "robust across variants" : undefined} help="cost" />
        </div>
      </FigureCard>
      <DesignTips d={d} />
      <WhatIf designId={d.design_id} />
      <FigureCard title="Mission Accomplishment conditions" subtitle="Model proxies for the four conditions in the Evaluation Framework (share of runs / normalised 0–100%)" help="mission_accomplishment" testId="fig-conditions">
        <Conditions d={d} />
      </FigureCard>
      <div className="ffs-fig-grid">
        <FigureCard title="Score by Red plan" subtitle="Mean Cycle 2 score per Red course of action; green = Blue won most runs" help="coa" testId="fig-coa">
          {sum.coaRows.length ? <CoaBars rows={sum.coaRows} /> : <div className="ffs-muted">This result has a single Red plan.</div>}
        </FigureCard>
        <FigureCard title="Per-criterion breakdown" subtitle="Score 0–100 per Cycle 2 criterion; label = points it adds to the total" help="mission_accomplishment" testId="fig-criteria">
          <CriteriaBars d={d} />
        </FigureCard>
      </div>
      <FigureCard title="Score distribution" subtitle="Every simulated battle; shaded band = where the judges' 3-run average will likely fall" help="three_run_avg" testId="fig-hist">
        <ScoreHistogram d={d} />
      </FigureCard>
      <div className="ffs-tech-toggle">
        <Button minimal icon={tech ? "chevron-down" : "chevron-right"} text={tech ? "Hide technical detail" : "Show technical detail (statistics, sub-metrics)"} onClick={() => setTech(!tech)} data-testid="results-tech-toggle" />
      </div>
      <Collapse isOpen={tech}>
        <TechDetail d={d} mc={mc} />
      </Collapse>
    </>
  );
}

export default function ResultsPanel() {
  const mcFocus = useStore((s) => s.mcFocus);
  const setFocus = useStore((s) => s.setMcFocus);
  const goStep = useStore((s) => s.goStep);
  const analysis = useStore((s) => s.analysis);
  const job = useStore((s) => (s.analysis ? s.trackedJobs[s.analysis.jobId] : null));
  const [source, setSource] = useState("latest");
  const { data: mc, loading } = useMcSource(source);
  const designId = mc?.designs.some((d) => d.design_id === mcFocus) ? mcFocus! : mc?.designs[0]?.design_id ?? "";
  const running = job && (job.status === "running" || job.status === "queued");

  return (
    <NeedsBackend>
      <div className="ffs-scroll ffs-pad ffs-results" data-testid="results-panel">
        <div className="ffs-results-bar">
          <div className="ffs-step-intro" style={{ margin: 0 }}>
            <span className="ffs-step-badge">STEP 5</span>
            <div className="ffs-step-title">Results</div>
          </div>
          <span className="ffs-spacer" />
          <McSourcePicker value={source} onChange={setSource} testId="results-source" />
          {mc && mc.designs.length > 1 && (
            <label className="ffs-inline-label">
              Design
              <HTMLSelect value={designId} onChange={(e) => setFocus(e.target.value)} data-testid="results-design">
                {mc.designs.map((d) => (
                  <option key={d.design_id} value={d.design_id}>
                    {d.design_id}
                  </option>
                ))}
              </HTMLSelect>
            </label>
          )}
        </div>
        <RunMetaLine source={source} mc={mc} />
        {running && analysis && (
          <div className="ffs-results-running">
            <Spinner size={16} /> Analysis of <b>{analysis.designId}</b> is running; the results below update when it finishes.
          </div>
        )}
        {loading ? (
          <div className="ffs-center" style={{ height: 200 }}>
            <Spinner size={24} />
          </div>
        ) : mc && designId ? (
          <ResultsBody mc={mc} designId={designId} />
        ) : (
          <div className="ffs-empty-cta" data-testid="results-empty">
            <Icon icon="timeline-bar-chart" size={36} />
            <h3>No results yet</h3>
            <p>Run your design against the Red plans first. It takes about a minute.</p>
            <Button intent="primary" icon="play" text="Go to Run" onClick={() => goStep("run")} />
          </div>
        )}
        {mc && (
          <div className="ffs-muted ffs-small" style={{ marginTop: 8 }}>
            <Tag minimal>{mc.study ?? mc.job_id}</Tag> {mc.n_runs_total} runs · {mc.variants.length} variant(s) · {mc.coas.length} Red plan(s). Next:{" "}
            <button type="button" className="ffs-linklike" onClick={() => goStep("compare")}>
              compare designs
            </button>{" "}
            or{" "}
            <button type="button" className="ffs-linklike" onClick={() => goStep("export")}>
              export for the CONOPS
            </button>
            .
          </div>
        )}
      </div>
    </NeedsBackend>
  );
}
