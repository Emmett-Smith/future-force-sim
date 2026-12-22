/**
 * Georeference tool: upload a scenario map image, pair >= 3 image points with sim-map points (click the
 * map or type local metres), preview the warped overlay live, then save it via /api/georef/overlays.
 */
import {
  Button,
  ButtonGroup,
  Callout,
  Checkbox,
  Classes,
  Dialog,
  DialogBody,
  FormGroup,
  HTMLTable,
  InputGroup,
  Popover,
  Radio,
  RadioGroup,
  Slider,
  Switch,
  Tag,
  Tooltip,
} from "@blueprintjs/core";
import { useMemo, useRef, useState, type MouseEvent } from "react";
import type { GeorefOverlay } from "../api/types";
import { fitTransform, fitWarnings, minPoints, type GeorefFit, type GeorefMethod } from "../lib/georef";
import { useStore } from "../store";
import { completePoints } from "../store/georefSlice";
import type { DraftPoint, GeorefDraft } from "../store/types";
import { Empty, NeedsBackend, Section } from "./common";
import { PackageMapPicker } from "./map/BasemapControl";
import { ViewerLock } from "./shell/ViewerMode";

const MAX_TEXTURE_PX = 8192;
const ZOOMS = [0.5, 1, 2, 4];

function fmtM(v: number): string {
  return v >= 1000 ? `${(v / 1000).toFixed(2)} km` : `${v.toFixed(1)} m`;
}

function OverlayRow({ o }: { o: GeorefOverlay }) {
  const view = useStore((s) => s.overlayViews[o.id]) ?? { visible: true, opacity: o.opacity ?? 0.6 };
  const setView = useStore((s) => s.setOverlayView);
  const del = useStore((s) => s.deleteOverlay);
  return (
    <div className="ffs-georef-row" data-testid={`georef-overlay-${o.id}`}>
      <div className="ffs-row">
        <Switch
          checked={view.visible}
          onChange={() => setView(o.id, { visible: !view.visible })}
          className="ffs-cb"
          style={{ marginBottom: 0 }}
          aria-label={`show ${o.name}`}
        />
        <b className="ffs-grow" title={o.filename ?? o.name}>
          {o.name}
        </b>
        <Popover
          placement="left"
          content={
            <div className="ffs-pad">
              <div style={{ marginBottom: 6 }}>Delete overlay “{o.name}” and its image?</div>
              <Button small intent="danger" text="Delete" className={Classes.POPOVER_DISMISS} onClick={() => void del(o.id)} />
            </div>
          }
        >
          <Button small minimal icon="trash" aria-label={`delete ${o.name}`} />
        </Popover>
      </div>
      <div className="ffs-row" style={{ marginTop: 2 }}>
        <Tag minimal>{o.method}</Tag>
        <Tag minimal className="num">{o.control_points.length} pts</Tag>
        <Tooltip content="Root-mean-square distance between each map point and where the fit puts its image point" compact>
          <Tag minimal className="num" intent={o.warnings.some((w) => w.startsWith("RMS")) ? "warning" : "none"}>
            RMS {fmtM(o.rms_m)}
          </Tag>
        </Tooltip>
      </div>
      <div className="ffs-row" style={{ marginTop: 2, flexWrap: "nowrap" }}>
        <span className="ffs-muted ffs-small">opacity</span>
        <div className="ffs-grow" style={{ padding: "0 6px" }}>
          <Slider
            min={0}
            max={1}
            stepSize={0.05}
            labelRenderer={false}
            value={view.opacity}
            onChange={(v) => setView(o.id, { opacity: v })}
          />
        </div>
      </div>
    </div>
  );
}

