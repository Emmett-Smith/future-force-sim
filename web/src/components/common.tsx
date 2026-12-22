import { Button, Callout, Classes, NonIdealState, Spinner, Tooltip } from "@blueprintjs/core";
import type { IconName } from "@blueprintjs/icons";
import type { ReactNode } from "react";
import { VIEWER } from "../api/viewer";
import { useStore } from "../store";

/** Shown wherever data needs the backend while it is unreachable. */
export function OfflineState({ compact = false }: { compact?: boolean }) {
  const check = useStore((s) => s.checkHealth);
  return (
    <NonIdealState
      className={compact ? "ffs-nis-compact" : undefined}
      icon="offline"
      title={VIEWER ? "Saved data unavailable" : "Backend offline"}
      description={
        VIEWER ? (
          <span>The viewer could not load its saved data. Reload the page, or run the simulator locally.</span>
        ) : (
          <span>
            Start the API with <code>make api</code> (or <code>make dev</code>), then retry.
          </span>
        )
      }
      action={<Button icon="refresh" text="Retry" onClick={() => void check()} />}
    />
  );
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return <NonIdealState icon={<Spinner size={28} />} description={label} />;
}

export function Empty({ icon = "inbox", title, children }: { icon?: IconName; title: string; children?: ReactNode }) {
  return <NonIdealState icon={icon} title={title} description={children} className="ffs-nis-compact" />;
}

/** Gate: renders children only when the backend is online. */
export function NeedsBackend({ children }: { children: ReactNode }) {
  const backend = useStore((s) => s.backend);
  if (backend === "offline") return <OfflineState compact />;
  if (backend === "unknown") return <Loading label="Connecting to backend…" />;
  return <>{children}</>;
}

export function OfflineBanner() {
  const backend = useStore((s) => s.backend);
  const check = useStore((s) => s.checkHealth);
  if (backend !== "offline") return null;
  if (VIEWER)
    return (
      <Callout intent="danger" icon="offline" className="ffs-offline-banner" data-testid="offline-banner">
        <b>The viewer could not load its saved data.</b>
        <Button small minimal icon="refresh" text="Retry" onClick={() => void check()} style={{ marginLeft: 8 }} />
      </Callout>
    );
  return (
    <Callout intent="danger" icon="offline" className="ffs-offline-banner" data-testid="offline-banner">
      <b>Backend offline — run </b>
      <code>make api</code>
      <span className={Classes.TEXT_MUTED}> (FastAPI on 127.0.0.1:8000). The UI shows no data until it is reachable.</span>
      <Button small minimal icon="refresh" text="Retry" onClick={() => void check()} style={{ marginLeft: 8 }} />
    </Callout>
  );
}

export function Stat({
  label,
  value,
  sub,
  testId,
  tip,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  testId?: string;
  tip?: string;
}) {
  const body = (
    <div className="ffs-stat" data-testid={testId}>
      <div className="ffs-stat-label">{label}</div>
      <div className="ffs-stat-value num">{value}</div>
      {sub !== undefined && <div className="ffs-stat-sub num">{sub}</div>}
    </div>
  );
  return tip ? (
    <Tooltip content={tip} placement="bottom" compact>
      {body}
    </Tooltip>
  ) : (
    body
  );
}

export function Section({ title, right, children }: { title: string; right?: ReactNode; children: ReactNode }) {
  return (
    <div className="ffs-section">
      <div className="ffs-section-head">
        <span>{title}</span>
        <span>{right}</span>
      </div>
      {children}
    </div>
  );
}
