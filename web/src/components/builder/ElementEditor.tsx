import { Button, Classes, FormGroup, HTMLSelect, InputGroup, NumericInput, Switch } from "@blueprintjs/core";
import { useEffect, useState } from "react";
import type { DesignElement, PositionRef } from "../../api/types";
import { AUTONOMY_LABEL, AUTONOMY_LEVELS, COMMAND_RELATIONSHIPS, MISSION_KINDS } from "../../api/types";
import { fmtUsd } from "../../lib/format";
import { useStore } from "../../store";

function posKey(p: PositionRef | null | undefined): string {
  if (!p) return "";
  if (p.named) return `named:${p.named}`;
  if (p.sector) return `sector:${p.sector}`;
  if (p.xy) return `xy:${p.xy[0]},${p.xy[1]}`;
  return "";
}

function keyToPos(k: string, prev?: PositionRef): PositionRef {
  const [kind, v] = k.split(/:(.*)/s);
  const spread = prev?.spread_m;
  const base = spread !== undefined ? { spread_m: spread } : {};
  if (kind === "named") return { named: v, ...base };
  if (kind === "sector") return { sector: v, ...base };
  const [x, y] = v.split(",").map(Number);
  return { xy: [x, y], ...base };
}

export function PositionSelect({ value, onChange }: { value: PositionRef | null | undefined; onChange: (p: PositionRef) => void }) {
  const scenario = useStore((s) => s.scenario);
  const k = posKey(value);
  return (
    <HTMLSelect fill value={k} onChange={(e) => onChange(keyToPos(e.target.value, value ?? undefined))}>
      {!k && <option value="">— choose —</option>}
      {k.startsWith("xy:") && <option value={k}>{k}</option>}
      <optgroup label="Named positions">
        {(scenario?.named_positions ?? [])
          .filter((p) => p.kind !== "assembly_area")
          .map((p) => (
            <option key={p.id} value={`named:${p.id}`}>
              {p.id} — {p.name}
            </option>
          ))}
      </optgroup>
      <optgroup label="Sectors (auto-place)">
        {(scenario?.sectors ?? []).map((s) => (
          <option key={s.id} value={`sector:${s.id}`}>
            {s.id} — {s.name}
          </option>
        ))}
      </optgroup>
    </HTMLSelect>
  );
}

export function ElementEditor({ element, onClose }: { element: DesignElement; onClose: () => void }) {
  const catalogById = useStore((s) => s.catalogById);
  const catalog = useStore((s) => s.catalog);
  const builder = useStore((s) => s.builder);
  const upsert = useStore((s) => s.upsertElement);
  const remove = useStore((s) => s.removeElement);
  const [draft, setDraft] = useState<DesignElement>(element);
  useEffect(() => setDraft(element), [element]);
  const p = catalogById[draft.platform];
  const levels = p?.autonomy_levels?.length ? p.autonomy_levels : AUTONOMY_LEVELS;
  const set = (patch: Partial<DesignElement>) => setDraft({ ...draft, ...patch });
  const dupId = draft.id !== element.id && builder?.elements.some((e) => e.id === draft.id);

  return (
    <div className="ffs-editor" data-testid="element-editor">
      <div className="ffs-row">
        <FormGroup label="Element id" className="ffs-fg ffs-grow" intent={dupId ? "danger" : "none"} helperText={dupId ? "id already used" : undefined}>
          <InputGroup small value={draft.id} onChange={(e) => set({ id: e.target.value.replace(/\s+/g, "_") })} />
        </FormGroup>
        <FormGroup label="Name" className="ffs-fg ffs-grow">
          <InputGroup small value={draft.name ?? ""} onChange={(e) => set({ name: e.target.value || null })} />
        </FormGroup>
      </div>
      <FormGroup label="Platform" className="ffs-fg">
        <HTMLSelect
          fill
          value={draft.platform}
          onChange={(e) => {
            const np = catalogById[e.target.value];
            const auto = np && draft.autonomy && !np.autonomy_levels.includes(draft.autonomy) ? null : draft.autonomy;
            set({ platform: e.target.value, autonomy: auto });
          }}
        >
          {catalog
            .filter((c) => c.side !== "red")
            .map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} ({c.id})
              </option>
            ))}
        </HTMLSelect>
      </FormGroup>
      <div className="ffs-row">
        <FormGroup label="Quantity" className="ffs-fg">
          <NumericInput small value={draft.quantity} min={0} max={10000} onValueChange={(v) => set({ quantity: Math.max(0, Math.round(v || 0)) })} style={{ width: 70 }} />
        </FormGroup>
        <FormGroup label="Mission" className="ffs-fg ffs-grow">
          <HTMLSelect fill value={draft.mission} onChange={(e) => set({ mission: e.target.value as DesignElement["mission"] })}>
            {MISSION_KINDS.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </HTMLSelect>
        </FormGroup>
      </div>
      <FormGroup label="Autonomy (limited to platform levels)" className="ffs-fg">
        <HTMLSelect fill value={draft.autonomy ?? ""} onChange={(e) => set({ autonomy: (e.target.value || null) as DesignElement["autonomy"] })}>
          <option value="">platform default ({p ? AUTONOMY_LABEL[p.default_autonomy] : "?"})</option>
          {levels.map((l) => (
            <option key={l} value={l}>
              {AUTONOMY_LABEL[l]}
            </option>
          ))}
        </HTMLSelect>
      </FormGroup>
      <FormGroup label="Position" className="ffs-fg">
        <PositionSelect value={draft.position} onChange={(pos) => set({ position: pos })} />
      </FormGroup>
      <div className="ffs-row">
        <FormGroup label="Parent (C2 node)" className="ffs-fg ffs-grow">
          <HTMLSelect fill value={draft.parent ?? ""} onChange={(e) => set({ parent: e.target.value || null })}>
            <option value="">— none —</option>
            {(builder?.c2_nodes ?? []).map((n) => (
              <option key={n.id} value={n.id}>
                {n.name}
              </option>
            ))}
          </HTMLSelect>
        </FormGroup>
        <FormGroup label="Relationship" className="ffs-fg">
          <HTMLSelect value={draft.relationship ?? "OPCON"} onChange={(e) => set({ relationship: e.target.value as DesignElement["relationship"] })}>
            {COMMAND_RELATIONSHIPS.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </HTMLSelect>
        </FormGroup>
      </div>
      <Switch checked={!!draft.reserve} label="Reserve (held until committed by a decision point)" onChange={() => set({ reserve: !draft.reserve })} />
      {p && (
        <div className={`${Classes.TEXT_MUTED} ffs-small num`}>
          {fmtUsd(p.unit_cost_usd)} each · {fmtUsd(p.unit_cost_usd * draft.quantity)} total · {p.crewed ? `crew ${p.crew}+${p.dismounts}` : "uncrewed"}
        </div>
      )}
      <div className="ffs-row" style={{ marginTop: 6 }}>
        <Button small intent="primary" icon="tick" text="Apply" disabled={!draft.id || !!dupId} onClick={() => upsert(draft, element.id)} data-testid="element-apply" />
        <Button small icon="trash" intent="danger" minimal text="Remove" onClick={() => { remove(element.id); onClose(); }} />
        <Button small minimal text="Close" onClick={onClose} />
      </div>
    </div>
  );
}
