/**
 * 3D globe (CesiumJS, Apache-2.0) as a dockable panel. No Cesium ion token: imagery is the Natural
 * Earth II tile set bundled with Cesium (offline) with optional OpenStreetMap tiles (online, no key),
 * the AO is draped with the scenario terrain image, and terrain is the WGS-84 ellipsoid.
 *
 * Shows: NOTIONAL satellites propagated with SGP4 (satellite.js) from data/space/constellations.yaml,
 * ISR ground tracks and sensor footprints sweeping the AO, air tracks at their replay altitude (with
 * drop lines), ground units, EW / jamming volumes as translucent domes, GNSS-denial regions shaded,
 * SATCOM links from Blue C2 nodes to satellites in view coloured by availability. The clock is the
 * shared one (replay playhead, or a preview clock when no replay is loaded).
 */
import "./cesiumBase";
import "cesium/Build/Cesium/Widgets/widgets.css";
import "../map/views.css";
import { Button, ButtonGroup, HTMLSelect, Tag, Tooltip } from "@blueprintjs/core";
import * as Cesium from "cesium";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../../api/client";
import type { EntityFrame } from "../../api/types";
import { AFFIL, EFFECT_COLORS } from "../../lib/colors";
import { fmtDPlus } from "../../lib/format";
import { makeProjector } from "../../lib/geo";
import { entitiesAt, frameIndexAt } from "../../lib/replay";
import { symbolUrl } from "../../lib/symbols";
import { useStore } from "../../store";
import { useSimTime, useViews } from "../../store/viewsStore";
import { Empty, Loading, OfflineState } from "../common";
import { circleLonLat } from "../map/viewLayers";
import { AccessStrip } from "./AccessStrip";
import { footprintRadiusKm, groundTrack, hasAccess, lookFrom, periodS, satState, type Sat } from "./orbits";
import { aoCenter, satsOf, zoneIntensityAt } from "./spaceData";

type Cam = "ao" | "theater" | "orbit";
type Imagery = "ne2" | "osm";

const col = (hex: string, a = 1) => Cesium.Color.fromCssColorString(hex).withAlpha(a);

interface Scene3D {
  viewer: Cesium.Viewer;
  sats: Cesium.PointPrimitiveCollection;
  satLabels: Cesium.LabelCollection;
  lines: Cesium.PolylineCollection; // ground tracks + footprints (rebuilt on t change)
  links: Cesium.PolylineCollection;
  units: Cesium.BillboardCollection;
  drops: Cesium.PolylineCollection;
  zones: Cesium.CustomDataSource;
  osm: Cesium.ImageryLayer | null;
}

