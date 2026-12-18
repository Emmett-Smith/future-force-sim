import { Alignment, Button, Navbar, ProgressBar, Spinner, Tag, Tooltip } from "@blueprintjs/core";
import { useStore } from "../store";

function BackendStatus() {
  const backend = useStore((s) => s.backend);
  const health = useStore((s) => s.health);
  const intent = backend === "online" ? "success" : backend === "offline" ? "danger" : "none";
  const text = backend === "online" ? `API ${health?.version ?? ""}` : backend === "offline" ? "Backend offline" : "Connecting…";
  return (
    <Tooltip
      content={
        backend === "online"
          ? `API ${health?.version} · contracts ${health?.contracts_version || "?"}`
          : "Run `make api` to start the FastAPI backend on :8000"
      }
      placement="bottom"
    >
      <Tag
        minimal
        intent={intent}
        icon={backend === "online" ? "link" : backend === "offline" ? "offline" : undefined}
        data-testid="backend-status"
        data-status={backend}
      >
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
  if (phase === "idle") return <Tag minimal>No replay</Tag>;
  if (phase === "starting") return <Tag minimal icon={<Spinner size={12} />}>Starting run…</Tag>;
  if (phase === "error") return <Tag minimal intent="danger" icon="error">Run error</Tag>;
  if (phase === "streaming")
    return (
      <Tooltip content={label} placement="bottom">
        <div className="ffs-runstatus">
          <Spinner size={12} />
          <span className="num">Streaming · {nFrames} frames</span>
          <ProgressBar value={progress || undefined} intent="primary" stripes={false} className="ffs-mini-progress" />
        </div>
      </Tooltip>
    );
  return (
    <Tooltip content={label} placement="bottom">
      <Tag minimal intent={out?.score ? (out.score.win ? "success" : "danger") : "none"} icon="tick" className="num">
        Replay {out?.score ? `${out.score.total.toFixed(1)} · ${out.score.win ? "WIN" : "LOSS"}` : "ready"}
      </Tag>
    </Tooltip>
  );
}

function JobsIndicator() {
  const jobs = useStore((s) => s.trackedJobs);
  const running = Object.values(jobs).filter((j) => j.status === "running" || j.status === "queued");
  if (!running.length) return null;
  const j = running[0];
  return (
    <Tooltip content={`${running.length} job(s) running · ${j.kind} ${j.done}/${j.total} ${j.message}`} placement="bottom">
      <Tag minimal intent="primary" icon={<Spinner size={12} />} className="num">
        {j.kind.toUpperCase()} {j.total ? `${Math.round((100 * j.done) / j.total)}%` : "…"}
      </Tag>
    </Tooltip>
  );
}

export function TopBar() {
  const scenario = useStore((s) => s.scenario);
  const setQs = useStore((s) => s.setQuickStartOpen);
  return (
    <Navbar className="ffs-navbar">
      <Navbar.Group align={Alignment.LEFT}>
        <Navbar.Heading className="ffs-brand">
          <span className="ffs-brand-mark">◆</span> FUTURE FORCE SIM
        </Navbar.Heading>
        <Navbar.Divider />
        <span className="ffs-scenario-name" data-testid="scenario-name">
          {scenario ? scenario.name : "No scenario loaded"}
        </span>
        {scenario?.notional && (
          <Tag minimal intent="warning" style={{ marginLeft: 8 }}>
            NOTIONAL
          </Tag>
        )}
      </Navbar.Group>
      <Navbar.Group align={Alignment.RIGHT} className="ffs-navbar-right">
        <JobsIndicator />
        <RunStatus />
        <Navbar.Divider />
        <Button intent="primary" icon="play" text="Quick Start" onClick={() => setQs(true)} data-testid="quickstart-button" />
        <Navbar.Divider />
        <BackendStatus />
      </Navbar.Group>
    </Navbar>
  );
}
