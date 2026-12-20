import { Button, Menu, MenuItem, Popover } from "@blueprintjs/core";
import { useRef, useState, type ReactNode, type RefObject } from "react";
import { errMsg } from "../../api/client";
import { downloadNodePng } from "../../lib/exportPng";
import { toastError, toastSuccess } from "../../lib/toast";
import { HelpContent, HelpTip } from "./HelpTip";

/** "PNG" button with a 2x / 3x menu that exports the referenced node. */
export function ExportPngButton({ target, name, testId }: { target: RefObject<HTMLElement | null>; name: string; testId?: string }) {
  const [busy, setBusy] = useState(false);
  const go = async (scale: number) => {
    if (!target.current) return;
    setBusy(true);
    try {
      await downloadNodePng(target.current, name, scale);
      toastSuccess(`Saved ${name} (${scale}x PNG)`);
    } catch (e) {
      toastError(`PNG export failed: ${errMsg(e)}`);
    } finally {
      setBusy(false);
    }
  };
  return (
    <span data-no-export="1">
      <Popover
        placement="bottom-end"
        content={
          <Menu>
            <li className="ffs-menu-help">
              <HelpContent k="export_png" />
            </li>
            <MenuItem icon="media" text="PNG 2x (slides)" onClick={() => void go(2)} data-testid={testId ? `${testId}-2x` : undefined} />
            <MenuItem icon="media" text="PNG 3x (print)" onClick={() => void go(3)} data-testid={testId ? `${testId}-3x` : undefined} />
          </Menu>
        }
      >
        <Button small minimal icon="camera" text="PNG" loading={busy} data-testid={testId} title="Export this view as a high-resolution PNG" />
      </Popover>
    </span>
  );
}

/** A titled figure card whose whole body exports as a PNG (title included, buttons excluded). */
export function FigureCard({
  title,
  subtitle,
  help,
  children,
  right,
  testId,
  className,
}: {
  title: string;
  subtitle?: ReactNode;
  help?: string;
  children: ReactNode;
  right?: ReactNode;
  testId?: string;
  className?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  return (
    <div className={`ffs-figure ${className ?? ""}`} ref={ref} data-testid={testId}>
      <div className="ffs-figure-head">
        <div className="ffs-grow">
          <div className="ffs-figure-title">
            {title} {help && <HelpTip k={help} />}
          </div>
          {subtitle && <div className="ffs-figure-sub">{subtitle}</div>}
        </div>
        <div className="ffs-row" data-no-export="1">
          {right}
          <ExportPngButton target={ref} name={title} testId={testId ? `${testId}-png` : undefined} />
        </div>
      </div>
      <div className="ffs-figure-body">{children}</div>
    </div>
  );
}