export default function GlobeView() {
  const backend = useStore((s) => s.backend);
  const scenario = useStore((s) => s.scenario);
  const frames = useStore((s) => s.frames);
  const playing = useStore((s) => s.playing);
  const setPlaying = useStore((s) => s.setPlaying);
  const cons = useViews((s) => s.constellations);
  const constStatus = useViews((s) => s.constStatus);
  const constError = useViews((s) => s.constError);
  const loadConstellations = useViews((s) => s.loadConstellations);
  const previewPlaying = useViews((s) => s.previewPlaying);
  const setPreviewPlaying = useViews((s) => s.setPreviewPlaying);
  const previewSpeed = useViews((s) => s.previewSpeed);
  const setPreviewSpeed = useViews((s) => s.setPreviewSpeed);
  const { t, source } = useSimTime();
  const elRef = useRef<HTMLDivElement>(null);
  const sceneRef = useRef<Scene3D | null>(null);
  const [ready, setReady] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [cam, setCam] = useState<Cam>("theater");
  const [imagery, setImagery] = useState<Imagery>("ne2");
  const [altX, setAltX] = useState(5);
  const [showSatcom, setShowSatcom] = useState(true);
  const [showGnss, setShowGnss] = useState(false);
  const [sun, setSun] = useState(false);

  useEffect(() => {
    if (backend === "online" && constStatus === "idle") void loadConstellations();
  }, [backend, constStatus, loadConstellations]);

  const proj = useMemo(() => (scenario ? makeProjector(scenario) : null), [scenario]);
  const sats = useMemo(() => (cons ? satsOf(cons) : []), [cons]);
  const ao = scenario ? aoCenter(scenario) : null;

  // ---- create the viewer once
  useEffect(() => {
    if (!scenario || !elRef.current || sceneRef.current) return;
    let viewer: Cesium.Viewer;
    try {
      Cesium.Ion.defaultAccessToken = "";
      viewer = new Cesium.Viewer(elRef.current, {
        baseLayer: Cesium.ImageryLayer.fromProviderAsync(
          Cesium.TileMapServiceImageryProvider.fromUrl(Cesium.buildModuleUrl("Assets/Textures/NaturalEarthII")),
          {},
        ),
        terrainProvider: new Cesium.EllipsoidTerrainProvider(),
        animation: false,
        timeline: false,
        baseLayerPicker: false,
        geocoder: false,
        homeButton: false,
        sceneModePicker: false,
        navigationHelpButton: false,
        fullscreenButton: false,
        infoBox: false,
        selectionIndicator: false,
        requestRenderMode: true,
        maximumRenderTimeChange: Infinity,
      });
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      return;
    }
    viewer.scene.globe.enableLighting = false;
    viewer.scene.globe.baseColor = Cesium.Color.fromCssColorString("#0b1620");
    viewer.clock.shouldAnimate = false;
    (viewer.cesiumWidget.creditContainer as HTMLElement).style.display = "none";
    const [[w, s], [e, n]] = scenario.bounds_lonlat;
    // AO drape: the scenario terrain image
    Cesium.SingleTileImageryProvider.fromUrl(api.terrainUrl(scenario), { rectangle: Cesium.Rectangle.fromDegrees(w, s, e, n) })
      .then((p) => {
        if (viewer.isDestroyed()) return;
        const l = viewer.imageryLayers.addImageryProvider(p);
        l.alpha = 0.85;
        viewer.scene.requestRender();
      })
      .catch(() => undefined);
    const p = viewer.scene.primitives;
    const sc: Scene3D = {
      viewer,
      sats: p.add(new Cesium.PointPrimitiveCollection()),
      satLabels: p.add(new Cesium.LabelCollection()),
      lines: p.add(new Cesium.PolylineCollection()),
      links: p.add(new Cesium.PolylineCollection()),
      units: p.add(new Cesium.BillboardCollection({ scene: viewer.scene })),
      drops: p.add(new Cesium.PolylineCollection()),
      zones: new Cesium.CustomDataSource("zones"),
      osm: null,
    };
    void viewer.dataSources.add(sc.zones);
    // AO outline
    viewer.entities.add({
      rectangle: {
        coordinates: Cesium.Rectangle.fromDegrees(w, s, e, n),
        fill: false,
        outline: true,
        outlineColor: Cesium.Color.fromCssColorString("#fad25a"),
        height: 0,
      },
    });
    sceneRef.current = sc;
    setReady(true);
    const ro = new ResizeObserver(() => viewer.scene.requestRender());
    ro.observe(elRef.current);
    return () => {
      ro.disconnect();
      sceneRef.current = null;
      setReady(false);
      if (!viewer.isDestroyed()) viewer.destroy();
    };
  }, [scenario]);

  useEffect(() => {
    const sc = sceneRef.current;
    if (!sc || !ready) return;
    sc.viewer.scene.globe.enableLighting = sun;
    sc.viewer.scene.requestRender();
  }, [sun, ready]);

  // ---- camera presets
  useEffect(() => {
    const sc = sceneRef.current;
    if (!sc || !ready || !ao) return;
    const [lon, lat] = ao;
    const v = sc.viewer;
    if (cam === "ao")
      v.camera.flyTo({
        destination: Cesium.Cartesian3.fromDegrees(lon, lat - 0.95, 55_000),
        orientation: { heading: 0, pitch: Cesium.Math.toRadians(-32), roll: 0 },
        duration: 1.2,
      });
    else if (cam === "theater")
      v.camera.flyTo({ destination: Cesium.Cartesian3.fromDegrees(lon, lat - 9, 2_600_000), orientation: { heading: 0, pitch: Cesium.Math.toRadians(-62), roll: 0 }, duration: 1.2 });
    else v.camera.flyTo({ destination: Cesium.Cartesian3.fromDegrees(lon, lat - 20, 42_000_000), duration: 1.2 });
  }, [cam, ready, ao?.[0], ao?.[1]]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- imagery toggle (OSM is online-only; Natural Earth II is bundled)
  useEffect(() => {
    const sc = sceneRef.current;
    if (!sc || !ready) return;
    if (imagery === "osm" && !sc.osm) {
      sc.osm = sc.viewer.imageryLayers.addImageryProvider(new Cesium.OpenStreetMapImageryProvider({ url: "https://tile.openstreetmap.org/" }), 1);
    } else if (imagery === "ne2" && sc.osm) {
      sc.viewer.imageryLayers.remove(sc.osm, true);
      sc.osm = null;
    }
    sc.viewer.scene.requestRender();
  }, [imagery, ready]);

  // ---- per-tick update: satellites, tracks, footprints, units, zones, links
  const frameIdx = frameIndexAt(frames, t);
  const frame = frameIdx >= 0 ? frames[frameIdx] : null;
  const entities = useMemo(() => (frames.length ? entitiesAt(frames, t) : []), [frames, t]);
  const zonesKey = (frame?.effects ?? []).map((e) => `${e.id}:${(e.intensity ?? 0).toFixed(2)}`).join("|");

  useEffect(() => {
    const sc = sceneRef.current;
    if (!sc || !ready || !scenario || !ao) return;
    const date = new Date(new Date(scenario.start_time).getTime() + t * 1000);
    sc.viewer.clock.currentTime = Cesium.JulianDate.fromDate(date);
    updateSatellites(sc, sats, date, ao, showSatcom, showGnss);
    sc.viewer.scene.requestRender();
  }, [ready, sats, t, scenario, ao?.[0], ao?.[1], showSatcom, showGnss]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const sc = sceneRef.current;
    if (!sc || !ready || !proj) return;
    updateUnits(sc, entities, proj, altX);
    sc.viewer.scene.requestRender();
  }, [ready, entities, proj, altX]);

  useEffect(() => {
    const sc = sceneRef.current;
    if (!sc || !ready || !proj || !scenario) return;
    updateZones(sc, frame?.effects ?? [], proj, scenario.bounds_lonlat);
    sc.viewer.scene.requestRender();
  }, [ready, zonesKey, proj, scenario]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const sc = sceneRef.current;
    if (!sc || !ready || !proj || !scenario) return;
    const date = new Date(new Date(scenario.start_time).getTime() + t * 1000);
    const [ax, ay] = ao ? proj.toXY(ao[0], ao[1]) : [0, 0];
    const avail = frames.length ? 1 - zoneIntensityAt(frame, ["satcom_outage"], "blue", ax, ay) : 1;
    // Blue C2 nodes from the replay, else the scenario command posts
    const nodes: [number, number][] = entities.length
      ? entities.filter((e) => e.side === "blue" && e.category === "c2" && e.count > 0).map((e) => proj.toLonLat(e.x, e.y))
      : scenario.named_positions.filter((p) => p.kind === "command_post").map((p) => proj.toLonLat(p.pos[0], p.pos[1]));
    updateLinks(sc, sats, date, nodes.slice(0, 3), avail, showSatcom);
    sc.viewer.scene.requestRender();
  }, [ready, sats, t, entities, frame, proj, scenario, showSatcom]); // eslint-disable-line react-hooks/exhaustive-deps

  if (backend === "offline" && !scenario) return <OfflineState />;
  if (!scenario) return <Loading label="Loading scenario…" />;
  if (err) return <Empty icon="error" title="3D globe unavailable">{err} (WebGL is required.)</Empty>;

  const date = new Date(new Date(scenario.start_time).getTime() + t * 1000);
  const replayMode = source === "replay";
  return (
    <div className="ffv-globe-wrap" data-testid="globe">
      <div className="ffv-globe" ref={elRef} />
      <div className="ffv-globe-bar">
        <ButtonGroup>
          {(["ao", "theater", "orbit"] as Cam[]).map((c) => (
            <Button key={c} small text={c === "ao" ? "AO" : c === "theater" ? "Theater" : "Orbits"} active={cam === c} onClick={() => setCam(c)} data-testid={`globe-cam-${c}`} />
          ))}
        </ButtonGroup>
        <Tooltip content={replayMode ? "Clock synced to the replay timeline" : "Preview clock (no replay loaded)"} placement="bottom">
          <Button
            small
            icon={(replayMode ? playing : previewPlaying) ? "pause" : "play"}
            onClick={() => (replayMode ? setPlaying(!playing) : setPreviewPlaying(!previewPlaying))}
            data-testid="globe-play"
          />
        </Tooltip>
        {!replayMode && (
          <HTMLSelect minimal value={previewSpeed} onChange={(e) => setPreviewSpeed(Number(e.target.value))} options={[30, 120, 600, 1800].map((v) => ({ value: v, label: `${v}×` }))} />
        )}
        <span className="ffv-globe-clock num" data-testid="globe-clock" data-t={Math.round(t)}>
          {fmtDPlus(t)} · {date.toISOString().slice(0, 16).replace("T", " ")}Z <Tag minimal>{replayMode ? "replay" : "preview"}</Tag>
        </span>
        <HTMLSelect minimal value={altX} onChange={(e) => setAltX(Number(e.target.value))} options={[1, 5, 10].map((v) => ({ value: v, label: `alt ×${v}` }))} title="Air-track altitude exaggeration" />
        <HTMLSelect minimal value={imagery} onChange={(e) => setImagery(e.target.value as Imagery)} options={[{ value: "ne2", label: "Natural Earth (offline)" }, { value: "osm", label: "OpenStreetMap (online)" }]} />
        <Button small minimal active={showSatcom} text="SATCOM" onClick={() => setShowSatcom(!showSatcom)} />
        <Button small minimal active={showGnss} text="GNSS" onClick={() => setShowGnss(!showGnss)} />
        <Button small minimal active={sun} text="Day/night" onClick={() => setSun(!sun)} title="Sun lighting at the shared clock time (18 Nov: long Baltic night)" />
      </div>
      <div className="ffv-globe-legend">
        <span className="ffv-notional">NOTIONAL ORBITS</span>
        {(cons?.constellations ?? []).map((c) => (
          <span key={c.id}>
            <i style={{ background: c.color }} />
            {c.id.replace(/_/g, " ").toLowerCase()} ({c.satellites.length})
          </span>
        ))}
        <span>
          <i style={{ background: EFFECT_COLORS.jamming_comms }} />
          comms jam
        </span>
        <span>
          <i style={{ background: EFFECT_COLORS.jamming_gnss }} />
          GNSS denial
        </span>
        {constStatus === "loading" && <span>loading constellations…</span>}
        {constStatus === "error" && <span style={{ color: "#e76a6e" }}>constellations: {constError}</span>}
        {!frames.length && <span>· run a replay to add air tracks, units and EW volumes</span>}
      </div>
      <AccessStrip />
    </div>
  );
}

