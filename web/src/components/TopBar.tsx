import { Button, Icon, Menu, MenuDivider, MenuItem, Popover, ProgressBar, Spinner, Switch, Tag, Tooltip } from "@blueprintjs/core";
import { HELP } from "../content/help";
import { PRESETS } from "../layout/panels";
import { STEPS, type StepId } from "../layout/steps";
import { VIEWER } from "../api/viewer";
import { useStore } from "../store";
import { HelpContent } from "./help/HelpTip";

function BackendStatus() {
  const backend = useStore((s) => s.backend);
  const health = useStore((s) => s.health);
  if (VIEWER)
    return (
      <Tooltip content="Read-only viewer of saved results (no simulator behind this page). Run the simulator locally to launch new runs." placement="bottom">
        <Tag minimal intent={backend === "offline" ? "danger" : "primary"} icon="eye-open" data-testid="backend-status" data-status={backend} className="ffs-status-tag">
          {backend === "offline" ? "Saved data unavailable" : "Viewer · saved results"}
        </Tag>
      </Tooltip>
    );
  const intent = backend === "online" ? "success" : backend === "offline" ? "danger" : "none";
  const text = backend === "online" ? "Simulator online" : backend === "offline" ? "Backend offline" : "Connecting…";
  return (
    <Tooltip
      content={
        backend === "online"
          ? `Connected to the simulation API ${health?.version} (contracts ${health?.contracts_version || "?"})`
          : "The simulator backend is not running. Start it with `make api` (or `make dev`)."
      }
      placement="bottom"
    >
      <Tag minimal intent={intent} icon={backend === "online" ? "pulse" : backend === "offline" ? "offline" : undefined} data-testid="backend-status" data-status={backend} className="ffs-status-tag">
        {text}
      </Tag>
    </Tooltip>
  );
}

function RunStatus() {
  const phase = useStore((s) => s.runPhase);
  const progress = useStore((s) => s.runProgress);
  const out = useStore((s) => s.runOut);
  const label = useStore((s) => s.runLabel);
  const nFrames = useStore((s) => s.frames.length);
  if (phase === "idle") return null;
  if (phase === "starting") return <Tag minimal icon={<Spinner size={12} />} data-testid="run-status" data-phase={phase}>Starting replay…</Tag>;
  if (phase === "error") return <Tag minimal intent="danger" icon="error" data-testid="run-status" data-phase={phase}>Replay error</Tag>;
  if (phase === "streaming")
    return (
      <Tooltip content={label} placement="bottom">
        <div className="ffs-runstatus" data-testid="run-status" data-phase={phase}>
          <Spinner size={12} />
          <span className="num">Replay · {nFrames} frames</span>
          <ProgressBar value={progress || undefined} intent="primary" stripes={false} className="ffs-mini-progress" />
        </div>
      </Tooltip>
    );
  return (
    <Tooltip content={label} placement="bottom">
      <Tag minimal intent={out?.score ? (out.score.win ? "success" : "danger") : "none"} icon="tick" className="num" data-testid="run-status" data-phase={phase}>
        Replay {out?.score ? `${out.score.total.toFixed(1)} · ${out.score.win ? "WIN" : "LOSS"}` : "ready"}
      </Tag>
    </Tooltip>
  );
}

function ScenarioChip() {
  const scenario = useStore((s) => s.scenario);
  const goStep = useStore((s) => s.goStep);
  const official = !!scenario && !scenario.notional;
  return (
    <Tooltip content={HELP.step_scenario.what} placement="bottom">
      <button type="button" className="ffs-scenario-chip" onClick={() => goStep("scenario")} data-testid="scenario-chip">
        <Icon icon="globe-network" size={12} />
        <span className="ffs-scenario-name" data-testid="scenario-name">
          {scenario ? scenario.name : "No scenario loaded"}
        </span>
        {scenario && (
          <span className={`ffs-class-tag ${official ? "official" : "notional"}`}>{official ? "OFFICIAL PACKAGE" : "NOTIONAL"}</span>
        )}
      </button>
    </Tooltip>
  );
}

function PresetSwitch() {
  const preset = useStore((s) => s.preset);
  const setPreset = useStore((s) => s.setPreset);
  return (
    <div className="ffs-presets" role="radiogroup" aria-label="Layout preset" data-tour="presets">
      {PRESETS.map((p) => (
        <Tooltip key={p.id} content={<span><b>{p.title}</b>: {p.description}</span>} placement="bottom">
          <button
            type="button"
            role="radio"
            aria-checked={preset === p.id}
            className={`ffs-preset ${preset === p.id ? "active" : ""}`}
            onClick={() => setPreset(p.id)}
            data-testid={`preset-${p.id}`}
          >
            <Icon icon={p.icon} size={12} />
            <span>{p.title}</span>
          </button>
        </Tooltip>
      ))}
    </div>
  );
}

