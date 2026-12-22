/**
 * Typed API client for the FastAPI backend (contract: sim/api/schema.py).
 * All paths are relative; Vite proxies `/api` and `/ws` to http://127.0.0.1:8000.
 */
import type {
  AAROut,
  AdaptiveResult,
  ExpertRunRequest,
  ParamMeta,
  ProvenanceOut,
  ScenarioInfo,
  StudyInfo,
  DesignOut,
  DesignSummary,
  EventRecord,
  FigureOut,
  GeorefOverlay,
  ForceDesign,
  Frame,
  Health,
  JobCreated,
  JobOut,
  MCRequest,
  MCResults,
  McRunMeta,
  OptimizeRequest,
  OptimizerResults,
  PlatformOut,
  RedCOA,
  RedOOB,
  RunCreated,
  RunOut,
  RunRequest,
  ScenarioOut,
  SensitivityRequest,
  SensitivityResults,
  SensitivitySaved,
  ValidationOut,
  Variant,
} from "./types";
import { expandEvents, expandFrames, filterEvents, isCompactEvents, isCompactFrames, VIEWER, VIEWER_TIP, viewerUrl } from "./viewer";

export class ApiError extends Error {
  status: number;
  detail: string;
  constructor(status: number, detail: string, path: string) {
    super(status === 0 ? `Backend unreachable (${path})` : `${status} ${path}: ${detail}`);
    this.status = status;
    this.detail = detail;
  }
  get offline(): boolean {
    return this.status === 0 || this.status === 502 || this.status === 503 || this.status === 504;
  }
}

function detailOf(body: unknown): string {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) {
      return d
        .map((x) => {
          if (x && typeof x === "object") {
            const o = x as { loc?: unknown[]; msg?: string };
            return `${(o.loc ?? []).join(".")}: ${o.msg ?? ""}`;
          }
          return String(x);
        })
        .join("; ");
    }
    return JSON.stringify(d);
  }
  return typeof body === "string" ? body : JSON.stringify(body);
}

/** Static cache for viewer mode (the data never changes while the page is open). */
const viewerCache = new Map<string, Promise<unknown>>();

/**
 * Viewer mode: GETs read the static export (see api/viewer.ts), everything else is refused with a
 * 405 that explains how to get the full simulator. Run frames/events are expanded from their compact
 * on-disk formats here, so every caller sees exactly what the live API returns.
 */
async function viewerRequest<T>(path: string, init?: RequestInit & { json?: unknown; text?: boolean }): Promise<T> {
  const method = (init?.method ?? "GET").toUpperCase();
  if (method !== "GET") throw new ApiError(405, VIEWER_TIP, path);
  const [bare, query = ""] = path.split("?", 2);
  const key = `${init?.text ? "t:" : "j:"}${bare}`;
  let p = viewerCache.get(key);
  if (!p) {
    const url = viewerUrl(bare);
    p = (async () => {
      let res: Response;
      try {
        res = await fetch(url, { headers: { Accept: init?.text ? "text/plain" : "application/json" } });
      } catch (e) {
        throw new ApiError(0, e instanceof Error ? e.message : String(e), path);
      }
      // GitHub Pages answers missing files with 404.html (= index.html): treat any HTML as "not exported"
      const ctype = res.headers.get("content-type") ?? "";
      if (!res.ok || (ctype.includes("text/html") && !bare.endsWith(".html"))) {
        throw new ApiError(404, "Not included in the viewer's saved data (run the simulator locally for this).", path);
      }
      if (init?.text) return res.text();
      const data: unknown = await res.json();
      if (isCompactFrames(data)) return expandFrames(data);
      if (isCompactEvents(data)) return expandEvents(data);
      return data;
    })();
    viewerCache.set(key, p);
    p.catch(() => viewerCache.delete(key));
  }
  const data = await p;
  if (/^\/api\/runs\/[^/]+\/events$/.test(bare) && Array.isArray(data)) {
    return filterEvents(data as EventRecord[], query) as T;
  }
  return data as T;
}

