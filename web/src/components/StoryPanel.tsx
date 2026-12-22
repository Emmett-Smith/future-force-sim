/** "What happened" story of the loaded replay: chapters you can watch, moments you can jump to. */
import { Button, Spinner, Tag } from "@blueprintjs/core";
import { useMemo } from "react";
import { fmtDPlus } from "../lib/format";
import { nameIndex } from "../lib/narrate";
import { buildStory } from "../lib/story";
import { useStore } from "../store";
import { useBriefing } from "./BriefingPlayer";
import { Empty } from "./common";

const KIND_TAG: Record<string, { label: string; intent: "primary" | "danger" | "warning" | "success" | "none" }> = {
  DecisionPoint: { label: "decision", intent: "primary" },
  PhaseLineCrossed: { label: "Red advance", intent: "danger" },
  UnitCulminated: { label: "Red culminates", intent: "success" },
  Destroyed: { label: "Blue loss", intent: "warning" },
  EffectStarted: { label: "Red effect", intent: "warning" },
};

export default function StoryPanel() {
  const frames = useStore((s) => s.frames);
  const events = useStore((s) => s.events);
  const aar = useStore((s) => s.aar);
  const runOut = useStore((s) => s.runOut);
  const phase = useStore((s) => s.runPhase);
  const label = useStore((s) => s.runLabel);
  const playhead = useStore((s) => s.playhead);
  const setPlayhead = useStore((s) => s.setPlayhead);
  const setPlaying = useStore((s) => s.setPlaying);
  const duration = useStore((s) => s.runDuration());
  const nameOf = useMemo(() => nameIndex(frames), [frames]);
  const story = useMemo(
    () => (events.length && phase === "done" ? buildStory(events, nameOf, aar, runOut, duration) : null),
    [events, nameOf, aar, runOut, duration, phase],
  );
  if (!frames.length)
    return (
      <Empty title="No battle loaded" icon="book">
        Watch a saved replay (Run panel → Watch one battle) and its story appears here.
      </Empty>
    );
  if (!story) return <Spinner size={20} />;
  const jump = (t: number, play = false) => {
    setPlaying(false);
    setPlayhead(t);
    if (play) setTimeout(() => useStore.getState().setPlaying(true), 50);
  };
  return (
    <div className="ffs-story ffs-pad" data-testid="story">
      <div className="ffs-story-head">
        <div className="ffs-story-top">
          <div className="ffs-story-headline ffs-grow">{story.headline}</div>
          <Button small intent="primary" icon="video" text="Play as briefing" title="Full-screen narrated walkthrough of this battle (about 3 minutes), ready to screen-record" onClick={() => useBriefing.getState().start()} data-testid="play-briefing" />
        </div>
        <div className="ffs-muted ffs-small">{label}</div>
        <p className="ffs-story-lede">{story.lede}</p>
      </div>
      <div className="ffs-story-chapters">
        {story.chapters.map((c, i) => {
          const here = playhead >= c.t0 && playhead < c.t1;
          return (
            <div key={i} className={`ffs-story-ch ${here ? "here" : ""}`} data-testid={`story-chapter-${i}`}>
              <div className="ffs-story-ch-head">
                <span className="ffs-story-n">{i + 1}</span>
                <b className="ffs-grow">{c.title}</b>
                <span className="num ffs-muted ffs-small">
                  {fmtDPlus(c.t0)}–{fmtDPlus(c.t1)}
                </span>
                <Button small minimal icon="play" text="Watch" onClick={() => jump(c.t0, true)} />
              </div>
              {c.summary.map((s, k) => (
                <p key={k} className="ffs-story-p">
                  {s}
                </p>
              ))}
              {c.moments.map((m, k) => (
                <button type="button" key={k} className="ffs-story-m" onClick={() => jump(m.t)} title="Jump the map to this moment">
                  <span className="num ffs-muted">{fmtDPlus(m.t)}</span>{" "}
                  {KIND_TAG[m.kind] && (
                    <Tag minimal intent={KIND_TAG[m.kind].intent} className="ffs-story-tag">
                      {KIND_TAG[m.kind].label}
                    </Tag>
                  )}{" "}
                  {m.text}
                </button>
              ))}
            </div>
          );
        })}
      </div>
    </div>
  );
}
