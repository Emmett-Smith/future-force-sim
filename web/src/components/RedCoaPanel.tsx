import { Button, Card, Classes, FormGroup, HTMLSelect, NumericInput, Radio, RadioGroup, Tag, Tooltip } from "@blueprintjs/core";
import type { RedCOA } from "../api/types";
import { fmtPct } from "../lib/format";
import { useStore } from "../store";
import { findAdaptiveCoa } from "../store/runSlice";
import type { CoaMode } from "../store/types";
import { Empty, NeedsBackend, Section } from "./common";
import { VIEWER } from "../api/viewer";

function Bar({ v }: { v: number | undefined }) {
  const x = Math.max(0, Math.min(1, v ?? 0));
  return (
    <span className="ffs-ibar">
      <i style={{ width: `${x * 100}%` }} />
    </span>
  );
}

function CoaCard({ coa, selected, standard, onSelect }: { coa: RedCOA; selected: boolean; standard: boolean; onSelect: () => void }) {
  return (
    <Card interactive className={`ffs-coa ${selected ? "ffs-coa-selected" : ""}`} onClick={onSelect} data-testid={`coa-${coa.id}`}>
      <div className="ffs-coa-head">
        <b>{coa.name}</b>
        {standard && <Tag minimal intent="primary">standard</Tag>}
        {(coa.tags ?? []).filter((t) => t !== "standard").map((t) => (
          <Tag key={t} minimal>
            {t}
          </Tag>
        ))}
      </div>
      {coa.description && <div className={`${Classes.TEXT_MUTED} ffs-coa-desc`}>{coa.description}</div>}
      <div className="ffs-coa-grid num">
        <span>Main axis</span>
        <span>{coa.main_axis}</span>
        <span>Split</span>
        <span>
          {Object.entries(coa.force_split)
            .map(([k, v]) => `${k.replace("AA_", "")} ${fmtPct(v)}`)
            .join(" · ")}
          {coa.reserve_fraction !== undefined && ` · res ${fmtPct(coa.reserve_fraction)}`}
        </span>
        <span>H-hour</span>
        <span>
          H+{coa.h_hour_h ?? "?"}h · {coa.attack_type ?? "deliberate"} · prep {coa.prep_fires_h ?? 0}h
          {coa.feint ? ` · feint ${coa.feint.route}` : ""}
        </span>
        <span>EW</span>
        <Bar v={coa.ew_intensity} />
        <span>UAS</span>
        <Bar v={coa.uas_intensity} />
        <span>Cyber</span>
        <Bar v={coa.cyber_intensity} />
        <span>Maritime</span>
        <Bar v={coa.maritime_intensity} />
      </div>
    </Card>
  );
}

export default function RedCoaPanel() {
  const coas = useStore((s) => s.coas);
  const variants = useStore((s) => s.variants);
  const scenario = useStore((s) => s.scenario);
  const rs = useStore((s) => s.runSettings);
  const setRs = useStore((s) => s.setRunSettings);
  const startReplay = useStore((s) => s.startReplay);
  const phase = useStore((s) => s.runPhase);
  const builder = useStore((s) => s.builder);
  const dirty = useStore((s) => s.builderDirty);
  const effective = useStore((s) => s.effectiveCoaId());
  const adaptive = findAdaptiveCoa(coas);
  const variant = variants.find((v) => v.id === rs.variant);

  return (
    <NeedsBackend>
      <div className="ffs-scroll ffs-pad">
        <Section title="Run replay">
          <div className="ffs-muted" style={{ marginBottom: 6 }}>
            Blue: <b>{builder ? `${builder.name}${dirty ? " (unsaved edits sent inline)" : ""}` : "first saved design"}</b> · Red:{" "}
            <b className="num">{effective ?? "—"}</b>
          </div>
          <div className="ffs-row">
            <FormGroup label="Seed" inline className="ffs-fg">
              <NumericInput value={rs.seed} min={0} onValueChange={(v) => setRs({ seed: Number.isFinite(v) ? v : 1 })} style={{ width: 70 }} />
            </FormGroup>
            <FormGroup label="Fidelity" inline className="ffs-fg">
              <HTMLSelect value={rs.fidelity} onChange={(e) => setRs({ fidelity: e.target.value as "entity" | "aggregate" })}>
                <option value="entity">entity</option>
                <option value="aggregate">aggregate</option>
              </HTMLSelect>
            </FormGroup>
            <FormGroup label="Frame" inline className="ffs-fg">
              <HTMLSelect value={rs.frameIntervalS} onChange={(e) => setRs({ frameIntervalS: Number(e.target.value) })}>
                {[30, 60, 120, 300].map((v) => (
                  <option key={v} value={v}>
                    {v}s
                  </option>
                ))}
              </HTMLSelect>
            </FormGroup>
          </div>
          <Button
            intent="primary"
            icon="play"
            text={VIEWER ? "Load saved replay" : "Run replay"}
            fill
            loading={phase === "starting"}
            disabled={!effective}
            onClick={() => void startReplay()}
            data-testid="run-replay"
          />
        </Section>
        <Section title="Model-ensemble variant">
          <HTMLSelect fill value={rs.variant} onChange={(e) => setRs({ variant: e.target.value })} data-testid="variant-select">
            {variants.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
          </HTMLSelect>
          {variant && (
            <div className="ffs-muted ffs-small" style={{ marginTop: 4 }}>
              {variant.description}
              {Object.keys(variant.overrides).length > 0 && (
                <div className="num">
                  {Object.entries(variant.overrides)
                    .map(([k, v]) => `${k}=${v}`)
                    .join(", ")}
                </div>
              )}
            </div>
          )}
        </Section>
        <Section title="Red course of action">
          <RadioGroup
            inline
            selectedValue={rs.coaMode}
            onChange={(e) => setRs({ coaMode: e.currentTarget.value as CoaMode })}
          >
            <Radio value="standard" label="Standard" />
            <Radio value="specific" label="Specific" />
            <Radio
              value="adaptive"
              disabled={!adaptive}
              labelElement={
                <Tooltip
                  content={adaptive ? adaptive.name : "Adaptive worst-case Red is not available from the backend yet (needs a COA tagged 'adaptive')"}
                  compact
                >
                  <span>Adaptive worst-case</span>
                </Tooltip>
              }
            />
          </RadioGroup>
          {!coas.length ? (
            <Empty title="No Red COAs" icon="warning-sign">
              GET /api/red/coas returned nothing.
            </Empty>
          ) : (
            coas.map((c) => (
              <CoaCard
                key={c.id}
                coa={c}
                standard={c.id === scenario?.standard_coa}
                selected={c.id === effective}
                onSelect={() => setRs({ coaMode: "specific", coaId: c.id })}
              />
            ))
          )}
        </Section>
      </div>
    </NeedsBackend>
  );
}
