import { Button, Card, Checkbox, Classes, HTMLTable, Icon, Tag } from "@blueprintjs/core";
import { MapboxOverlay } from "@deck.gl/mapbox";
import maplibregl, { type StyleSpecification } from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../../api/client";
import type { EntityFrame } from "../../api/types";
import { AUTONOMY_LABEL } from "../../api/types";
import { EFFECT_COLORS, EFFECT_LABELS, STATUS } from "../../lib/colors";
import { fmtDPlus } from "../../lib/format";
import { makeProjector } from "../../lib/geo";
import { entitiesAt, frameIndexAt, trailsAt } from "../../lib/replay";
import { sidcFor } from "../../lib/sidc";
import { symbolUrl } from "../../lib/symbols";
import { useStore } from "../../store";
import { findAdaptiveCoa } from "../../store/runSlice";
import { LAYER_KEYS, type LayerKey } from "../../store/types";
import { Loading, OfflineState } from "../common";
import { buildDynamicLayers, buildStaticLayers, tooltipFor } from "./layers";
import { buildGeorefPointLayers, useGeorefImages, useMapPick } from "./georefMap";

const LAYER_LABEL: Record<LayerKey, string> = {
  terrain: "Terrain",
  sectors: "Sectors",
  phaseLines: "Phase lines",
  objectives: "Objectives",
  routes: "Red avenues",
  roads: "Roads & bridges",
  positions: "Named positions",
  units: "Units (2525C)",
  trails: "Movement trails",
  engagements: "Engagements",
  sensors: "Sensor footprints",
  effects: "EW / effect zones",
  links: "Comms links",
  labels: "Labels",
};

const TRAIL_FRAMES = 15;
const ENGAGEMENT_FADE_FRAMES = 3;

function LayerControl() {
  const layers = useStore((s) => s.layers);
  const toggle = useStore((s) => s.toggleLayer);
  const [open, setOpen] = useState(true);
  return (
    <Card className="ffs-map-card ffs-layer-control" elevation={2}>
      <div className="ffs-map-card-head" onClick={() => setOpen(!open)}>
        <Icon icon="layers" size={12} /> <span>Layers</span>
        <Icon icon={open ? "chevron-up" : "chevron-down"} size={12} />
      </div>
      {open && (
        <div className="ffs-layer-list">
          {LAYER_KEYS.map((k) => (
            <Checkbox key={k} checked={layers[k]} label={LAYER_LABEL[k]} onChange={() => toggle(k)} className="ffs-cb" />
          ))}
          <div className="ffs-legend">
            {Object.entries(EFFECT_LABELS).map(([k, label]) => (
              <span key={k} className="ffs-legend-item">
                <i style={{ background: EFFECT_COLORS[k] }} /> {label}
              </span>
            ))}
            <span className="ffs-legend-item">
              <i style={{ background: STATUS.good }} /> link ≥0.7
            </span>
            <span className="ffs-legend-item">
              <i style={{ background: STATUS.warning }} /> link 0.35–0.7
            </span>
            <span className="ffs-legend-item">
              <i style={{ background: STATUS.critical }} /> link &lt;0.35
            </span>
          </div>
        </div>
      )}
    </Card>
  );
}

