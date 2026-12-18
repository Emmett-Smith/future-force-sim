import { Button, Callout, Classes, Dialog, DialogBody, DialogFooter, Icon, ProgressBar, Spinner } from "@blueprintjs/core";
import { useStore } from "../store";
import { QS_STEPS } from "../store/uiSlice";

export function QuickStartDialog() {
  const open = useStore((s) => s.quickStartOpen);
  const setOpen = useStore((s) => s.setQuickStartOpen);
  const qs = useStore((s) => s.quickStart);
  const run = useStore((s) => s.runQuickStart);
  const backend = useStore((s) => s.backend);
  const job = useStore((s) => (s.quickStart.jobId ? s.trackedJobs[s.quickStart.jobId] : null));
  const finished = qs.steps.every((s) => s === "done");

  return (
    <Dialog
      isOpen={open}
      onClose={() => setOpen(false)}
      title="Quick Start"
      icon="play"
      className="bp5-dark ffs-qs-dialog"
      data-testid="quickstart-dialog"
    >
      <DialogBody>
        <p className={Classes.TEXT_MUTED}>
          One click runs the whole first-look analysis: the notional Oland scenario, the sample Blue design, a
          ~100-run aggregate Monte Carlo against the standard Red COA across every model-ensemble variant, then the
          results dashboard.
        </p>
        <ol className="ffs-qs-steps">
          {QS_STEPS.map((label, i) => {
            const st = qs.steps[i];
            return (
              <li key={label} className={`ffs-qs-step ffs-qs-${st}`} data-testid={`qs-step-${i}`} data-state={st}>
                <span className="ffs-qs-icon">
                  {st === "running" ? (
                    <Spinner size={14} />
                  ) : st === "done" ? (
                    <Icon icon="tick-circle" intent="success" />
                  ) : st === "error" ? (
                    <Icon icon="error" intent="danger" />
                  ) : (
                    <Icon icon="circle" className={Classes.TEXT_MUTED} />
                  )}
                </span>
                <span>{label}</span>
              </li>
            );
          })}
        </ol>
        {job && qs.steps[2] === "running" && (
          <div className="ffs-qs-progress">
            <ProgressBar value={job.total ? job.done / job.total : undefined} intent="primary" />
            <span className="num">
              {job.done}/{job.total || "?"} runs {job.message ? `· ${job.message}` : ""}
            </span>
          </div>
        )}
        {qs.message && !qs.error && <div className={Classes.TEXT_MUTED}>{qs.message}</div>}
        {qs.error && (
          <Callout intent="danger" icon="error" style={{ marginTop: 8 }}>
            {qs.error}
          </Callout>
        )}
        {backend === "offline" && (
          <Callout intent="warning" icon="offline" style={{ marginTop: 8 }}>
            Backend offline — run <code>make api</code> first.
          </Callout>
        )}
      </DialogBody>
      <DialogFooter
        actions={
          finished ? (
            <Button intent="success" icon="chart" text="View results" onClick={() => setOpen(false)} data-testid="quickstart-close" />
          ) : (
            <>
              <Button text="Close" onClick={() => setOpen(false)} />
              <Button
                intent="primary"
                icon="play"
                text={qs.running ? "Running…" : qs.error ? "Retry" : "Run Quick Start"}
                loading={qs.running}
                disabled={backend !== "online"}
                onClick={() => void run()}
                data-testid="quickstart-run"
              />
            </>
          )
        }
      />
    </Dialog>
  );
}
