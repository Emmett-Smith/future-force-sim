import { Icon, Tooltip } from "@blueprintjs/core";
import type { ReactNode } from "react";
import { HELP } from "../../content/help";

export function HelpContent({ k }: { k: string }) {
  const h = HELP[k];
  if (!h) return null;
  return (
    <div className="ffs-help-tip">
      <div className="ffs-help-term">{h.term}</div>
      <div>{h.what}</div>
      {h.why && (
        <div className="ffs-help-why">
          <b>Why it matters: </b>
          {h.why}
        </div>
      )}
    </div>
  );
}

/** Small "?" icon with the plain-English explanation of `k` (src/content/help.ts). */
export function HelpTip({ k, size = 12 }: { k: string; size?: number }) {
  if (!HELP[k]) return null;
  return (
    <Tooltip content={<HelpContent k={k} />} placement="top" hoverOpenDelay={150} className="ffs-help-anchor">
      <Icon icon="help" size={size} className="ffs-help-icon" aria-label={`Help: ${HELP[k].term}`} />
    </Tooltip>
  );
}

/** Wraps any control with the help tooltip for `k` (no extra icon). */
export function Hint({ k, children, placement = "bottom" }: { k: string; children: ReactNode; placement?: "top" | "bottom" | "left" | "right" }) {
  if (!HELP[k]) return <>{children}</>;
  return (
    <Tooltip content={<HelpContent k={k} />} placement={placement} hoverOpenDelay={350}>
      {children}
    </Tooltip>
  );
}
