/**
 * Space & EW panel: satellite access windows over the AO (Gantt), PNT accuracy and SATCOM availability
 * over time, and the jamming on/off timeline. Every chart says where its data comes from:
 * "replay" = effect zones in the loaded replay frames (engine truth); "orbits" = SGP4 propagation of the
 * NOTIONAL constellations (geometry only, display). All charts share the clock cursor; click to seek.
 */
import "../map/views.css";
import { Tag } from "@blueprintjs/core";
import { useEffect, useRef } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { EFFECT_COLORS, EFFECT_LABELS } from "../../lib/colors";
import { fmtDPlus } from "../../lib/format";
import { useStore } from "../../store";
import { seekSimTime, useSimTime, useViews } from "../../store/viewsStore";
import { Empty, Loading, OfflineState } from "../common";
import { useSpaceTimeline, type SpaceTimeline } from "./spaceData";

interface GanttRow {
  label: string;
  color: string;
  ivs: { start: number; end: number; intensity?: number; title?: string }[];
}

const AXIS = { stroke: "#5f6b7c", fontSize: 10 };
const hoursTick = (v: number) => `H+${Math.round(v / 3600)}`;

function Gantt({ rows, duration, t, testId }: { rows: GanttRow[]; duration: number; t: number; testId?: string }) {
  const ref = useRef<SVGSVGElement>(null);
  const W = 1000;
  const L = 170;
  const rh = 14;
  const H = rows.length * rh + 18;
  const x = (s: number) => L + ((W - L - 6) * Math.max(0, Math.min(duration, s))) / duration;
  const ticks: number[] = [];
  const stepH = duration > 24 * 3600 ? 6 : duration > 8 * 3600 ? 2 : 1;
  for (let h = 0; h * 3600 <= duration; h += stepH) ticks.push(h * 3600);
  return (
    <svg
      ref={ref}
      className="ffv-gantt"
      viewBox={`0 0 ${W} ${H}`}
      style={{ height: H * 0.9, cursor: "pointer" }}
      preserveAspectRatio="none"
      data-testid={testId}
      onClick={(e) => {
        const r = ref.current?.getBoundingClientRect();
        if (!r) return;
        const fx = ((e.clientX - r.left) / r.width) * W;
        if (fx >= L) seekSimTime(((fx - L) / (W - L - 6)) * duration);
      }}
    >
      {ticks.map((s) => (
        <g key={s}>
          <line x1={x(s)} x2={x(s)} y1={0} y2={H - 14} stroke="#252c35" vectorEffect="non-scaling-stroke" />
          <text x={x(s)} y={H - 3} fontSize={9} fill="#8f99a8" textAnchor="middle">
            {hoursTick(s)}
          </text>
        </g>
      ))}
      {rows.map((r, i) => (
        <g key={r.label + i}>
          <text x={4} y={i * rh + 10} fontSize={9.5} fill="#c5cbd3">
            {r.label}
          </text>
          <rect x={L} y={i * rh + 2} width={W - L - 6} height={rh - 4} fill="#151a21" />
          {r.ivs.map((iv, k) => (
            <rect
              key={k}
              x={x(iv.start)}
              y={i * rh + 2}
              width={Math.max(2, x(iv.end) - x(iv.start))}
              height={rh - 4}
              rx={2}
              fill={r.color}
              opacity={iv.intensity !== undefined ? 0.35 + 0.65 * Math.min(1, iv.intensity) : 0.9}
            >
              <title>{`${iv.title ?? r.label}: ${fmtDPlus(iv.start)} – ${fmtDPlus(iv.end)} (${Math.max(1, Math.round((iv.end - iv.start) / 60))} min)${
                iv.intensity !== undefined ? ` · intensity ${iv.intensity.toFixed(2)}` : ""
              }`}</title>
            </rect>
          ))}
        </g>
      ))}
      <line x1={x(t)} x2={x(t)} y1={0} y2={H - 14} stroke="#ffd24d" strokeWidth={2} vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

function SeriesChart({
  tl,
  t,
  lines,
  yLabel,
  domain,
  testId,
}: {
  tl: SpaceTimeline;
  t: number;
  lines: { key: string; name: string; color: string; step?: boolean }[];
  yLabel: string;
  domain?: [number | "auto", number | "auto"];
  testId?: string;
}) {
  return (
    <div style={{ height: 130 }} data-testid={testId}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart
          data={tl.series}
          margin={{ top: 4, right: 12, left: 0, bottom: 0 }}
          onClick={(e) => {
            const v = (e as { activeLabel?: number | string } | null)?.activeLabel;
            if (v !== undefined) seekSimTime(Number(v));
          }}
        >
          <CartesianGrid stroke="#222a33" vertical={false} />
          <XAxis dataKey="t" type="number" domain={[0, tl.duration]} tickFormatter={hoursTick} tick={AXIS} stroke="#3a434e" />
          <YAxis tick={AXIS} stroke="#3a434e" width={44} domain={domain ?? ["auto", "auto"]} label={{ value: yLabel, angle: -90, position: "insideLeft", fill: "#8f99a8", fontSize: 9, dy: 30 }} />
          <Tooltip
            contentStyle={{ background: "#1c2127", border: "1px solid #404854", fontSize: 11 }}
            labelFormatter={(v) => fmtDPlus(Number(v))}
            formatter={(v: number | string, n: string) => [typeof v === "number" ? (Math.abs(v) < 10 ? v.toFixed(2) : v.toFixed(0)) : v, n]}
          />
          {lines.map((l) => (
            <Line key={l.key} dataKey={l.key} name={l.name} stroke={l.color} strokeWidth={2} dot={false} type={l.step ? "stepAfter" : "monotone"} isAnimationActive={false} connectNulls={false} />
          ))}
          <ReferenceLine x={t} stroke="#ffd24d" strokeWidth={1.5} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export default function SpaceEwPanel() {
  const backend = useStore((s) => s.backend);
  const scenario = useStore((s) => s.scenario);
  const cons = useViews((s) => s.constellations);
  const constStatus = useViews((s) => s.constStatus);
  const constError = useViews((s) => s.constError);
  const loadConstellations = useViews((s) => s.loadConstellations);
  const tl = useSpaceTimeline();
  const { t, source } = useSimTime();

  useEffect(() => {
    if (backend === "online" && constStatus === "idle") void loadConstellations();
  }, [backend, constStatus, loadConstellations]);
  if (backend === "offline" && !scenario) return <OfflineState />;
  if (!scenario || !tl) return <Loading label="Loading scenario…" />;

  // --- access Gantt rows: one per ISR satellite (propagated) + engine passes by side (replay)
  const accessRows: GanttRow[] = [];
  for (const c of cons?.constellations ?? []) {
    if (c.role !== "isr_eo" && c.role !== "isr_sar") continue;
    const ws = tl.access[c.id] ?? [];
    for (const s of c.satellites) {
      const name = String(s.OBJECT_NAME);
      accessRows.push({
        label: `${name.replace(/^BLUE_|^RED_/, "")} ${c.role === "isr_sar" ? "SAR" : "EO"}`,
        color: c.color,
        ivs: ws.filter((w) => w.sat === name).map((w) => ({ start: w.start, end: w.end, title: `${name} max el ${w.maxElevationDeg.toFixed(0)}°` })),
      });
    }
  }
  const passes = tl.replay.space_isr_pass ?? [];
  if (tl.hasReplay) {
    accessRows.push({ label: "ENGINE pass · Blue (replay)", color: "#199e70", ivs: passes.filter((p) => p.owner === "blue").map((p) => ({ ...p, title: p.label })) });
    accessRows.push({ label: "ENGINE pass · Red (replay)", color: "#e76a6e", ivs: passes.filter((p) => p.owner === "red").map((p) => ({ ...p, title: p.label })) });
  }

  // --- jamming / EW timeline rows from the replay
  const ewKinds = ["jamming_comms", "jamming_gnss", "pnt_degraded", "cyber_c2", "satcom_outage"];
  const jamRows: GanttRow[] = [];
  for (const k of ewKinds) {
    const ivs = tl.replay[k] ?? [];
    if (!ivs.length) continue;
    const byOwner = new Map<string, typeof ivs>();
    ivs.forEach((iv) => byOwner.set(iv.owner, [...(byOwner.get(iv.owner) ?? []), iv]));
    for (const [owner, list] of byOwner)
      jamRows.push({
        label: `${EFFECT_LABELS[k] ?? k} · ${owner} (${list.length})`,
        color: EFFECT_COLORS[k] ?? "#8f99a8",
        ivs: list.map((iv) => ({ start: iv.start, end: iv.end, intensity: iv.intensity, title: iv.label })),
      });
  }
  const cur = tl.series[Math.min(tl.series.length - 1, Math.max(0, Math.round(t / 300)))];

  return (
    <div className="ffv-spew" data-testid="space-ew-panel">
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <Tag minimal intent={source === "replay" ? "success" : "none"}>clock: {source === "replay" ? "replay" : "preview"} {fmtDPlus(t)}</Tag>
        {cur && (
          <>
            <Tag minimal>GNSS in view {cur.gnss_vis ?? "–"}</Tag>
            <Tag minimal>PDOP {cur.pdop != null ? cur.pdop.toFixed(2) : "–"}</Tag>
            <Tag minimal>σ PNT {cur.pnt_sigma_m != null ? `${cur.pnt_sigma_m.toFixed(1)} m` : "–"}</Tag>
            <Tag minimal>SATCOM sats in view {cur.satcom_vis ?? "–"}</Tag>
            {cur.satcom_avail != null && (
              <Tag minimal intent={cur.satcom_avail >= 0.5 ? "success" : "danger"}>SATCOM {cur.satcom_avail >= 0.5 ? "UP" : "OUTAGE"} (replay)</Tag>
            )}
          </>
        )}
        <span className="ffv-src ffv-notional">Orbits NOTIONAL (data/space/constellations.yaml)</span>
        {constStatus === "error" && <span style={{ color: "#e76a6e" }}>constellations: {constError}</span>}
      </div>

      <h4>
        ISR access windows over the AO <span className="ffv-src">orbits: elevation ≥ mask and within sensor half-angle{tl.hasReplay ? "; replay: engine SPACE_ISR_PASS zones" : ""}</span>
      </h4>
      {accessRows.length ? <Gantt rows={accessRows} duration={tl.duration} t={t} testId="access-gantt" /> : <Empty icon="satellite" title="No constellations loaded" />}

      <h4>
        PNT accuracy (1σ horizontal+vertical) <span className="ffv-src">orbits: UERE × PDOP; degraded by replay GNSS jamming / PNT zones at the AO (notional display model)</span>
      </h4>
      <SeriesChart tl={tl} t={t} yLabel="σ m" lines={[{ key: "pnt_sigma_m", name: "PNT σ (m)", color: "#fbb360" }]} testId="pnt-chart" />
      <SeriesChart tl={tl} t={t} yLabel="sats" lines={[{ key: "gnss_vis", name: "GNSS satellites in view", color: "#9085e9", step: true }]} />

      <h4>
        SATCOM availability <span className="ffv-src">{tl.hasReplay ? "replay: 1 = up, 0 = SATCOM_OUTAGE active" : "no replay — geometry only"}; orbits: LEO/GEO SATCOM satellites above the terminal mask</span>
      </h4>
      {tl.hasReplay && <SeriesChart tl={tl} t={t} yLabel="avail" domain={[0, 1]} lines={[{ key: "satcom_avail", name: "SATCOM availability (replay)", color: "#32a467", step: true }]} testId="satcom-chart" />}
      <SeriesChart tl={tl} t={t} yLabel="sats" lines={[{ key: "satcom_vis", name: "SATCOM satellites in view", color: "#72ca9b", step: true }]} />

      <h4>
        Jamming / EW on-off timeline <span className="ffv-src">replay effect zones; bar opacity = intensity</span>
      </h4>
      {tl.hasReplay ? (
        jamRows.length ? (
          <Gantt rows={jamRows} duration={tl.duration} t={t} testId="jam-gantt" />
        ) : (
          <Empty icon="feed" title="No EW zones in this replay" />
        )
      ) : (
        <Empty icon="feed" title="No replay loaded">
          Run a replay to see when jamming, GNSS denial, PNT degradation and SATCOM outages were active.
        </Empty>
      )}
    </div>
  );
}
