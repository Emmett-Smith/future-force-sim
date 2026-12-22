import { Button, HTMLTable, InputGroup, SegmentedControl, Spinner, Tag } from "@blueprintjs/core";
import { useEffect, useMemo, useState } from "react";
import type { ScenarioInfo } from "../../api/types";
import { fmtUsd } from "../../lib/format";
import { useStore } from "../../store";
import { Hint, HelpTip } from "../help/HelpTip";
import { NeedsBackend, Section } from "../common";
import { ViewerLock } from "../shell/ViewerMode";

function ScenarioCard({ s }: { s: ScenarioInfo }) {
  const select = useStore((st) => st.selectScenario);
  const switching = useStore((st) => st.switchingScenario);
  const [more, setMore] = useState(false);
  const desc = s.description || "";
  return (
    <div className={`ffs-scard ${s.active ? "active" : ""} ${s.official ? "official" : ""}`} data-testid={`scenario-card-${s.id}`} data-active={s.active}>
      <div className="ffs-scard-head">
        <span className={`ffs-class-tag ${s.official ? "official" : "notional"}`}>{s.official ? "OFFICIAL PACKAGE" : "NOTIONAL"}</span>
        {s.active && (
          <Tag intent="success" minimal icon="tick-circle">
            Active
          </Tag>
        )}
      </div>
      <div className="ffs-scard-title">{s.name}</div>
      <div className="ffs-scard-desc">
        {more || desc.length < 220 ? desc : `${desc.slice(0, 220)}…`}{" "}
        {desc.length >= 220 && (
          <button type="button" className="ffs-linklike" onClick={() => setMore(!more)}>
            {more ? "less" : "more"}
          </button>
        )}
      </div>
      {s.loads && (
        <div className="ffs-scard-facts num">
          <span>{s.duration_h} h battle</span>
          <span>{s.n_objectives} objectives</span>
          <span>{s.n_phase_lines} phase lines</span>
          {!!s.n_provenance && (
            <Hint k="provenance">
              <span>
                {s.n_sourced} sourced · {s.n_assumptions} assumptions
              </span>
            </Hint>
          )}
        </div>
      )}
      {!s.active && (
        <Hint k="scenario_switch">
          <ViewerLock>
            <Button
              intent={s.official ? "primary" : "none"}
              icon="swap-horizontal"
              text="Use this scenario"
              disabled={!s.loads || switching}
              loading={switching}
              onClick={() => void select(s.id)}
              data-testid={`scenario-use-${s.id}`}
            />
          </ViewerLock>
        </Hint>
      )}
    </div>
  );
}

