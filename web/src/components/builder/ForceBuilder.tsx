import { Button, ButtonGroup, Callout, Classes, HTMLSelect, Icon, InputGroup, ProgressBar, Tag, Tooltip, Tree, type TreeNodeInfo } from "@blueprintjs/core";
import { useMemo, useRef, useState } from "react";
import type { DesignElement, MissionKind, PlatformOut } from "../../api/types";
import { DOMAINS } from "../../api/types";
import { designToYaml, uniqueId, yamlToDesign } from "../../lib/designYaml";
import { downloadText, fmtInt, fmtPct, fmtUsd, titleCase } from "../../lib/format";
import { symbolUrl } from "../../lib/symbols";
import { toastError, toastSuccess } from "../../lib/toast";
import { useStore } from "../../store";
import { Empty, NeedsBackend, Section } from "../common";
import { ElementEditor } from "./ElementEditor";
import { HelpContent, HelpTip } from "../help/HelpTip";
import { SAMPLE_DESIGN_ID } from "../../store/designsSlice";
import { ViewerLock } from "../shell/ViewerMode";

const DEFAULT_MISSION: Record<string, MissionKind> = {
  maneuver: "defend",
  recon: "screen",
  isr: "screen",
  fires: "strike",
  strike: "strike",
  air_defense: "air_defense",
  c_uas: "air_defense",
  ew: "ew_support",
  cyber: "ew_support",
  c2: "c2",
  logistics: "sustain",
  engineer: "obstacle",
  maritime: "patrol",
  space: "screen",
};

function Summary() {
  const v = useStore((s) => s.validation);
  const validating = useStore((s) => s.validating);
  const scenario = useStore((s) => s.scenario);
  const s = v?.summary;
  const cap = scenario?.blue_constraints?.budget_cap_usd ?? 0;
  const pcap = scenario?.blue_constraints?.personnel_cap ?? 0;
  if (!s) return <div className="ffs-muted ffs-small">{validating ? "Validating…" : "No summary yet"}</div>;
  const costFrac = cap ? s.cost_usd / cap : 0;
  const persFrac = pcap ? s.personnel / pcap : 0;
  return (
    <div className="ffs-summary" data-testid="builder-summary">
      <div className="ffs-summary-row">
        <span>
          Cost <HelpTip k="cost" />
        </span>
        <ProgressBar value={Math.min(1, costFrac)} intent={costFrac > 1 ? "danger" : costFrac > 0.9 ? "warning" : "primary"} stripes={false} animate={false} />
        <span className="num">
          {fmtUsd(s.cost_usd)} / {fmtUsd(cap)}
        </span>
      </div>
      <div className="ffs-summary-row">
        <span>
          People <HelpTip k="crew_at_risk" />
        </span>
        <ProgressBar value={Math.min(1, persFrac)} intent={persFrac > 1 ? "danger" : "primary"} stripes={false} animate={false} />
        <span className="num">
          {fmtInt(s.personnel)} / {fmtInt(pcap)}
        </span>
      </div>
      <div className="ffs-summary-grid num">
        <Tooltip content="Personnel deployed east of the port (exposure / crew at risk)" compact>
          <span>
            crew-at-risk fwd <b>{fmtInt(s.personnel_forward)}</b>
          </span>
        </Tooltip>
        <span>
          uncrewed <b>{fmtPct(s.uncrewed_fraction)}</b> <HelpTip k="ugv" size={10} />
        </span>
        <span>
          platforms <b>{s.n_platforms}</b> ({s.crewed_platforms}c/{s.uncrewed_platforms}u)
        </span>
        <span>
          {validating ? <Icon icon="refresh" size={10} /> : null} {s.within_budget ? <Tag minimal intent="success">in budget</Tag> : <Tag minimal intent="danger">over budget</Tag>}
        </span>
      </div>
      {v && v.errors.length > 0 && (
        <Callout intent="danger" icon="error" className="ffs-callout-sm">
          {v.errors.slice(0, 6).map((e, i) => (
            <div key={i}>{e}</div>
          ))}
        </Callout>
      )}
      {v && v.warnings.length > 0 && (
        <Callout intent="warning" icon="warning-sign" className="ffs-callout-sm">
          {v.warnings.slice(0, 6).map((e, i) => (
            <div key={i}>{e}</div>
          ))}
        </Callout>
      )}
    </div>
  );
}