function ImagePointPicker({
  draft,
  active,
  onPick,
  onClose,
}: {
  draft: GeorefDraft;
  active: number | null;
  onPick: (px: number, py: number) => void;
  onClose: () => void;
}) {
  const [zoom, setZoom] = useState<number | "fit">("fit");
  const imgRef = useRef<HTMLImageElement>(null);
  const click = (e: MouseEvent<HTMLImageElement>) => {
    const r = imgRef.current?.getBoundingClientRect();
    if (!r || active === null) return;
    const px = ((e.clientX - r.left) / r.width) * draft.width;
    const py = ((e.clientY - r.top) / r.height) * draft.height;
    onPick(Math.round(px * 10) / 10, Math.round(py * 10) / 10);
  };
  return (
    <Dialog
      isOpen={active !== null}
      onClose={onClose}
      title={`Image point ${active !== null ? active + 1 : ""}: click the feature on the image`}
      className="bp5-dark ffs-georef-dialog"
      canOutsideClickClose={false}
    >
      <DialogBody className="ffs-georef-dialog-body">
        <div className="ffs-row" style={{ marginBottom: 6 }}>
          <ButtonGroup>
            <Button small text="Fit" active={zoom === "fit"} onClick={() => setZoom("fit")} />
            {ZOOMS.map((z) => (
              <Button key={z} small text={`${z * 100}%`} active={zoom === z} onClick={() => setZoom(z)} />
            ))}
          </ButtonGroup>
          <span className="ffs-muted ffs-small">
            {draft.width} × {draft.height} px. Pick sharp features (road junctions, grid intersections, coastline points) spread
            across the whole image.
          </span>
        </div>
        <div className="ffs-georef-imgwrap">
          <div className="ffs-georef-imgbox" style={zoom === "fit" ? { maxWidth: "100%" } : { width: draft.width * zoom }}>
            <img
              ref={imgRef}
              src={draft.imageUrl}
              alt="map to georeference"
              onClick={click}
              draggable={false}
              data-testid="georef-image"
              style={zoom === "fit" ? { maxWidth: "100%", maxHeight: "70vh" } : { width: "100%" }}
            />
            {draft.points.map((p, i) =>
              Number.isFinite(p.px) && Number.isFinite(p.py) ? (
                <span
                  key={i}
                  className={`ffs-georef-mark ${i === active ? "active" : ""}`}
                  style={{ left: `${((p.px as number) / draft.width) * 100}%`, top: `${((p.py as number) / draft.height) * 100}%` }}
                >
                  {i + 1}
                </span>
              ) : null,
            )}
          </div>
        </div>
      </DialogBody>
    </Dialog>
  );
}

function NumCell({ value, onChange, label }: { value: number | undefined; onChange: (v: number | undefined) => void; label: string }) {
  const [text, setText] = useState<string | null>(null);
  return (
    <input
      className={`${Classes.INPUT} ${Classes.SMALL} num ffs-georef-num`}
      type="text"
      inputMode="decimal"
      aria-label={label}
      placeholder="—"
      value={text ?? (value === undefined ? "" : String(value))}
      onChange={(e) => {
        setText(e.target.value);
        const t = e.target.value.trim().replace(/,/g, "");
        if (t === "") onChange(undefined);
        else if (Number.isFinite(Number(t))) onChange(Number(t));
      }}
      onBlur={() => setText(null)}
    />
  );
}

function FitSummary({ draft, fit, error }: { draft: GeorefDraft; fit: GeorefFit | null; error: string | null }) {
  const n = completePoints(draft.points).length;
  const need = minPoints(draft.method);
  if (n < need)
    return (
      <Callout icon="info-sign" className="ffs-georef-callout">
        {n} of at least {need} control points complete. Each point needs an image position and a map position.
      </Callout>
    );
  if (error || !fit)
    return (
      <Callout intent="danger" icon="error" className="ffs-georef-callout" data-testid="georef-error">
        {error}
      </Callout>
    );
  const warns = fitWarnings(fit, draft.width, draft.height);
  const detail =
    fit.method === "affine"
      ? (() => {
          const [a, b, , d, e] = fit.coeffs;
          const scale = Math.sqrt(Math.abs(a * e - b * d));
          const rot = (Math.atan2(d, a) * 180) / Math.PI;
          return ` · scale ${scale.toFixed(2)} m/px · rotation ${rot.toFixed(1)}°`;
        })()
      : "";
  return (
    <Callout intent={warns.length ? "warning" : "success"} icon={warns.length ? "warning-sign" : "tick"} className="ffs-georef-callout" data-testid="georef-fit">
      <div className="num">
        RMS {fmtM(fit.rms_m)} · max {fmtM(fit.max_residual_m)}
        {detail}
      </div>
      {warns.map((w) => (
        <div key={w}>{w}</div>
      ))}
    </Callout>
  );
}

