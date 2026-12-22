/**
 * Briefing video script (Wave 4 B4): a ≤3-minute narrated walk through one saved battle, built from the
 * "What happened" story. Each segment plays the replay from t0 to t1 (sim seconds) over `seconds` of real
 * time while a caption (title + narration text) is shown. The same text is the voiceover script
 * (scripts/record_briefing.mjs generates speech per segment and passes the real durations back in).
 */
import type { Story } from "./story";

export interface BriefingSegment {
  title: string;
  narration: string;
  t0: number;
  t1: number;
  seconds: number;
}

const WPS = 2.5; // ~150 words per minute
export function readSeconds(text: string): number {
  return Math.max(4, text.split(/\s+/).filter(Boolean).length / WPS + 1);
}

export function buildBriefing(story: Story, designName: string, durationS: number, maxTotal = 175): BriefingSegment[] {
  const segs: BriefingSegment[] = [];
  segs.push({
    title: "Defense of Oland",
    narration:
      `Torrike's mechanized battalion attacks south toward the Port of Oland. Joint Force Next must hold Camp Oland, the Port and the airport. ` +
      `This is our design, ${designName}, against the scenario's standard Red plan, in our own simulation of the official scenario.`,
    t0: 0,
    t1: 0,
    seconds: 0,
  });
  for (const c of story.chapters) {
    const lead = c.moments.find((m) => m.kind === "DecisionPoint" || m.kind === "UnitCulminated" || m.kind === "PhaseLineCrossed");
    const text = [c.summary[0], lead ? lead.text : ""].filter(Boolean).join(" ");
    segs.push({ title: c.title, narration: text, t0: c.t0, t1: Math.min(c.t1, durationS), seconds: 0 });
  }
  segs.push({ title: "Outcome", narration: `${story.headline} ${story.lede}`, t0: durationS, t1: durationS, seconds: 0 });
  for (const s of segs) s.seconds = readSeconds(s.narration);
  // keep under the limit: shrink the battle chapters (never below their reading time)
  const total = segs.reduce((a, s) => a + s.seconds, 0);
  if (total > maxTotal) {
    const k = maxTotal / total;
    for (const s of segs) s.seconds = Math.max(4, s.seconds * k);
  }
  return segs;
}
