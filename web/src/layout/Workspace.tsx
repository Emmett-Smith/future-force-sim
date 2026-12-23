/**
 * Dockable multi-panel workspace. Groups the panel registry (./panels.tsx) by the active preset and
 * zone, renders each zone as a tab strip inside resizable panels. Right-click a tab (or use the zone
 * menu) to move it to another zone; the choice is remembered per preset.
 */
import { Button, ContextMenu, Icon, Menu, MenuDivider, MenuItem, Popover, Spinner, Tooltip } from "@blueprintjs/core";
import { Fragment, Suspense, useMemo } from "react";
import { Panel, PanelGroup, PanelResizeHandle } from "react-resizable-panels";
import { HelpContent } from "../components/help/HelpTip";
import { Timeline } from "../components/Timeline";
import { useStore } from "../store";
import { PANELS, panelById, type PanelDef, type PresetId, type Zone } from "./panels";

const ZONES: Zone[] = ["left", "center", "right", "bottom"];
const ZONE_LABEL: Record<Zone, string> = { left: "left dock", center: "center", right: "right dock", bottom: "bottom dock" };

const fallback = (
  <div className="ffs-center">
    <Spinner size={24} />
  </div>
);

function usePanelsByZone(preset: PresetId): Record<Zone, PanelDef[]> {
  const dock = useStore((s) => s.dock);
  const expert = useStore((s) => s.expertMode);
  return useMemo(() => {
    const out: Record<Zone, PanelDef[]> = { left: [], center: [], right: [], bottom: [] };
    for (const p of PANELS) {
      if (p.expertOnly && !expert) continue;
      const z = dock[preset]?.[p.id] ?? p.presets[preset];
      if (z) out[z].push(p);
    }
    for (const z of ZONES) out[z].sort((a, b) => (a.order ?? 50) - (b.order ?? 50));
    return out;
  }, [dock, expert, preset]);
}

function DockMenu({ preset, panel, zone }: { preset: PresetId; panel: PanelDef; zone: Zone }) {
  const dockPanel = useStore((s) => s.dockPanel);
  const resetDock = useStore((s) => s.resetDock);
  return (
    <Menu>
      <MenuDivider title={`Move “${panel.title}” to`} />
      {ZONES.filter((z) => z !== zone).map((z) => (
        <MenuItem key={z} icon="drag-handle-horizontal" text={ZONE_LABEL[z]} onClick={() => dockPanel(preset, panel.id, z)} />
      ))}
      <MenuDivider />
      <MenuItem icon="reset" text="Reset layout" onClick={resetDock} />
    </Menu>
  );
}

function ZoneTabs({ preset, zone, panels }: { preset: PresetId; zone: Zone; panels: PanelDef[] }) {
  const key = `${preset}:${zone}`;
  const activeId = useStore((s) => s.activeTabs[key]);
  const setActive = useStore((s) => s.setActiveTab);
  const active = panels.find((p) => p.id === activeId) ?? panels[0];
  const Comp = active.component;
  const solo = preset === "briefing";
  return (
    <div className={`ffs-zone ffs-zone-${zone}`} data-testid={`zone-${zone}`}>
      {!solo && (
        <div className="ffs-ztabs" role="tablist">
          {panels.map((p) => (
            <ContextMenu key={p.id} content={<DockMenu preset={preset} panel={p} zone={zone} />}>
              <Tooltip content={p.help ? <HelpContent k={p.help} /> : p.title} placement="bottom" hoverOpenDelay={700} disabled={!p.help} portalClassName="ffs-click-through">
                <button
                  type="button"
                  role="tab"
                  aria-selected={p.id === active.id}
                  className={`ffs-ztab ${p.id === active.id ? "active" : ""}`}
                  onClick={() => setActive(preset, zone, p.id)}
                  data-testid={`tab-${p.id}`}
                  data-tour={`tab-${p.id}`}
                >
                  <Icon icon={p.icon} size={12} />
                  <span>{p.title}</span>
                  {p.expertOnly && <span className="ffs-ztab-badge">EXPERT</span>}
                </button>
              </Tooltip>
            </ContextMenu>
          ))}
          <span className="ffs-spacer" />
          <Popover content={<DockMenu preset={preset} panel={active} zone={zone} />} placement="bottom-end">
            <Button small minimal icon="more" className="ffs-zone-menu" aria-label="Panel layout menu" title="Move this panel to another dock" />
          </Popover>
        </div>
      )}
      <div className="ffs-zone-body" data-panel={active.id}>
        <Suspense fallback={fallback}>
          <Comp />
        </Suspense>
      </div>
    </div>
  );
}

