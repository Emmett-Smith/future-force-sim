import { Button, Callout, ProgressBar, Tag } from "@blueprintjs/core";
import type { JobKind } from "../../api/types";
import { useStore } from "../../store";

export function JobProgress({ kind }: { kind: JobKind }) {
  const job = useStore((s) => s.activeJob(kind));
  if (!job) return null;
  const running = job.status === "running" || job.status === "queued";
  if (!running && job.status !== "error") return null;
  const cancel = async () => {
    try {
      await fetch(`/api/jobs/${encodeURIComponent(job.job_id)}/cancel`, { method: "POST" });
    } catch {
      /* ignore */
    }
  };
  return (
    <Callout intent={job.status === "error" ? "danger" : "primary"} icon={null} className="ffs-job" data-testid={`job-${kind}`}>
      <div className="ffs-row" style={{ justifyContent: "space-between" }}>
        <span className="num">
          <Tag minimal>{job.status}</Tag> {job.job_id} · {job.done}/{job.total || "?"}
        </span>
        {running && <Button small minimal icon="stop" text="Cancel" onClick={() => void cancel()} />}
      </div>
      {running && <ProgressBar value={job.total ? job.done / job.total : undefined} intent="primary" />}
      {job.message && <div className="ffs-muted ffs-small num">{job.message}</div>}
    </Callout>
  );
}
