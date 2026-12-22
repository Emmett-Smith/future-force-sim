/**
 * Viewer mode (static GitHub Pages build, `VITE_VIEWER=1`): the app reads precomputed JSON written by
 * scripts/export_static.py under `${BASE_URL}data/` instead of calling the FastAPI backend.
 *
 * URL -> file mapping (must match `static_path` in scripts/export_static.py):
 *   /api/designs                  -> data/api/designs/index.json
 *   /api/designs/autonomy_max     -> data/api/designs/autonomy_max/index.json
 *   /api/scenario/terrain.png     -> data/api/scenario/terrain.png   (last segment has a known file extension)
 * Query strings are dropped (the only parameterised GET the viewer uses, run events, is filtered here).
 *
 * Replays are stored compactly (`ffs-replay-v1` frames, `ffs-events-v1` events); `expandFrames` and
 * `expandEvents` are the exact inverses of `compact_frames` / `compact_events` in the export script.
 */

/** True in the static read-only build. */
export const VIEWER: boolean = import.meta.env.VITE_VIEWER === "1";
/** Vite base ("/" for the normal build, "/future-force-sim/" for the Pages viewer). Always ends with "/". */
export const BASE: string = import.meta.env.BASE_URL.endsWith("/") ? import.meta.env.BASE_URL : `${import.meta.env.BASE_URL}/`;

export const VIEWER_BANNER = "Viewer mode — run the full simulator locally to launch new runs";
export const VIEWER_TIP = "Viewer mode: this needs the full simulator. Run it on your computer (see the banner) to use it.";
export const INSTALL_ONE_LINER = "curl -fsSL https://emmett-smith.github.io/future-force-sim/install.sh | bash";

const FILE_EXTS = new Set(["png", "csv", "md", "svg", "jpg", "jpeg", "yaml", "xlsx", "pptx", "json"]);

/** Site-relative path of the static file that stands in for an API GET (no leading slash, no base). */
export function staticDataPath(url: string): string {
  let path = url.split("?", 1)[0].replace(/^\/+/, "");
  try {
    path = decodeURIComponent(path);
  } catch {
    /* keep as is */
  }
  const last = path.slice(path.lastIndexOf("/") + 1);
  const dot = last.lastIndexOf(".");
  if (dot > 0 && FILE_EXTS.has(last.slice(dot + 1).toLowerCase())) return `data/${path}`;
  return `data/${path}/index.json`;
}

/** Same-origin URL of the static stand-in for an API path (used for links, images, downloads). */
export function viewerUrl(url: string): string {
  return `${BASE}${staticDataPath(url)}`;
}

/** Prefixes a site-root path (e.g. "/basemap/x.geojson") with the Vite base. */
export function withBase(path: string): string {
  return `${BASE}${path.replace(/^\/+/, "")}`;
}

// ------------------------------------------------------------------------------------------------
// Compact replay formats
// ------------------------------------------------------------------------------------------------
type Row = unknown[];
interface CompactList {
  key: string[];
  dyn: string[];
  items: Record<string, unknown>[];
  frames: [Row[], number[]][];
}
export interface CompactFrames {
  format: "ffs-replay-v1";
  n: number;
  t: number[];
  lists: Record<string, CompactList>;
  changes: Record<string, [number, unknown][]>;
}
export interface CompactEvents {
  format: "ffs-events-v1";
  cols: string[];
  types: string[];
  rows: Row[];
}

export function isCompactFrames(x: unknown): x is CompactFrames {
  return !!x && typeof x === "object" && (x as { format?: unknown }).format === "ffs-replay-v1";
}
export function isCompactEvents(x: unknown): x is CompactEvents {
  return !!x && typeof x === "object" && (x as { format?: unknown }).format === "ffs-events-v1";
}

export function expandFrames(c: CompactFrames): Record<string, unknown>[] {
  const frames: Record<string, unknown>[] = c.t.slice(0, c.n).map((t) => ({ t }));
  for (const [name, L] of Object.entries(c.lists)) {
    const state = new Map<number, Row>();
    L.frames.forEach(([changed, gone], i) => {
      for (const g of gone) state.delete(g);
      for (const row of changed) state.set(row[0] as number, row.slice(1));
      const out: Record<string, unknown>[] = [];
      state.forEach((vals, idx) => {
        const el: Record<string, unknown> = { ...L.items[idx] };
        L.dyn.forEach((k, j) => {
          el[k] = vals[j];
        });
        out.push(el);
      });
      frames[i][name] = out;
    });
  }
  for (const [k, pts] of Object.entries(c.changes)) {
    let j = 0;
    let cur: unknown = null;
    for (let i = 0; i < c.n; i++) {
      while (j < pts.length && pts[j][0] <= i) {
        cur = pts[j][1];
        j += 1;
      }
      frames[i][k] = cur;
    }
  }
  return frames;
}

export function expandEvents(c: CompactEvents): Record<string, unknown>[] {
  return c.rows.map((row) => {
    const e: Record<string, unknown> = { type: c.types[row[0] as number] };
    c.cols.forEach((k, j) => {
      e[k] = row[j + 1];
    });
    return e;
  });
}

/** Server-side filter + paging of GET /api/runs/{id}/events, applied to the full static list. */
export function filterEvents<E extends { type: string; side?: string | null }>(events: E[], query: string): E[] {
  const q = new URLSearchParams(query);
  let out = events;
  const type = q.get("type");
  if (type) {
    const types = new Set(type.split(","));
    out = out.filter((e) => types.has(e.type));
  }
  const side = q.get("side");
  if (side) out = out.filter((e) => e.side === side);
  const offset = Math.max(0, Number(q.get("offset") ?? 0) || 0);
  const limit = Math.max(1, Number(q.get("limit") ?? 1000) || 1000);
  return out.slice(offset, offset + limit);
}

// ------------------------------------------------------------------------------------------------
// Precomputed replays index (data/replays/index.json)
// ------------------------------------------------------------------------------------------------
export interface ReplayEntry {
  run_id: string;
  design_id: string;
  design_name?: string;
  coa_id: string;
  variant: string;
  seed: number;
  fidelity: string;
  frame_interval_s: number;
  n_frames: number;
  n_events: number;
  score: number | null;
  win: boolean | null;
}
export interface ReplayIndex {
  scenario_id?: string;
  coa_id: string;
  replays: ReplayEntry[];
}

let replayIndex: Promise<ReplayIndex> | null = null;
export function loadReplayIndex(): Promise<ReplayIndex> {
  if (!replayIndex) {
    replayIndex = fetch(viewerUrl("/replays"), { headers: { Accept: "application/json" } })
      .then((r) => (r.ok ? (r.json() as Promise<ReplayIndex>) : { coa_id: "", replays: [] }))
      .catch(() => ({ coa_id: "", replays: [] }));
  }
  return replayIndex;
}
