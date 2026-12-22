/**
 * "What happened" after-action story (Wave 4 B7): turns a replay's events into a short plain-English story
 * in chapters, each with the moments worth jumping to. Pure functions; unit-tested in story.test.ts.
 * Also drives the captions of the briefing video (scripts/record_briefing.mjs reads the same output).
 */
import type { AAROut, EventRecord, RunOut } from "../api/types";
import { describeEvent, prettyWeapon, type NameOf } from "./narrate";

export interface StoryMoment {
  t: number;
  text: string;
  kind: string;
}
export interface StoryChapter {
  title: string;
  t0: number;
  t1: number;
  summary: string[];
  moments: StoryMoment[];
}
export interface Story {
  headline: string;
  lede: string;
  chapters: StoryChapter[];
}

const num = (v: unknown): number => (typeof v === "number" && Number.isFinite(v) ? v : 0);

function hhmm(t: number): string {
  const h = Math.floor(t / 3600);
  const m = Math.floor((t % 3600) / 60);
  return `${h}h${m ? ` ${String(m).padStart(2, "0")}m` : ""}`;
}

function top(m: Map<string, number>, k: number): [string, number][] {
  return [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, k);
}

function list(xs: string[]): string {
  if (xs.length <= 1) return xs.join("");
  return `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`;
}

interface Window {
  redLost: number;
  blueLost: number;
  bluePersonnel: number;
  redPersonnel: number;
  blueWeapons: Map<string, number>;
  redWeapons: Map<string, number>;
  commsLost: number;
  engagements: number;
}

function tally(events: EventRecord[], t0: number, t1: number): Window {
  const w: Window = { redLost: 0, blueLost: 0, bluePersonnel: 0, redPersonnel: 0, blueWeapons: new Map(), redWeapons: new Map(), commsLost: 0, engagements: 0 };
  for (const e of events) {
    if (e.t < t0 || e.t >= t1) continue;
    if (e.type === "Destroyed") {
      const k = num(e.data?.killed) || 1;
      const cause = prettyWeapon(e.data?.cause);
      if (e.side === "red") {
        w.redLost += k;
        w.redPersonnel += num(e.data?.personnel_lost);
        w.blueWeapons.set(cause, (w.blueWeapons.get(cause) ?? 0) + k);
      } else if (e.side === "blue") {
        w.blueLost += k;
        w.bluePersonnel += num(e.data?.personnel_lost);
        w.redWeapons.set(cause, (w.redWeapons.get(cause) ?? 0) + k);
      }
    } else if (e.type === "CommsLost" && e.side === "blue") w.commsLost += 1;
    else if (e.type === "Engaged") w.engagements += 1;
  }
  return w;
}

/** Time by which `frac` of all Red losses had happened (or undefined if Red lost nothing). */
function redLossQuantile(events: EventRecord[], frac: number): number | undefined {
  const red = events.filter((e) => e.type === "Destroyed" && e.side === "red");
  const total = red.reduce((a, e) => a + (num(e.data?.killed) || 1), 0);
  if (!total) return undefined;
  let acc = 0;
  for (const e of red) {
    acc += num(e.data?.killed) || 1;
    if (acc >= total * frac) return e.t;
  }
  return red[red.length - 1].t;
}

function momentsIn(events: EventRecord[], t0: number, t1: number, nameOf: NameOf, max: number): StoryMoment[] {
  const out: StoryMoment[] = [];
  let lastBigBlueLoss = -1e9;
  for (const e of events) {
    if (e.t < t0 || e.t >= t1) continue;
    const want =
      e.type === "DecisionPoint" ||
      e.type === "PhaseLineCrossed" ||
      (e.type === "UnitCulminated" && e.side === "red") ||
      (e.type === "Destroyed" && e.side === "blue" && (num(e.data?.personnel_lost) >= 2 || e.t - lastBigBlueLoss > 3600)) ||
      (e.type === "EffectStarted" && /cyber|satcom|jamming_gnss|outage/.test(String(e.data?.kind ?? "")) && e.side !== "blue");
    if (!want) continue;
    if (e.type === "Destroyed") lastBigBlueLoss = e.t;
    out.push({ t: e.t, text: describeEvent(e, nameOf), kind: e.type });
  }
  // keep decision points, phase lines and culminations first, then the rest, in time order
  const prio = (m: StoryMoment) => (m.kind === "Destroyed" || m.kind === "EffectStarted" ? 1 : 0);
  return out
    .map((m, i) => ({ m, i }))
    .sort((a, b) => prio(a.m) - prio(b.m) || a.i - b.i)
    .slice(0, max)
    .map((x) => x.m)
    .sort((a, b) => a.t - b.t);
}

