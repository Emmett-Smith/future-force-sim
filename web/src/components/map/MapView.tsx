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
import { buildPlannedLayers } from "./plannedLayers";
import { plannedUnits } from "./plannedUnits";
import { MapToolbar, ViewLayerToggles } from "./MapToolbar";
import {
  bandOf,
  boxAround,
  buildCopLayers,
  buildProfileLayers,
  buildViewLayers,
  campXY,
  detectionsIndex,
  layersForBand,
  perceivedPicture,
  type BasemapFC,
} from "./viewLayers";
import { useViews } from "../../store/viewsStore";
import "./views.css";

/** Natural Earth (public domain) basemap, clipped and bundled in web/public/basemap (offline). */
const BASEMAP_URLS = { region: "/basemap/ne_region.geojson", theater: "/basemap/ne_theater.geojson" };
const EXTENT_SIZE_M = { operational: 300_000, theater: 1_500_000 };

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
          <ViewLayerToggles />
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
  const [basemap, setBasemap] = useState<{ region: BasemapFC | null; theater: BasemapFC | null }>({ region: null, theater: null });
  const zoom = useViews((s) => s.zoom);
  const viewLayers = useViews((s) => s.viewLayers);
  const extent = useViews((s) => s.extent);
  const extentNonce = useViews((s) => s.extentNonce);
  const copMode = useViews((s) => s.copMode);
  const profile = useViews((s) => s.profile);
  const events = useStore((s) => s.events);
  const catalogById = useStore((s) => s.catalogById);
  const builder = useStore((s) => s.builder);
  const band = bandOf(zoom);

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
      // theater extent (~1,500 km) and a bit more; tactical bounds remain the initial view
      maxBounds: [w - 22, Math.max(-80, s - 12), e + 22, Math.min(84, n + 12)],
      minZoom: 3,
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
        if (useViews.getState().profile.drawing) return; // profile line tool owns clicks
        if (layer?.id === "units" && object) selectEntity((object as EntityFrame).id);
      },
    });
    map.addControl(overlay as unknown as maplibregl.IControl);
    map.on("load", () => setMapReady(true));
    const onZoom = () => useViews.getState().setZoom(map.getZoom());
    map.on("zoomend", onZoom);
    map.on("load", onZoom);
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

  // --- Natural Earth basemap: MapLibre line/fill layers (zoom-dependent: 50m theater < z6.5 <= 10m region)
  useEffect(() => {
    let cancelled = false;
    Promise.all(
      (["region", "theater"] as const).map((k) =>
        fetch(BASEMAP_URLS[k])
          .then((r) => (r.ok ? (r.json() as Promise<BasemapFC>) : null))
          .catch(() => null),
      ),
    ).then(([region, theater]) => !cancelled && setBasemap({ region, theater }));
    return () => {
      cancelled = true;
    };
  }, []);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const before = map.getLayer("terrain") ? "terrain" : undefined;
    for (const k of ["region", "theater"] as const) {
      const fc = basemap[k];
      const src = `ne-${k}`;
      if (!fc || map.getSource(src)) continue;
      map.addSource(src, { type: "geojson", data: fc as unknown as GeoJSON.FeatureCollection });
      const zoomRange = k === "region" ? { minzoom: 6.5 } : { maxzoom: 6.5 };
      map.addLayer({ id: `${src}-lake`, type: "fill", source: src, filter: ["==", ["get", "layer"], "lake"], paint: { "fill-color": "#16222e" }, ...zoomRange }, before);
      map.addLayer({ id: `${src}-coast`, type: "line", source: src, filter: ["==", ["get", "layer"], "coast"], paint: { "line-color": "#5d7e99", "line-width": 1.1 }, ...zoomRange });
      map.addLayer({ id: `${src}-border`, type: "line", source: src, filter: ["==", ["get", "layer"], "border"], paint: { "line-color": "#8a7a9e", "line-width": 1, "line-dasharray": [3, 2] }, ...zoomRange });
    }
  }, [basemap, mapReady]);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    for (const k of ["region", "theater"]) {
      for (const l of ["lake", "coast", "border"]) {
        const id = `ne-${k}-${l}`;
        if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", viewLayers.basemap ? "visible" : "none");
      }
    }
  }, [viewLayers.basemap, mapReady, basemap]);

  // --- one-click extents (tactical = scenario bounds; operational ~300 km; theater ~1,500 km)
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !scenario || !proj || extentNonce === 0) return;
    if (extent === "tactical") {
      const [[w, s], [e, n]] = scenario.bounds_lonlat;
      map.fitBounds([w, s, e, n], { padding: 20, duration: 900 });
    } else {
      const [x, y] = campXY(scenario);
      const [lon, lat] = proj.toLonLat(x, y);
      const [[w, s], [e, n]] = boxAround(lon, lat, EXTENT_SIZE_M[extent]);
      map.fitBounds([w, s, e, n], { padding: 10, duration: 900 });
    }
  }, [extent, extentNonce, mapReady, scenario, proj]);

  // --- profile line tool: two clicks on the map set A and B (scenario metres)
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !proj) return;
    const onClick = (e: maplibregl.MapMouseEvent) => {
      const v = useViews.getState();
      if (!v.profile.drawing) return;
      const [x, y] = proj.toXY(e.lngLat.lng, e.lngLat.lat);
      v.profileClick([Math.round(x), Math.round(y)]);
    };
    map.on("click", onClick);
    return () => {
      map.off("click", onClick);
    };
  }, [mapReady, proj]);
  useEffect(() => {
    containerRef.current?.classList.toggle("ffv-drawing", profile.drawing > 0);
  }, [profile.drawing]);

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
  // zoom-dependent visibility of the base layers
  const bandLayers = useMemo(() => layersForBand(layers, band), [layers, band]);
  const staticLayers = useMemo(
    () =>
      scenario && proj ? buildStaticLayers({ scenario, proj, layers: bandLayers, objectiveControl, highlightRoutes }) : [],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [scenario, proj, bandLayers, JSON.stringify(objectiveControl), highlightRoutes],
  );
  const trailsAll = useMemo(() => (bandLayers.trails ? trailsAt(frames, frameIdx, TRAIL_FRAMES) : []), [frames, frameIdx, bandLayers.trails]);
  const truthEntities = useMemo(() => entitiesAt(frames, playhead), [frames, playhead]);
  const detIdx = useMemo(() => detectionsIndex(events), [events]);
  // Truth vs Blue COP vs Red COP: a COP shows own forces + the enemy entities that side tracks
  const cop = useMemo(
    () => (copMode === "truth" ? null : perceivedPicture(copMode, truthEntities, frame, detIdx)),
    [copMode, truthEntities, frame, detIdx],
  );
  const entities = cop ? cop.own : truthEntities;
  const trails = useMemo(() => {
    if (!cop) return trailsAll;
    const ids = new Set(cop.own.map((e) => e.id));
    return trailsAll.filter((t) => ids.has(t.id));
  }, [cop, trailsAll]);
  const selected = truthEntities.find((e) => e.id === selectedId) ?? null;
  const viewStatic = useMemo(
    () =>
      scenario && proj
        ? buildViewLayers({ scenario, proj, band, on: viewLayers, entities: truthEntities, catalogById, selectedId, basemap })
        : [],
    [scenario, proj, band, viewLayers, truthEntities, catalogById, selectedId, basemap],
  );

  // "Plan on Map": the builder's units at their planned positions until a replay is streamed
  const planned = useMemo(
    () => (scenario && builder && !frames.length && bandLayers.units ? plannedUnits(builder, scenario, catalogById) : []),
    [scenario, builder, frames.length, bandLayers.units, catalogById],
  );
  const plannedL = useMemo(() => (proj ? buildPlannedLayers(proj, planned, bandLayers.labels !== false) : []), [proj, planned, bandLayers.labels]);

  useEffect(() => {
    const overlay = overlayRef.current;
    if (!overlay || !proj) return;
    const recent = frameIdx >= 0 ? frames.slice(Math.max(0, frameIdx - ENGAGEMENT_FADE_FRAMES + 1), frameIdx + 1) : [];
    const dyn = buildDynamicLayers({ proj, layers: bandLayers, entities, frame, recentFrames: recent, trails, selectedId });
    const copL = cop ? buildCopLayers(proj, copMode, cop.tracks, band) : [];
    const prof = buildProfileLayers(proj, profile.a, profile.b, profile.hover);
    const geo = georefDraft ? buildGeorefPointLayers(georefDraft.points, proj, mapPick) : [];
    overlay.setProps({ layers: [...staticLayers, ...viewStatic, ...plannedL, ...dyn, ...copL, ...prof, ...geo] });
  }, [plannedL, staticLayers, viewStatic, entities, frame, frames, frameIdx, trails, selectedId, bandLayers, proj, mapReady, georefDraft, mapPick, cop, copMode, band, profile.a, profile.b, profile.hover]);

  const theatreEffects = (frame?.effects ?? []).filter((e) => e.x === null || e.x === undefined || !(e.radius_m ?? 0));
  const blueAlive = entities.filter((e) => e.side === "blue" && e.count > 0).length;
  const redAlive = entities.filter((e) => e.side === "red" && e.count > 0).length;

  if (backend === "offline" && !scenario) return <OfflineState />;
  if (!scenario) return scenarioStatus === "error" ? <OfflineState /> : <Loading label="Loading scenario…" />;

  return (
    <div className="ffs-map-wrap" data-testid="map">
      <div ref={containerRef} className="ffs-map" />
      <LayerControl />
      <MapToolbar hasFrames={frames.length > 0} />
      {copMode !== "truth" && (
        <div className="ffv-cop-legend" data-testid="cop-legend">
          <b>{copMode === "blue" ? "Blue" : "Red"} COP</b>{" "}
          {frames.length ? (
            <>
              · own forces {cop?.own.filter((e) => e.count > 0).length ?? 0} · enemy tracks {cop?.tracks.length ?? 0} · enemy not
              detected {cop?.hiddenEnemy ?? 0}. Rings = 2σ location uncertainty from track quality (notional mapping); yellow
              frame = identity unconfirmed (quality &lt; 0.4). Positions are truth for tracked entities — full fog of war
              (perceived positions, latency, false tracks) needs the engine work in P1 realism item 2.
            </>
          ) : (
            <>· load a replay to see which enemy entities this side has detected.</>
          )}
        </div>
      )}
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
      {mapPick === null && profile.drawing > 0 && (
        <div className="ffs-map-hint" data-testid="profile-hint">
          <Icon icon="timeline-area-chart" size={12} /> Click the {profile.drawing === 1 ? "start (A)" : "end (B)"} of the profile line
        </div>
      )}
      {mapPick === null && !profile.drawing && !frames.length && (
        <div className="ffs-map-hint" data-testid="map-plan-hint">
          <Icon icon="info-sign" size={12} />{" "}
          {planned.length ? (
            <>
              Showing your planned force: <b>{planned.length}</b> units from the Force Builder at their positions. Press <b>Run replay</b> below to watch a battle.
            </>
          ) : (
            <>Load a design in the Force Builder to see it here, or press Run replay below to watch a battle.</>
          )}
        </div>
      )}
      {selected && <UnitDrawer entity={selected} onClose={() => selectEntity(null)} />}
    </div>
  );
}
