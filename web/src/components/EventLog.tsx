import { HTMLSelect, InputGroup, Tag } from "@blueprintjs/core";
import { useMemo, useRef, useState } from "react";
import { fmtDPlus } from "../lib/format";
import { eventSummary } from "../lib/replay";
import { useStore } from "../store";
import { Empty } from "./common";

const ROW_H = 22;
const INTENT: Record<string, "danger" | "warning" | "success" | "primary" | "none"> = {
  Destroyed: "danger",
  Damaged: "warning",
  DecisionPoint: "primary",
  ObjectiveStatus: "success",
  PhaseLineCrossed: "warning",
  UnitCulminated: "success",
  CommsLost: "warning",
};

export default function EventLog() {
  const events = useStore((s) => s.events);
  const playhead = useStore((s) => s.playhead);
  const setPlayhead = useStore((s) => s.setPlayhead);
  const setPlaying = useStore((s) => s.setPlaying);
  const [type, setType] = useState("");
  const [side, setSide] = useState("");
  const [q, setQ] = useState("");
  const [scroll, setScroll] = useState(0);
  const [height, setHeight] = useState(200);
  const ref = useRef<HTMLDivElement | null>(null);

  const types = useMemo(() => [...new Set(events.map((e) => e.type))].sort(), [events]);
  const rows = useMemo(() => {
    const ql = q.toLowerCase();
    return events.filter(
      (e) =>
        (!type || e.type === type) &&
        (!side || e.side === side) &&
        (!ql || `${e.type} ${e.actor ?? ""} ${e.target ?? ""} ${JSON.stringify(e.data)}`.toLowerCase().includes(ql)),
    );
  }, [events, type, side, q]);

  const start = Math.max(0, Math.floor(scroll / ROW_H) - 5);
  const end = Math.min(rows.length, start + Math.ceil(height / ROW_H) + 10);
  const visible = rows.slice(start, end);

  return (
    <div className="ffs-eventlog" data-testid="event-log">
      <div className="ffs-row ffs-filters">
        <HTMLSelect value={type} onChange={(e) => setType(e.target.value)}>
          <option value="">all types</option>
          {types.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </HTMLSelect>
        <HTMLSelect value={side} onChange={(e) => setSide(e.target.value)}>
          <option value="">all sides</option>
          <option value="blue">blue</option>
          <option value="red">red</option>
        </HTMLSelect>
        <InputGroup small leftIcon="search" placeholder="filter text…" value={q} onChange={(e) => setQ(e.target.value)} className="ffs-grow" />
        <span className="ffs-muted num ffs-small">
          {rows.length}/{events.length}
        </span>
      </div>
      {!events.length ? (
        <Empty title="No events" icon="list">
          Run a replay to populate the event stream.
        </Empty>
      ) : (
        <div
          className="ffs-vlist"
          ref={(el) => {
            ref.current = el;
            if (el && Math.abs(el.clientHeight - height) > 4) setHeight(el.clientHeight);
          }}
          onScroll={(e) => setScroll(e.currentTarget.scrollTop)}
        >
          <div style={{ height: rows.length * ROW_H, position: "relative" }}>
            {visible.map((e, i) => (
              <div
                key={`${e.seq}-${start + i}`}
                className={`ffs-vrow ${e.t <= playhead ? "" : "ffs-future"}`}
                style={{ top: (start + i) * ROW_H, height: ROW_H }}
                onClick={() => {
                  setPlaying(false);
                  setPlayhead(e.t);
                }}
              >
                <span className="num ffs-ev-t">{fmtDPlus(e.t)}</span>
                <Tag minimal intent={INTENT[e.type] ?? "none"} className="ffs-ev-type">
                  {e.type}
                </Tag>
                <span className={`ffs-ev-side ffs-side-${e.side ?? "none"}`}>{e.side ?? ""}</span>
                <span className="ffs-ev-actor num">
                  {e.actor ?? ""}
                  {e.target ? ` → ${e.target}` : ""}
                </span>
                <span className="ffs-ev-sum ffs-muted">{eventSummary(e)}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
