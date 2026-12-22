/**
 * MapLibre side of the basemap stack (bottom to top):
 *   bg (background) -> Natural Earth land/lakes (offline fallback) -> tile basemap (Imagery / Topo /
 *   Streets) -> synthetic terrain grid (semi-transparent) -> Scenario Package map page -> Natural
 *   Earth coast / border lines -> user georeference overlays (georefMap.ts) -> deck.gl overlay canvas.
 * Two invisible background layers ("anchor-overlay", "anchor-lines") mark insertion points so layers
 * added later (async GeoJSON, package page) land at the right depth.
 */
import type maplibregl from "maplibre-gl";
import type { ImageSource, StyleSpecification } from "maplibre-gl";
import { useEffect, useRef, type RefObject } from "react";
import type { ScenarioOut } from "../../api/types";
import type { Projector } from "../../lib/geo";
import {
  OFFLINE_CREDIT,
  PACKAGE_MAPS,
  TILE_BASEMAPS,
  bmSourceId,
  packageCornersXY,
  packageMapsApply,
  tileBasemap,
  tileHealth,
} from "../../lib/basemaps";
import { useViews } from "../../store/viewsStore";
import type { BasemapFC } from "./viewLayers";

type Quad = [[number, number], [number, number], [number, number], [number, number]];

export const BG_DARK = "#0e1318";
export const BG_SEA = "#0c1a28";
const LAND = "#2c372d";
const ANCHOR_OVERLAY = "anchor-overlay";
const ANCHOR_LINES = "anchor-lines";

/** Bundled Natural Earth (public domain) assets in web/public/basemap (work offline). */
export const NE_URLS = {
  region: `${import.meta.env.BASE_URL}basemap/ne_region.geojson`,
  theater: `${import.meta.env.BASE_URL}basemap/ne_theater.geojson`,
  landRegion: `${import.meta.env.BASE_URL}basemap/ne_land_region.geojson`,
  landTheater: `${import.meta.env.BASE_URL}basemap/ne_land_theater.geojson`,
};

function tileLayer(id: string, visible: boolean): maplibregl.LayerSpecification {
  return {
    id: bmSourceId(id),
    type: "raster",
    source: bmSourceId(id),
    layout: { visibility: visible ? "visible" : "none" },
    paint: { "raster-fade-duration": 150 },
  };
}

function tileSource(id: string): maplibregl.RasterSourceSpecification {
  const b = TILE_BASEMAPS.find((t) => t.id === id)!;
  return { type: "raster", tiles: b.tiles, tileSize: b.tileSize, maxzoom: b.maxzoom, attribution: b.attribution };
}

export function buildBaseStyle(scenario: ScenarioOut, terrainUrl: string, terrainOpacity: number): StyleSpecification {
  const sel = useViews.getState().basemapId;
  const sources: StyleSpecification["sources"] = {
    terrain: {
      type: "image",
      url: terrainUrl,
      coordinates: scenario.terrain_image_corners.map((c) => [c[0], c[1]]) as Quad,
    },
  };
  for (const b of TILE_BASEMAPS) sources[bmSourceId(b.id)] = tileSource(b.id);
  return {
    version: 8,
    sources,
    layers: [
      { id: "bg", type: "background", paint: { "background-color": sel === "offline" ? BG_SEA : BG_DARK } },
      ...TILE_BASEMAPS.map((b) => tileLayer(b.id, b.id === sel)),
      { id: "terrain", type: "raster", source: "terrain", paint: { "raster-opacity": terrainOpacity, "raster-fade-duration": 0 } },
      { id: ANCHOR_OVERLAY, type: "background", layout: { visibility: "none" }, paint: { "background-color": "#000" } },
      { id: ANCHOR_LINES, type: "background", layout: { visibility: "none" }, paint: { "background-color": "#000" } },
    ],
  };
}

/** Whether the map currently shows the offline (Natural Earth) basemap instead of tiles. */
export function offlineEffective(basemapId: string, tileStatus: string): boolean {
  return basemapId === "offline" || (tileBasemap(basemapId as never) !== null && tileStatus === "failed");
}