/** Step 8 (Final products) is a reading view: the products panel full width, no docks. */
function ProductsView() {
  const Comp = panelById("products")!.component;
  return (
    <div className="ffs-body ffs-products-body" data-testid="workspace" data-preset="products">
      <div className="ffs-zone ffs-zone-center" data-testid="zone-center">
        <div className="ffs-zone-body" data-panel="products">
          <Suspense fallback={fallback}>
            <Comp />
          </Suspense>
        </div>
      </div>
    </div>
  );
}

export function Workspace() {
  const step = useStore((s) => s.step);
  const preset = useStore((s) => s.preset);
  if (step === "products" && preset === "analyst") return <ProductsView />;
  return <DockedWorkspace preset={preset} />;
}

function DockedWorkspace({ preset }: { preset: PresetId }) {
  const zones = usePanelsByZone(preset);
  const has = (z: Zone) => zones[z].length > 0;
  const showBottom = has("bottom") && preset !== "briefing";
  const sideKey = `${has("left") ? "L" : ""}${has("right") ? "R" : ""}${showBottom ? "B" : ""}`;

  const centerCol = (
    <PanelGroup direction="vertical" autoSaveId={`ffs2-${preset}-v-${sideKey}`}>
      <Panel id="center" order={1} defaultSize={showBottom ? 72 : 100} minSize={30} className="ffs-map-panel">
        {has("center") ? (
          <ZoneTabs preset={preset} zone="center" panels={zones.center} />
        ) : (
          <div className="ffs-center ffs-muted">Drag a panel here (right-click any tab → Move to center)</div>
        )}
      </Panel>
      {showBottom && (
        <>
          <PanelResizeHandle className="ffs-resize-v" />
          <Panel id="bottom" order={2} defaultSize={28} minSize={10} className="ffs-panel ffs-bottom">
            <Timeline />
            <ZoneTabs preset={preset} zone="bottom" panels={zones.bottom} />
          </Panel>
        </>
      )}
    </PanelGroup>
  );

  if (preset === "briefing") {
    return (
      <div className="ffs-body ffs-briefing" data-testid="workspace" data-preset={preset}>
        {centerCol}
      </div>
    );
  }

  const parts: { id: Zone; el: JSX.Element; size: number; min: number }[] = [];
  if (has("left")) parts.push({ id: "left", el: <ZoneTabs preset={preset} zone="left" panels={zones.left} />, size: 24, min: 15 });
  parts.push({ id: "center", el: centerCol, size: 0, min: 25 });
  if (has("right")) parts.push({ id: "right", el: <ZoneTabs preset={preset} zone="right" panels={zones.right} />, size: preset === "analyst" ? 28 : 27, min: 16 });
  const sides = parts.filter((p) => p.id !== "center").reduce((a, p) => a + p.size, 0);
  parts.forEach((p) => p.id === "center" && (p.size = 100 - sides));

  return (
    <div className="ffs-body" data-testid="workspace" data-preset={preset}>
      <PanelGroup direction="horizontal" autoSaveId={`ffs2-${preset}-h-${sideKey}`}>
        {parts.map((p, i) => (
          <Fragment key={p.id}>
            {i > 0 && <PanelResizeHandle className="ffs-resize-h" />}
            <Panel id={p.id} order={i} defaultSize={p.size} minSize={p.min} className={p.id === "center" ? "" : "ffs-panel"}>
              {p.el}
            </Panel>
          </Fragment>
        ))}
      </PanelGroup>
    </div>
  );
}
