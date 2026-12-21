/** Basemap picker, terrain-grid opacity, and the official Scenario Package map overlay picker. */
import { Button, HTMLSelect, Icon, Slider, Tag, Tooltip } from "@blueprintjs/core";
import { useState } from "react";
import { BASEMAP_OPTIONS, PACKAGE_MAPS, packageMapsApply, tileBasemap, type BasemapId } from "../../lib/basemaps";
import { useStore } from "../../store";
import { useViews } from "../../store/viewsStore";

function OpacityRow({ value, onChange, testId, label }: { value: number; onChange: (v: number) => void; testId: string; label: string }) {
  return (
    <div className="ffm-row" data-testid={testId}>
      <span className="ffm-sub">{label}</span>
      <div className="ffm-slider">
        <Slider min={0} max={1} stepSize={0.05} labelRenderer={false} value={value} onChange={onChange} />
      </div>
      <span className="ffm-num num">{Math.round(value * 100)}%</span>
    </div>
  );
}

/** Package map page selector (+ opacity); shared by the map card and the Georeference tab. */
export function PackageMapPicker({ compact }: { compact?: boolean }) {
  const scenario = useStore((s) => s.scenario);
  const id = useViews((s) => s.packageMapId);
  const setId = useViews((s) => s.setPackageMap);
  const opacity = useViews((s) => s.packageOpacity);
  const setOpacity = useViews((s) => s.setPackageOpacity);
  if (!packageMapsApply(scenario)) {
    return compact ? null : (
      <div className="ffs-muted ffs-small">Official package maps are georeferenced to the official scenario only (switch to “Defense of Oland (official Scenario Package)”).</div>
    );
  }
  return (
    <div className="ffm-pkg" data-testid="package-map-picker">
      <div className="ffm-row">
        <span className="ffm-sub">{compact ? "Package map" : "Page"}</span>
        <HTMLSelect
          minimal
          className="ffm-select"
          value={id ?? ""}
          onChange={(e) => setId(e.currentTarget.value || null)}
          data-testid="package-map-select"
          options={[{ value: "", label: "off" }, ...PACKAGE_MAPS.map((p) => ({ value: p.id, label: `p.${p.page} ${p.title}` }))]}
        />
      </div>
      {id && <OpacityRow label="opacity" value={opacity} onChange={setOpacity} testId="package-map-opacity" />}
      {!compact && (
        <div className="ffs-muted ffs-small" style={{ marginTop: 4 }}>
          Pages p.10–16 and p.19–21 of the Scenario Package share one framing; placed with the same transform the
          scenario was digitised with (x = (px − 380)·86 m, y = (822 − py)·86 m on the 150-dpi render; ~1 km accuracy).
        </div>
      )}
    </div>
  );
}

export function BasemapControl() {
  const basemapId = useViews((s) => s.basemapId);
  const setBasemap = useViews((s) => s.setBasemap);
  const status = useViews((s) => s.tileStatus);
  const retry = useViews((s) => s.retryTiles);
  const terrainOpacity = useViews((s) => s.terrainOpacity);
  const setTerrainOpacity = useViews((s) => s.setTerrainOpacity);
  const terrainOn = useStore((s) => s.layers.terrain);
  const [open, setOpen] = useState(true);
  const tiles = tileBasemap(basemapId);
  return (
    <div className="ffm-basemap" data-testid="basemap-control">
      <div className="ffs-map-card-head" onClick={() => setOpen(!open)}>
        <Icon icon="globe" size={12} /> <span>Basemap</span>
        <Icon icon={open ? "chevron-up" : "chevron-down"} size={12} />
      </div>
      {open && (
        <>
          <div className="ffm-seg" role="radiogroup" aria-label="basemap">
            {BASEMAP_OPTIONS.map((o) => (
              <Tooltip key={o.id} content={o.tip} placement="left" hoverOpenDelay={500} compact>
                <Button
                  small
                  text={o.label}
                  active={basemapId === o.id}
                  intent={basemapId === o.id ? "primary" : "none"}
                  onClick={() => setBasemap(o.id as BasemapId)}
                  data-testid={`basemap-${o.id}`}
                />
              </Tooltip>
            ))}
          </div>
          {tiles && (
            <div className="ffm-row" data-testid="tile-status" data-status={status}>
              {status === "failed" ? (
                <>
                  <Tag minimal intent="warning" icon="offline" className="ffm-status">
                    tiles unreachable: offline basemap
                  </Tag>
                  <Button small minimal icon="refresh" onClick={retry} title="Retry tiles" data-testid="tile-retry" />
                </>
              ) : status === "loading" ? (
                <Tag minimal className="ffm-status">loading tiles…</Tag>
              ) : (
                <Tag minimal intent="success" className="ffm-status">{tiles.label} tiles online</Tag>
              )}
            </div>
          )}
          {terrainOn && <OpacityRow label="terrain grid" value={terrainOpacity} onChange={setTerrainOpacity} testId="terrain-opacity" />}
          <PackageMapPicker compact />
        </>
      )}
    </div>
  );
}