/**
 * Tile basemap selection + health monitoring. Tile errors / loads come from MapLibre's "error" and
 * "data" events for the selected source; tileHealth() turns the counts into ok / loading / failed.
 */
export function useTileBasemap(mapRef: RefObject<maplibregl.Map | null>, ready: boolean) {
  const basemapId = useViews((s) => s.basemapId);
  const retry = useViews((s) => s.tileRetry);
  const everOk = useRef(new Set<string>());
  const lastRetry = useRef(0);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const setStatus = useViews.getState().setTileStatus;
    const sel = tileBasemap(basemapId);
    // a retry re-creates the selected source so errored tiles are requested again
    if (sel && retry !== lastRetry.current) {
      const id = bmSourceId(sel.id);
      if (map.getLayer(id)) map.removeLayer(id);
      if (map.getSource(id)) map.removeSource(id);
      map.addSource(id, tileSource(sel.id));
      map.addLayer(tileLayer(sel.id, true), "terrain");
      everOk.current.delete(id);
    }
    lastRetry.current = retry;
    for (const b of TILE_BASEMAPS) {
      const id = bmSourceId(b.id);
      if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", b.id === basemapId ? "visible" : "none");
    }
    if (!sel) {
      setStatus("ok");
      return;
    }
    const src = bmSourceId(sel.id);
    let loaded = 0;
    let errors = 0;
    const t0 = performance.now();
    const wasOk = everOk.current.has(src);
    const evaluate = () => {
      // a source that already served tiles this session is cached (no new load events): only
      // fresh errors demote it
      if (wasOk) setStatus(errors >= 3 && loaded === 0 ? "failed" : "ok");
      else setStatus(tileHealth(loaded, errors, performance.now() - t0));
    };
    const onData = (e: maplibregl.MapDataEvent & { sourceId?: string; tile?: unknown }) => {
      if (e.dataType === "source" && e.sourceId === src && e.tile) {
        loaded++;
        everOk.current.add(src);
        evaluate();
      }
    };
    const onError = (e: { error?: Error; sourceId?: string }) => {
      if (e.sourceId === src) {
        errors++;
        evaluate();
      } else if (e.sourceId?.startsWith("bm-")) {
        /* hidden basemap source: ignore */
      } else {
        console.warn("map:", e.error?.message ?? e);
      }
    };
    map.on("data", onData);
    map.on("error", onError);
    evaluate();
    const timer = window.setInterval(evaluate, 1000);
    return () => {
      window.clearInterval(timer);
      map.off("data", onData);
      map.off("error", onError);
    };
  }, [mapRef, ready, basemapId, retry]);
}

/**
 * Natural Earth layers: land + lakes (offline fallback, zoom-dependent 10m region >= z6.5 > 50m
 * theater), coast lines (offline / no basemap) and borders (always, if the layer toggle is on).
 */
