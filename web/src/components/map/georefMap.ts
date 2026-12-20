/**
 * Map-side plumbing for the Georeference tool:
 *  - useGeorefImages: keeps one MapLibre image source + raster layer per saved overlay (and the unsaved
 *    preview), placed by the four transformed image corners (TL, TR, BR, BL).
 *  - useMapPick: when a control point is armed (store.mapPick), the next map click sets its local metres.
 *  - buildGeorefPointLayers: numbered deck.gl markers for the draft control points.
 */
import type { Layer } from "@deck.gl/core";
import { ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import type maplibregl from "maplibre-gl";
import type { ImageSource } from "maplibre-gl";
import { useEffect, useMemo, type RefObject } from "react";
import { absoluteUrl } from "../../api/client";
import type { Projector } from "../../lib/geo";
import { cornersXY, fitTransform } from "../../lib/georef";
import { useStore } from "../../store";
import { completePoints } from "../../store/georefSlice";
import type { DraftPoint } from "../../store/types";

type Quad = [[number, number], [number, number], [number, number], [number, number]];

interface OverlaySpec {
  id: string;
  url: string;
  coords: Quad;
  opacity: number;
  visible: boolean;
}

const PREFIX = "georef-";
const DRAFT_ID = `${PREFIX}draft`;

function quadOf(corners: [number, number][], proj: Projector): Quad {
  return corners.map(([x, y]) => proj.toLonLat(x, y)) as Quad;
}

export function useGeorefImages(mapRef: RefObject<maplibregl.Map | null>, ready: boolean, proj: Projector | null) {
  const overlays = useStore((s) => s.overlays);
  const views = useStore((s) => s.overlayViews);
  const draft = useStore((s) => s.georefDraft);
  const loadOverlays = useStore((s) => s.loadOverlays);
  const status = useStore((s) => s.overlaysStatus);
  const backend = useStore((s) => s.backend);

  useEffect(() => {
    if (backend === "online" && status === "idle") void loadOverlays();
  }, [backend, status, loadOverlays]);

  const draftCorners = useMemo(() => {
    if (!draft?.preview) return null;
    try {
      return cornersXY(fitTransform(completePoints(draft.points), draft.method), draft.width, draft.height);
    } catch {
      return null;
    }
  }, [draft]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !proj) return;
    const specs: OverlaySpec[] = overlays.map((o) => {
      const v = views[o.id] ?? { visible: true, opacity: o.opacity ?? 0.6 };
      return { id: PREFIX + o.id, url: absoluteUrl(o.image_url), coords: quadOf(o.corners_xy, proj), ...v };
    });
    if (draft && draftCorners) {
      specs.push({ id: DRAFT_ID, url: draft.imageUrl, coords: quadOf(draftCorners, proj), opacity: draft.opacity, visible: true });
    }
    const want = new Set(specs.map((s) => s.id));
    // remove stale
    for (const l of map.getStyle().layers ?? []) {
      if (l.id.startsWith(PREFIX) && !want.has(l.id)) map.removeLayer(l.id);
    }
    for (const id of Object.keys(map.getStyle().sources ?? {})) {
      if (id.startsWith(PREFIX) && !want.has(id)) map.removeSource(id);
    }
    for (const s of specs) {
      const src = map.getSource(s.id) as (ImageSource & { _ffsUrl?: string }) | undefined;
      if (!src) {
        map.addSource(s.id, { type: "image", url: s.url, coordinates: s.coords });
        (map.getSource(s.id) as ImageSource & { _ffsUrl?: string })._ffsUrl = s.url;
        map.addLayer({ id: s.id, type: "raster", source: s.id, paint: { "raster-fade-duration": 0 } });
      } else if (src._ffsUrl !== s.url) {
        src.updateImage({ url: s.url, coordinates: s.coords });
        src._ffsUrl = s.url;
      } else if (JSON.stringify(src.coordinates) !== JSON.stringify(s.coords)) {
        src.setCoordinates(s.coords);
      }
      map.setPaintProperty(s.id, "raster-opacity", s.opacity);
      map.setLayoutProperty(s.id, "visibility", s.visible ? "visible" : "none");
    }
  }, [mapRef, ready, proj, overlays, views, draft, draftCorners]);
}

/** Arms map clicks for control-point picking; returns the armed point index (or null). */
export function useMapPick(mapRef: RefObject<maplibregl.Map | null>, ready: boolean, proj: Projector | null) {
  const mapPick = useStore((s) => s.mapPick);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !proj) return;
    const onClick = (e: maplibregl.MapMouseEvent) => {
      const st = useStore.getState();
      if (st.mapPick === null || !st.georefDraft) return;
      const [x, y] = proj.toXY(e.lngLat.lng, e.lngLat.lat);
      st.setDraftPoint(st.mapPick, { x: Math.round(x), y: Math.round(y) });
      st.setMapPick(null);
    };
    map.on("click", onClick);
    return () => {
      map.off("click", onClick);
    };
  }, [mapRef, ready, proj]);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    map.getContainer().classList.toggle("ffs-map-picking", mapPick !== null);
    if (mapPick === null) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && useStore.getState().setMapPick(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mapRef, ready, mapPick]);
  return mapPick;
}

export function buildGeorefPointLayers(points: DraftPoint[], proj: Projector, armed: number | null): Layer[] {
  const data = points
    .map((p, i) => ({ i, p }))
    .filter(({ p }) => Number.isFinite(p.x) && Number.isFinite(p.y))
    .map(({ i, p }) => ({ i, pos: proj.toLonLat(p.x as number, p.y as number) }));
  return [
    new ScatterplotLayer<(typeof data)[number]>({
      id: "georef-points",
      data,
      getPosition: (d) => d.pos,
      getRadius: 6,
      radiusUnits: "pixels",
      stroked: true,
      lineWidthUnits: "pixels",
      getLineWidth: 2,
      getFillColor: (d) => (d.i === armed ? [255, 200, 60, 255] : [255, 120, 40, 230]),
      getLineColor: [10, 13, 16, 255],
      updateTriggers: { getFillColor: armed },
    }),
    new TextLayer<(typeof data)[number]>({
      id: "georef-point-labels",
      data,
      getPosition: (d) => d.pos,
      getText: (d) => String(d.i + 1),
      getSize: 12,
      sizeUnits: "pixels",
      getPixelOffset: [10, -10],
      getColor: [255, 200, 120, 255],
      fontFamily: "Menlo, Consolas, monospace",
      fontWeight: 700,
      outlineWidth: 3,
      outlineColor: [10, 13, 16, 230],
      fontSettings: { sdf: true },
    }),
  ];
}
