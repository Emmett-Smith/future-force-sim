/**
 * Colour system. Dark-surface steps of a CVD-validated categorical palette (see web/README.md),
 * a single-hue sequential ramp for magnitudes, reserved status colours, and affiliation colours.
 */

export type RGBA = [number, number, number, number];

export function hexToRgb(hex: string, alpha = 255): RGBA {
  const h = hex.replace("#", "");
  const full = h.length === 3 ? h.split("").map((c) => c + c).join("") : h;
  const n = parseInt(full, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255, alpha];
}

export function rgba(hex: string, a: number): string {
  const [r, g, b] = hexToRgb(hex);
  return `rgba(${r},${g},${b},${a})`;
}

/** Chart surface (matches the panel background) and ink tokens. */
export const INK = {
  surface: "#1c2127",
  primary: "#f0efec",
  secondary: "#c3c2b7",
  muted: "#8f99a8",
  grid: "#2f343c",
  axis: "#404854",
};

/** Categorical slots, fixed order (dark-mode steps). Never cycle past 8. */
export const SERIES = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300", "#9085e9", "#e66767"];

/** Sequential single-hue (blue) ramp, light -> dark. */
export const SEQ_BLUE = [
  "#cde2fb",
  "#b7d3f6",
  "#9ec5f4",
  "#86b6ef",
  "#6da7ec",
  "#5598e7",
  "#3987e5",
  "#2a78d6",
  "#256abf",
  "#1c5cab",
  "#184f95",
  "#104281",
  "#0d366b",
];

/** Status palette (reserved: good / warning / serious / critical). */
export const STATUS = { good: "#0ca30c", warning: "#fab219", serious: "#ec835a", critical: "#d03b3b" };

/** Affiliation colours (MIL-STD convention: friend blue, hostile red, neutral green, unknown yellow). */
export const AFFIL: Record<string, string> = {
  blue: "#4c90f0",
  red: "#e76a6e",
  neutral: "#72ca9b",
  none: "#8f99a8",
};

export function affilColor(side: string | null | undefined): string {
  return AFFIL[side ?? "none"] ?? AFFIL.none;
}

/** Effect-zone kind colours (translucent circles on the map). */
export const EFFECT_COLORS: Record<string, string> = {
  jamming_comms: "#d55181",
  jamming_gnss: "#9085e9",
  pnt_degraded: "#9085e9",
  satcom_outage: "#c98500",
  space_isr_pass: "#199e70",
  cyber_c2: "#c98500",
  obstacle: "#d95926",
  sea_mines: "#d95926",
  smoke: "#abb3bf",
  decoy: "#8f99a8",
};

export const EFFECT_LABELS: Record<string, string> = {
  jamming_comms: "Comms jamming",
  jamming_gnss: "GNSS denial",
  pnt_degraded: "PNT degraded",
  satcom_outage: "SATCOM outage",
  space_isr_pass: "Space ISR pass",
  cyber_c2: "Cyber (C2)",
  obstacle: "Obstacle / minefield",
  sea_mines: "Sea mines",
  smoke: "Smoke",
  decoy: "Decoys",
};

/** Link quality 0..1 -> status colour (critical < 0.35 <= warning < 0.7 <= good). */
export function linkQualityColor(q: number): string {
  if (q >= 0.7) return STATUS.good;
  if (q >= 0.35) return STATUS.warning;
  return STATUS.critical;
}

/** Maps t in [0,1] onto the sequential ramp (skips the near-white steps for marks on dark). */
export function seqColor(t: number, minStep = 3): string {
  const clamped = Math.max(0, Math.min(1, Number.isFinite(t) ? t : 0));
  const steps = SEQ_BLUE.length - minStep;
  return SEQ_BLUE[minStep + Math.min(steps - 1, Math.floor(clamped * steps))];
}

/** Heatmap cell background on the dark surface: low = dark recessive, high = bright blue. */
export function heatColor(t: number): string {
  const clamped = Math.max(0, Math.min(1, Number.isFinite(t) ? t : 0));
  // dark -> light so that "more" reads as more luminous against the dark panel
  const ramp = [...SEQ_BLUE].reverse();
  return ramp[Math.min(ramp.length - 1, Math.floor(clamped * ramp.length))];
}

/** Readable ink on top of a heat cell. */
export function heatInk(t: number): string {
  return t > 0.55 ? "#0b0b0b" : INK.primary;
}