function Catalog({ onAdd }: { onAdd: (p: PlatformOut) => void }) {
  const catalog = useStore((s) => s.catalog);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const blue = catalog.filter((p) => p.side !== "red");
  const ql = q.toLowerCase();
  const filtered = blue.filter((p) => !ql || `${p.name} ${p.id} ${p.category} ${p.tags.join(" ")}`.toLowerCase().includes(ql));
  return (
    <Section title={`Catalog (${blue.length})`}>
      <InputGroup small leftIcon="search" placeholder="Search platforms…" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="ffs-catalog">
        {DOMAINS.map((dom) => {
          const items = filtered.filter((p) => p.domain === dom);
          if (!items.length) return null;
          const isOpen = open[dom] ?? !!q;
          return (
            <div key={dom}>
              <div className="ffs-cat-head" onClick={() => setOpen({ ...open, [dom]: !isOpen })}>
                <Icon icon={isOpen ? "caret-down" : "caret-right"} size={12} /> {titleCase(dom)} <span className="ffs-muted">({items.length})</span>
              </div>
              {isOpen &&
                items.map((p) => (
                  <div
                    key={p.id}
                    className="ffs-cat-item"
                    draggable
                    onDragStart={(e) => e.dataTransfer.setData("text/ffs-platform", p.id)}
                    title={`${p.description}\nsources: ${p.sources.join(", ") || "notional"} · notional share ${fmtPct(p.notional_fraction)}`}
                  >
                    <img src={symbolUrl({ ...p, side: "blue" })} alt="" height={16} />
                    <span className="ffs-grow">{p.name}</span>
                    <span className="num ffs-muted">{fmtUsd(p.unit_cost_usd)}</span>
                    {!p.crewed && <Tag minimal>UxS</Tag>}
                    <Button small minimal icon="plus" onClick={() => onAdd(p)} data-testid={`add-${p.id}`} />
                  </div>
                ))}
            </div>
          );
        })}
      </div>
    </Section>
  );
}

