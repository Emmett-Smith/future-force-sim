import { HTMLTable, Spinner } from "@blueprintjs/core";
import { fmtDPlus, fmtNum } from "../lib/format";
import { Markdown } from "../lib/markdown";
import { useStore } from "../store";
import { Empty } from "./common";

export default function AarPanel() {
  const aar = useStore((s) => s.aar);
  const status = useStore((s) => s.aarStatus);
  const runOut = useStore((s) => s.runOut);
  const setPlayhead = useStore((s) => s.setPlayhead);
  if (status === "loading") return <Spinner size={20} />;
  if (!aar) return <Empty title="No after-action review" icon="document">AARs are generated when a replay finishes.</Empty>;
  return (
    <div className="ffs-aar ffs-pad" data-testid="aar">
      <div className="ffs-aar-cols">
        <div className="ffs-aar-md">
          <Markdown source={aar.markdown} />
        </div>
        <div className="ffs-aar-side">
          {runOut?.score && (
            <HTMLTable compact className="ffs-table">
              <tbody>
                <tr>
                  <td>Total</td>
                  <td className="num">
                    <b>{fmtNum(runOut.score.total)}</b> {runOut.score.win ? "WIN" : "LOSS"}
                  </td>
                </tr>
                {runOut.score.criteria.map((c) => (
                  <tr key={c.key}>
                    <td>
                      {c.name} <span className="ffs-muted">({Math.round(c.weight * 100)}%)</span>
                    </td>
                    <td className="num">{fmtNum(c.score)}</td>
                  </tr>
                ))}
              </tbody>
            </HTMLTable>
          )}
          <div className="ffs-section-head">
            <span>Key moments</span>
            <span className="ffs-muted num">{aar.red_culminated_t !== null ? `Red culminated ${fmtDPlus(aar.red_culminated_t)}` : "Red did not culminate"}</span>
          </div>
          {aar.key_moments.map((m, i) => (
            <div key={i} className="ffs-moment" onClick={() => setPlayhead(m.t)}>
              <span className="num">{fmtDPlus(m.t)}</span> <b>{m.title}</b>
              <div className="ffs-muted ffs-small">{m.detail}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