export function useNaturalEarth(
  mapRef: RefObject<maplibregl.Map | null>,
  ready: boolean,
  basemap: { region: BasemapFC | null; theater: BasemapFC | null },
  land: { region: BasemapFC | null; theater: BasemapFC | null },
) {
  const basemapId = useViews((s) => s.basemapId);
  const tileStatus = useViews((s) => s.tileStatus);
  const linesOn = useViews((s) => s.viewLayers.basemap);

  // add sources / layers once the data arrives
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const firstTile = bmSourceId(TILE_BASEMAPS[0].id);
    for (const k of ["region", "theater"] as const) {
      const zoomRange = k === "region" ? { minzoom: 6.5 } : { maxzoom: 6.5 };
      const lf = land[k];
      const lsrc = `ne-land-${k}`;
      if (lf && !map.getSource(lsrc)) {
        map.addSource(lsrc, { type: "geojson", data: lf as unknown as GeoJSON.FeatureCollection, attribution: OFFLINE_CREDIT });
        map.addLayer({ id: lsrc, type: "fill", source: lsrc, paint: { "fill-color": LAND }, layout: { visibility: "none" }, ...zoomRange }, firstTile);
      }
      const fc = basemap[k];
      const src = `ne-${k}`;
      if (!fc || map.getSource(src)) continue;
      map.addSource(src, { type: "geojson", data: fc as unknown as GeoJSON.FeatureCollection });
      map.addLayer(
        { id: `${src}-lake`, type: "fill", source: src, filter: ["==", ["get", "layer"], "lake"], paint: { "fill-color": BG_SEA }, layout: { visibility: "none" }, ...zoomRange },
        firstTile,
      );
      map.addLayer(
        { id: `${src}-coast`, type: "line", source: src, filter: ["==", ["get", "layer"], "coast"], paint: { "line-color": "#5d7e99", "line-width": 1.1 }, ...zoomRange },
        ANCHOR_LINES,
      );
      map.addLayer(
        {
          id: `${src}-border`,
          type: "line",
          source: src,
          filter: ["==", ["get", "layer"], "border"],
          paint: { "line-color": "#c9b8e0", "line-width": 1.1, "line-dasharray": [3, 2], "line-opacity": 0.8 },
          ...zoomRange,
        },
        ANCHOR_LINES,
      );
    }
  }, [mapRef, ready, basemap, land]);

  // visibility rules
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const off = offlineEffective(basemapId, tileStatus);
    const vis = (id: string, on: boolean) => {
      if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
    };
    for (const k of ["region", "theater"]) {
      vis(`ne-land-${k}`, off);
      vis(`ne-${k}-lake`, off);
      vis(`ne-${k}-coast`, linesOn && (off || basemapId === "none"));
      vis(`ne-${k}-border`, linesOn);
    }
    if (map.getLayer("bg")) map.setPaintProperty("bg", "background-color", off ? BG_SEA : BG_DARK);
  }, [mapRef, ready, basemapId, tileStatus, linesOn, basemap, land]);
}

/** Synthetic terrain grid opacity / visibility. */
export function useTerrainLayer(mapRef: RefObject<maplibregl.Map | null>, ready: boolean, visible: boolean) {
  const opacity = useViews((s) => s.terrainOpacity);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !map.getLayer("terrain")) return;
    map.setLayoutProperty("terrain", "visibility", visible ? "visible" : "none");
    map.setPaintProperty("terrain", "raster-opacity", opacity);
  }, [mapRef, ready, visible, opacity]);
}

const PKG_ID = "pkg-map";

/** The selected official Scenario Package map page as a MapLibre image overlay (official scenario only). */
export function usePackageMap(mapRef: RefObject<maplibregl.Map | null>, ready: boolean, proj: Projector | null, scenario: ScenarioOut | null) {
  const id = useViews((s) => s.packageMapId);
  const opacity = useViews((s) => s.packageOpacity);
  const applies = packageMapsApply(scenario);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !proj) return;
    const page = applies ? PACKAGE_MAPS.find((p) => p.id === id) : undefined;
    const coords = packageCornersXY().map(([x, y]) => proj.toLonLat(x, y)) as Quad;
    const src = map.getSource(PKG_ID) as (ImageSource & { _ffsUrl?: string }) | undefined;
    if (!page) {
      if (map.getLayer(PKG_ID)) map.setLayoutProperty(PKG_ID, "visibility", "none");
      return;
    }
    if (!src) {
      map.addSource(PKG_ID, { type: "image", url: page.url, coordinates: coords });
      (map.getSource(PKG_ID) as ImageSource & { _ffsUrl?: string })._ffsUrl = page.url;
      map.addLayer({ id: PKG_ID, type: "raster", source: PKG_ID, paint: { "raster-fade-duration": 0 } }, ANCHOR_LINES);
    } else if (src._ffsUrl !== page.url) {
      src.updateImage({ url: page.url, coordinates: coords });
      src._ffsUrl = page.url;
    }
    map.setPaintProperty(PKG_ID, "raster-opacity", opacity);
    map.setLayoutProperty(PKG_ID, "visibility", "visible");
  }, [mapRef, ready, proj, id, opacity, applies]);
}
