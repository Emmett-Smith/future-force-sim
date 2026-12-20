import { Button, Icon, ProgressBar } from "@blueprintjs/core";
import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import type { JobOut } from "../../api/types";
import { useStore } from "../../store";

const KIND: Record<string, string> = { mc: "Monte Carlo", sensitivity: "Sensitivity analysis", optimize: "Optimizer" };

function fmtEta(s: number): string {
  if (!Number.isFinite(s) || s <= 0) return "";
  const m = Math.floor(s / 60);
  const r = Math.round(s % 60);
  return m ? `${m} min ${r.toString().padStart(2, "0")} s` : `${r} s`;
}

/** Remaining-time estimate from the observed completion rate since the banner first saw the job. */
function useEta(job: JobOut | null): string {
  const first = useRef<{ id: string; t: number; done: number } | null>(null);
  const [, force] = useState(0);
  useEffect(() => {
    const id = setInterval(() => force((x) => x + 1), 1000);
    return () => clearInterval(id);
  }, []);
  if (!job) return "";
  if (!first.current || first.current.id !== job.job_id) first.current = { id: job.job_id, t: Date.now(), done: job.done };
  const dt = (Date.now() - first.current.t) / 1000;
  const dd = job.done - first.current.done;
  if (dd <= 0 || dt < 2 || !job.total) return "estimating time…";
  return `about ${fmtEta(((job.total - job.done) * dt) / dd)} left`;
}

/** Prominent, app-wide progress strip for any running Monte Carlo / sensitivity / optimizer job. */
export function JobBanner() {
  const jobs = useStore((s) => s.trackedJobs);
  const analysis = useStore((s) => s.analysis);
  const running = Object.values(jobs)
    .filter((j) => j.status === "running" || j.status === "queued")
    .sort((a, b) => (a.job_id === analysis?.jobId ? -1 : b.job_id === analysis?.jobId ? 1 : 0));
  const job = running[0] ?? null;
  const eta = useEta(job);
  if (!job) return null;
  const frac = job.total ? job.done / job.total : undefined;
  const isAnalysis = job.job_id === analysis?.jobId;
  return (
    <div className="ffs-jobbanner" data-testid="job-banner" role="status" aria-live="polite">
      <Icon icon="pulse" className="ffs-jobbanner-icon" />
      <div className="ffs-jobbanner-text">
        <b>{isAnalysis ? `Running analysis of ${analysis?.designId}` : `${KIND[job.kind] ?? job.kind} running`}</b>
        <span className="num">
          {job.status === "queued" ? " · queued (waiting for another job)" : ` · ${job.done}/${job.total || "?"} simulated battles`}
          {frac !== undefined && ` · ${Math.round(frac * 100)}%`}
          {eta && ` · ${eta}`}
        </span>
        {running.length > 1 && <span className="ffs-muted"> · +{running.length - 1} more job(s)</span>}
      </div>
      <ProgressBar value={frac} intent="primary" className="ffs-jobbanner-bar" stripes={frac === undefined} />
      <Button small minimal icon="stop" text="Cancel" onClick={() => void api.cancelJob(job.job_id).catch(() => undefined)} data-testid="job-cancel" />
    </div>
  );
}