async function request<T>(path: string, init?: RequestInit & { json?: unknown; text?: boolean }): Promise<T> {
  if (VIEWER) return viewerRequest<T>(path, init);
  const headers: Record<string, string> = { Accept: "application/json" };
  let body = init?.body;
  if (init?.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(init.json);
  }
  let res: Response;
  try {
    res = await fetch(path, { ...init, headers: { ...headers, ...(init?.headers as Record<string, string>) }, body });
  } catch (e) {
    throw new ApiError(0, e instanceof Error ? e.message : String(e), path);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const txt = await res.text();
      try {
        detail = detailOf(JSON.parse(txt));
      } catch {
        // Vite's proxy returns a plain-text 500 when the backend is down.
        detail = txt || res.statusText;
      }
    } catch {
      /* ignore */
    }
    // Vite dev proxy reports ECONNREFUSED as HTTP 500 with an empty/plain body.
    const proxyDown = res.status === 500 && /ECONNREFUSED|proxy error|socket hang up/i.test(detail);
    throw new ApiError(proxyDown ? 0 : res.status, detail, path);
  }
  if (init?.text) return (await res.text()) as T;
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Returns null on 404 (used for the `/latest` endpoints). */
async function requestOrNull<T>(path: string): Promise<T | null> {
  try {
    return await request<T>(path);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null;
    throw e;
  }
}

const enc = encodeURIComponent;