function summarizeWindow(w: Window): string[] {
  const s: string[] = [];
  if (w.redLost || w.blueLost) {
    const bw = top(w.blueWeapons, 2).map(([k]) => k);
    s.push(
      `Blue destroyed ${w.redLost} Red platform${w.redLost === 1 ? "" : "s"}${bw.length ? `, mostly with ${list(bw)}` : ""}; ` +
        `Blue lost ${w.blueLost} platform${w.blueLost === 1 ? "" : "s"}${w.bluePersonnel ? ` and ${w.bluePersonnel} ${w.bluePersonnel === 1 ? "person" : "people"}` : ", with no one killed"}.`,
    );
    const rw = top(w.redWeapons, 1).map(([k]) => k);
    if (w.blueLost >= 3 && rw.length) s.push(`Most Blue losses came from Red ${rw[0]}.`);
  } else s.push("Neither side lost anything.");
  if (w.commsLost >= 20) s.push(`Blue units lost their links ${w.commsLost} times (jamming, cyber or range), so pre-delegated rules mattered.`);
  return s;
}

/** Build the story. `penetration` is the AAR's "Red furthest penetration" line when known. */
export function buildStory(events: EventRecord[], nameOf: NameOf, aar: AAROut | null, run: RunOut | null, durationS: number): Story {
  const end = Math.max(durationS, events.length ? events[events.length - 1].t : 0, 1);
  const score = run?.score;
  const pen = /Red furthest penetration:\s*([^\n]+)/.exec(aar?.markdown ?? "")?.[1]?.trim();
  const objs = /Objectives at end:\s*([^\n]+)/.exec(aar?.markdown ?? "")?.[1] ?? "";
  const lostObjs = objs
    .split(",")
    .map((x) => x.trim())
    .filter((x) => x && !/:\s*blue$/.test(x))
    .map((x) => x.split(":")[0].replace(/^OBJ_/, "").toLowerCase());
  const culm = aar?.red_culminated_t ?? null;

  const headline = score
    ? `${score.win ? "Blue won" : "Blue lost"}, scoring ${score.total.toFixed(1)} out of 100.`
    : "Battle replay";
  const ledeParts: string[] = [];
  ledeParts.push(lostObjs.length ? `Red took ${list(lostObjs)}.` : "Blue held every objective.");
  if (pen) ledeParts.push(`Red's furthest push reached ${pen}.`);
  ledeParts.push(culm !== null ? `Red's attack ran out of strength (culminated) ${hhmm(culm)} into the battle.` : "Red never culminated: it still had the strength to attack at the end.");
  const all = tally(events, 0, end + 1);
  ledeParts.push(`Over ${hhmm(end)}, Blue destroyed ${all.redLost} Red platforms and lost ${all.blueLost} (${all.bluePersonnel} personnel).`);

  // chapter boundaries: a quarter of Red's losses, then Red's culmination
  const q = redLossQuantile(events, 0.25);
  const cuts = [0];
  if (q !== undefined && q > 600 && q < end - 600) cuts.push(q);
  if (culm !== null && culm > cuts[cuts.length - 1] + 600 && culm < end - 600) cuts.push(culm);
  cuts.push(end + 1);
  const titles =
    cuts.length === 4
      ? ["Opening: first contact and deep strikes", "Red's main push", "After Red culminates"]
      : cuts.length === 3
        ? culm !== null && cuts[1] === culm
          ? ["Red's attack", "After Red culminates"]
          : ["Opening: first contact and deep strikes", "The fight for the objectives"]
        : ["The battle"];
  const chapters: StoryChapter[] = [];
  for (let i = 0; i < cuts.length - 1; i++) {
    const t0 = cuts[i];
    const t1 = cuts[i + 1];
    chapters.push({
      title: titles[i],
      t0,
      t1: Math.min(t1, end),
      summary: summarizeWindow(tally(events, t0, t1)),
      moments: momentsIn(events, t0, t1, nameOf, 6),
    });
  }
  return { headline, lede: ledeParts.join(" "), chapters };
}
