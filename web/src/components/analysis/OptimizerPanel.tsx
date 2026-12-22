import { Button, Callout, FormGroup, HTMLTable, NumericInput } from "@blueprintjs/core";
import { FigureCard } from "../help/ExportPng";
import { useState } from "react";
import { CartesianGrid, Cell, Line, ComposedChart, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis, ZAxis } from "recharts";
import type { ParetoPoint } from "../../api/types";
import { INK, seqColor } from "../../lib/colors";
import { fmtNum, fmtUsd } from "../../lib/format";
import { useStore } from "../../store";
import { Empty, NeedsBackend, Section } from "../common";
import { JobProgress } from "./JobProgress";
import { ViewerLock } from "../shell/ViewerMode";

function Pareto({ pts, onPick, picked }: { pts: ParetoPoint[]; onPick?: (id: string) => void; picked?: string | null }) {
  const risks = pts.map((p) => p.human_risk);
  const rLo = Math.min(...risks);
  const rHi = Math.max(...risks);
  const norm = (v: number) => (rHi > rLo ? (v - rLo) / (rHi - rLo) : 0.5);
  const data = pts.map((p) => ({ ...p, costM: p.cost_usd / 1e6 }));
  const front = data.filter((p) => p.on_front).sort((a, b) => a.costM - b.costM);
  return (
    <>
      <ResponsiveContainer width="100%" height={240}>
        <ComposedChart margin={{ top: 8, right: 12, bottom: 16, left: -10 }}>
          <CartesianGrid stroke={INK.grid} />
          <XAxis dataKey="costM" type="number" name="cost" unit="M" domain={["auto", "auto"]} stroke={INK.axis} tick={{ fill: INK.muted, fontSize: 10 }} label={{ value: "cost ($M)", position: "insideBottom", offset: -8, fill: INK.muted, fontSize: 10 }} />
          <YAxis dataKey="robust_score" type="number" name="robust" domain={["auto", "auto"]} stroke={INK.axis} tick={{ fill: INK.muted, fontSize: 10 }} />
          <ZAxis range={[40, 40]} />
          <Tooltip
            contentStyle={{ background: "#252a31", border: "1px solid #404854", fontSize: 11 }}
            content={({ payload }) => {
              const p = payload?.[0]?.payload as (ParetoPoint & { costM: number }) | undefined;
              if (!p) return null;
              return (
                <div className="ffs-chart-tip num">
                  <b>{p.design_id}</b>
                  <div>robust {fmtNum(p.robust_score)} · mean {fmtNum(p.mean_score)}</div>
                  <div>cost {fmtUsd(p.cost_usd)} · risk {fmtNum(p.human_risk)} cas · {p.personnel} pers</div>
                  {p.on_front && <div>on Pareto front</div>}
                </div>
              );
            }}
          />
          <Line data={front} dataKey="robust_score" stroke={INK.secondary} strokeWidth={1} dot={false} isAnimationActive={false} type="stepAfter" />
          <Scatter
            data={data}
            isAnimationActive={false}
            cursor="pointer"
            onClick={(p: { payload?: ParetoPoint }) => p?.payload?.design_id && onPick?.(p.payload.design_id)}
          >
            {data.map((p) => (
              <Cell
                key={p.design_id}
                fill={seqColor(norm(p.human_risk))}
                stroke={p.design_id === picked ? "#4ca6ff" : p.on_front ? "#f0efec" : "#1c2127"}
                strokeWidth={p.design_id === picked ? 3 : p.on_front ? 1.5 : 1}
              />
            ))}
          </Scatter>
        </ComposedChart>
      </ResponsiveContainer>
      <div className="ffs-gradient-legend num">
        <span>human risk {fmtNum(rLo)}</span>
        <i style={{ background: `linear-gradient(90deg, ${seqColor(0)}, ${seqColor(0.5)}, ${seqColor(1)})` }} />
        <span>{fmtNum(rHi)} exp. casualties</span>
        <span className="ffs-muted">· white ring = Pareto front</span>
      </div>
    </>
  );
}