// ---------------------------------------------------------------------------------------
function updateSatellites(sc: Scene3D, sats: Sat[], date: Date, ao: [number, number], showSatcom: boolean, showGnss: boolean) {
  sc.sats.removeAll();
  sc.satLabels.removeAll();
  sc.lines.removeAll();
  for (const s of sats) {
    const role = s.constellation.role;
    const isIsr = role === "isr_eo" || role === "isr_sar";
    if ((role === "satcom" && !showSatcom) || (role === "pnt" && !showGnss)) continue;
    const st = satState(s, date);
    if (!st) continue;
    const pos = Cesium.Cartesian3.fromDegrees(st.lon, st.lat, st.altKm * 1000);
    const lk = lookFrom(ao[0], ao[1], 0, st);
    const access = hasAccess(s.constellation, lk);
    sc.sats.add({
      position: pos,
      pixelSize: isIsr ? (access ? 9 : 6) : role === "satcom" ? 3.5 : 5,
      color: col(s.constellation.color, isIsr || access ? 1 : 0.75),
      outlineColor: access ? Cesium.Color.WHITE : Cesium.Color.BLACK,
      outlineWidth: access ? 2 : 1,
    });
    if (!isIsr) continue;
    sc.satLabels.add({
      position: pos,
      text: s.name.replace(/^BLUE_|^RED_/, ""),
      font: "10px Menlo, monospace",
      fillColor: col(s.constellation.color),
      pixelOffset: new Cesium.Cartesian2(8, -8),
      outlineColor: Cesium.Color.BLACK,
      outlineWidth: 2,
      style: Cesium.LabelStyle.FILL_AND_OUTLINE,
    });
    // ground track: half an orbit back, one orbit ahead
    const per = periodS(s);
    const trk = groundTrack(s, date, per * 0.5, per, 60);
    // split at the antimeridian
    let seg: Cesium.Cartesian3[] = [];
    for (let i = 0; i < trk.length; i++) {
      if (i > 0 && Math.abs(trk[i][0] - trk[i - 1][0]) > 180) {
        if (seg.length > 1) sc.lines.add({ positions: seg, width: 1, material: Cesium.Material.fromType("Color", { color: col(s.constellation.color, 0.45) }) });
        seg = [];
      }
      seg.push(Cesium.Cartesian3.fromDegrees(trk[i][0], trk[i][1], 1000));
    }
    if (seg.length > 1) sc.lines.add({ positions: seg, width: 1, material: Cesium.Material.fromType("Color", { color: col(s.constellation.color, 0.45) }) });
    // sensor footprint (field of regard limited by the elevation mask), sweeping with the satellite
    const rKm = footprintRadiusKm(s.constellation, st.altKm);
    const ring = circleLonLat(st.lon, st.lat, rKm * 1000, 72).map(([lo, la]) => Cesium.Cartesian3.fromDegrees(lo, la, 2000));
    sc.lines.add({ positions: ring, width: access ? 3 : 1.5, material: Cesium.Material.fromType("Color", { color: col(s.constellation.color, access ? 1 : 0.7) }) });
    // nadir line from satellite to sub-satellite point
    sc.lines.add({ positions: [pos, Cesium.Cartesian3.fromDegrees(st.lon, st.lat, 0)], width: 1, material: Cesium.Material.fromType("Color", { color: col(s.constellation.color, 0.25) }) });
  }
}

