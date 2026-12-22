/**
 * Viewer mode: the precomputed battle replays shipped with the static site (scripts/export_static.py
 * runs the deterministic engine for the top designs of the production study against the standard Red
 * COA, fixed seed). Picking one loads it onto the map, timeline, event log and AAR like a live replay.
 */
import { Button, Tag } from "@blueprintjs/core";
import { useEffect, useState } from "react";
import { loadReplayIndex, type ReplayIndex } from "../../api/viewer";
import { useStore } from "../../store";
import { Empty, Loading } from "../common";

export function SavedReplays({ onLoaded }: { onLoaded?: () => void }) {
  const [idx, setIdx] = useState<ReplayIndex | null>(null);
  const runId = useStore((s) => s.runId);
  const phase = useStore((s) => s.runPhase);
  const load = useStore((s) => s.loadPrecomputedReplay);
  useEffect(() => {
    let live = true;
    void loadReplayIndex().then((r) => live && setIdx(r));
    return () => {
      live = false;
    };
  }, []);
  if (!idx) return <Loading label="Loading saved replays…" />;
  if (!idx.replays.length) return <Empty icon="video" title="No saved replays in this build" />;
  return (
    <div className="ffs-saved-replays" data-testid="saved-replays">
      {idx.replays.map((r) => {
        const loaded = runId === r.run_id;
        return (
          <div key={r.run_id} className={`ffs-saved-replay ${loaded ? "loaded" : ""}`}>
            <div className="ffs-saved-replay-text">
              <div>
                <b className="num">{r.design_id}</b>{" "}
                {r.score != null && <span className="num">{r.score.toFixed(1)}</span>}{" "}
                {r.win != null && (
                  <Tag minimal intent={r.win ? "success" : "danger"}>
                    {r.win ? "WIN" : "LOSS"}
                  </Tag>
                )}
              </div>
              <div className="ffs-muted ffs-small ffs-ellipsis" title={r.design_name ?? r.design_id}>
                {r.design_name ?? r.design_id}
              </div>
              <div className="ffs-muted ffs-small num">
                vs {r.coa_id} · {r.variant} · seed {r.seed} · {r.n_frames} frames
              </div>
            </div>
            <Button
              small
              icon="eye-open"
              intent={loaded ? "success" : "primary"}
              text={loaded ? "Loaded" : "Watch"}
              loading={loaded && phase === "starting"}
              onClick={() => {
                void load(r.run_id);
                onLoaded?.();
              }}
              data-testid={`saved-replay-${r.design_id}`}
            />
          </div>
        );
      })}
    </div>
  );
}