export default function ForceBuilder() {
  const designs = useStore((s) => s.designs);
  const builder = useStore((s) => s.builder);
  const sourceId = useStore((s) => s.builderSourceId);
  const dirty = useStore((s) => s.builderDirty);
  const catalogById = useStore((s) => s.catalogById);
  const scenario = useStore((s) => s.scenario);
  const selectedId = useStore((s) => s.selectedElementId);
  const load = useStore((s) => s.loadDesignIntoBuilder);
  const newDesign = useStore((s) => s.newDesign);
  const setBuilder = useStore((s) => s.setBuilder);
  const patch = useStore((s) => s.patchBuilder);
  const saveInteractive = useStore((s) => s.saveDesignInteractive);
  const upsert = useStore((s) => s.upsertElement);
  const select = useStore((s) => s.selectElement);
  const goStep = useStore((s) => s.goStep);
  const fileRef = useRef<HTMLInputElement>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  const addPlatform = (p: PlatformOut, parent?: string | null) => {
    if (!builder) return;
    const id = uniqueId(p.id.replace(/^blue_/, ""), [...builder.elements.map((e) => e.id), ...(builder.c2_nodes ?? []).map((n) => n.id)]);
    const firstBp = scenario?.named_positions.find((n) => n.kind === "battle_position");
    const el: DesignElement = {
      id,
      name: p.name,
      platform: p.id,
      quantity: 1,
      autonomy: null,
      mission: DEFAULT_MISSION[p.category] ?? "defend",
      position: firstBp ? { named: firstBp.id } : { sector: scenario?.sectors[0]?.id ?? "CENTRAL" },
      parent: parent ?? builder.c2_nodes?.[0]?.id ?? null,
      relationship: "OPCON",
      reserve: false,
    };
    upsert(el);
  };

  const tree = useMemo<TreeNodeInfo<string>[]>(() => {
    if (!builder) return [];
    const nodes = builder.c2_nodes ?? [];
    const elLeaf = (e: DesignElement): TreeNodeInfo<string> => {
      const p = catalogById[e.platform];
      return {
        id: `el:${e.id}`,
        nodeData: e.id,
        isSelected: e.id === selectedId,
        icon: p ? <img src={symbolUrl({ ...p, side: "blue" })} alt="" height={14} className="ffs-tree-sym" /> : "cube",
        label: (
          <span className="ffs-tree-label">
            {e.name || e.id} {e.reserve && <Tag minimal intent="warning">RES</Tag>}
          </span>
        ),
        secondaryLabel: <span className="num ffs-muted">×{e.quantity}</span>,
      };
    };
    const build = (parent: string | null): TreeNodeInfo<string>[] =>
      nodes
        .filter((n) => (n.parent ?? null) === parent)
        .map((n) => ({
          id: `c2:${n.id}`,
          nodeData: undefined,
          icon: "office" as const,
          isExpanded: expanded[n.id] ?? true,
          label: <b>{n.name}</b>,
          secondaryLabel: <span className="ffs-muted">{n.kind}</span>,
          childNodes: [...build(n.id), ...builder.elements.filter((e) => e.parent === n.id).map(elLeaf)],
        }));
    const known = new Set(nodes.map((n) => n.id));
    const orphans = builder.elements.filter((e) => !e.parent || !known.has(e.parent));
    const roots = build(null);
    if (orphans.length)
      roots.push({ id: "c2:__none", icon: "folder-open", isExpanded: expanded.__none ?? true, label: <i>No C2 parent</i>, childNodes: orphans.map(elLeaf) });
    return roots;
  }, [builder, catalogById, selectedId, expanded]);

  const selected = builder?.elements.find((e) => e.id === selectedId) ?? null;

  const onImport = async (f: File) => {
    try {
      const d = yamlToDesign(await f.text());
      setBuilder(d, null, true);
      toastSuccess(`Imported design “${d.name}” (${d.elements.length} elements)`);
    } catch (e) {
      toastError(`Import failed: ${e instanceof Error ? e.message : String(e)}`);
    }
  };

  return (
    <NeedsBackend>
      <div className="ffs-scroll ffs-pad" data-testid="force-builder">
        <div className="ffs-step-intro">
          <span className="ffs-step-badge">STEP 2</span>
          <div>
            <div className="ffs-step-title">
              Choose your force <HelpTip k="oob" />
            </div>
            <div className="ffs-muted">Pick a ready-made design, or build your own from the catalog. Changes are checked live.</div>
          </div>
        </div>
        <div className="ffs-row" data-tour="design-picker">
          <HTMLSelect
            className="ffs-grow"
            value={sourceId ?? ""}
            onChange={(e) => e.target.value && void load(e.target.value)}
            data-testid="design-select"
          >
            <option value="">{builder && !sourceId ? "(unsaved design)" : "— load a design —"}</option>
            {designs.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name} · {fmtUsd(d.cost_usd)}
              </option>
            ))}
          </HTMLSelect>
          <ButtonGroup>
            <Tooltip content="New: start an empty design from scratch" compact>
              <Button small icon="document" onClick={newDesign} />
            </Tooltip>
            <Tooltip content={<HelpContent k="design_save" />} compact>
              <ViewerLock>
                <Button small icon="floppy-disk" text="Save" intent={dirty ? "primary" : "none"} disabled={!builder} onClick={() => void saveInteractive("save")} data-testid="design-save" />
              </ViewerLock>
            </Tooltip>
            <Tooltip content={<HelpContent k="design_save_as" />} compact>
              <ViewerLock>
                <Button small icon="duplicate" text="Save As…" disabled={!builder} onClick={() => void saveInteractive("saveAs")} data-testid="design-save-as" />
              </ViewerLock>
            </Tooltip>
            <Tooltip content="Export: download this design as a YAML file to share with the team" compact>
              <Button small icon="export" disabled={!builder} onClick={() => builder && downloadText(`${builder.id}.yaml`, designToYaml(builder), "text/yaml")} />
            </Tooltip>
            <Tooltip content="Import: load a design YAML file (e.g. from data/designs/_TEMPLATE.yaml)" compact>
              <Button small icon="import" onClick={() => fileRef.current?.click()} />
            </Tooltip>
          </ButtonGroup>
          <input
            ref={fileRef}
            type="file"
            accept=".yaml,.yml"
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) void onImport(f);
              e.target.value = "";
            }}
          />
        </div>
        {!builder ? (
          <Empty title="No design loaded yet" icon="diagram-tree">
            Pick a ready-made design from the list above (the balanced sample is a good start), press <b>New</b> to start from scratch, or{" "}
            <b>Import</b> a YAML design file from your team.
            {designs.length > 0 && (
              <div style={{ marginTop: 8 }}>
                <Button intent="primary" icon="import" text="Load the sample design" onClick={() => void load(designs.find((d) => d.id === SAMPLE_DESIGN_ID)?.id ?? designs[0].id)} data-testid="builder-load-sample" />
              </div>
            )}
          </Empty>
        ) : (
          <>
            <div className="ffs-row" style={{ marginTop: 6 }}>
              <InputGroup small className="ffs-grow" value={builder.name} onChange={(e) => patch({ name: e.target.value })} leftElement={<span className="ffs-input-tag">name</span>} />
              <InputGroup small value={builder.id} onChange={(e) => patch({ id: e.target.value.replace(/\s+/g, "_") })} leftElement={<span className="ffs-input-tag">id</span>} style={{ width: 150 }} />
            </div>
            {dirty && <div className="ffs-small" style={{ color: "#fbb360" }}>● unsaved changes</div>}
            <div className="ffs-row" style={{ marginTop: 8 }}>
              <Button small intent="primary" rightIcon="arrow-right" text="Next: plan on the map" onClick={() => goStep("map")} />
              <Button small icon="play" text="Skip to Run" onClick={() => goStep("run")} />
            </div>
            <Section title="Live summary">
              <Summary />
            </Section>
            <Section title={`Order of battle (${builder.elements.length})`} right={<span className="ffs-muted ffs-small">drop catalog items here</span>}>
              <div
                className="ffs-oob"
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  const id = e.dataTransfer.getData("text/ffs-platform");
                  const p = catalogById[id];
                  if (p) addPlatform(p);
                }}
              >
                {tree.length ? (
                  <Tree
                    contents={tree}
                    className={Classes.ELEVATION_0}
                    onNodeClick={(n) => n.nodeData && select(n.nodeData)}
                    onNodeExpand={(n) => setExpanded({ ...expanded, [String(n.id).slice(3)]: true })}
                    onNodeCollapse={(n) => setExpanded({ ...expanded, [String(n.id).slice(3)]: false })}
                  />
                ) : (
                  <Empty title="Empty force" icon="add">Add platforms from the catalog below.</Empty>
                )}
              </div>
              {selected && <ElementEditor element={selected} onClose={() => select(null)} />}
            </Section>
            <Catalog onAdd={(p) => addPlatform(p)} />
          </>
        )}
      </div>
    </NeedsBackend>
  );
}
