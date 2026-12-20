import { Button, Callout, HTMLTable, InputGroup, NumericInput, Tag, Tooltip } from "@blueprintjs/core";
import { useEffect, useMemo, useState } from "react";
import type { ParamMeta } from "../../api/types";
import { useStore } from "../../store";
import { NeedsBackend } from "../common";
import { FigureCard } from "../help/ExportPng";
import { HelpTip } from "../help/HelpTip";

function OverrideInput({ p }: { p: ParamMeta }) {
  const value = useStore((s) => s.paramOverrides[p.param]);
  const set = useStore((s) => s.setParamOverride);
  if (typeof p.default === "boolean") return <span className="ffs-muted">—</span>;
  const [lo, hi] = p.bounds;
  const v = typeof value === "number" ? value : undefined;
  const out = v !== undefined && (v < lo || v > hi);
  return (
    <div className="ffs-row" style={{ flexWrap: "nowrap" }}>
      <NumericInput
        small
        fill
        buttonPosition="none"
        placeholder={String(p.default)}
        value={v ?? ""}
        stepSize={(hi - lo) / 20 || 0.1}
        minorStepSize={null}
        majorStepSize={null}
        intent={out ? "warning" : v !== undefined ? "primary" : "none"}
        onValueChange={(n, s) => set(p.param, s === "" || !Number.isFinite(n) ? null : n)}
        data-testid={`param-${p.param}`}
        style={{ width: 80 }}
      />
      {out && (
        <Tooltip content="Outside the documented bounds: the result is an extrapolation" compact>
          <Tag minimal intent="warning" icon="warning-sign" />
        </Tooltip>
      )}
    </div>
  );
}

export default function ExpertParamsPanel() {
  const params = useStore((s) => s.params);
  const load = useStore((s) => s.loadParams);
  const overrides = useStore((s) => s.paramOverrides);
  const clear = useStore((s) => s.clearParamOverrides);
  const goStep = useStore((s) => s.goStep);
  const variants = useStore((s) => s.variants);
  const [q, setQ] = useState("");
  useEffect(() => {
    if (!params.length) void load();
  }, [params.length, load]);
  const groups = useMemo(() => {
    const needle = q.toLowerCase();
    const m = new Map<string, ParamMeta[]>();
    params
      .filter((p) => !needle || `${p.param} ${p.assumption} ${p.description} ${p.rationale} ${p.source ?? ""}`.toLowerCase().includes(needle))
      .forEach((p) => m.set(p.group, [...(m.get(p.group) ?? []), p]));
    return [...m.entries()];
  }, [params, q]);
  const n = Object.keys(overrides).length;
  const nNotional = params.filter((p) => p.notional).length;

  return (
    <NeedsBackend>
      <div className="ffs-scroll ffs-pad" data-testid="expert-params">
        <Callout icon="settings" className="ffs-callout-sm" intent={n ? "warning" : "none"}>
          Every global model parameter, with its assumption ID, plausible bounds and whether it is sourced or notional ({nNotional} of {params.length} are
          notional). Type a value to override it for <b>Watch one battle</b> replays; Monte Carlo runs use the model variants instead.{" "}
          <HelpTip k="expert_mode" />
          {n > 0 && (
            <div className="ffs-row" style={{ marginTop: 6 }}>
              <Tag intent="warning" data-testid="override-count">{n} override(s) active</Tag>
              <Button small text="Clear all" onClick={clear} />
              <Button small icon="eye-open" text="Run a replay with them" onClick={() => goStep("run")} />
            </div>
          )}
        </Callout>
        <InputGroup leftIcon="search" placeholder="Filter by name, assumption ID or text…" value={q} onChange={(e) => setQ(e.target.value)} style={{ margin: "6px 0" }} />
        <FigureCard title="Model parameters (ModelParams)" subtitle="Assumption register: id, default, bounds used by sensitivity analysis, provenance" testId="fig-params">
          <div className="ffs-table-wrap">
            <HTMLTable compact className="ffs-table ffs-params-table" data-testid="params-table">
              <thead>
                <tr>
                  <th>parameter</th>
                  <th>id</th>
                  <th>default</th>
                  <th>bounds</th>
                  <th>source</th>
                  <th data-no-export="1">override</th>
                </tr>
              </thead>
              {groups.map(([g, ps]) => (
                <tbody key={g}>
                  <tr className="ffs-group-row">
                    <td colSpan={6}>{g}</td>
                  </tr>
                  {ps.map((p) => (
                    <tr key={p.param} className={overrides[p.param] !== undefined ? "ffs-row-sel" : ""}>
                      <td>
                        <Tooltip content={<div className="ffs-help-tip"><div className="ffs-help-term">{p.param}</div>{p.description}{p.rationale && <div className="ffs-help-why">{p.rationale}</div>}</div>} placement="right" hoverOpenDelay={250}>
                          <span className="ffs-param-name">{p.description}</span>
                        </Tooltip>
                        <div className="num ffs-muted ffs-param-key">{p.param}</div>
                      </td>
                      <td className="num">{p.assumption}</td>
                      <td className="num">{String(p.default)}</td>
                      <td className="num">
                        {p.bounds[0]}–{p.bounds[1]}
                      </td>
                      <td>{p.notional ? <Tag minimal>notional</Tag> : <Tag minimal intent="success">{p.source}</Tag>}</td>
                      <td data-no-export="1">
                        <OverrideInput p={p} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              ))}
            </HTMLTable>
          </div>
        </FigureCard>
        {variants.length > 0 && (
          <FigureCard title="Model-ensemble variants" subtitle="Alternative assumption sets every Monte Carlo can include" help="variant" testId="fig-variants">
            <HTMLTable compact className="ffs-table">
              <thead>
                <tr>
                  <th>variant</th>
                  <th>overrides</th>
                </tr>
              </thead>
              <tbody>
                {variants.map((v) => (
                  <tr key={v.id}>
                    <td>
                      <b>{v.name}</b>
                      <div className="ffs-muted ffs-small">{v.description}</div>
                    </td>
                    <td className="num ffs-small">
                      {Object.entries(v.overrides)
                        .map(([k, x]) => `${k}=${x}`)
                        .join(", ") || "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </HTMLTable>
          </FigureCard>
        )}
      </div>
    </NeedsBackend>
  );
}
