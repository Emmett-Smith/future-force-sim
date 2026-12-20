/**
 * Side-profile view (altitude vs range) along the line drawn on the 2D map: terrain + land-cover
 * obstruction, 4/3-earth radar horizon from a sensor at the line start, terrain-masked "radar
 * shadow" shading, and UAS / air tracks within a corridor of the line at their replay altitude
 * (coloured by whether the sensor can see them). Equations: profileMath.ts.
 */
import "./views.css";
import { Button, HTMLSelect, NumericInput, Tag } from "@blueprintjs/core";
import { useMemo, useRef, useState } from "react";
import type { XY } from "../../api/types";
import { entitiesAt } from "../../lib/replay";
import { useStore } from "../../store";
import { useSimTime, useViews } from "../../store/viewsStore";
import { Empty, Loading, OfflineState } from "../common";
import { computeProfile, groundAt, hMinAt, maskedFraction, projectOnLine } from "./profileMath";

const CORRIDOR_M = 3000;
const W = 1000;
const H = 300;
const M = { l: 48, r: 12, t: 10, b: 24 };

export default function ProfileView() {
  const backend = useStore((s) => s.backend);
  const scenario = useStore((s) => s.scenario);
  const frames = useStore((s) => s.frames);
  const profile = useViews((s) => s.profile);
  const startDraw = useViews((s) => s.startProfileDraw);
  const setLine = useViews((s) => s.setProfileLine);
  const patch = useViews((s) => s.patchProfile);
  const { t } = useSimTime();
  const svgRef = useRef<SVGSVGElement>(null);
  const [aglProbe, setAglProbe] = useState(100);

  const calc = useMemo(() => (profile.data ? computeProfile(profile.data, profile.sensorMastM) : null), [profile.data, profile.sensorMastM]);
  const entities = useMemo(() => (frames.length ? entitiesAt(frames, t) : []), [frames, t]);

  // candidate sensor sites: Blue entities with sensors (replay) + scenario sensor-like named positions
  const sites = useMemo(() => {
    const out: { id: string; label: string; pos: XY }[] = [];
    const seen = new Set<string>();
    for (const e of entities) {
      if (e.side !== "blue" || e.count <= 0 || e.domain === "air") continue;
      if (!["air_defense", "c_uas", "isr", "recon", "ew"].includes(e.category)) continue;
      if (seen.has(e.unit_id)) continue;
      seen.add(e.unit_id);
      out.push({ id: `e:${e.id}`, label: `${e.name} (${e.category})`, pos: [e.x, e.y] });
    }
    for (const p of scenario?.named_positions ?? []) {
      if (["air_defense_site", "observation_post", "relay", "command_post"].includes(String(p.kind)))
        out.push({ id: `p:${p.id}`, label: `${p.name}`, pos: p.pos });
    }
    return out;
  }, [entities, scenario]);

  if (backend === "offline" && !scenario) return <OfflineState />;
  if (!scenario) return <Loading label="Loading scenario…" />;

  const head = (
    <div className="ffv-profile-head">
      <Button small icon="timeline-area-chart" text={profile.drawing ? "Click on the map…" : profile.b ? "Redraw line" : "Draw line on map"} active={profile.drawing > 0} onClick={startDraw} data-testid="profile-draw-panel" />
      <span>Sensor at A:</span>
      <HTMLSelect
        minimal
        value={profile.sensorId ?? ""}
        onChange={(e) => {
          const id = e.target.value || null;
          patch({ sensorId: id });
          const s = sites.find((x) => x.id === id);
          if (s && profile.b) setLine([Math.round(s.pos[0]), Math.round(s.pos[1])], profile.b);
        }}
        options={[{ value: "", label: "line start (A)" }, ...sites.map((s) => ({ value: s.id, label: s.label }))]}
        data-testid="profile-sensor"
      />
      <span>mast</span>
      <NumericInput small value={profile.sensorMastM} min={0} max={200} stepSize={5} onValueChange={(v) => patch({ sensorMastM: Number.isFinite(v) ? v : 0 })} style={{ width: 54 }} buttonPosition="none" />
      <span>m · probe AGL</span>
      <NumericInput small value={aglProbe} min={0} max={5000} stepSize={50} onValueChange={(v) => setAglProbe(Number.isFinite(v) ? v : 0)} style={{ width: 60 }} buttonPosition="none" />
      <span>m</span>
      {profile.status === "loading" && <Tag minimal>sampling terrain…</Tag>}
    </div>
  );

  if (!profile.a || !profile.b)
    return (
      <div className="ffv-profile" data-testid="profile-view">
        {head}
        <Empty icon="timeline-area-chart" title="No profile line">
          Click <b>Profile line</b> on the map toolbar (or above), then click two points on the map. The profile shows terrain, the 4/3-earth
          radar horizon from a sensor at A, line-of-sight masking and UAS altitudes along the line.
        </Empty>
      </div>
    );
  if (profile.status === "error")
    return (
      <div className="ffv-profile" data-testid="profile-view">
        {head}
        <Empty icon="error" title="Terrain profile unavailable">
          {profile.error}
        </Empty>
      </div>
    );
  if (!calc || !profile.data)
    return (
      <div className="ffv-profile" data-testid="profile-view">
        {head}
        <Loading label="Sampling terrain…" />
      </div>
    );

  const a = profile.a;
  const b = profile.b;
  const len = profile.data.length_m;
  // air tracks within the corridor
  const air = entities
    .filter((e) => e.domain === "air" && e.count > 0 && e.status !== "destroyed")
    .map((e) => ({ e, ...projectOnLine(a, b, [e.x, e.y]) }))
    .filter((r) => r.along >= 0 && r.along <= len && r.cross <= CORRIDOR_M)
    .map((r) => {
      const g = groundAt(calc, r.along);
      const alt = g + Math.max(0, r.e.z);
      return { ...r, alt, visible: alt >= hMinAt(calc, r.along) };
    });
  const yMaxData = Math.max(...calc.top, calc.sensorH, ...air.map((x) => x.alt), ...calc.hMin.filter(Number.isFinite)) + 30;
  const yMax = Math.min(Math.max(150, yMaxData), Math.max(400, ...air.map((x) => x.alt + 50)));
  const yMin = Math.min(0, ...calc.ground) - 5;
  const sx = (d: number) => M.l + ((W - M.l - M.r) * d) / Math.max(1, len);
  const sy = (h: number) => H - M.b - ((H - M.t - M.b) * (Math.min(h, yMax) - yMin)) / (yMax - yMin);
  const path = (ys: number[]) => calc.d.map((d, i) => `${i ? "L" : "M"}${sx(d).toFixed(1)},${sy(ys[i]).toFixed(1)}`).join("");
  const area = (lo: number[], hi: number[]) =>
    path(hi) + calc.d.map((_, k) => calc.d.length - 1 - k).map((i) => `L${sx(calc.d[i]).toFixed(1)},${sy(lo[i]).toFixed(1)}`).join("") + "Z";
  const shadowHi = calc.hMin.map((h, i) => Math.max(calc.top[i], Math.min(h, yMax)));
  const ticksX = niceTicks(0, len / 1000, 8);
  const ticksY = niceTicks(yMin, yMax, 5);
  const masked = maskedFraction(calc, aglProbe);
  const hov = profile.hover ? projectOnLine(a, b, profile.hover).along : null;

  return (
    <div className="ffv-profile" data-testid="profile-view">
      {head}
      <div className="ffv-profile-stats">
        <span>
          line <b className="num">{(len / 1000).toFixed(1)} km</b>
        </span>
        <span>
          sensor height <b className="num">{calc.sensorH.toFixed(0)} m ASL</b>
        </span>
        <span>
          smooth-earth radar horizon (4/3 R) <b className="num">{(calc.horizonM / 1000).toFixed(1)} km</b>
        </span>
        <span data-testid="profile-masked">
          masked at {aglProbe} m AGL <b className="num">{Math.round(masked * 100)}%</b> of line
        </span>
        <span>
          air tracks in ±{CORRIDOR_M / 1000} km corridor <b className="num">{air.length}</b> ({air.filter((x) => x.visible).length} visible)
        </span>
      </div>
      <div className="ffv-profile-chart">
        <svg
          ref={svgRef}
          viewBox={`0 0 ${W} ${H}`}
          preserveAspectRatio="none"
          style={{ width: "100%", height: "100%" }}
          data-testid="profile-svg"
          onMouseMove={(ev) => {
            const r = svgRef.current?.getBoundingClientRect();
            if (!r) return;
            const fx = ((ev.clientX - r.left) / r.width) * W;
            const d = Math.max(0, Math.min(len, ((fx - M.l) / (W - M.l - M.r)) * len));
            const f = d / Math.max(1, len);
            patch({ hover: [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f] });
          }}
          onMouseLeave={() => patch({ hover: null })}
        >
          <rect x={M.l} y={M.t} width={W - M.l - M.r} height={H - M.t - M.b} fill="#0f141a" />
          {ticksY.map((v) => (
            <g key={`y${v}`}>
              <line x1={M.l} x2={W - M.r} y1={sy(v)} y2={sy(v)} stroke="#222a33" vectorEffect="non-scaling-stroke" />
              <text x={M.l - 4} y={sy(v) + 3} fontSize={9} fill="#8f99a8" textAnchor="end">
                {Math.round(v)}
              </text>
            </g>
          ))}
          {ticksX.map((v) => (
            <text key={`x${v}`} x={sx(v * 1000)} y={H - 8} fontSize={9} fill="#8f99a8" textAnchor="middle">
              {v} km
            </text>
          ))}
          {/* LOS-masked region (radar shadow) */}
          <path d={area(calc.top, shadowHi)} fill="rgba(231,106,110,0.22)" stroke="none" data-testid="profile-shadow" />
          {/* obstruction band */}
          <path d={area(calc.ground, calc.top)} fill="#2f4a2c" />
          {/* terrain */}
          <path d={area(calc.ground.map(() => yMin), calc.ground)} fill="#5a4a36" />
          {calc.d.map((d, i) =>
            profile.data!.water[i] && i > 0 ? <rect key={i} x={sx(calc.d[i - 1])} width={Math.max(0.5, sx(d) - sx(calc.d[i - 1]))} y={sy(calc.ground[i]) - 1} height={3} fill="#2d72d2" /> : null,
          )}
          {/* lowest visible altitude and smooth-earth horizon */}
          <path d={path(calc.hMin.map((h) => Math.min(h, yMax)))} fill="none" stroke="#e76a6e" strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
          <path d={path(calc.hSmooth)} fill="none" stroke="#fbb360" strokeDasharray="5 4" strokeWidth={1} vectorEffect="non-scaling-stroke" />
          {/* sensor */}
          <line x1={sx(0)} x2={sx(0)} y1={sy(calc.ground[0])} y2={sy(calc.sensorH)} stroke="#4c90f0" strokeWidth={3} vectorEffect="non-scaling-stroke" />
          <circle cx={sx(0)} cy={sy(calc.sensorH)} r={4} fill="#4c90f0" />
          {/* air tracks + sight lines */}
          {air.map((r) => (
            <g key={r.e.id}>
              <line x1={sx(0)} y1={sy(calc.sensorH)} x2={sx(r.along)} y2={sy(r.alt)} stroke={r.visible ? "rgba(50,164,103,0.5)" : "rgba(231,106,110,0.35)"} strokeDasharray="3 3" vectorEffect="non-scaling-stroke" />
              <line x1={sx(r.along)} x2={sx(r.along)} y1={sy(r.alt)} y2={sy(groundAt(calc, r.along))} stroke="#8f99a8" strokeDasharray="1 2" vectorEffect="non-scaling-stroke" />
              <circle cx={sx(r.along)} cy={sy(r.alt)} r={4.5} fill={r.e.side === "red" ? "#e76a6e" : "#4c90f0"} stroke={r.visible ? "#32a467" : "#111"} strokeWidth={2} />
              <text x={sx(r.along) + 6} y={sy(r.alt) - 5} fontSize={9} fill="#c5cbd3">
                {r.e.name} {Math.round(r.e.z)} m
              </text>
            </g>
          ))}
          {hov !== null && <line x1={sx(hov)} x2={sx(hov)} y1={M.t} y2={H - M.b} stroke="#fff" strokeOpacity={0.5} vectorEffect="non-scaling-stroke" />}
          <text x={M.l + 4} y={M.t + 10} fontSize={9} fill="#8f99a8">
            altitude m ASL · A → B
          </text>
        </svg>
      </div>
      <div className="ffs-legend-inline">
        <span className="ffs-legend-item"><i style={{ background: "#5a4a36" }} />terrain</span>
        <span className="ffs-legend-item"><i style={{ background: "#2f4a2c" }} />forest / urban obstruction</span>
        <span className="ffs-legend-item"><i style={{ background: "rgba(231,106,110,0.5)" }} />masked from sensor (radar shadow)</span>
        <span className="ffs-legend-item"><i style={{ background: "#e76a6e" }} />lowest visible altitude</span>
        <span className="ffs-legend-item"><i style={{ background: "#fbb360" }} />smooth 4/3-earth horizon</span>
        <span className="ffs-legend-item">elevation is procedural (no DEM in the package)</span>
      </div>
    </div>
  );
}

function niceTicks(lo: number, hi: number, n: number): number[] {
  const span = Math.max(1e-9, hi - lo);
  const raw = span / n;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw;
  const out: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(Math.round(v * 1000) / 1000);
  return out;
}