function HelpMenu() {
  const openTour = useStore((s) => s.openTour);
  const setDrawer = useStore((s) => s.setHelpDrawer);
  const setQs = useStore((s) => s.setQuickStartOpen);
  return (
    <Popover
      placement="bottom-end"
      content={
        <Menu>
          <MenuItem icon="route" text="Take the guided tour" onClick={openTour} data-testid="help-tour" />
          <MenuItem icon="book" text="Glossary (COA, P(win), Sobol…)" onClick={() => setDrawer("glossary")} data-testid="help-glossary" />
          <MenuItem icon="help" text="How to use this workstation" onClick={() => setDrawer("help")} data-testid="help-page" />
          <MenuDivider />
          <MenuItem icon="play" text="Quick Start (automatic first look)" onClick={() => setQs(true)} />
        </Menu>
      }
    >
      <Button icon="help" minimal className="ffs-help-btn" data-testid="help-button" aria-label="Help, glossary and guided tour" text="Help" />
    </Popover>
  );
}

function ExpertToggle() {
  const on = useStore((s) => s.expertMode);
  const set = useStore((s) => s.setExpertMode);
  return (
    <Tooltip content={<HelpContent k="expert_mode" />} placement="bottom">
      <Switch checked={on} onChange={() => set(!on)} label="Expert" className="ffs-expert-switch" data-testid="expert-toggle" innerLabelChecked="ON" innerLabel="OFF" />
    </Tooltip>
  );
}

/** Completion heuristics for the step bar. */
function useStepDone(): Record<StepId, boolean> {
  const scenario = useStore((s) => !!s.scenario);
  const builder = useStore((s) => !!s.builder);
  const visited = useStore((s) => s.visited);
  const ran = useStore((s) => !!s.analysis || s.frames.length > 0);
  const results = useStore((s) => !!s.mc);
  return {
    scenario,
    builder,
    map: builder && visited.includes("map"),
    run: ran,
    results: results && visited.includes("results"),
    compare: visited.includes("compare"),
    export: visited.includes("export"),
    products: visited.includes("products"),
  };
}

export function StepBar() {
  const step = useStore((s) => s.step);
  const preset = useStore((s) => s.preset);
  const goStep = useStore((s) => s.goStep);
  const done = useStepDone();
  const idx = STEPS.findIndex((s) => s.id === step);
  const next = STEPS[idx + 1];
  return (
    <nav className="ffs-stepbar" aria-label="Workflow steps" data-tour="stepbar">
      <ol className="ffs-steps">
        {STEPS.map((s, i) => {
          const current = s.id === step && preset === s.preset;
          return (
            <li key={s.id} className="ffs-step-li">
              {i > 0 && <span className={`ffs-step-sep ${done[STEPS[i - 1].id] ? "done" : ""}`} />}
              <Tooltip content={<HelpContent k={s.help} />} placement="bottom" hoverOpenDelay={400} portalClassName="ffs-click-through">
                <button
                  type="button"
                  className={`ffs-step ${current ? "current" : ""} ${done[s.id] ? "done" : ""}`}
                  aria-current={current ? "step" : undefined}
                  onClick={() => goStep(s.id)}
                  data-testid={`step-${s.id}`}
                  data-tour={`step-${s.id}`}
                >
                  <span className="ffs-step-n">{done[s.id] && !current ? <Icon icon="tick" size={10} /> : s.n}</span>
                  <span className="ffs-step-label">{s.label}</span>
                </button>
              </Tooltip>
            </li>
          );
        })}
      </ol>
      <span className="ffs-spacer" />
      {next && (
        <Button small rightIcon="arrow-right" text={`Next: ${next.label}`} onClick={() => goStep(next.id)} className="ffs-next" data-testid="step-next" />
      )}
    </nav>
  );
}

export function TopBar() {
  return (
    <header className="ffs-navbar">
      <div className="ffs-brand" title="Future Force Simulator: analyst workstation">
        <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" className="ffs-brand-mark">
          <path d="M12 2 22 7v10l-10 5L2 17V7z" fill="none" stroke="currentColor" strokeWidth="1.6" />
          <path d="M12 7v10M7 9.5l5 2.5 5-2.5" fill="none" stroke="currentColor" strokeWidth="1.6" />
        </svg>
        <span>FUTURE FORCE</span>
        <span className="ffs-brand-sub">SIMULATOR</span>
      </div>
      <ScenarioChip />
      <span className="ffs-spacer" />
      <RunStatus />
      <PresetSwitch />
      <ExpertToggle />
      <HelpMenu />
      <Button small minimal icon="play" text="Quick Start" onClick={() => useStore.getState().setQuickStartOpen(true)} data-testid="quickstart-button" className="ffs-qs-btn" />
      <BackendStatus />
    </header>
  );
}
