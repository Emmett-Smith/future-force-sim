/**
 * Click-a-unit info card (Wave 4 B8): what the unit is, its status now, why it is doing what it is doing
 * (mission from the design, link and autonomy rules, latest order) and its recent activity in the replay.
 * Clicking an activity line jumps the replay to that moment.
 */
import { Button, Card, Classes, Collapse, HTMLTable, Tag } from "@blueprintjs/core";
import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import { AUTONOMY_LABEL, type DesignOut, type EntityFrame } from "../../api/types";
import { fmtDPlus } from "../../lib/format";
import { describeEvent, eventsByEntity, lastBefore, nameIndex, whyNow } from "../../lib/narrate";
import { useStore } from "../../store";
import { sidcFor } from "../../lib/sidc";
import { symbolUrl } from "../../lib/symbols";

const designCache = new Map<string, Promise<DesignOut | null>>();
function loadDesign(id: string): Promise<DesignOut | null> {
  if (!designCache.has(id)) designCache.set(id, api.design(id).catch(() => null));
  return designCache.get(id)!;
}

export function UnitCard({ entity, onClose }: { entity: EntityFrame; onClose: () => void }) {
  const platform = useStore((s) => s.catalogById[entity.platform]);
  const events = useStore((s) => s.events);
  const frames = useStore((s) => s.frames);
  const playhead = useStore((s) => s.playhead);
  const setPlayhead = useStore((s) => s.setPlayhead);
  const setPlaying = useStore((s) => s.setPlaying);
  const designId = useStore((s) => s.runOut?.spec?.design_id ?? s.builderSourceId ?? null);
  const [design, setDesign] = useState<DesignOut | null>(null);
  const [details, setDetails] = useState(false);
  const sym = sidcFor(entity);
  const frac = entity.initial ? entity.count / entity.initial : 0;

  useEffect(() => {
    let live = true;
    if (designId && entity.side === "blue") void loadDesign(String(designId)).then((d) => live && setDesign(d));
    else setDesign(null);
    return () => {
      live = false;
    };
  }, [designId, entity.side]);

  const byEntity = useMemo(() => eventsByEntity(events), [events]);
  const nameOf = useMemo(() => nameIndex(frames), [frames]);
  const recent = useMemo(() => lastBefore(byEntity.get(entity.id), playhead, 6), [byEntity, entity.id, playhead]);
  const element = design?.design.elements.find((e) => e.id === entity.unit_id) ?? null;
  const c2 = !element ? design?.design.c2_nodes?.find((n) => n.id === entity.unit_id) ?? null : null;
  const mission = element?.mission ?? (c2 ? "c2" : null);
  const lastOrder = useMemo(() => recent.find((e) => e.type === "OrderReceived") ?? null, [recent]);
  const why = whyNow(entity, mission, lastOrder, (platform?.weapons?.length ?? 1) > 0);
  const kills = useMemo(
    () => (byEntity.get(entity.id) ?? []).filter((e) => e.type === "Destroyed" && e.actor === entity.id && e.t <= playhead).length,
    [byEntity, entity.id, playhead],
  );

  return (
    <Card className="ffs-map-card ffs-unit-drawer ffs-unit-card" elevation={3} data-testid="unit-drawer">
      <div className="ffs-drawer-head">
        <img src={symbolUrl(entity)} alt="" height={30} />
        <div className="ffs-grow">
          <div className="ffs-drawer-title">{entity.name}</div>
          <div className={Classes.TEXT_MUTED}>
            {sym.label} · <span style={{ color: entity.side === "blue" ? "#4c90f0" : "#e76a6e" }}>{entity.side.toUpperCase()}</span>
          </div>
        </div>
        <Button minimal small icon="cross" onClick={onClose} aria-label="Close unit card" />
      </div>

      <div className="ffs-unit-section">
        <div className="ffs-unit-h">What it is</div>
        <div className="ffs-small">
          <b>{platform?.name ?? entity.platform}</b>
          {element?.name && element.name !== entity.name ? <> in {element.name}</> : null}. {platform?.description}
        </div>
        <div className="ffs-unit-tags">
          <Tag minimal>{entity.crewed ? "crewed" : "uncrewed"}</Tag>
          {entity.autonomy && <Tag minimal>{AUTONOMY_LABEL[entity.autonomy as keyof typeof AUTONOMY_LABEL] ?? entity.autonomy}</Tag>}
          {platform && <Tag minimal>${(platform.unit_cost_usd / 1e6).toFixed(2)}M each</Tag>}
        </div>
      </div>

      <div className="ffs-unit-section">
        <div className="ffs-unit-h">
          Status at {fmtDPlus(playhead)}
          <span className="ffs-spacer" />
          <span className="num ffs-small">
            {entity.count}/{entity.initial} ({Math.round(frac * 100)}%)
          </span>
        </div>
        <div className="ffs-unit-bar">
          <i style={{ width: `${Math.round(frac * 100)}%`, background: frac > 0.66 ? "#32a467" : frac > 0.33 ? "#ec9a3c" : "#e76a6e" }} />
        </div>
        <div className="ffs-unit-tags">
          {entity.connected ? <Tag minimal intent="success">linked</Tag> : <Tag minimal intent="warning">lost link</Tag>}
          {kills > 0 && <Tag minimal intent="primary">{kills} kill{kills === 1 ? "" : "s"} so far</Tag>}
        </div>
      </div>

      <div className="ffs-unit-section" data-testid="unit-why">
        <div className="ffs-unit-h">Why it is doing this</div>
        {why.map((s, i) => (
          <div key={i} className="ffs-small ffs-unit-why">
            {s}
          </div>
        ))}
      </div>

      <div className="ffs-unit-section" data-testid="unit-activity">
        <div className="ffs-unit-h">Recent activity</div>
        {recent.length ? (
          recent.map((e) => (
            <button
              type="button"
              key={e.seq}
              className="ffs-unit-act"
              title="Jump the replay to this moment"
              onClick={() => {
                setPlaying(false);
                setPlayhead(e.t);
              }}
            >
              <span className="num ffs-muted">{fmtDPlus(e.t)}</span> {describeEvent(e, nameOf, entity.id)}
            </button>
          ))
        ) : (
          <div className="ffs-small ffs-muted">{frames.length ? "Nothing notable yet at this point in the replay." : "Load a replay to see what it does."}</div>
        )}
      </div>

      <Button minimal small icon={details ? "chevron-down" : "chevron-right"} text="Details" onClick={() => setDetails(!details)} />
      <Collapse isOpen={details}>
        <HTMLTable compact className="ffs-kv">
          <tbody>
            <tr>
              <td>Status code</td>
              <td>{entity.status}</td>
            </tr>
            <tr>
              <td>Mission</td>
              <td>{mission ?? "—"}</td>
            </tr>
            <tr>
              <td>Position</td>
              <td className="num">
                {(entity.x / 1000).toFixed(1)} E, {(entity.y / 1000).toFixed(1)} N km
              </td>
            </tr>
            <tr>
              <td>Unit / id</td>
              <td className="num">
                {entity.unit_id} / {entity.id}
              </td>
            </tr>
            {element?.lost_link && (
              <tr>
                <td>Lost-link rule</td>
                <td>{element.lost_link.replace(/_/g, " ")}</td>
              </tr>
            )}
          </tbody>
        </HTMLTable>
      </Collapse>
    </Card>
  );
}
