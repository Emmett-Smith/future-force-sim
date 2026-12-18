import { AnchorButton, Classes, HTMLTable, Tag, Tooltip } from "@blueprintjs/core";
import { api } from "../../api/client";
import type { Trigger } from "../../api/types";
import { useStore } from "../../store";
import { Empty, NeedsBackend } from "../common";

function triggerText(t: Trigger): string {
  const p = Object.entries(t.params ?? {})
    .map(([k, v]) => `${k}=${Array.isArray(v) ? v.join("/") : typeof v === "object" ? JSON.stringify(v) : v}`)
    .join(", ");
  return `${t.kind.replace(/_/g, " ")}${p ? ` (${p})` : ""}`;
}

export default function DecisionSupportPanel() {
  const builder = useStore((s) => s.builder);
  const sourceId = useStore((s) => s.builderSourceId);
  const dirty = useStore((s) => s.builderDirty);
  const dps = builder?.decision_points ?? [];
  const canExport = !!sourceId && !dirty;
  const why = !sourceId ? "Save the design first" : dirty ? "Save your changes first (matrix is built from the saved design)" : "";
  return (
    <NeedsBackend>
      <div className="ffs-scroll ffs-pad" data-testid="decision-support">
        <div className="ffs-row" style={{ justifyContent: "space-between" }}>
          <span className="ffs-muted">
            {builder ? (
              <>
                Decision points for <b>{builder.name}</b>
              </>
            ) : (
              "No design loaded"
            )}
          </span>
          <span>
            <Tooltip content={why || "Decision matrix as CSV (CONOPS shell)"} compact>
              <AnchorButton small icon="th" text="CSV" disabled={!canExport} href={canExport ? api.decisionMatrixUrl(sourceId!, "csv") : undefined} download data-testid="dsm-csv" />
            </Tooltip>{" "}
            <Tooltip content={why || "Decision matrix as PNG"} compact>
              <AnchorButton small icon="media" text="PNG" disabled={!canExport} href={canExport ? api.decisionMatrixUrl(sourceId!, "png") : undefined} target="_blank" />
            </Tooltip>
          </span>
        </div>
        {!dps.length ? (
          <Empty title="No decision points" icon="fork">
            {builder ? "This design defines no decision points." : "Load a design in the Force Builder."}
          </Empty>
        ) : (
          <div className="ffs-table-wrap">
            <HTMLTable compact striped className="ffs-table ffs-dsm">
              <thead>
                <tr>
                  <th>Decision point</th>
                  <th>Trigger</th>
                  <th>Authority</th>
                  <th>Options (default ★)</th>
                  <th>Contingency</th>
                </tr>
              </thead>
              <tbody>
                {dps.map((d) => (
                  <tr key={d.id}>
                    <td>
                      <b>{d.name}</b>
                      <div className={`${Classes.TEXT_MUTED} ffs-small`}>{d.description}</div>
                    </td>
                    <td className="ffs-small">{triggerText(d.trigger)}</td>
                    <td>
                      {d.authority}
                      <div className="ffs-muted ffs-small num">{d.decision_time_s ?? 300}s</div>
                    </td>
                    <td>
                      {d.options.map((o) => (
                        <div key={o.id} className="ffs-small">
                          {o.id === d.default_option ? <Tag minimal intent="primary">★ {o.name}</Tag> : o.name}
                          {o.actions?.length ? (
                            <span className="ffs-muted"> — {o.actions.map((a) => a.kind).join(", ")}</span>
                          ) : null}
                        </div>
                      ))}
                    </td>
                    <td className="ffs-small">{d.contingency || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </HTMLTable>
          </div>
        )}
      </div>
    </NeedsBackend>
  );
}