function Provenance() {
  const prov = useStore((s) => s.provenance);
  const load = useStore((s) => s.loadProvenance);
  const scenarioId = useStore((s) => s.scenario?.id);
  const [kind, setKind] = useState<"all" | "source" | "assumption" | "notional">("all");
  const [q, setQ] = useState("");
  useEffect(() => {
    if (!prov || prov.scenario_id !== scenarioId) void load();
  }, [prov, scenarioId, load]);
  const items = useMemo(
    () =>
      (prov?.items ?? []).filter(
        (i) => (kind === "all" || i.kind === kind) && (!q || `${i.key} ${i.note ?? ""} ${i.rationale ?? ""} ${i.source ?? ""}`.toLowerCase().includes(q.toLowerCase())),
      ),
    [prov, kind, q],
  );
  if (!prov) return <Spinner size={16} />;
  return (
    <Section title="Scenario provenance (expert)" right={<HelpTip k="provenance" />}>
      <div className="ffs-row" style={{ marginBottom: 6 }}>
        <SegmentedControl
          small
          value={kind}
          onValueChange={(v) => setKind(v as typeof kind)}
          options={[
            { label: `All ${prov.items.length}`, value: "all" },
            { label: `Sourced ${prov.items.filter((i) => i.kind === "source").length}`, value: "source" },
            { label: `Assumption ${prov.items.filter((i) => i.kind === "assumption").length}`, value: "assumption" },
            { label: `Notional ${prov.items.filter((i) => i.kind === "notional").length}`, value: "notional" },
          ]}
        />
        <InputGroup small leftIcon="search" placeholder="filter" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <div className="ffs-table-wrap ffs-prov-wrap">
        <HTMLTable compact className="ffs-table" data-testid="provenance-table">
          <thead>
            <tr>
              <th>item</th>
              <th>type</th>
              <th>source / note</th>
            </tr>
          </thead>
          <tbody>
            {items.map((i) => (
              <tr key={i.key}>
                <td className="num">{i.key}</td>
                <td>
                  <Tag minimal intent={i.kind === "source" ? "success" : i.kind === "assumption" ? "warning" : "none"}>{i.kind}</Tag>
                </td>
                <td className="ffs-small">
                  {i.source && <span className="num">{i.source} </span>}
                  {i.note && <span>{i.note} </span>}
                  {i.rationale && <span className="ffs-muted">{i.rationale}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </HTMLTable>
      </div>
    </Section>
  );
}

function MissionGlance() {
  const scenario = useStore((s) => s.scenario);
  const coas = useStore((s) => s.coas);
  const oob = useStore((s) => s.redOob);
  if (!scenario) return null;
  const budget = scenario.blue_constraints?.budget_cap_usd;
  const pers = scenario.blue_constraints?.personnel_cap;
  const redUnits = oob?.units?.length ?? 0;
  return (
    <Section title="Mission at a glance">
      <div className="ffs-glance">
        <div>
          <div className="ffs-glance-k">
            Defend <HelpTip k="cond_terrain" />
          </div>
          <div>{scenario.objectives.map((o) => o.name).join(" · ") || "—"}</div>
        </div>
        <div>
          <div className="ffs-glance-k">
            Phase lines <HelpTip k="pl" />
          </div>
          <div>{[...scenario.phase_lines].sort((a, b) => a.order - b.order).map((p) => p.name).join(" → ") || "—"}</div>
        </div>
        <div>
          <div className="ffs-glance-k">
            Red force <HelpTip k="oob" />
          </div>
          <div>
            {oob?.name ?? "—"} {redUnits ? `(${redUnits} units)` : ""}
          </div>
        </div>
        <div>
          <div className="ffs-glance-k">
            Red plans to test <HelpTip k="coa" />
          </div>
          <div>{coas.length ? `${coas.length} courses of action` : "—"}</div>
        </div>
        <div>
          <div className="ffs-glance-k">
            Budget / personnel cap <HelpTip k="cost" />
          </div>
          <div className="num">
            {budget ? fmtUsd(budget) : "—"} · {pers ? `${pers} people` : "—"}
          </div>
        </div>
        <div>
          <div className="ffs-glance-k">Start / length</div>
          <div className="num">
            {scenario.start_time.slice(0, 16).replace("T", " ")} · {scenario.duration_h} h
          </div>
        </div>
      </div>
    </Section>
  );
}

export default function ScenarioPanel() {
  const scenarios = useStore((s) => s.scenarios);
  const status = useStore((s) => s.scenariosStatus);
  const scenario = useStore((s) => s.scenario);
  const expert = useStore((s) => s.expertMode);
  const goStep = useStore((s) => s.goStep);
  const load = useStore((s) => s.loadScenarios);
  useEffect(() => {
    if (status === "idle") void load();
  }, [status, load]);
  // fallback when the backend lacks /api/scenarios: show the one active scenario
  const cards: ScenarioInfo[] = scenarios.length
    ? [...scenarios].sort((a, b) => Number(a.official) - Number(b.official))
    : scenario
      ? [{ id: scenario.id, name: scenario.name, description: scenario.description, notional: scenario.notional, official: !scenario.notional, active: true, loads: true }]
      : [];
  return (
    <NeedsBackend>
      <div className="ffs-scroll ffs-pad" data-testid="scenario-panel">
        <div className="ffs-step-intro">
          <span className="ffs-step-badge">STEP 1</span>
          <div>
            <div className="ffs-step-title">Choose the battlefield</div>
            <div className="ffs-muted">Everything else (map, Red plans, runs) follows the active scenario.</div>
          </div>
        </div>
        <div className="ffs-scards" data-tour="scenario-cards">
          {cards.map((s) => (
            <ScenarioCard key={s.id} s={s} />
          ))}
          {!cards.length && <Spinner size={20} />}
        </div>
        <MissionGlance />
        {expert && <Provenance />}
        <Button intent="primary" rightIcon="arrow-right" text="Next: choose your force" fill onClick={() => goStep("builder")} data-testid="scenario-next" />
      </div>
    </NeedsBackend>
  );
}
