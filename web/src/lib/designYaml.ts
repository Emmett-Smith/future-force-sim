/**
 * ForceDesign <-> YAML. Export uses the same `design:` wrapper that
 * `sim.core.schemas.load_design` accepts (it also accepts a bare document).
 */
import yaml from "js-yaml";
import type { DesignElement, ForceDesign } from "../api/types";

/** Drops null/undefined/empty-default fields so the YAML stays readable and schema-strict. */
export function cleanDesign(d: ForceDesign): ForceDesign {
  const strip = <T extends object>(o: T): T => {
    const out: Record<string, unknown> = {};
    Object.entries(o).forEach(([k, v]) => {
      if (v === undefined || v === null) return;
      out[k] = v;
    });
    return out as T;
  };
  return strip({
    ...d,
    c2_nodes: (d.c2_nodes ?? []).map((n) => strip({ ...n, position: strip(n.position) })),
    elements: d.elements.map((e: DesignElement) =>
      strip({ ...e, position: strip(e.position), start: e.start ? strip(e.start) : undefined }),
    ),
  });
}

export function designToYaml(d: ForceDesign): string {
  const header =
    `# Force design exported from the Future Force Simulator web UI\n` +
    `# Load with sim.core.schemas.load_design(<path>) or import it back into the Force Builder.\n`;
  return header + yaml.dump({ design: cleanDesign(d) }, { noRefs: true, lineWidth: 110, sortKeys: false });
}

export function yamlToDesign(text: string): ForceDesign {
  const raw = yaml.load(text) as unknown;
  if (!raw || typeof raw !== "object") throw new Error("YAML is empty or not a mapping");
  const obj = ("design" in (raw as Record<string, unknown>) ? (raw as { design: unknown }).design : raw) as Record<
    string,
    unknown
  >;
  if (!obj || typeof obj !== "object") throw new Error("missing `design` mapping");
  if (typeof obj.id !== "string" || !obj.id) throw new Error("design.id (string) is required");
  if (typeof obj.name !== "string") throw new Error("design.name (string) is required");
  if (!Array.isArray(obj.elements)) throw new Error("design.elements (list) is required");
  for (const [i, e] of (obj.elements as Record<string, unknown>[]).entries()) {
    if (!e || typeof e !== "object") throw new Error(`elements[${i}] is not a mapping`);
    if (typeof e.id !== "string") throw new Error(`elements[${i}].id is required`);
    if (typeof e.platform !== "string") throw new Error(`elements[${i}].platform is required`);
    if (typeof e.quantity !== "number") throw new Error(`elements[${i}].quantity (number) is required`);
    if (!e.position || typeof e.position !== "object") throw new Error(`elements[${i}].position is required`);
  }
  return obj as unknown as ForceDesign;
}

export function uniqueId(prefix: string, taken: Iterable<string>): string {
  const set = new Set(taken);
  const base = prefix.replace(/[^a-zA-Z0-9_]/g, "_").toLowerCase() || "el";
  if (!set.has(base)) return base;
  for (let i = 2; i < 10000; i++) {
    const c = `${base}_${i}`;
    if (!set.has(c)) return c;
  }
  return `${base}_${Date.now()}`;
}