function UnitDrawer({ entity, onClose }: { entity: EntityFrame; onClose: () => void }) {
  const platform = useStore((s) => s.catalogById[entity.platform]);
  const sym = sidcFor(entity);
  const frac = entity.initial ? entity.count / entity.initial : 0;
  return (
    <Card className="ffs-map-card ffs-unit-drawer" elevation={3} data-testid="unit-drawer">
      <div className="ffs-drawer-head">
        <img src={symbolUrl(entity)} alt="" height={30} />
        <div>
          <div className="ffs-drawer-title">{entity.name}</div>
          <div className={Classes.TEXT_MUTED}>{sym.label}</div>
        </div>
        <Button minimal small icon="cross" onClick={onClose} />
      </div>
      <HTMLTable compact className="ffs-kv">
        <tbody>
          <tr>
            <td>Platform</td>
            <td>{platform?.name ?? entity.platform}</td>
          </tr>
          <tr>
            <td>Side</td>
            <td>
              <Tag minimal intent={entity.side === "blue" ? "primary" : "danger"}>{entity.side}</Tag>
            </td>
          </tr>
          <tr>
            <td>Strength</td>
            <td className="num">
              {entity.count}/{entity.initial} ({Math.round(frac * 100)}%)
            </td>
          </tr>
          <tr>
            <td>Status</td>
            <td>{entity.status}</td>
          </tr>
          <tr>
            <td>Autonomy</td>
            <td>{entity.autonomy ? AUTONOMY_LABEL[entity.autonomy as keyof typeof AUTONOMY_LABEL] ?? entity.autonomy : "—"}</td>
          </tr>
          <tr>
            <td>Connected</td>
            <td>{entity.connected ? <Tag minimal intent="success">yes</Tag> : <Tag minimal intent="warning">lost link</Tag>}</td>
          </tr>
          <tr>
            <td>Crewed</td>
            <td>{entity.crewed ? "crewed" : "uncrewed"}</td>
          </tr>
          <tr>
            <td>Position</td>
            <td className="num">
              {(entity.x / 1000).toFixed(1)} E, {(entity.y / 1000).toFixed(1)} N km
            </td>
          </tr>
          <tr>
            <td>Unit / id</td>
            <td className="num">{entity.unit_id} / {entity.id}</td>
          </tr>
          {platform && (
            <tr>
              <td>Unit cost</td>
              <td className="num">${(platform.unit_cost_usd / 1e6).toFixed(2)}M</td>
            </tr>
          )}
        </tbody>
      </HTMLTable>
    </Card>
  );
}