function DraftEditor({ draft }: { draft: GeorefDraft }) {
  const patch = useStore((s) => s.patchDraft);
  const setPoint = useStore((s) => s.setDraftPoint);
  const addPoint = useStore((s) => s.addDraftPoint);
  const removePoint = useStore((s) => s.removeDraftPoint);
  const clear = useStore((s) => s.clearDraft);
  const save = useStore((s) => s.saveDraft);
  const mapPick = useStore((s) => s.mapPick);
  const setMapPick = useStore((s) => s.setMapPick);
  const [imgPick, setImgPick] = useState<number | null>(null);
  const [armMapAfter, setArmMapAfter] = useState(false);

  const { fit, error } = useMemo(() => {
    const cps = completePoints(draft.points);
    if (cps.length < minPoints(draft.method)) return { fit: null, error: null };
    try {
      return { fit: fitTransform(cps, draft.method), error: null };
    } catch (e) {
      return { fit: null, error: e instanceof Error ? e.message : String(e) };
    }
  }, [draft.points, draft.method]);
  // residual per row (only rows that are complete, in order)
  const resid = useMemo(() => {
    const out: (number | null)[] = [];
    let k = 0;
    draft.points.forEach((p) => {
      const ok = [p.px, p.py, p.x, p.y].every((v) => typeof v === "number" && Number.isFinite(v));
      out.push(ok && fit ? fit.residuals_m[k] : null);
      if (ok) k++;
    });
    return out;
  }, [draft.points, fit]);

  const startAdd = () => {
    const i = addPoint();
    setArmMapAfter(true);
    setImgPick(i);
  };
  const onImgPick = (px: number, py: number) => {
    if (imgPick === null) return;
    const p: DraftPoint = draft.points[imgPick] ?? {};
    setPoint(imgPick, { px, py });
    if (armMapAfter && !Number.isFinite(p.x)) setMapPick(imgPick);
    setImgPick(null);
    setArmMapAfter(false);
  };
  const tooBig = draft.width > MAX_TEXTURE_PX || draft.height > MAX_TEXTURE_PX;

  return (
    <>
      <FormGroup label="Overlay name" className="ffs-fg">
        <InputGroup small value={draft.name} onChange={(e) => patch({ name: e.target.value })} data-testid="georef-name" />
      </FormGroup>
      <div className="ffs-muted ffs-small" style={{ marginBottom: 4 }}>
        {draft.filename} · {draft.width} × {draft.height} px
      </div>
      {tooBig && (
        <Callout intent="warning" icon="warning-sign" className="ffs-georef-callout">
          Image is larger than {MAX_TEXTURE_PX} px on a side; some GPUs cannot display it. Downscale it before uploading if the overlay
          stays blank.
        </Callout>
      )}
      <RadioGroup
        inline
        selectedValue={draft.method}
        onChange={(e) => patch({ method: e.currentTarget.value as GeorefMethod })}
        className="ffs-small"
      >
        <Radio value="affine" label="Affine (3+ pts)" />
        <Radio value="projective" label="Projective (4+ pts)" />
      </RadioGroup>
      {draft.method === "projective" && (
        <div className="ffs-muted ffs-small" style={{ marginBottom: 4 }}>
          Projective corrects an oblique/photographed map. The map draws it from its 4 corners, so interior accuracy is approximate; prefer
          affine for flat scans and PDF renders.
        </div>
      )}

      <div className="ffs-row" style={{ margin: "4px 0" }}>
        <Button small intent="primary" icon="add" text="Add control point" onClick={startAdd} data-testid="georef-add-point" />
        <span className="ffs-muted ffs-small">Click on the image, then the same place on the map (or type metres).</span>
      </div>

      {draft.points.length > 0 && (
        <div className="ffs-table-wrap">
          <HTMLTable compact className="ffs-table ffs-georef-table" data-testid="georef-points">
            <thead>
              <tr>
                <th>#</th>
                <th>Image px</th>
                <th>Map x (m E)</th>
                <th>Map y (m N)</th>
                <th>Resid</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {draft.points.map((p, i) => (
                <tr key={i} className={mapPick === i ? "ffs-row-sel" : undefined}>
                  <td className="num">{i + 1}</td>
                  <td>
                    <Button
                      small
                      minimal
                      className="num"
                      icon="media"
                      text={Number.isFinite(p.px) ? `${Math.round(p.px as number)}, ${Math.round(p.py as number)}` : "pick"}
                      onClick={() => setImgPick(i)}
                      title="Pick this point on the image"
                    />
                  </td>
                  <td>
                    <NumCell label={`point ${i + 1} x`} value={p.x} onChange={(v) => setPoint(i, { x: v })} />
                  </td>
                  <td>
                    <NumCell label={`point ${i + 1} y`} value={p.y} onChange={(v) => setPoint(i, { y: v })} />
                  </td>
                  <td className="num">{resid[i] === null ? "—" : fmtM(resid[i] as number)}</td>
                  <td style={{ whiteSpace: "nowrap" }}>
                    <Tooltip content="Click this point on the sim map" compact>
                      <Button
                        small
                        minimal
                        icon="locate"
                        active={mapPick === i}
                        intent={mapPick === i ? "warning" : "none"}
                        onClick={() => setMapPick(mapPick === i ? null : i)}
                        aria-label={`pick point ${i + 1} on map`}
                      />
                    </Tooltip>
                    <Button small minimal icon="cross" onClick={() => removePoint(i)} aria-label={`remove point ${i + 1}`} />
                  </td>
                </tr>
              ))}
            </tbody>
          </HTMLTable>
        </div>
      )}

      <FitSummary draft={draft} fit={fit} error={error} />

      <div className="ffs-row" style={{ margin: "6px 0" }}>
        <Checkbox checked={draft.preview} label="Preview on map" onChange={() => patch({ preview: !draft.preview })} className="ffs-cb" />
        <span className="ffs-spacer" />
        <span className="ffs-muted ffs-small">opacity</span>
        <div style={{ width: 100 }}>
          <Slider min={0} max={1} stepSize={0.05} labelRenderer={false} value={draft.opacity} onChange={(v) => patch({ opacity: v })} />
        </div>
      </div>
      <div className="ffs-row">
        <Button
          intent="success"
          icon="floppy-disk"
          text="Save overlay"
          disabled={!fit || draft.saving}
          loading={draft.saving}
          onClick={() => void save()}
          data-testid="georef-save"
        />
        <Button minimal icon="trash" text="Discard" onClick={clear} />
      </div>

      <ImagePointPicker
        draft={draft}
        active={imgPick}
        onPick={onImgPick}
        onClose={() => {
          if (armMapAfter && imgPick !== null) {
            const p = draft.points[imgPick];
            if (p && !Number.isFinite(p.px) && !Number.isFinite(p.x)) removePoint(imgPick);
          }
          setImgPick(null);
          setArmMapAfter(false);
        }}
      />
    </>
  );
}