function updateUnits(sc: Scene3D, entities: EntityFrame[], proj: ReturnType<typeof makeProjector>, altX: number) {
  sc.units.removeAll();
  sc.drops.removeAll();
  for (const e of entities) {
    if (e.count <= 0 || e.status === "destroyed") continue;
    const [lon, lat] = proj.toLonLat(e.x, e.y);
    const air = e.domain === "air" && e.z > 1;
    const h = air ? e.z * altX : 0;
    const pos = Cesium.Cartesian3.fromDegrees(lon, lat, h + (air ? 0 : 30));
    sc.units.add({
      position: pos,
      image: symbolUrl(e),
      scale: air ? 0.9 : 0.6,
      verticalOrigin: Cesium.VerticalOrigin.CENTER,
      disableDepthTestDistance: Number.POSITIVE_INFINITY,
      scaleByDistance: new Cesium.NearFarScalar(2e4, 1.2, 2e6, 0.25),
    });
    if (air)
      sc.drops.add({
        positions: [pos, Cesium.Cartesian3.fromDegrees(lon, lat, 0)],
        width: 1,
        material: Cesium.Material.fromType("Color", { color: col(AFFIL[e.side] ?? "#ccc", 0.6) }),
      });
  }
}

function updateZones(sc: Scene3D, effects: { id: string; kind: string; owner: string; affects: string; x?: number | null; y?: number | null; radius_m?: number; intensity: number }[], proj: ReturnType<typeof makeProjector>, bounds: number[][]) {
  sc.zones.entities.removeAll();
  const [[w, s], [e, n]] = bounds;
  for (const z of effects) {
    const local = z.x !== null && z.x !== undefined && (z.radius_m ?? 0) > 0;
    const hex = EFFECT_COLORS[z.kind] ?? "#8f99a8";
    const a = 0.12 + 0.2 * Math.min(1, z.intensity ?? 0.5);
    if (local && (z.kind === "jamming_comms" || z.kind === "jamming_gnss" || z.kind === "cyber_c2")) {
      const [lon, lat] = proj.toLonLat(Number(z.x), Number(z.y));
      const r = Number(z.radius_m);
      sc.zones.entities.add({
        position: Cesium.Cartesian3.fromDegrees(lon, lat, 0),
        ellipsoid: {
          radii: new Cesium.Cartesian3(r, r, r),
          maximumCone: Cesium.Math.PI_OVER_TWO,
          material: col(hex, a),
          outline: true,
          outlineColor: col(hex, 0.5),
          slicePartitions: 24,
          stackPartitions: 12,
        },
      });
      if (z.kind === "jamming_gnss")
        sc.zones.entities.add({
          position: Cesium.Cartesian3.fromDegrees(lon, lat, 0),
          ellipse: { semiMajorAxis: r, semiMinorAxis: r, material: col(hex, 0.3), height: 0 },
        });
    } else if (local) {
      const [lon, lat] = proj.toLonLat(Number(z.x), Number(z.y));
      sc.zones.entities.add({
        position: Cesium.Cartesian3.fromDegrees(lon, lat, 0),
        ellipse: { semiMajorAxis: Number(z.radius_m), semiMinorAxis: Number(z.radius_m), material: col(hex, a), height: 0 },
      });
    } else if (z.kind === "pnt_degraded" || z.kind === "jamming_gnss") {
      // theatre-wide GNSS / PNT degradation: shade the AO (and a margin) region
      sc.zones.entities.add({
        rectangle: { coordinates: Cesium.Rectangle.fromDegrees(w - 0.5, s - 0.3, e + 0.5, n + 0.3), material: col(hex, 0.18 + 0.25 * (z.intensity ?? 0)), height: 0 },
      });
    }
  }
}