export const api = {
  health: () => request<Health>("/api/health"),
  scenario: () => request<ScenarioOut>("/api/scenario"),
  catalog: () => request<PlatformOut[]>("/api/catalog"),
  designs: () => request<DesignSummary[]>("/api/designs"),
  design: (id: string) => request<DesignOut>(`/api/designs/${enc(id)}`),
  designYaml: (id: string) => request<string>(`/api/designs/${enc(id)}/yaml`, { text: true }),
  /**
   * Save under `d.id` (or `opts.saveAs` for a copy). The backend answers 409 when the id exists and
   * `overwrite` is not set (ask the user first), 403 for reserved ids starting with "_".
   */
  saveDesign: (d: ForceDesign, opts: { overwrite?: boolean; saveAs?: string } = {}) => {
    const q = new URLSearchParams();
    if (opts.overwrite) q.set("overwrite", "true");
    if (opts.saveAs) q.set("save_as", opts.saveAs);
    const qs = q.toString();
    return request<DesignSummary>(`/api/designs${qs ? `?${qs}` : ""}`, { method: "POST", json: d });
  },
  validateDesign: (d: ForceDesign) => request<ValidationOut>("/api/designs/validate", { method: "POST", json: d }),
  decisionMatrixUrl: (id: string, fmt: "csv" | "png") => apiUrl(`/api/designs/${enc(id)}/decision-matrix.${fmt}`),
  designYamlUrl: (id: string) => apiUrl(`/api/designs/${enc(id)}/yaml`),
  redOob: () => request<RedOOB>("/api/red/oob"),
  redCoas: () => request<RedCOA[]>("/api/red/coas"),
  variants: () => request<Variant[]>("/api/variants"),
  createRun: (r: RunRequest) => request<RunCreated>("/api/runs", { method: "POST", json: r }),
  run: (id: string) => request<RunOut>(`/api/runs/${enc(id)}`),
  runFrames: (id: string) => request<Frame[]>(`/api/runs/${enc(id)}/frames`),
  runEvents: (id: string, q: { type?: string; side?: string; limit?: number; offset?: number } = {}) => {
    const p = new URLSearchParams();
    Object.entries(q).forEach(([k, v]) => v !== undefined && v !== "" && p.set(k, String(v)));
    const qs = p.toString();
    return request<EventRecord[]>(`/api/runs/${enc(id)}/events${qs ? `?${qs}` : ""}`);
  },
  runAar: (id: string) => request<AAROut>(`/api/runs/${enc(id)}/aar`),
  launchMc: (r: MCRequest) => request<JobCreated>("/api/mc", { method: "POST", json: r }),
  jobs: () => request<JobOut[]>("/api/jobs"),
  job: (id: string) => request<JobOut>(`/api/jobs/${enc(id)}`),
  mcLatest: () => requestOrNull<MCResults>("/api/mc/latest"),
  mcRuns: () => request<McRunMeta[]>("/api/mc/runs"),
  mcRun: (runId: string) => request<MCResults>(`/api/mc/runs/${enc(runId)}`),
  launchSensitivity: (r: SensitivityRequest) =>
    request<JobCreated>("/api/sensitivity", { method: "POST", json: r }),
  sensitivityLatest: () => requestOrNull<SensitivityResults>("/api/sensitivity/latest"),
  /** every saved sensitivity result (read-only helper route, sim/api/routes_ux.py); [] on older backends */
  sensitivitySaved: () => requestOrNull<SensitivitySaved[]>("/api/sensitivity/saved").then((r) => r ?? []),
  sensitivitySavedOne: (name: string) => request<SensitivityResults>(`/api/sensitivity/saved/${enc(name)}`),
  launchOptimize: (r: OptimizeRequest) => request<JobCreated>("/api/optimize", { method: "POST", json: r }),
  optimizeLatest: () => requestOrNull<OptimizerResults>("/api/optimize/latest"),
  evidenceUrl: (designId: string) => apiUrl(`/api/export/${enc(designId)}/evidence.md`),
  evidence: (designId: string) => request<string>(`/api/export/${enc(designId)}/evidence.md`, { text: true }),
  figures: () => request<FigureOut[]>("/api/export/figures"),
  /**
   * Figure download URL. The contract has a single route `GET /api/export/figures/{name}`
   * returning png or svg; when a figure offers several formats we address them as
   * `{name}.{fmt}` unless the name already carries an extension.
   */
  figureUrl: (f: FigureOut, fmt: string) => {
    const hasExt = /\.(png|svg|pdf)$/i.test(f.name);
    if (hasExt) return apiUrl(`/api/export/figures/${enc(f.name)}`);
    return apiUrl(`/api/export/figures/${enc(f.name)}.${enc(fmt)}`);
  },
  georefOverlays: () => request<GeorefOverlay[]>("/api/georef/overlays"),
  createGeorefOverlay: (file: Blob, filename: string, meta: Record<string, unknown>) => {
    const fd = new FormData();
    fd.append("file", file, filename);
    fd.append("meta", JSON.stringify(meta));
    return request<GeorefOverlay>("/api/georef/overlays", { method: "POST", body: fd });
  },
  deleteGeorefOverlay: (id: string) => request<{ deleted: string }>(`/api/georef/overlays/${enc(id)}`, { method: "DELETE" }),
  // ---- workstation helper routes (sim/api/routes_workstation.py)
  scenarios: () => request<ScenarioInfo[]>("/api/scenarios"),
  selectScenario: (id: string) => request<{ active: string }>("/api/scenarios/active", { method: "POST", json: { id } }),
  provenance: () => request<ProvenanceOut>("/api/scenario/provenance"),
  params: () => request<ParamMeta[]>("/api/params"),
  createExpertRun: (r: ExpertRunRequest) => request<RunCreated>("/api/runs/expert", { method: "POST", json: r }),
  studies: () => request<StudyInfo[]>("/api/mc/studies"),
  study: (id: string) => request<MCResults>(`/api/mc/studies/${enc(id)}`),
  adaptive: () => request<AdaptiveResult[]>("/api/adaptive"),
  cancelJob: (id: string) => request<JobOut>(`/api/jobs/${enc(id)}/cancel`, { method: "POST" }),
  terrainUrl: (s: ScenarioOut) => absoluteUrl(s.terrain_image_url || "/api/scenario/terrain.png"),
};

