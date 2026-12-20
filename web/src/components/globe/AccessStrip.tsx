/**
 * Mini timeline under the globe: ISR access windows over the AO (propagated, per constellation),
 * engine space-ISR passes and SATCOM outages from the replay, and the shared clock cursor.
 * Click / drag to seek the shared clock (replay playhead or preview clock).
 */
import { useRef } from "react";
import { fmtDPlus } from "../../lib/format";
import { seekSimTime, useSimTime, useViews } from "../../store/viewsStore";
import { useSpaceTimeline } from "./spaceData";

export function AccessStrip() {
  const tl = useSpaceTimeline();
  const { t } = useSimTime();
  const cons = useViews((s) => s.constellations);
  const ref = useRef<HTMLDivElement>(null);
  if (!tl) return null;
  const isr = (cons?.constellations ?? []).filter((c) => c.role === "isr_eo" || c.role === "isr_sar");
  const rows: { label: string; color: string; ivs: { start: number; end: number }[] }[] = isr.map((c) => ({
    label: c.id.replace(/_/g, " "),
    color: c.color,
    ivs: tl.accessUnion[c.id] ?? [],
  }));
  if (tl.hasReplay) {
    rows.push({ label: "ENGINE ISR PASS", color: "#199e70", ivs: tl.replay.space_isr_pass ?? [] });
    rows.push({ label: "SATCOM OUTAGE", color: "#c98500", ivs: tl.replay.satcom_outage ?? [] });
  }
  const W = 1000;
  const LABEL = 120;
  const rowH = Math.max(4, Math.floor(40 / Math.max(1, rows.length)));
  const x = (s: number) => LABEL + ((W - LABEL) * s) / tl.duration;
  const seek = (clientX: number) => {
    const el = ref.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const fx = ((clientX - r.left) / r.width) * W;
    seekSimTime(Math.max(0, Math.min(tl.duration, ((fx - LABEL) / (W - LABEL)) * tl.duration)));
  };
  return (
    <div
      ref={ref}
      className="ffv-strip"
      data-testid="access-strip"
      onMouseDown={(e) => {
        seek(e.clientX);
        const mv = (ev: MouseEvent) => seek(ev.clientX);
        const up = () => {
          window.removeEventListener("mousemove", mv);
          window.removeEventListener("mouseup", up);
        };
        window.addEventListener("mousemove", mv);
        window.addEventListener("mouseup", up);
      }}
      title="ISR access windows over the AO (propagated NOTIONAL orbits) and replay space effects — click to seek"
    >
      <svg viewBox={`0 0 ${W} 46`} preserveAspectRatio="none">
        {rows.map((r, i) => (
          <g key={r.label}>
            <text x={2} y={3 + i * rowH + rowH - 1} className="ffv-strip-label" style={{ fontSize: Math.min(9, rowH + 1) }}>
              {r.label}
            </text>
            <rect x={LABEL} y={3 + i * rowH} width={W - LABEL} height={rowH - 1} fill="#161b22" />
            {r.ivs.map((iv, k) => (
              <rect key={k} x={x(iv.start)} y={3 + i * rowH} width={Math.max(1.5, x(iv.end) - x(iv.start))} height={rowH - 1} fill={r.color} opacity={0.85} />
            ))}
          </g>
        ))}
        <line x1={x(t)} x2={x(t)} y1={0} y2={46} stroke="#ffd24d" strokeWidth={2} vectorEffect="non-scaling-stroke" />
        <text x={Math.min(W - 60, x(t) + 4)} y={44} className="ffv-strip-label" style={{ fill: "#ffd24d" }}>
          {fmtDPlus(t)}
        </text>
      </svg>
    </div>
  );
}
