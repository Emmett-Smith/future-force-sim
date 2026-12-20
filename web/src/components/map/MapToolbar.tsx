/** Map toolbar: one-click scale extents, Truth / Blue COP / Red COP picture, side-profile line tool. */
import { Button, ButtonGroup, Checkbox, Icon, Tag, Tooltip } from "@blueprintjs/core";
import { useState } from "react";
import { VIEW_LAYER_KEYS, VIEW_LAYER_LABEL, useViews, type CopMode, type MapExtent } from "../../store/viewsStore";
import { bandOf } from "./viewLayers";

const EXTENTS: { id: MapExtent; label: string; tip: string }[] = [
  { id: "tactical", label: "Tactical", tip: "~70 km: the AO around Camp Oland (units, trails, NAIs, kill boxes)" },
  { id: "operational", label: "Operational", tip: "~300 km: approaches, sea lanes, airfields, AD rings" },
  { id: "theater", label: "Theater", tip: "~1,500 km: northern Europe, long-range air and space context" },
];

const COPS: { id: CopMode; label: string; tip: string }[] = [
  { id: "truth", label: "Truth", tip: "Ground truth: every entity where it really is" },
  { id: "blue", label: "Blue COP", tip: "What Blue believes: own forces + Red entities Blue currently tracks" },
  { id: "red", label: "Red COP", tip: "What Red believes: own forces + Blue entities Red currently tracks" },
];

export function MapToolbar({ hasFrames }: { hasFrames: boolean }) {
  const extent = useViews((s) => s.extent);
  const setExtent = useViews((s) => s.setExtent);
  const zoom = useViews((s) => s.zoom);
  const cop = useViews((s) => s.copMode);
  const setCop = useViews((s) => s.setCopMode);
  const drawing = useViews((s) => s.profile.drawing);
  const hasLine = useViews((s) => !!s.profile.b);
  const startDraw = useViews((s) => s.startProfileDraw);
  const clearProfile = useViews((s) => s.clearProfile);
  const patchProfile = useViews((s) => s.patchProfile);
  const band = bandOf(zoom);
  return (
    <div className="ffv-toolbar" data-testid="map-toolbar">
      <ButtonGroup className="ffv-group">
        {EXTENTS.map((e) => (
          <Tooltip key={e.id} content={e.tip} placement="bottom" hoverOpenDelay={400}>
            <Button
              small
              text={e.label}
              active={band === e.id}
              intent={extent === e.id && band === e.id ? "primary" : "none"}
              onClick={() => setExtent(e.id)}
              data-testid={`extent-${e.id}`}
            />
          </Tooltip>
        ))}
      </ButtonGroup>
      <Tag minimal className="ffv-band num" data-testid="scale-band" data-band={band}>
        {band} · z{zoom.toFixed(1)}
      </Tag>
      <ButtonGroup className="ffv-group">
        {COPS.map((c) => (
          <Tooltip key={c.id} content={hasFrames || c.id === "truth" ? c.tip : "Load a replay to see perceived pictures"} placement="bottom" hoverOpenDelay={400}>
            <Button
              small
              text={c.label}
              active={cop === c.id}
              intent={cop === c.id && c.id !== "truth" ? (c.id === "blue" ? "primary" : "danger") : "none"}
              onClick={() => setCop(c.id)}
              data-testid={`cop-${c.id}`}
            />
          </Tooltip>
        ))}
      </ButtonGroup>
      <ButtonGroup className="ffv-group">
        <Tooltip content="Draw a line (two clicks) for the Side Profile view" placement="bottom" hoverOpenDelay={400}>
          <Button
            small
            icon="timeline-area-chart"
            text={drawing ? (drawing === 1 ? "Click start…" : "Click end…") : "Profile line"}
            active={drawing > 0}
            onClick={() => (drawing ? patchProfile({ drawing: 0 }) : startDraw())}
            data-testid="profile-draw"
          />
        </Tooltip>
        {hasLine && <Button small icon="cross" onClick={clearProfile} title="Clear profile line" data-testid="profile-clear" />}
      </ButtonGroup>
    </div>
  );
}

/** Extra layer toggles (scale / planning), rendered inside the map's layer card. */
export function ViewLayerToggles() {
  const on = useViews((s) => s.viewLayers);
  const toggle = useViews((s) => s.toggleViewLayer);
  const [open, setOpen] = useState(true);
  return (
    <div className="ffv-viewlayers">
      <div className="ffs-map-card-head" onClick={() => setOpen(!open)}>
        <Icon icon="map" size={12} /> <span>Scale & planning</span>
        <Icon icon={open ? "chevron-up" : "chevron-down"} size={12} />
      </div>
      {open &&
        VIEW_LAYER_KEYS.map((k) => (
          <Checkbox key={k} checked={on[k]} label={VIEW_LAYER_LABEL[k]} onChange={() => toggle(k)} className="ffs-cb" data-testid={`vlayer-${k}`} />
        ))}
    </div>
  );
}
