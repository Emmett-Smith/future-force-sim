/**
 * Step 8 "Final products": the team's submission products for each design, as committed under exports/
 * (thesis and abstract drafts, CONOPS deck + slide PNGs, Decision Support Matrix workbook, anticipated
 * judge questions, thesis figures). Viewer mode reads them from data/exports/ (scripts/export_static.py);
 * the local app from GET /api/products.
 */
import { AnchorButton, Button, Callout, HTMLSelect, Spinner, Tag } from "@blueprintjs/core";
import type { IconName } from "@blueprintjs/icons";
import { useEffect, useMemo, useState } from "react";
import { VIEWER, withBase } from "../../api/viewer";
import { FINAL_DESIGN_ID } from "../../lib/finalDesign";
import { Markdown } from "../../lib/markdown";
import { loadReplayIndex } from "../../api/viewer";
import { useStore } from "../../store";
import { Empty } from "../common";

export interface ProductRow {
  path: string; // exports/<design>/...
  design_id: string;
  name: string;
  bytes: number;
}

export type ProductKind = "start" | "pdf" | "thesis" | "abstract" | "conops" | "slide" | "dsm" | "questions" | "figure" | "video" | "script" | "other";

function productKind(r: ProductRow): ProductKind {
  const n = r.name.toLowerCase();
  if (n === "start_here.md") return "start";
  if (n.endsWith(".pdf")) return "pdf";
  if (n === "thesis_draft.md") return "thesis";
  if (n === "abstract_draft.md") return "abstract";
  if (n === "anticipated_questions.md") return "questions";
  if (n === "briefing_script.md") return "script";
  if (n.endsWith(".mp4")) return "video";
  if (n.endsWith(".pptx")) return "conops";
  if (n.endsWith(".xlsx")) return "dsm";
  if (n.endsWith(".png") && r.path.includes("/submission/")) return "slide";
  if (n.endsWith(".png")) return "figure";
  return "other";
}

const KIND: Record<ProductKind, { label: string; icon: IconName; order: number }> = {
  start: { label: "Start here: results and to-do", icon: "flag", order: 0 },
  pdf: { label: "Thesis draft (PDF)", icon: "document", order: 2 },
  thesis: { label: "Thesis draft", icon: "document", order: 1 },
  abstract: { label: "Abstract draft", icon: "align-left", order: 2 },
  conops: { label: "CONOPS slides (.pptx)", icon: "presentation", order: 3 },
  dsm: { label: "Decision Support Matrix (.xlsx)", icon: "th", order: 4 },
  questions: { label: "Anticipated judge questions", icon: "help", order: 5 },
  video: { label: "Briefing video (draft, .mp4)", icon: "video", order: 0 },
  script: { label: "Briefing video script", icon: "manually-entered-data", order: 6 },
  slide: { label: "CONOPS slide images", icon: "media", order: 6 },
  figure: { label: "Thesis figures", icon: "chart", order: 7 },
  other: { label: "Other files", icon: "folder-close", order: 8 },
};

function productUrl(path: string): string {
  return VIEWER ? withBase(`data/${path}`) : `/api/products/file/${path.replace(/^exports\//, "")}`;
}

async function loadProducts(): Promise<ProductRow[]> {
  const r = await fetch(VIEWER ? withBase("data/exports/index.json") : "/api/products", { headers: { Accept: "application/json" } });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return (await r.json()) as ProductRow[];
}

/** Our Markdown renderer has no images or HTML comments: drop comments, turn figures into captions. */
function cleanDoc(md: string): string {
  return md
    .replace(/<!--[\s\S]*?-->/g, "")
    .replace(/!\[([^\]]*)\]\(([^)]+)\)/g, (_m, alt: string, src: string) => `*Figure (${src.split("/").pop()}, under Slides and figures): ${alt}*`);
}

