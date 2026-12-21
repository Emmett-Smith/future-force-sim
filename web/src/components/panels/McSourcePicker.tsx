/**
 * Run picker shared by Results and Compare. Every Monte Carlo result is kept on the server
 * (GET /api/mc/runs); the user picks the newest (default), any saved run, or a production study.
 * Shows who ran it, when, and on which scenario so team members do not mix up each other's results.
 */
import { HTMLSelect, Icon, Tag, Tooltip } from "@blueprintjs/core";
import { useEffect } from "react";
import type { McRunMeta, MCResults } from "../../api/types";
import { fmtWhen } from "../../lib/format";
import { useStore } from "../../store";
import { HelpTip } from "../help/HelpTip";
import { studyLabel } from "./useMcSource";

function useScenarioName(): (id: string | undefined) => { name: string; official: boolean } {
  const scenarios = useStore((s) => s.scenarios);
  return (id) => {
    const sc = scenarios.find((x) => x.id === id);
    if (sc) return { name: sc.name, official: sc.official };
    return { name: id ?? "unknown scenario", official: !!id && /official/i.test(id) };
  };
}

function runOptionLabel(r: McRunMeta, scen: string): string {
  const n = r.n_runs ? ` · ${r.n_runs} runs/cell` : "";
  return `${fmtWhen(r.created)} · ${r.user || "unknown"} · ${scen} · ${r.designs.length} design${r.designs.length === 1 ? "" : "s"}${n}`;
}

/** The metadata line under the picker for whichever result is shown. */
export function RunMetaLine({ source, mc }: { source: string; mc: MCResults | null }) {
  const runs = useStore((s) => s.mcRuns);
  const studies = useStore((s) => s.studies);
  const scenName = useScenarioName();
  if (!mc) return null;
  let meta: Partial<McRunMeta> | undefined = mc.run_meta;
  if (!meta && source.startsWith("run:")) meta = runs.find((r) => `run:${r.run_id}` === source);
  if (!meta && source !== "latest") {
    const st = studies.find((s) => s.study === source);
    if (st) meta = { study: st.study, created: st.created, designs: st.designs };
  }
  const sc = scenName(meta?.scenario_id);
  return (
    <div className="ffs-runmeta" data-testid="run-meta">
      <Icon icon="history" size={12} />
      <span>
        {source === "latest" ? "Newest result" : source.startsWith("run:") ? "Saved run" : "Study"}
        {meta?.user ? (
          <>
            {" "}
            · run by <b>{meta.user}</b>
          </>
        ) : null}
        {" "}· {fmtWhen(meta?.created ?? mc.created)}
      </span>
      {meta?.scenario_id && (
        <Tag minimal className={`ffs-tag-xs ffs-class-tag ${sc.official ? "official" : "notional"}`} data-testid="run-meta-scenario">
          {sc.name}
        </Tag>
      )}
      <span className="ffs-muted">
        {mc.n_runs_total} battles · {mc.designs.length} design{mc.designs.length === 1 ? "" : "s"} · {mc.coas.length} Red plan{mc.coas.length === 1 ? "" : "s"} · {mc.variants.length} variant
        {mc.variants.length === 1 ? "" : "s"}
      </span>
    </div>
  );
}

/**
 * <select> of data sources: "latest" | "run:<run_id>" | <study id>. `minDesigns` hides sources with
 * fewer designs (Compare needs 2+).
 */
export function McSourcePicker({ value, onChange, testId, minDesigns = 1 }: { value: string; onChange: (v: string) => void; testId: string; minDesigns?: number }) {
  const runs = useStore((s) => s.mcRuns);
  const studies = useStore((s) => s.studies);
  const loadMcRuns = useStore((s) => s.loadMcRuns);
  const scenName = useScenarioName();
  useEffect(() => {
    void loadMcRuns();
  }, [loadMcRuns]);
  const shownRuns = runs.filter((r) => r.designs.length >= minDesigns);
  // studies that are not session (api_*) runs: those already appear as saved runs with who/when
  const shownStudies = studies.filter((s) => s.designs.length >= minDesigns && (!s.study.startsWith("api_") || !runs.some((r) => r.study === s.study)));
  return (
    <label className="ffs-inline-label">
      <Tooltip content="Which Monte Carlo result to show. Every run anyone on the team launches is kept; the newest is shown by default." placement="bottom">
        <span>Result</span>
      </Tooltip>
      <HTMLSelect value={value} onChange={(e) => onChange(e.target.value)} data-testid={testId} className="ffs-source-select">
        <option value="latest">Newest result</option>
        {shownRuns.length > 0 && (
          <optgroup label="Saved runs (who · when · scenario)">
            {shownRuns.map((r) => (
              <option key={r.run_id} value={`run:${r.run_id}`}>
                {runOptionLabel(r, scenName(r.scenario_id).name)}
              </option>
            ))}
          </optgroup>
        )}
        {shownStudies.length > 0 && (
          <optgroup label="Production studies">
            {shownStudies.map((s) => (
              <option key={s.study} value={s.study}>
                {studyLabel(s.study)} · {s.designs.length} designs · {s.n_runs_total} runs
              </option>
            ))}
          </optgroup>
        )}
      </HTMLSelect>
      <HelpTip k="run_picker" />
    </label>
  );
}