function updateLinks(sc: Scene3D, sats: Sat[], date: Date, nodes: [number, number][], avail: number, show: boolean) {
  sc.links.removeAll();
  if (!show) return;
  const color = avail >= 0.7 ? "#32a467" : avail >= 0.35 ? "#fab219" : "#e76a6e";
  const satcom = sats.filter((s) => s.constellation.role === "satcom");
  for (const [lon, lat] of nodes) {
    const vis: { s: Sat; el: number; pos: Cesium.Cartesian3 }[] = [];
    for (const s of satcom) {
      const st = satState(s, date);
      if (!st) continue;
      const lk = lookFrom(lon, lat, 0, st);
      if (lk.elevationDeg < s.constellation.min_elevation_deg) continue;
      vis.push({ s, el: lk.elevationDeg, pos: Cesium.Cartesian3.fromDegrees(st.lon, st.lat, st.altKm * 1000) });
    }
    vis.sort((a, b) => b.el - a.el);
    const pick = [...vis.filter((v) => v.s.constellation.altitude_km < 30000).slice(0, 2), ...vis.filter((v) => v.s.constellation.altitude_km > 30000).slice(0, 1)];
    const ground = Cesium.Cartesian3.fromDegrees(lon, lat, 50);
    for (const v of pick) {
      sc.links.add({
        positions: [ground, v.pos],
        width: 1.5,
        material: Cesium.Material.fromType("Color", { color: col(color, avail >= 0.35 ? 0.85 : 0.5) }),
      });
    }
  }
}