export default function OptimizerPanel() {
  const r = useStore((s) => s.opt);
  const scenario = useStore((s) => s.scenario);
  const launch = useStore((s) => s.launchOptimize);
  const load = useStore((s) => s.loadDesignIntoBuilder);
  const goStep = useStore((s) => s.goStep);
  const [picked, setPicked] = useState<string | null>(null);
  const [loaded, setLoaded] = useState<string | null>(null);
  const pick = async (id: string) => {
    setPicked(id);
    setLoaded(null);
    if (await load(id)) setLoaded(id);
  };
  const [gens, setGens] = useState(20);
  const [pop, setPop] = useState(24);
  const [rpe, setRpe] = useState(6);
  const [lam, setLam] = useState(0.5);
  const [capM, setCapM] = useState<number | null>(null);
  const defCap = (scenario?.blue_constraints?.budget_cap_usd ?? 0) / 1e6;
  const byId = new Map((r?.points ?? []).map((p) => [p.design_id, p]));
  return (
    <NeedsBackend>
      <div className="ffs-scroll ffs-pad">
        <Section title="Launch optimizer">
          <div className="ffs-row">
            <FormGroup label="Budget $M" className="ffs-fg">
              <NumericInput value={capM ?? defCap} min={0} onValueChange={(v) => setCapM(v)} style={{ width: 70 }} />
            </FormGroup>
            <FormGroup label="Gens" className="ffs-fg">
              <NumericInput value={gens} min={1} onValueChange={(v) => setGens(v || 1)} style={{ width: 50 }} />
            </FormGroup>
            <FormGroup label="Pop" className="ffs-fg">
              <NumericInput value={pop} min={4} onValueChange={(v) => setPop(v || 4)} style={{ width: 50 }} />
            </FormGroup>
            <FormGroup label="Runs/eval" className="ffs-fg">
              <NumericInput value={rpe} min={1} onValueChange={(v) => setRpe(v || 1)} style={{ width: 50 }} />
            </FormGroup>
            <FormGroup label="λ" className="ffs-fg">
              <NumericInput value={lam} min={0} stepSize={0.1} minorStepSize={0.05} onValueChange={(v) => setLam(Number.isFinite(v) ? v : 0.5)} style={{ width: 50 }} />
            </FormGroup>
          </div>
          <div className="ffs-muted ffs-small">Robust objective = mean − λ·σ over variants × COAs.</div>
          <ViewerLock>
            <Button
              intent="primary"
              icon="play"
              text="Launch"
              onClick={() =>
                void launch({ budget_cap_usd: capM !== null ? capM * 1e6 : null, generations: gens, population: pop, runs_per_eval: rpe, lam })
              }
            />
          </ViewerLock>
        </Section>
        <JobProgress kind="optimize" />
        {!r || !r.points.length ? (
          <Empty title="No optimizer results yet" icon="scatter-plot">
            Press Launch above to search for force designs that score well for their cost (takes tens of minutes).
          </Empty>
        ) : (
          <>
            <FigureCard
              title="Pareto front: robust score vs cost"
              subtitle="Each dot is a design the optimizer tried; colour = expected casualties; white ring = on the front. Click a dot to load that design."
              help="pareto"
              testId="fig-pareto"
            >
              <Pareto pts={r.points} onPick={(id) => void pick(id)} picked={picked} />
              {picked && (
                <Callout intent={loaded ? "success" : "none"} icon={loaded ? "tick-circle" : "info-sign"} className="ffs-callout-sm" data-testid="pareto-picked" data-no-export="1">
                  {loaded ? (
                    <>
                      <b>{loaded}</b> is now in the Force Builder.{" "}
                      <Button small minimal intent="primary" text="Open builder" rightIcon="arrow-right" onClick={() => goStep("builder")} />{" "}
                      <Button small minimal icon="play" text="Run it" onClick={() => goStep("run")} />
                    </>
                  ) : (
                    <>
                      <b>{picked}</b>: only designs saved as files (the top designs below) can be loaded; this one was an intermediate candidate.
                    </>
                  )}
                </Callout>
              )}
            </FigureCard>
            <Section title="Top designs">
              <HTMLTable compact striped className="ffs-table">
                <thead>
                  <tr>
                    <th>design</th>
                    <th>robust</th>
                    <th>mean</th>
                    <th>cost</th>
                    <th>risk</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {r.top_designs.map((id) => {
                    const p = byId.get(id);
                    return (
                      <tr key={id}>
                        <td>{id}</td>
                        <td className="num">{fmtNum(p?.robust_score)}</td>
                        <td className="num">{fmtNum(p?.mean_score)}</td>
                        <td className="num">{fmtUsd(p?.cost_usd)}</td>
                        <td className="num">{fmtNum(p?.human_risk)}</td>
                        <td>
                          <Button
                            small
                            minimal
                            icon="import"
                            text="Load into builder"
                            onClick={async () => {
                              if (await load(id)) goStep("builder");
                            }}
                          />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </HTMLTable>
            </Section>
          </>
        )}
      </div>
    </NeedsBackend>
  );
}
