/**
 * MIL-STD-2525C (letter-based, 15 character) symbol identification codes from the simulator's
 * platform taxonomy (side / domain / category / mobility_class / crewed).
 *
 * SIDC layout: [1] coding scheme 'S' (warfighting) · [2] affiliation · [3] battle dimension ·
 * [4] status 'P' (present) · [5-10] function id · [11-12] symbol modifier · [13-14] country ·
 * [15] order of battle.
 *
 * Uncrewed systems have no dedicated 2525C function codes for most classes (e.g. UGVs), so they
 * keep the function code of the role they perform and are marked with an "uncrewed" badge by the
 * icon renderer (see symbols.ts) — the distinguishing modifier the UI uses throughout.
 */

export interface SymbolSubject {
  side: string;
  domain: string;
  category: string;
  mobility_class: string;
  crewed: boolean;
  platform?: string;
}

export interface SidcResult {
  sidc: string;
  /** function id used, for fallbacks */
  fn: string;
  dimension: "G" | "A" | "S" | "U" | "P";
  uncrewed: boolean;
  /** human-readable symbol description (tooltips, legend) */
  label: string;
}

export function affiliationCode(side: string): string {
  switch (side) {
    case "blue":
      return "F";
    case "red":
      return "H";
    case "neutral":
      return "N";
    default:
      return "U";
  }
}

const has = (p: string | undefined, ...keys: string[]) => !!p && keys.some((k) => p.includes(k));

function dimensionOf(s: SymbolSubject): SidcResult["dimension"] {
  const m = s.mobility_class;
  if (s.domain === "space") return "P";
  if (s.domain === "subsurface" || m === "subsurface") return "U";
  if (m === "surface_vessel" || s.domain === "sea") return m === "static" ? "G" : "S";
  if (s.domain === "air" && (m === "rotary" || m === "fixed_wing" || m === "uas")) return "A";
  if (m === "rotary" || m === "fixed_wing" || m === "uas") return "A";
  return "G";
}

function groundFn(s: SymbolSubject): [string, string] {
  const p = s.platform ?? "";
  const m = s.mobility_class;
  switch (s.category) {
    case "maneuver":
      if (has(p, "mbt", "tank")) return ["UCA---", "Armour"];
      if (m === "foot") return ["UCI---", "Infantry"];
      if (m === "tracked") return ["UCIZ--", "Mechanized infantry"];
      if (m === "wheeled") return ["UCIM--", "Motorized infantry"];
      return ["UCI---", "Infantry"];
    case "recon":
    case "isr":
      return ["UCR---", "Reconnaissance"];
    case "fires":
      if (has(p, "rocket", "mlrs")) return ["UCFR--", "Rocket artillery"];
      if (has(p, "mortar")) return ["UCFM--", "Mortar"];
      if (m === "tracked" || has(p, "spg")) return ["UCFHE-", "Self-propelled artillery"];
      return ["UCF---", "Field artillery"];
    case "strike":
      if (has(p, "atgm", "inf")) return ["UCAA--", "Anti-armour"];
      return ["UCF---", "Strike / fires"];
    case "air_defense":
    case "c_uas":
      return ["UCD---", s.category === "c_uas" ? "Counter-UAS (air defence)" : "Air defence"];
    case "ew":
    case "cyber":
      return ["UUMSE-", s.category === "cyber" ? "Cyber / EW" : "Electronic warfare"];
    case "c2":
      return ["UUS---", "Signal / C2"];
    case "logistics":
      return ["USS---", "Supply"];
    case "engineer":
      return ["UCE---", "Engineer"];
    case "maritime":
      if (has(p, "asm", "missile")) return ["UCFR--", "Coastal missile"];
      return ["UCR---", "Coastal surveillance"];
    case "space":
      return ["UUS---", "Space ground segment"];
    default:
      return ["U-----", "Unit"];
  }
}

function airFn(s: SymbolSubject): [string, string] {
  const p = s.platform ?? "";
  const m = s.mobility_class;
  if (m === "rotary") return s.category === "strike" || has(p, "attack") ? ["MHA---", "Attack helicopter"] : ["MH----", "Rotary wing"];
  if (m === "uas" || !s.crewed) {
    if (has(p, "lm", "loiter")) return ["MFQA--", "Loitering munition"];
    switch (s.category) {
      case "isr":
      case "recon":
        return ["MFQR--", "Reconnaissance UAS"];
      case "strike":
        return ["MFQA--", "Attack UAS"];
      case "ew":
        return ["MFQJ--", "EW UAS (jammer)"];
      case "c2":
        return ["MFQY--", "Communications relay UAS"];
      default:
        return ["MFQ---", "UAS"];
    }
  }
  if (m === "fixed_wing") return ["MF----", "Fixed wing"];
  return ["------", "Air track"];
}

function seaFn(s: SymbolSubject): [string, string] {
  const p = s.platform ?? "";
  if (!s.crewed) return s.category === "strike" || has(p, "attack") ? ["CL----", "Uncrewed surface vessel (attack)"] : ["CP----", "Uncrewed surface vessel"];
  if (has(p, "fac", "attack")) return ["CL----", "Surface combatant"];
  if (has(p, "minelayer", "mine")) return ["CM----", "Mine warfare vessel"];
  return ["CP----", "Patrol vessel"];
}

export function sidcFor(s: SymbolSubject): SidcResult {
  const aff = affiliationCode(s.side);
  const dim = dimensionOf(s);
  let fn: string;
  let label: string;
  switch (dim) {
    case "A":
      [fn, label] = airFn(s);
      break;
    case "S":
      [fn, label] = seaFn(s);
      break;
    case "U":
      [fn, label] = ["V-----", "Uncrewed underwater vehicle"];
      break;
    case "P":
      [fn, label] = ["S-----", "Satellite / space service"];
      break;
    default:
      [fn, label] = groundFn(s);
  }
  const sidc = `S${aff}${dim}P${fn}-----`.slice(0, 15).padEnd(15, "-");
  return { sidc, fn, dimension: dim, uncrewed: !s.crewed, label: s.crewed ? label : `${label} (uncrewed)` };
}

/** Generic fallback SIDC for a dimension when a specific function code is not renderable. */
export function fallbackSidc(side: string, dim: SidcResult["dimension"]): string {
  const fn = dim === "G" ? "U-----" : "------";
  return `S${affiliationCode(side)}${dim}P${fn}-----`;
}