function prettyDesign(id: string): string {
  if (id === FINAL_DESIGN_ID) return "Layered Autonomous Defense (our pick)";
  return id.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function fmtBytes(b: number): string {
  return b > 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1e3))} KB`;
}

/** Open the final design in the Force Builder, or (on the website) load its saved battle on the map. */
function FinalDesignActions() {
  const goStep = useStore((s) => s.goStep);
  const loadDesign = useStore((s) => s.loadDesignIntoBuilder);
  const loadReplay = useStore((s) => s.loadPrecomputedReplay);
  const [busy, setBusy] = useState(false);
  const watch = async () => {
    setBusy(true);
    try {
      const r = (await loadReplayIndex()).replays.find((x) => x.design_id === FINAL_DESIGN_ID);
      if (!r) return;
      await loadDesign(FINAL_DESIGN_ID);
      goStep("map");
      await loadReplay(r.run_id);
    } finally {
      setBusy(false);
    }
  };
  return (
    <span className="ffs-products-actions">
      {VIEWER && <Button small intent="success" icon="play" loading={busy} text="Watch it fight" onClick={() => void watch()} data-testid="final-watch" />}
      <Button
        small
        icon="build"
        text="See the force"
        onClick={() => {
          void loadDesign(FINAL_DESIGN_ID);
          goStep("builder");
        }}
        data-testid="final-builder"
      />
    </span>
  );
}

export default function FinalProductsPanel() {
  const [rows, setRows] = useState<ProductRow[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [design, setDesign] = useState("");
  const [open, setOpen] = useState<ProductRow | null>(null);
  const [text, setText] = useState<string | null>(null);

  useEffect(() => {
    loadProducts()
      .then(setRows)
      .catch((e) => {
        setErr(String(e));
        setRows([]);
      });
  }, []);

  const designs = useMemo(() => {
    const ids = [...new Set((rows ?? []).map((r) => r.design_id).filter(Boolean))];
    // the recommended design first, then the other full packages (with a thesis draft), then the rest
    const full = (id: string) => (rows ?? []).some((r) => r.design_id === id && productKind(r) === "thesis");
    const rank = (id: string) => (id === FINAL_DESIGN_ID ? 4 : 0) + (id === "hybrid_resilient" ? 2 : 0) + (full(id) ? 1 : 0);
    return ids.sort((a, b) => rank(b) - rank(a) || a.localeCompare(b));
  }, [rows]);
  const d = design || designs[0] || "";
  const files = useMemo(
    () =>
      (rows ?? [])
        .filter((r) => r.design_id === d && productKind(r) !== "other")
        .sort((a, b) => KIND[productKind(a)].order - KIND[productKind(b)].order || a.name.localeCompare(b.name)),
    [rows, d],
  );

  // open the start page, else the thesis (or the first document), of the chosen design by default
  useEffect(() => {
    const first = files.find((f) => productKind(f) === "start") ?? files.find((f) => productKind(f) === "thesis") ?? files.find((f) => f.name.endsWith(".md")) ?? null;
    setOpen(first);
  }, [files]);

  useEffect(() => {
    setText(null);
    if (!open || !open.name.endsWith(".md")) return;
    let live = true;
    fetch(productUrl(open.path))
      .then((r) => (r.ok ? r.text() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((t) => live && setText(t))
      .catch((e) => live && setText(`Could not load ${open.name}: ${e}`));
    return () => {
      live = false;
    };
  }, [open]);

  if (rows === null) return <Spinner size={20} />;
  if (!rows.length)
    return (
      <Empty title="No final products yet" icon="box">
        {err ? `Could not load the product list (${err}). ` : ""}Generate them with <code>scripts/export_submission.py</code> and{" "}
        <code>scripts/draft_thesis.py</code>; they are saved under <code>exports/&lt;design&gt;/</code>.
      </Empty>
    );

  const docs = files.filter((f) => f.name.endsWith(".md"));
  const downloads = files.filter((f) => ["conops", "dsm", "video", "pdf"].includes(productKind(f)));
  const video = files.find((f) => productKind(f) === "video");
  const images = files.filter((f) => ["slide", "figure"].includes(productKind(f)));

  return (
    <div className="ffs-products ffs-pad" data-testid="final-products">
      <div className="ffs-products-head">
        <div>
          <h3 className="ffs-products-title">Final products</h3>
          <div className="ffs-muted ffs-small">
            The submission package built from the simulator: thesis and abstract drafts, CONOPS slides, the Decision Support Matrix
            and the questions judges are likely to ask.
          </div>
        </div>
        <span className="ffs-spacer" />
        <label className="ffs-small ffs-muted">
          Design{" "}
          <HTMLSelect value={d} onChange={(e) => setDesign(e.target.value)} data-testid="products-design">
            {designs.map((id) => (
              <option key={id} value={id}>
                {prettyDesign(id)}
              </option>
            ))}
          </HTMLSelect>
        </label>
      </div>
      {d === FINAL_DESIGN_ID ? (
        <Callout intent="success" icon="endorsed" compact className="ffs-products-note" data-testid="final-pick">
          <b>Our pick.</b> Drafts for the team, not submitted.
          <FinalDesignActions />
        </Callout>
      ) : (
        <Callout intent="warning" icon="history" compact className="ffs-products-note" data-testid="earlier-design">
          <b>Earlier design, kept for comparison.</b> This is not our pick, and its drafts are out of date.
        </Callout>
      )}

      <div className="ffs-products-cols">
        <div className="ffs-products-list">
          {docs.length > 0 && <div className="ffs-section-head">Documents</div>}
          {docs.map((f) => (
            <Button
              key={f.path}
              minimal
              alignText="left"
              fill
              icon={KIND[productKind(f)].icon}
              active={open?.path === f.path}
              text={KIND[productKind(f)].label}
              onClick={() => setOpen(f)}
              data-testid={`product-${productKind(f)}`}
            />
          ))}
          {downloads.length > 0 && <div className="ffs-section-head">Downloads</div>}
          {downloads.map((f) => (
            <AnchorButton
              key={f.path}
              minimal
              alignText="left"
              fill
              icon={KIND[productKind(f)].icon}
              rightIcon="download"
              href={productUrl(f.path)}
              download={f.name}
              text={
                <span>
                  {KIND[productKind(f)].label} <span className="ffs-muted ffs-small">{fmtBytes(f.bytes)}</span>
                </span>
              }
              data-testid={`product-${productKind(f)}`}
            />
          ))}
          {docs.length > 0 && open?.name.endsWith(".md") && (
            <AnchorButton minimal small icon="download" href={productUrl(open.path)} download={`${d}_${open.name}`} text={`Download ${open.name}`} />
          )}
        </div>

        <div className="ffs-products-main">
          {video && (
            <div className="ffs-products-video">
              <div className="ffs-section-head">Briefing video (AI-voiced draft)</div>
              <video src={productUrl(video.path)} controls preload="metadata" data-testid="product-video-player" />
            </div>
          )}
          {open && open.name.endsWith(".md") && (
            <div className="ffs-products-doc" data-testid="product-doc">
              <Tag minimal icon={KIND[productKind(open)].icon}>
                {KIND[productKind(open)].label} · {prettyDesign(d)}
              </Tag>
              {text === null ? <Spinner size={20} /> : <Markdown source={cleanDoc(text)} />}
            </div>
          )}
          {images.length > 0 && (
            <>
              <div className="ffs-section-head">Slides and figures</div>
              <div className="ffs-products-gallery">
                {images.map((f) => (
                  <a key={f.path} href={productUrl(f.path)} target="_blank" rel="noreferrer" className="ffs-products-thumb" title={f.name}>
                    <img src={productUrl(f.path)} alt={f.name} loading="lazy" />
                    <span className="ffs-small ffs-muted ffs-ellipsis">{f.name.replace(/^TeamName_/, "").replace(/\.png$/, "")}</span>
                  </a>
                ))}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