export default function MapView() {
  const backend = useStore((s) => s.backend);
  const scenario = useStore((s) => s.scenario);
  const scenarioStatus = useStore((s) => s.scenarioStatus);
  const layers = useStore((s) => s.layers);
  const frames = useStore((s) => s.frames);
  const playhead = useStore((s) => s.playhead);
  const selectedId = useStore((s) => s.selectedEntityId);
  const selectEntity = useStore((s) => s.selectEntity);
  const coas = useStore((s) => s.coas);
  const runSettings = useStore((s) => s.runSettings);
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const overlayRef = useRef<MapboxOverlay | null>(null);
  const [mapReady, setMapReady] = useState(false);

  const proj = useMemo(() => (scenario ? makeProjector(scenario) : null), [scenario]);

  // --- create the MapLibre map once a scenario is available
  useEffect(() => {
    if (!scenario || !containerRef.current || mapRef.current) return;
    const style: StyleSpecification = {
      version: 8,
      sources: {
        terrain: {
          type: "image",
          url: api.terrainUrl(scenario),
          coordinates: scenario.terrain_image_corners.map((c) => [c[0], c[1]]) as [
            [number, number],
            [number, number],
            [number, number],
            [number, number],
          ],
        },
      },
      layers: [
        { id: "bg", type: "background", paint: { "background-color": "#0e1318" } },
        { id: "terrain", type: "raster", source: "terrain", paint: { "raster-opacity": 0.9, "raster-fade-duration": 0 } },
      ],
    };
    const [[w, s], [e, n]] = scenario.bounds_lonlat;
    const map = new maplibregl.Map({
      container: containerRef.current,
      style,
      bounds: [w, s, e, n],
      fitBoundsOptions: { padding: 20 },
      attributionControl: false,
      dragRotate: false,
      pitchWithRotate: false,
      maxBounds: [w - (e - w), s - (n - s), e + (e - w), n + (n - s)],
    });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
    map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");
    // Overlaid (non-interleaved) deck.gl canvas: robust across GPUs; we draw no 3D content.
    const overlay = new MapboxOverlay({
      interleaved: false,
      layers: [],
      getTooltip: ({ object, layer }) => {
        if (!object || !layer) return null;
        const html = tooltipFor(layer.id, object as Record<string, unknown>);
        return html ? { html, className: "ffs-deck-tooltip" } : null;
      },
      onClick: ({ object, layer }) => {
        if (useStore.getState().mapPick !== null) return; // georeference point picking owns clicks
        if (layer?.id === "units" && object) selectEntity((object as EntityFrame).id);
      },
    });
    map.addControl(overlay as unknown as maplibregl.IControl);
    map.on("load", () => setMapReady(true));
    mapRef.current = map;
    overlayRef.current = overlay;
    const ro = new ResizeObserver(() => map.resize());
    ro.observe(containerRef.current);
    return () => {
      ro.disconnect();
      map.remove();
      mapRef.current = null;
      overlayRef.current = null;
      setMapReady(false);
    };
  }, [scenario, selectEntity]);

  // terrain visibility
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    map.setLayoutProperty("terrain", "visibility", layers.terrain ? "visible" : "none");
  }, [layers.terrain, mapReady]);

  const georefDraft = useStore((s) => s.georefDraft);
  const mapPick = useMapPick(mapRef, mapReady, proj);
  useGeorefImages(mapRef, mapReady, proj);

  const frameIdx = frameIndexAt(frames, playhead);
  const frame = frameIdx >= 0 ? frames[frameIdx] : null;

  const highlightRoutes = useMemo(() => {
    const id =
      runSettings.coaMode === "standard"
        ? scenario?.standard_coa
        : runSettings.coaMode === "adaptive"
          ? findAdaptiveCoa(coas)?.id
          : runSettings.coaId;
    const coa = coas.find((c) => c.id === id);
    return new Set(coa ? Object.keys(coa.force_split).concat(coa.main_axis) : []);
  }, [coas, runSettings, scenario]);

  const objectiveControl = frame?.objectives ?? {};
  const staticLayers = useMemo(
    () =>
      scenario && proj ? buildStaticLayers({ scenario, proj, layers, objectiveControl, highlightRoutes }) : [],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [scenario, proj, layers, JSON.stringify(objectiveControl), highlightRoutes],
  );
  const trails = useMemo(() => (layers.trails ? trailsAt(frames, frameIdx, TRAIL_FRAMES) : []), [frames, frameIdx, layers.trails]);
  const entities = useMemo(() => entitiesAt(frames, playhead), [frames, playhead]);
  const selected = entities.find((e) => e.id === selectedId) ?? null;

  useEffect(() => {
    const overlay = overlayRef.current;
    if (!overlay || !proj) return;
    const recent = frameIdx >= 0 ? frames.slice(Math.max(0, frameIdx - ENGAGEMENT_FADE_FRAMES + 1), frameIdx + 1) : [];
    const dyn = buildDynamicLayers({ proj, layers, entities, frame, recentFrames: recent, trails, selectedId });
    const geo = georefDraft ? buildGeorefPointLayers(georefDraft.points, proj, mapPick) : [];
    overlay.setProps({ layers: [...staticLayers, ...dyn, ...geo] });
  }, [staticLayers, entities, frame, frames, frameIdx, trails, selectedId, layers, proj, mapReady, georefDraft, mapPick]);

  const theatreEffects = (frame?.effects ?? []).filter((e) => e.x === null || e.x === undefined || !(e.radius_m ?? 0));
  const blueAlive = entities.filter((e) => e.side === "blue" && e.count > 0).length;
  const redAlive = entities.filter((e) => e.side === "red" && e.count > 0).length;

  if (backend === "offline" && !scenario) return <OfflineState />;
  if (!scenario) return scenarioStatus === "error" ? <OfflineState /> : <Loading label="Loading scenario…" />;

  return (
    <div className="ffs-map-wrap" data-testid="map">
      <div ref={containerRef} className="ffs-map" />
      <LayerControl />
      {frame && (
        <div className="ffs-map-hud num">
          <span>{fmtDPlus(frame.t)}</span>
          <span style={{ color: "#4c90f0" }}>BLUE {blueAlive}</span>
          <span style={{ color: "#e76a6e" }}>RED {redAlive}</span>
          {theatreEffects.map((e) => (
            <Tag key={e.id} minimal className="ffs-theatre-tag" style={{ borderLeft: `3px solid ${EFFECT_COLORS[e.kind] ?? "#888"}` }}>
              {EFFECT_LABELS[e.kind] ?? e.kind} {Math.round((e.intensity ?? 0) * 100)}% (theatre)
            </Tag>
          ))}
        </div>
      )}
      {mapPick !== null && (
        <div className="ffs-map-hint ffs-map-pick-hint" data-testid="georef-pick-hint">
          <Icon icon="locate" size={12} /> Click the map to place control point {mapPick + 1} (Esc to cancel)
        </div>
      )}
      {mapPick === null && !frames.length && (
        <div className="ffs-map-hint">
          <Icon icon="info-sign" size={12} /> Run a replay (Red COA &amp; Run tab) to stream units onto the map.
        </div>
      )}
      {selected && <UnitDrawer entity={selected} onClose={() => selectEntity(null)} />}
    </div>
  );
}
