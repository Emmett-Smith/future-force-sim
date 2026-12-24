/**
 * Viewer-mode chrome (static GitHub Pages build, VITE_VIEWER=1): the persistent banner, the in-app
 * "Run on your computer" page (docs/RUN_LOCALLY.md, the single source of truth) and ViewerLock, which
 * disables controls that need the live simulator and explains why in a tooltip.
 * Everything here renders nothing in the normal (local simulator) build.
 */
import { Button, Callout, Classes, Dialog, DialogBody, Icon, Tooltip } from "@blueprintjs/core";
import { cloneElement, isValidElement, useEffect, useState, type ReactElement, type ReactNode } from "react";
import runLocallyMd from "../../../../docs/RUN_LOCALLY.md?raw";
import { INSTALL_ONE_LINER, VIEWER, VIEWER_BANNER, VIEWER_TIP } from "../../api/viewer";
import { FINAL_HASH } from "../../lib/finalDesign";
import { Markdown } from "../../lib/markdown";
import { toastSuccess } from "../../lib/toast";

const HASH = "#run-locally";

function useHashOpen(): [boolean, (o: boolean) => void] {
  const [open, setOpen] = useState(() => typeof window !== "undefined" && window.location.hash === HASH);
  useEffect(() => {
    const on = () => setOpen(window.location.hash === HASH);
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const set = (o: boolean) => {
    if (o) window.location.hash = HASH;
    else {
      history.replaceState(null, "", window.location.pathname + window.location.search);
      setOpen(false);
    }
  };
  return [open, set];
}

function CopyLine({ text }: { text: string }) {
  return (
    <div className="ffs-viewer-oneliner">
      <code data-testid="install-one-liner">{text}</code>
      <Button
        small
        minimal
        icon="duplicate"
        aria-label="Copy install command"
        onClick={() => {
          void navigator.clipboard?.writeText(text).then(() => toastSuccess("Copied"), () => undefined);
        }}
      />
    </div>
  );
}

export function RunLocallyPage() {
  const [open, setOpen] = useHashOpen();
  if (!VIEWER) return null;
  return (
    <Dialog
      isOpen={open}
      onClose={() => setOpen(false)}
      title="Run the simulator on your computer"
      icon="desktop"
      className="bp5-dark ffs-run-locally"
      style={{ width: 760, maxWidth: "94vw" }}
    >
      <DialogBody>
        <div data-testid="run-locally-page">
          <p className={Classes.TEXT_MUTED} style={{ marginTop: 0 }}>
            This site is a read-only viewer of saved results. Install the full simulator (free, about two minutes) to build designs, run
            Monte Carlo studies, sensitivity analysis and the optimizer, and watch any battle:
          </p>
          <CopyLine text={INSTALL_ONE_LINER} />
          <Markdown source={runLocallyMd} className="ffs-run-locally-md" />
          <p className={Classes.TEXT_MUTED}>
            Source code: <a href="https://github.com/Emmett-Smith/future-force-sim" target="_blank" rel="noreferrer">github.com/Emmett-Smith/future-force-sim</a>
          </p>
        </div>
      </DialogBody>
    </Dialog>
  );
}

export function ViewerBanner() {
  if (!VIEWER) return null;
  return (
    <Callout intent="primary" icon="eye-open" className="ffs-viewer-banner" data-testid="viewer-banner">
      <b>{VIEWER_BANNER}</b>
      <span className={Classes.TEXT_MUTED}> · showing the saved official-scenario study, optimizer, sensitivity and replays.</span>
      <a href={FINAL_HASH} className="ffs-viewer-banner-link" data-testid="viewer-final">
        <Icon icon="endorsed" size={12} /> Our final design and drafts
      </a>
      <a href={HASH} className="ffs-viewer-banner-link" data-testid="viewer-run-locally">
        <Icon icon="desktop" size={12} /> Run on your computer
      </a>
    </Callout>
  );
}

/**
 * Wraps a control that needs the live simulator. In viewer mode the child is disabled and a tooltip
 * explains why; otherwise the child is returned untouched.
 */
export function ViewerLock({ children, tip = VIEWER_TIP, fill = false }: { children: ReactNode; tip?: string; fill?: boolean }) {
  if (!VIEWER || !isValidElement(children)) return <>{children}</>;
  const child = cloneElement(children as ReactElement<{ disabled?: boolean; onClick?: unknown; "data-viewer-locked"?: string }>, {
    disabled: true,
    onClick: undefined,
    "data-viewer-locked": "1",
  });
  return (
    <Tooltip content={tip} placement="top" fill={fill}>
      <span className="ffs-viewer-lock" style={fill ? { display: "block", width: "100%" } : undefined}>
        {child}
      </span>
    </Tooltip>
  );
}
