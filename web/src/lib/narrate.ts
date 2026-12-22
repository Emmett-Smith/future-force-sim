/**
 * Plain-English narration of replay events, shared by the unit info card and the "What happened" story.
 * Pure functions (no store access); unit-tested in narrate.test.ts.
 */
import type { EventRecord, Frame } from "../api/types";

export type NameOf = (id: string | null | undefined) => string;

/** Entity id -> display name from the first frame that lists it (falls back to the id). */
export function nameIndex(frames: Frame[]): NameOf {
  const m = new Map<string, string>();
  for (const f of frames.slice(0, 3)) for (const e of f.entities) if (!m.has(e.id)) m.set(e.id, e.name || e.id);
  // unit-level names (Destroyed.data.unit, UnitCulminated.actor) map to the first entity of the unit
  for (const f of frames.slice(0, 1)) for (const e of f.entities) if (e.unit_id && !m.has(e.unit_id)) m.set(e.unit_id, stripIndex(e.name || e.unit_id));
  return (id) => (id ? m.get(id) ?? prettyId(id) : "unknown");
}

function stripIndex(name: string): string {
  return name.replace(/\s*[#-]\s*\d+$/, "");
}

export function prettyId(id: string): string {
  if (id === "RED_FORCE") return "Red's battalion";
  if (id === "BLUE_FORCE") return "Blue's force";
  return id.replace(/^R_/, "Red ").replace(/_/g, " ");
}

export function prettyWeapon(w: unknown): string {
  const s = String(w ?? "weapon");
  const MAP: Record<string, string> = {
    mrad_sam: "medium-range SAM",
    shorad_sam: "short-range SAM",
    lm_large: "large loitering munition",
    lm_small: "small loitering munition",
    ugv_atgm: "UGV anti-tank missile",
    atgm: "anti-tank missile",
    guided_rocket: "guided rocket",
    tank_gun: "tank gun",
    ifv_cannon: "IFV cannon",
    male_agm: "MALE drone missile",
  };
  if (MAP[s]) return MAP[s];
  const UP = new Set(["atgm", "umpk", "sam", "lm", "ugv", "usv", "mlrs", "ifv", "apc", "brdm", "ew", "gnss", "uas", "c2", "isr", "kab"]);
  return s
    .replace(/^ammo:/, "")
    .split("_")
    .map((w) => (UP.has(w) ? w.toUpperCase() : /^[a-z]+\d+[a-z]?$/.test(w) ? w.replace(/^([a-z]+)(\d.*)$/, (_m, a: string, b: string) => `${a.toUpperCase()}-${b}`) : w))
    .join(" ");
}

const n = (v: unknown, d = 0): number => (typeof v === "number" && Number.isFinite(v) ? v : d);
const km = (m: unknown): string => `${(n(m) / 1000).toFixed(1)} km`;
const mins = (s: unknown): string => {
  const v = n(s);
  return v >= 90 ? `${Math.round(v / 60)} min` : `${Math.round(v)} s`;
};

/** Event types worth showing to a person (the rest are bookkeeping: Arrived, Note, Weather, ...). */
export const NOTABLE = new Set([
  "Engaged",
  "Destroyed",
  "Detected",
  "Launched",
  "CommsLost",
  "CommsRestored",
  "OrderReceived",
  "DecisionPoint",
  "Suppressed",
  "PlatformFailure",
  "SupplyExhausted",
  "Resupplied",
  "UnitCulminated",
  "PhaseLineCrossed",
  "EffectStarted",
  "TrackLost",
]);

/** One sentence for an event, written from the point of view of `self` (an entity id) when given. */
export function describeEvent(e: EventRecord, nameOf: NameOf, self?: string): string {
  const d = e.data ?? {};
  const actor = e.actor === self ? "It" : nameOf(e.actor);
  const target = e.target === self ? "it" : nameOf(e.target);
  switch (e.type) {
    case "Engaged": {
      const kills = n(d.kills);
      return `${actor} fired ${n(d.shots, 1)} × ${prettyWeapon(d.weapon)} at ${target} from ${km(d.range_m)}${kills ? `, ${kills} destroyed` : ", no kill"}.`;
    }
    case "Destroyed": {
      const p = n(d.personnel_lost);
      return `${e.target === self ? "It was" : `${target} was`} destroyed by ${e.actor === self ? "this unit's" : `${nameOf(e.actor)}'s`} ${prettyWeapon(d.cause)}${p ? ` (${p} personnel lost)` : ""}.`;
    }
    case "Detected":
      return `${actor} detected ${target} with ${String(d.sensor ?? "a sensor").replace(/_/g, " ")} (track quality ${Math.round(n(d.quality) * 100)}%).`;
    case "Launched":
      return `${actor} launched a ${prettyWeapon(d.weapon)} at ${target}, arriving in about ${mins(d.eta_s)}.`;
    case "CommsLost":
      return `${actor} lost its link to command (${String(d.cause ?? "unknown").replace(/_/g, " ")}).`;
    case "CommsRestored":
      return `${actor} got its link back${d.via ? ` through ${nameOf(String(d.via))}` : ""}.`;
    case "OrderReceived":
      return `${actor} was ordered to ${String(d.mission ?? "a new task").replace(/_/g, " ")}${d.reason ? ` (decision point ${String(d.reason)})` : ""}.`;
    case "DecisionPoint":
      return `Decision point ${String(d.decision_point ?? "")}: ${String(d.option_name ?? d.option ?? "")}${d.trigger ? `, because ${lowerFirst(String(d.trigger).replace(/_/g, " "))}` : ""}. Decided by ${String(d.authority ?? "the commander")}.`;
    case "Suppressed":
      return `${target} was suppressed by ${actor === "It" ? "this unit" : actor} (${Math.round(n(d.level) * 100)}%).`;
    case "PlatformFailure":
      return `${actor} broke down (${String(d.cause ?? "reliability")}).`;
    case "SupplyExhausted":
      return `${actor} ran out of ${prettyWeapon(d.what)}.`;
    case "Resupplied":
      return `${actor} was resupplied with ${String(d.what ?? "supplies").replace(/^ammo:/, "").replace(/_/g, " ")}.`;
    case "UnitCulminated":
      return `${nameOf(e.actor)} culminated: down to ${Math.round(n(d.strength) * 100)}% strength, it can no longer attack.`;
    case "PhaseLineCrossed":
      return `${nameOf(String(d.unit ?? e.actor))} crossed ${String(d.phase_line ?? "a phase line").replace(/_/g, " ")}.`;
    case "EffectStarted":
      if (!e.actor) return `${String(d.kind ?? "An effect").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())} began${d.radius_m ? ` over ${km(d.radius_m)}` : ""}.`;
      return `${actor} started ${String(d.kind ?? "an effect").replace(/_/g, " ")}${d.radius_m ? ` over ${km(d.radius_m)}` : ""}.`;
    case "TrackLost":
      return `${actor} lost track of ${target}.`;
    default:
      return `${e.type}${e.actor ? ` · ${actor}` : ""}${e.target ? ` → ${target}` : ""}`;
  }
}

function lowerFirst(s: string): string {
  // keep acronyms (ISR, EW, ...) as they are
  return /^[A-Z][A-Z0-9]/.test(s) ? s : s.charAt(0).toLowerCase() + s.slice(1);
}

/** Notable events per entity id (as actor or target), in time order. Built once per replay. */
export function eventsByEntity(events: EventRecord[]): Map<string, EventRecord[]> {
  const m = new Map<string, EventRecord[]>();
  const add = (id: string | null, e: EventRecord) => {
    if (!id) return;
    let a = m.get(id);
    if (!a) m.set(id, (a = []));
    a.push(e);
  };
  for (const e of events) {
    if (!NOTABLE.has(e.type)) continue;
    add(e.actor, e);
    if (e.target !== e.actor) add(e.target, e);
  }
  return m;
}

/** The last `k` events of a list at or before time t. */
export function lastBefore(list: EventRecord[] | undefined, t: number, k: number): EventRecord[] {
  if (!list?.length) return [];
  let lo = 0;
  let hi = list.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (list[mid].t <= t) lo = mid + 1;
    else hi = mid;
  }
  return list.slice(Math.max(0, lo - k), lo).reverse();
}

const MISSION_WHY: Record<string, string> = {
  defend: "Its mission is to hold a battle position and stop Red from getting past it.",
  reserve: "It is the reserve: it waits out of contact until a decision point commits it to counterattack.",
  screen: "Its mission is to screen: watch the approaches and report Red before Red reaches the main defence.",
  recon: "Its mission is reconnaissance: find Red and pass tracks to the shooters.",
  strike: "Its mission is to strike Red deep, before Red reaches crewed positions.",
  counterattack: "It has been committed to counterattack.",
  support: "It supports other units (fires, sustainment or protection).",
  air_defense: "Its mission is air defence: shoot down Red drones, missiles and aircraft over what it protects.",
  attack: "Its mission is to attack toward its objective.",
  c2: "It is a command post or relay: it passes orders and tracks between units, so losing it slows every decision.",
  patrol: "Its mission is to patrol its area and report or engage what it finds.",
  ew_support: "Its mission is electronic warfare: jam Red's links and sensors and protect Blue's.",
  isr: "Its mission is surveillance: keep tracks on Red for the shooters.",
};

/** Plain sentences: what the unit is doing now and why (status, mission, link, autonomy). */
export function whyNow(
  ent: { side: string; status: string; connected: boolean; autonomy: string | null; crewed: boolean; count: number; initial: number },
  mission: string | null,
  last: EventRecord | null,
  armed = true,
): string[] {
  const out: string[] = [];
  const STATUS: Record<string, string> = {
    active: "It is in position and ready.",
    moving: "It is moving.",
    defending: "It is defending a prepared position.",
    engaging: "It is fighting right now.",
    halted: "It has halted.",
    reserve: "It is held in reserve, out of contact.",
    culminated: "It has culminated: too weak to keep attacking.",
    withdrawing: "It is withdrawing.",
    rtb: "It is returning to base to refuel or recharge.",
    grounded: "It is grounded (weather, maintenance or battery).",
    lost_link: "It has lost its link to command.",
    out_of_supply: "It is out of supply.",
    destroyed: "It has been destroyed.",
  };
  if (ent.count <= 0) out.push("It has been destroyed.");
  else out.push(STATUS[ent.status] ?? `Status: ${ent.status.replace(/_/g, " ")}.`);
  if (mission && ent.side === "blue") out.push(MISSION_WHY[mission] ?? `Its mission is ${mission.replace(/_/g, " ")}.`);
  if (ent.side === "red" && mission) out.push(`Red's plan gives it the task: ${mission.replace(/_/g, " ")}.`);
  if (!ent.crewed && ent.side === "blue" && ent.count > 0 && armed) {
    if (!ent.connected) {
      out.push(
        ent.autonomy === "autonomous_within_constraints" || ent.autonomy === "human_on_the_loop"
          ? "With no link it follows its pre-delegated rules: it may keep engaging, but only inside its approved engagement area."
          : "With no link it cannot get permission to fire, so it holds or returns until the link comes back.",
      );
    } else if (ent.autonomy === "human_in_the_loop" || ent.autonomy === "human_directed") out.push("A human approves every engagement it makes.");
    else if (ent.autonomy === "human_on_the_loop") out.push("It engages on its own while a human watches and can veto.");
    else if (ent.autonomy === "autonomous_within_constraints") out.push("It may engage on its own inside its approved area.");
  }
  if (last && last.type === "OrderReceived") out.push(`Latest order: ${String(last.data?.mission ?? "").replace(/_/g, " ")} (${String(last.data?.reason ?? "")}).`);
  return out;
}
