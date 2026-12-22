import { Button, Callout, Collapse, FormGroup, HTMLSelect, ProgressBar, SegmentedControl, Tag } from "@blueprintjs/core";
import { useState } from "react";
import { useStore } from "../../store";
import { ANALYSIS_DEFAULTS, mcHasDesign } from "../../store/workstationSlice";
import { VIEWER } from "../../api/viewer";
import { NeedsBackend, Section } from "../common";
import { HelpTip, Hint } from "../help/HelpTip";
import { SavedReplays } from "./SavedReplays";
import { ViewerLock } from "../shell/ViewerMode";

const RUNS_PER_MIN = 45; // conservative observed aggregate throughput on a laptop with another job running

export default function RunPanel() {
  const builder = useStore((s) => s.builder);
  const builderSourceId = useStore((s) => s.builderSourceId);
  const dirty = useStore((s) => s.builderDirty);
  const designs = useStore((s) => s.designs);
  const coas = useStore((s) => s.coas);
  const variants = useStore((s) => s.variants);
  const scenario = useStore((s) => s.scenario);
  const runAnalysis = useStore((s) => s.runAnalysis);
  const analysis = useStore((s) => s.analysis);
  const job = useStore((s) => (s.analysis ? s.trackedJobs[s.analysis.jobId] : null));
  const mc = useStore((s) => s.mc);
  const goStep = useStore((s) => s.goStep);
  const rs = useStore((s) => s.runSettings);
  const setRs = useStore((s) => s.setRunSettings);
  const startReplay = useStore((s) => s.startReplay);
  const phase = useStore((s) => s.runPhase);
  const focusPanel = useStore((s) => s.focusPanel);
  const expert = useStore((s) => s.expertMode);
  const overrides = useStore((s) => s.paramOverrides);

  const [open, setOpen] = useState(false);
  const [coaMode, setCoaMode] = useState<"all" | "standard">("all");
  const [varMode, setVarMode] = useState<"baseline" | "all">("baseline");
  const [seeds, setSeeds] = useState(ANALYSIS_DEFAULTS.seeds);
  const [busy, setBusy] = useState(false);

  const nCoa = coaMode === "all" ? Math.max(1, coas.length) : 1;
  const nVar = varMode === "all" ? Math.max(1, variants.filter((v) => !v.excursion).length) : 1;
  const total = nCoa * nVar * seeds;
  const minutes = Math.max(0.5, total / RUNS_PER_MIN);
  const running = job && (job.status === "running" || job.status === "queued");
  const finished = job?.status === "done" && analysis && mcHasDesign(mc, analysis.designId);
  const designName = builder?.name ?? designs.find((d) => d.id === "baseline_balanced")?.name ?? designs[0]?.name ?? "sample design";
  const replayCoa = rs.coaMode === "specific" && rs.coaId ? rs.coaId : scenario?.standard_coa ?? "";
  const nOverrides = Object.keys(overrides).length;

  const go = async () => {
    setBusy(true);
    await runAnalysis({ coas: coaMode, variants: varMode === "all" ? "all" : ["baseline"], seeds });
    setBusy(false);
  };

  return (
    <NeedsBackend>
      <div className="ffs-scroll ffs-pad" data-testid="run-panel">
        <div className="ffs-step-intro">
          <span className="ffs-step-badge">STEP 4</span>
          <div>
            <div className="ffs-step-title">Run the simulation</div>
            <div className="ffs-muted">One click tests your design against every Red plan.</div>
          </div>
        </div>

        <div className="ffs-runcard" data-tour="run-analysis">
          <div className="ffs-runcard-grid">
            <span className="ffs-muted">Blue force</span>
            <span>
              <b>{designName}</b>
              {builder && (dirty || !builderSourceId) && (
                <Tag minimal intent="warning" style={{ marginLeft: 6 }}>
                  unsaved edits: saved first
                </Tag>
              )}
            </span>
            <span className="ffs-muted">
              Red plans <HelpTip k="coa" />
            </span>
            <span>{coaMode === "all" ? `all ${coas.length || "?"} courses of action` : `standard plan only (${scenario?.standard_coa ?? "?"})`}</span>
            <span className="ffs-muted">
              Repetitions <HelpTip k="seeds" />
            </span>
            <span className="num">
              {seeds} per plan{varMode === "all" ? ` × ${nVar} model variants` : ""} = <b>{total} battles</b> · ~{minutes < 1.5 ? "1 min" : `${Math.round(minutes)} min`}
            </span>
          </div>
          <Hint k="run_analysis" placement="top">
            <ViewerLock fill>
              <Button
                large
                fill
                intent="primary"
                icon="play"
                text={running ? "Running…" : finished ? "Run analysis again" : "Run analysis"}
                loading={busy}
                disabled={!!running}
                onClick={() => void go()}
                data-testid="run-analysis"
                className="ffs-run-btn"
              />
            </ViewerLock>
          </Hint>
          {running && job && (
            <div className="ffs-run-progress" data-testid="run-progress">
              <ProgressBar value={job.total ? job.done / job.total : undefined} intent="primary" />
              <span className="num">
                {job.status === "queued" ? "queued behind another job…" : `${job.done}/${job.total || "?"} battles simulated`}
              </span>
            </div>
          )}
          {finished && (
            <Button fill intent="success" icon="timeline-bar-chart" text="See the results" onClick={() => goStep("results")} data-testid="run-see-results" />
          )}
          {job?.status === "error" && (
            <Callout intent="danger" icon="error" className="ffs-callout-sm">
              The run failed: {job.message || "unknown error"}. Check the backend log, then try again.
            </Callout>
          )}
          <button type="button" className="ffs-linklike ffs-small" onClick={() => setOpen(!open)} data-testid="run-options-toggle">
            {open ? "Hide options" : "Change what runs…"}
          </button>
          <Collapse isOpen={open}>
            <FormGroup label={<span>Red plans <HelpTip k="coa" /></span>} className="ffs-fg">
              <SegmentedControl small value={coaMode} onValueChange={(v) => setCoaMode(v as typeof coaMode)} options={[{ label: `All ${coas.length}`, value: "all" }, { label: "Standard only", value: "standard" }]} />
            </FormGroup>
            <FormGroup label={<span>Model variants <HelpTip k="variant" /></span>} className="ffs-fg">
              <SegmentedControl small value={varMode} onValueChange={(v) => setVarMode(v as typeof varMode)} options={[{ label: "Baseline", value: "baseline" }, { label: `All ${variants.length}`, value: "all" }]} />
            </FormGroup>
            <FormGroup label={<span>Repetitions per plan <HelpTip k="seeds" /></span>} className="ffs-fg">
              <SegmentedControl small value={String(seeds)} onValueChange={(v) => setSeeds(Number(v))} options={[3, 5, 10, 20].map((n) => ({ label: String(n), value: String(n) }))} />
            </FormGroup>
            <div className="ffs-muted ffs-small">
              For thesis-grade numbers use all variants and 20 repetitions, or the Monte Carlo detail panel (resilience & scalability runs).
            </div>
          </Collapse>
        </div>

        {VIEWER ? (
          <Section title="Watch one battle (saved replays)" right={<HelpTip k="watch_replay" />}>
            <div className="ffs-muted ffs-small" style={{ marginBottom: 6 }}>
              Precomputed battles of the top designs against the standard Red plan, played on the map with the timeline and event log.
            </div>
            <SavedReplays onLoaded={() => focusPanel("map")} />
          </Section>
        ) : (
          <Section title="Watch one battle" right={<HelpTip k="watch_replay" />}>
            <div className="ffs-muted ffs-small" style={{ marginBottom: 6 }}>
              Streams one detailed simulation onto the map, with a replay timeline and event log.
            </div>
            <FormGroup label="Red plan" className="ffs-fg">
              <HTMLSelect fill value={replayCoa} onChange={(e) => setRs({ coaMode: "specific", coaId: e.target.value })} data-testid="replay-coa">
                {coas.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                    {c.id === scenario?.standard_coa && !/standard/i.test(c.name) ? " (standard)" : ""}
                  </option>
                ))}
              </HTMLSelect>
            </FormGroup>
            {expert && nOverrides > 0 && (
              <Callout intent="warning" icon="settings" className="ffs-callout-sm" data-testid="replay-overrides">
                Expert: this replay uses {nOverrides} model-parameter override(s).
              </Callout>
            )}
            <Button
              fill
              icon="eye-open"
              text={phase === "streaming" ? "Streaming…" : "Watch one battle"}
              loading={phase === "starting"}
              disabled={!replayCoa}
              onClick={() => {
                if (rs.coaMode !== "specific") setRs({ coaMode: "specific", coaId: replayCoa });
                void startReplay();
                focusPanel("map");
              }}
              data-testid="watch-replay"
            />
          </Section>
        )}
      </div>
    </NeedsBackend>
  );
}
