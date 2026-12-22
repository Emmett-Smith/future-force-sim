import { Button, ButtonGroup, HTMLSelect, Tooltip } from "@blueprintjs/core";
import { useMemo, useRef } from "react";
import { fmtDPlus, fmtLocalClock, fmtOffset } from "../lib/format";
import { engagementDensity, interestingTimes, nextTime, prevTime } from "../lib/replay";
import { useStore } from "../store";
import { VIEWER } from "../api/viewer";

const SPEEDS = [1, 2, 4, 8, 16, 32, 64];
const BINS = 160;

export function Timeline() {
  const frames = useStore((s) => s.frames);
  const events = useStore((s) => s.events);
  const aar = useStore((s) => s.aar);
  const playhead = useStore((s) => s.playhead);
  const playing = useStore((s) => s.playing);
  const speed = useStore((s) => s.speed);
  const followLive = useStore((s) => s.followLive);
  const phase = useStore((s) => s.runPhase);
  const scenario = useStore((s) => s.scenario);
  const runMeta = useStore((s) => s.runMeta);
  const setPlayhead = useStore((s) => s.setPlayhead);
  const setPlaying = useStore((s) => s.setPlaying);
  const setSpeed = useStore((s) => s.setSpeed);
  const setFollowLive = useStore((s) => s.setFollowLive);
  const startReplay = useStore((s) => s.startReplay);
  const backend = useStore((s) => s.backend);
  const duration = useStore((s) => s.runDuration());
  const trackRef = useRef<HTMLDivElement>(null);

  const density = useMemo(() => engagementDensity(frames, duration, BINS, events), [frames, duration, events]);
  const maxD = Math.max(1, ...density);
  const keyTimes = useMemo(() => interestingTimes(events, aar?.key_moments ?? []), [events, aar]);
  const dps = useMemo(() => {
    const fromEvents = events.filter((e) => e.type === "DecisionPoint").map((e) => ({ t: e.t, label: `${e.data.decision_point} → ${e.data.option}` }));
    if (fromEvents.length) return fromEvents;
    return (aar?.decision_points ?? []).map((d) => ({ t: Number(d.t ?? 0), label: String(d.decision_point ?? d.name ?? "decision") }));
  }, [events, aar]);
  const lastT = frames.length ? frames[frames.length - 1].t : 0;
  const interval = Number(runMeta?.frame_interval_s) || (frames.length > 1 ? frames[1].t - frames[0].t : 60);
  const pct = (t: number) => `${Math.max(0, Math.min(100, (t / duration) * 100))}%`;

  const scrubTo = (clientX: number) => {
    const el = trackRef.current;
    if (!el || !frames.length) return;
    const r = el.getBoundingClientRect();
    const f = Math.max(0, Math.min(1, (clientX - r.left) / r.width));
    setPlayhead(f * duration);
  };
  const onPointerDown = (e: React.PointerEvent) => {
    if (!frames.length) return;
    setPlaying(false);
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
    scrubTo(e.clientX);
  };
  const onPointerMove = (e: React.PointerEvent) => {
    if (e.buttons & 1) scrubTo(e.clientX);
  };

  const sparkPath = useMemo(() => {
    const pts = density.map((v, i) => `${(i / (BINS - 1)) * 100},${100 - (v / maxD) * 100}`);
    return `M0,100 L${pts.join(" L")} L100,100 Z`;
  }, [density, maxD]);

  const noRun = !frames.length;
  return (
    <div className="ffs-timeline" data-testid="timeline">
      <div className="ffs-timeline-controls">
        <ButtonGroup minimal>
          <Tooltip content="Previous event of interest" compact>
            <Button
              icon="step-backward"
              disabled={noRun}
              onClick={() => {
                const t = prevTime(keyTimes, playhead);
                if (t !== undefined) setPlayhead(t);
              }}
            />
          </Tooltip>
          <Button
            icon={playing ? "pause" : "play"}
            disabled={noRun || frames.length < 2}
            onClick={() => {
              if (!playing && playhead >= lastT) setPlayhead(0);
              setPlaying(!playing);
            }}
            data-testid="timeline-play"
          />
          <Tooltip content="Next event of interest" compact>
            <Button
              icon="step-forward"
              disabled={noRun}
              onClick={() => {
                const t = nextTime(keyTimes, playhead);
                if (t !== undefined) setPlayhead(t);
              }}
            />
          </Tooltip>
        </ButtonGroup>
        <Tooltip content={`1× = one frame (${interval}s sim) per second`} compact>
          <HTMLSelect minimal value={speed} onChange={(e) => setSpeed(Number(e.target.value))} className="ffs-speed">
            {SPEEDS.map((s) => (
              <option key={s} value={s}>
                {s}×
              </option>
            ))}
          </HTMLSelect>
        </Tooltip>
        {phase === "streaming" && (
          <Button small minimal intent={followLive ? "primary" : "none"} icon="feed" text="Live" onClick={() => setFollowLive(!followLive)} />
        )}
        <span className="ffs-time num" data-testid="timeline-time">
          {fmtDPlus(playhead)}
        </span>
        <span className="ffs-clock num">
          {fmtLocalClock(scenario?.start_time, playhead)} <span className="ffs-muted">{fmtOffset(scenario?.start_time)}</span>
        </span>
        <span className="ffs-spacer" />
        {noRun && (
          <Button
            small
            intent="primary"
            icon="play"
            text={VIEWER ? "Load saved replay" : "Run replay"}
            disabled={backend !== "online" || phase === "starting"}
            loading={phase === "starting"}
            onClick={() => void startReplay()}
          />
        )}
        <span className="ffs-muted num">
          {frames.length ? `${frames.length} frames · ${events.length} events · ${fmtDPlus(duration)}` : "no replay loaded"}
        </span>
      </div>
      <div
        className={`ffs-track ${noRun ? "ffs-track-empty" : ""}`}
        ref={trackRef}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
      >
        <svg className="ffs-spark" viewBox="0 0 100 100" preserveAspectRatio="none" aria-label="engagement density">
          <path d={sparkPath} />
        </svg>
        <div className="ffs-track-buffer" style={{ width: pct(lastT) }} />
        {keyTimes.map((t) => (
          <div key={`k${t}`} className="ffs-track-key" style={{ left: pct(t) }} />
        ))}
        {dps.map((d, i) => (
          <Tooltip key={`dp${i}`} content={`${fmtDPlus(d.t)} · ${d.label}`} compact className="ffs-dp-wrap" targetProps={{ style: { left: pct(d.t) } }}>
            <div
              className="ffs-track-dp"
              onPointerDown={(e) => {
                e.stopPropagation();
                setPlaying(false);
                setPlayhead(d.t);
              }}
            />
          </Tooltip>
        ))}
        {!noRun && <div className="ffs-track-head" style={{ left: pct(playhead) }} />}
        <div className="ffs-track-ticks num">
          {Array.from({ length: Math.floor(duration / 21600) + 1 }, (_, i) => i * 21600).map((t) => (
            <span key={t} style={{ left: pct(t) }}>
              {fmtDPlus(t).slice(0, 5)}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}