/** An API GET path as a link target: unchanged normally, the static stand-in in viewer mode. */
export function apiUrl(path: string): string {
  return VIEWER && path.startsWith("/api/") ? viewerUrl(path) : path;
}

/** Makes a same-origin absolute http(s) URL (MapLibre image sources need absolute URLs). */
export function absoluteUrl(path: string): string {
  if (/^https?:\/\//.test(path)) {
    // route backend-absolute URLs through the dev proxy
    const u = new URL(path);
    return `${window.location.origin}${apiUrl(u.pathname)}${u.search}`;
  }
  const p = apiUrl(path.startsWith("/") ? path : `/${path}`);
  return `${window.location.origin}${p}`;
}

/** Converts a contract `ws_url` (path or absolute ws://) into a same-origin WebSocket URL. */
export function wsUrl(pathOrUrl: string): string {
  let path = pathOrUrl;
  if (/^(wss?|https?):\/\//.test(pathOrUrl)) {
    const u = new URL(pathOrUrl);
    path = `${u.pathname}${u.search}`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}${path.startsWith("/") ? "" : "/"}${path}`;
}

export interface WsHandlers<M> {
  onMessage: (msg: M) => void;
  onOpen?: () => void;
  /** Called when the socket closes for good (after retries are exhausted or after close()). */
  onFinalClose?: (reason: "closed" | "failed") => void;
}

export interface WsHandle {
  close: () => void;
  /** Mark the stream complete (no reconnect on the next close). */
  complete: () => void;
}

/**
 * WebSocket helper with bounded exponential-backoff reconnect. A stream that the caller has
 * marked `complete()` (e.g. after a `done` message) is not reconnected.
 */
export function openWs<M = Record<string, unknown>>(
  pathOrUrl: string,
  handlers: WsHandlers<M>,
  opts: { maxRetries?: number; baseDelayMs?: number } = {},
): WsHandle {
  const maxRetries = opts.maxRetries ?? 5;
  const base = opts.baseDelayMs ?? 500;
  let retries = 0;
  let closedByUser = false;
  let completed = false;
  let ws: WebSocket | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;

  const connect = () => {
    try {
      ws = new WebSocket(wsUrl(pathOrUrl));
    } catch {
      scheduleRetry();
      return;
    }
    ws.onopen = () => {
      retries = 0;
      handlers.onOpen?.();
    };
    ws.onmessage = (ev) => {
      try {
        handlers.onMessage(JSON.parse(ev.data as string) as M);
      } catch (e) {
        console.warn("bad ws message", e);
      }
    };
    ws.onclose = () => {
      if (closedByUser || completed) {
        handlers.onFinalClose?.("closed");
        return;
      }
      scheduleRetry();
    };
    ws.onerror = () => {
      /* onclose follows */
    };
  };

  const scheduleRetry = () => {
    if (retries >= maxRetries) {
      handlers.onFinalClose?.("failed");
      return;
    }
    const delay = base * 2 ** retries;
    retries += 1;
    timer = setTimeout(connect, delay);
  };

  connect();
  return {
    close: () => {
      closedByUser = true;
      if (timer) clearTimeout(timer);
      ws?.close();
    },
    complete: () => {
      completed = true;
    },
  };
}

/** Pulls every event of a run, paging with limit/offset. */
export async function fetchAllEvents(runId: string, pageSize = 5000, maxPages = 40): Promise<EventRecord[]> {
  const out: EventRecord[] = [];
  for (let page = 0; page < maxPages; page++) {
    const batch = await api.runEvents(runId, { limit: pageSize, offset: page * pageSize });
    out.push(...batch);
    if (batch.length < pageSize) break;
  }
  return out;
}

export function errMsg(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  if (e instanceof Error) return e.message;
  return String(e);
}