export default function GeorefPanel() {
  const overlays = useStore((s) => s.overlays);
  const status = useStore((s) => s.overlaysStatus);
  const load = useStore((s) => s.loadOverlays);
  const draft = useStore((s) => s.georefDraft);
  const startDraft = useStore((s) => s.startDraft);
  const scenario = useStore((s) => s.scenario);
  const fileRef = useRef<HTMLInputElement>(null);

  return (
    <NeedsBackend>
      <div className="ffs-scroll ffs-pad" data-testid="georef-panel">
        <Section title="Official package maps (pre-georeferenced)">
          <PackageMapPicker />
        </Section>
        <Section
          title="Map overlays"
          right={<Button small minimal icon="refresh" loading={status === "loading"} onClick={() => void load()} aria-label="refresh overlays" />}
        >
          {status === "error" && (
            <Callout intent="danger" icon="error" className="ffs-georef-callout">
              Could not load overlays. <Button small minimal text="Retry" onClick={() => void load()} />
            </Callout>
          )}
          {overlays.length === 0 && status !== "error" ? (
            <Empty icon="map" title="No overlays yet">
              Upload a scenario map image below to warp it onto the sim map.
            </Empty>
          ) : (
            overlays.map((o) => <OverlayRow key={o.id} o={o} />)
          )}
        </Section>

        <Section title={draft ? "New overlay" : "Georeference a map image"}>
          <input
            ref={fileRef}
            type="file"
            accept="image/png,image/jpeg"
            style={{ display: "none" }}
            data-testid="georef-file"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) void startDraft(f);
              e.target.value = "";
            }}
          />
          {!draft ? (
            <>
              <ViewerLock>
                <Button icon="upload" intent="primary" text="Upload map image (PNG/JPG)" onClick={() => fileRef.current?.click()} data-testid="georef-upload" />
              </ViewerLock>
              <ol className="ffs-muted ffs-small ffs-georef-help">
                <li>Upload a map image (e.g. a page render from the scenario package).</li>
                <li>Add 3+ control points: click a feature on the image, then the same feature on the sim map, or type its local metres
                  (x east, y north from the SW corner{scenario ? `; area ${(scenario.extent.width_m / 1000).toFixed(0)} × ${(scenario.extent.height_m / 1000).toFixed(0)} km` : ""}).</li>
                <li>Check the RMS residual and the live preview, then save. Use 4+ points so errors show up.</li>
              </ol>
            </>
          ) : (
            <DraftEditor draft={draft} />
          )}
        </Section>
      </div>
    </NeedsBackend>
  );
}
