/** Compact map legend: affiliation colours, symbol modifiers, control measures, basemap credits. */
import { Icon } from "@blueprintjs/core";
import { useEffect, useRef, useState } from "react";
import { AFFIL } from "../../lib/colors";
import { OFFLINE_CREDIT, PACKAGE_MAPS, packageMapsApply, tileBasemap } from "../../lib/basemaps";
import { symbolUrl } from "../../lib/symbols";
import { useStore } from "../../store";
import { useViews } from "../../store/viewsStore";
import { offlineEffective } from "./basemap";

const GROUND = { domain: "ground", category: "maneuver", mobility_class: "tracked", crewed: true };

function Sym({ side, crewed = true, faded }: { side: string; crewed?: boolean; faded?: boolean }) {
  const s = crewed ? { ...GROUND, side } : { side, domain: "air", category: "recon", mobility_class: "uas", crewed: false };
  return <img src={symbolUrl(s)} alt="" height={16} style={{ opacity: faded ? 0.55 : 1 }} />;
}

function LineSwatch({ color, dash, width = 2, arrow }: { color: string; dash?: string; width?: number; arrow?: boolean }) {
  return (
    <svg width="30" height="12" viewBox="0 0 30 12" aria-hidden>
      <line x1="1" y1="6" x2={arrow ? 22 : 29} y2="6" stroke={color} strokeWidth={width} strokeDasharray={dash} />
      {arrow && <polygon points="21,1 29,6 21,11" fill={color} />}
    </svg>
  );
}

export function MapLegend() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  // starts as a small "Legend" chip; opens by itself only on tall map panels where it cannot hide the AO
  useEffect(() => {
    const h = ref.current?.closest(".ffs-map-wrap")?.clientHeight ?? 0;
    if (h >= 900) setOpen(true);
  }, []);
  const basemapId = useViews((s) => s.basemapId);
  const tileStatus = useViews((s) => s.tileStatus);
  const pkgId = useViews((s) => s.packageMapId);
  const scenario = useStore((s) => s.scenario);
  const terrainOn = useStore((s) => s.layers.terrain);
  const tiles = tileBasemap(basemapId);
  const off = offlineEffective(basemapId, tileStatus);
  const pkg = packageMapsApply(scenario) ? PACKAGE_MAPS.find((p) => p.id === pkgId) : undefined;
  return (
    <div className="ffm-legend" data-testid="map-legend" ref={ref}>
      <div className="ffs-map-card-head" onClick={() => setOpen(!open)}>
        <Icon icon="info-sign" size={12} /> <span>Legend</span>
        <Icon icon={open ? "chevron-down" : "chevron-up"} size={12} />
      </div>
      {open && (
        <div className="ffm-legend-grid">
          <span><Sym side="blue" /> Blue (friendly)</span>
          <span><Sym side="red" /> Red (hostile)</span>
          <span><Sym side="unknown" /> unconfirmed track (COP)</span>
          <span><Sym side="blue" crewed={false} /> “U” = uncrewed</span>
          <span><Sym side="blue" faded /> faded = link lost</span>
          <span>
            <i className="ffm-badge" style={{ background: AFFIL.red }}>5</i> units aggregated (click to zoom)
          </span>
          <span>
            <i className="ffm-halo" /> selected unit
          </span>
          <span><LineSwatch color="#ebebeb" width={1.5} /> phase line</span>
          <span><LineSwatch color="#e76a6e" dash="5 3" arrow /> Red avenue</span>
          <span><LineSwatch color="#f05a5f" dash="5 3" width={3} arrow /> Red main effort</span>
          <span>
            <i className="ffm-ring" style={{ borderColor: AFFIL.blue }} />
            <i className="ffm-ring" style={{ borderColor: AFFIL.red, marginLeft: 2 }} /> objective (held by)
          </span>
          {terrainOn && (
            <span>
              <i className="ffm-terrain" /> synthetic terrain grid (model input)
            </span>
          )}
          <span className="ffm-credit" data-testid="legend-credit">
            Basemap:{" "}
            {off ? OFFLINE_CREDIT : tiles ? tiles.credit : "none"}
            {pkg && (
              <>
                <br />
                Overlay: Future Force Scenario Package p.{pkg.page} ({pkg.title})
              </>
            )}
          </span>
        </div>
      )}
    </div>
  );
}
