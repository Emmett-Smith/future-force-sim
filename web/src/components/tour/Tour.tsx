/**
 * Guided first-run tour: a spotlight overlay that walks a new user through
 * pick scenario -> pick/build design -> run -> read results. Replayable from Help; completion is
 * remembered in localStorage (ffs.tour.done).
 */
import { Button, Icon } from "@blueprintjs/core";
import { useEffect, useLayoutEffect, useState, type ReactNode } from "react";
import type { StepId } from "../../layout/steps";
import { useStore } from "../../store";
import { VIEWER } from "../../api/viewer";

interface TourStep {
  title: string;
  body: ReactNode;
  /** CSS selector of the element to spotlight (none = centered card) */
  target?: string;
  /** workflow step to open before showing this tour step */
  goto?: StepId;
}

const STEPS: TourStep[] = [
  {
    title: "Welcome to the Future Force workstation",
    body: (
      <>
        <p>
          This tool tests a Blue force design for the defense of Camp Oland against simulated Red attacks, and scores it on the six Cycle 2
          criteria the judges use.
        </p>
        <p>
          The tour takes about a minute: <b>pick a scenario → pick a design → run → read the results</b>.
        </p>
        {VIEWER && (
          <p>
            <b>Viewer mode:</b> this website shows saved results and replays; <b>Run</b>, <b>Save</b> and uploads are disabled. Use the{" "}
            <b>Run on your computer</b> link in the blue banner to install the full simulator.
          </p>
        )}
      </>
    ),
  },
  {
    title: "Your workflow, left to right",
    target: '[data-tour="stepbar"]',
    body: (
      <p>
        These numbered steps are the whole workflow. Click any step to jump to it, or use <b>Next</b> on the right. A tick means the step is
        done.
      </p>
    ),
  },
  {
    title: "1 · Pick the scenario",
    target: '[data-tour="scenario-cards"]',
    goto: "scenario",
    body: (
      <p>
        <b>Notional</b> is a practice battlefield; <b>Official</b> is built from the Vanderbilt Scenario Package (what the judges simulate).
        The highlighted card is active. Leave it as is for now.
      </p>
    ),
  },
  {
    title: "2 · Pick or build a force design",
    target: '[data-tour="design-picker"]',
    goto: "builder",
    body: (
      <p>
        A sample design is ready to go. Choose another from this list, or add units from the catalog below it. Hover anything with a{" "}
        <Icon icon="help" size={12} /> for a plain-English explanation.
      </p>
    ),
  },
  {
    title: "3 · See it on the map",
    target: '[data-testid="map-toolbar"]',
    goto: "map",
    body: (
      <p>
        Your units, the Red avenues of approach and the objectives are drawn with military symbols. Switch <b>Tactical / Operational /
        Theater</b> to zoom out, <b>Truth / Blue COP</b> to see only what Blue knows, and <b>Profile line</b> to check line of sight.
      </p>
    ),
  },
  {
    title: "4 · Run it",
    target: '[data-tour="run-analysis"]',
    goto: "run",
    body: (
      <p>
        Press <b>Run analysis</b>. It fights this design against every Red plan several times (about a minute) and a progress bar appears
        at the top. You can also <b>Watch one battle</b> on the map.
      </p>
    ),
  },
  {
    title: "5 · Read the results",
    target: '[data-tour="step-results"]',
    body: (
      <p>
        When the run finishes you land on <b>Results</b>: a plain-English verdict first, then score distributions and the per-criterion
        breakdown. <b>Compare</b> and <b>Export</b> come next.
      </p>
    ),
  },
  {
    title: "Layouts for every job",
    target: '[data-tour="presets"]',
    body: (
      <p>
        <b>Planner</b> (map + builder), <b>Analyst</b> (results, sensitivity, Pareto), <b>Space / EW</b> (3D globe with satellites and
        jamming) and <b>Briefing</b> (a clean map for slides). Every chart has a <b>PNG</b> button for 2x / 3x exports.
      </p>
    ),
  },
  {
    title: "Help is always one click away",
    target: '[data-testid="help-button"]',
    body: (
      <p>
        Replay this tour, open the <b>Glossary</b> (COA, P(win), Sobol…) or the how-to page from here. Now press <b>Finish</b>, then{" "}
        <b>Run analysis</b>.
      </p>
    ),
  },
];

interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

function useTargetRect(selector: string | undefined, dep: number): Rect | null {
  const [rect, setRect] = useState<Rect | null>(null);
  useLayoutEffect(() => {
    if (!selector) {
      setRect(null);
      return;
    }
    let raf = 0;
    const measure = () => {
      const el = document.querySelector(selector) as HTMLElement | null;
      if (el) {
        const r = el.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) {
          setRect((old) => (old && old.x === r.x && old.y === r.y && old.w === r.width && old.h === r.height ? old : { x: r.x, y: r.y, w: r.width, h: r.height }));
        }
      } else setRect(null);
    };
    measure();
    const id = setInterval(measure, 250); // panels load lazily / layouts animate
    window.addEventListener("resize", measure);
    raf = requestAnimationFrame(measure);
    return () => {
      clearInterval(id);
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", measure);
    };
  }, [selector, dep]);
  return rect;
}

export function Tour() {
  const open = useStore((s) => s.tourOpen);
  const i = useStore((s) => s.tourStep);
  const setI = useStore((s) => s.setTourStep);
  const close = useStore((s) => s.closeTour);
  const goStep = useStore((s) => s.goStep);
  const step = STEPS[Math.min(i, STEPS.length - 1)];
  const rect = useTargetRect(open ? step.target : undefined, i);

  useEffect(() => {
    if (open && step.goto) goStep(step.goto);
  }, [open, step, goStep]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close(true);
      if (e.key === "ArrowRight" && i < STEPS.length - 1) setI(i + 1);
      if (e.key === "ArrowLeft" && i > 0) setI(i - 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, i, setI, close]);

  if (!open) return null;
  const last = i === STEPS.length - 1;
  const pad = 6;
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const cardW = 380;
  let cardStyle: React.CSSProperties;
  if (rect) {
    // below the target if there is room, else above; else to the side
    const below = rect.y + rect.h + pad + 12;
    const spaceBelow = vh - below;
    let left = Math.min(Math.max(12, rect.x + rect.w / 2 - cardW / 2), vw - cardW - 12);
    let top: number;
    if (spaceBelow > 220) top = below;
    else if (rect.y > 240) top = Math.max(12, rect.y - pad - 12 - 210);
    else {
      top = Math.min(Math.max(12, rect.y), vh - 240);
      left = rect.x + rect.w + 20 + cardW < vw ? rect.x + rect.w + 20 : Math.max(12, rect.x - cardW - 20);
    }
    cardStyle = { left, top, width: cardW };
  } else {
    cardStyle = { left: vw / 2 - 230, top: Math.max(60, vh / 2 - 160), width: 460 };
  }

  return (
    <div className="ffs-tour" data-testid="tour" data-step={i} role="dialog" aria-modal="true" aria-label="Guided tour">
      {rect ? (
        <div
          className="ffs-tour-hole"
          style={{ left: rect.x - pad, top: rect.y - pad, width: rect.w + pad * 2, height: rect.h + pad * 2 }}
        />
      ) : (
        <div className="ffs-tour-dim" />
      )}
      <div className="ffs-tour-card" style={cardStyle} data-testid="tour-card">
        <div className="ffs-tour-progress">
          {STEPS.map((_, k) => (
            <i key={k} className={k <= i ? "on" : ""} />
          ))}
          <span className="num">
            {i + 1}/{STEPS.length}
          </span>
        </div>
        <h2 className="ffs-tour-title">{step.title}</h2>
        <div className="ffs-tour-body">{step.body}</div>
        <div className="ffs-tour-actions">
          <Button minimal text={i === 0 ? "Skip tour" : "Close"} onClick={() => close(true)} data-testid="tour-skip" />
          <span className="ffs-spacer" />
          {i > 0 && <Button icon="arrow-left" text="Back" onClick={() => setI(i - 1)} data-testid="tour-back" />}
          {last ? (
            <Button intent="primary" icon="tick" text="Finish" onClick={() => close(true)} data-testid="tour-finish" />
          ) : (
            <Button intent="primary" rightIcon="arrow-right" text={i === 0 ? "Start tour" : "Next"} onClick={() => setI(i + 1)} data-testid="tour-next" autoFocus />
          )}
        </div>
      </div>
    </div>
  );
}

