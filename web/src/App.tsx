import { OverlayToaster, Spinner, Tab, Tabs } from "@blueprintjs/core";
import { lazy, Suspense, useEffect } from "react";
import { Panel, PanelGroup, PanelResizeHandle } from "react-resizable-panels";
import { OfflineBanner } from "./components/common";
import { TopBar } from "./components/TopBar";
import { QuickStartDialog } from "./components/QuickStart";
import { Timeline } from "./components/Timeline";
import { setToaster } from "./lib/toast";
import { useStore } from "./store";
import type { BottomTab, LeftTab, RightTab } from "./store/types";

const MapView = lazy(() => import("./components/map/MapView"));
const ForceBuilder = lazy(() => import("./components/builder/ForceBuilder"));
const RedCoaPanel = lazy(() => import("./components/RedCoaPanel"));
const GeorefPanel = lazy(() => import("./components/GeorefPanel"));
const MonteCarloPanel = lazy(() => import("./components/analysis/MonteCarloPanel"));
const SensitivityPanel = lazy(() => import("./components/analysis/SensitivityPanel"));
const OptimizerPanel = lazy(() => import("./components/analysis/OptimizerPanel"));
const DecisionSupportPanel = lazy(() => import("./components/analysis/DecisionSupportPanel"));
const ExportPanel = lazy(() => import("./components/analysis/ExportPanel"));
const EventLog = lazy(() => import("./components/EventLog"));
const AarPanel = lazy(() => import("./components/AarPanel"));

const fallback = (
  <div className="ffs-center">
    <Spinner size={24} />
  </div>
);

function useHealthPolling() {
  const check = useStore((s) => s.checkHealth);
  const backend = useStore((s) => s.backend);
  useEffect(() => {
    void check();
  }, [check]);
  useEffect(() => {
    const id = setInterval(() => void check(), backend === "online" ? 10000 : 3000);
    return () => clearInterval(id);
  }, [check, backend]);
}

function usePlayback() {
  const playing = useStore((s) => s.playing);
  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    let last = performance.now();
    const loop = (now: number) => {
      const dt = Math.min(0.25, (now - last) / 1000);
      last = now;
      const st = useStore.getState();
      const frames = st.frames;
      if (frames.length < 2) {
        st.setPlaying(false);
        return;
      }
      const interval = Number(st.runMeta?.frame_interval_s) || frames[1].t - frames[0].t || 60;
      const end = frames[frames.length - 1].t;
      const t = st.playhead + dt * st.speed * interval; // 1x = one frame per second
      if (t >= end) {
        useStore.setState({ playhead: end, playing: false });
        return;
      }
      useStore.setState({ playhead: t });
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [playing]);
}

export function App() {
  useHealthPolling();
  usePlayback();
  const leftTab = useStore((s) => s.leftTab);
  const rightTab = useStore((s) => s.rightTab);
  const bottomTab = useStore((s) => s.bottomTab);
  const setLeftTab = useStore((s) => s.setLeftTab);
  const setRightTab = useStore((s) => s.setRightTab);
  const setBottomTab = useStore((s) => s.setBottomTab);
  const setQsOpen = useStore((s) => s.setQuickStartOpen);

  useEffect(() => {
    if (!localStorage.getItem("ffs.quickstart.seen")) setQsOpen(true);
  }, [setQsOpen]);

  return (
    <div className="ffs-app bp5-dark">
      <OverlayToaster ref={setToaster} position="top" maxToasts={5} />
      <TopBar />
      <OfflineBanner />
      <QuickStartDialog />
      <div className="ffs-body">
        <PanelGroup direction="horizontal" autoSaveId="ffs-h">
          <Panel defaultSize={22} minSize={14} className="ffs-panel">
            <Tabs
              id="left"
              selectedTabId={leftTab}
              onChange={(t) => setLeftTab(t as LeftTab)}
              className="ffs-tabs"
              renderActiveTabPanelOnly
            >
              <Tab id="builder" title="Force Builder" panel={<Suspense fallback={fallback}><ForceBuilder /></Suspense>} />
              <Tab id="redcoa" title="Red COA & Run" panel={<Suspense fallback={fallback}><RedCoaPanel /></Suspense>} />
              <Tab id="georef" title="Georeference" panel={<Suspense fallback={fallback}><GeorefPanel /></Suspense>} />
            </Tabs>
          </Panel>
          <PanelResizeHandle className="ffs-resize-h" />
          <Panel defaultSize={50} minSize={25}>
            <PanelGroup direction="vertical" autoSaveId="ffs-v">
              <Panel defaultSize={70} minSize={30} className="ffs-map-panel">
                <Suspense fallback={fallback}>
                  <MapView />
                </Suspense>
              </Panel>
              <PanelResizeHandle className="ffs-resize-v" />
              <Panel defaultSize={30} minSize={12} className="ffs-panel ffs-bottom">
                <Timeline />
                <Tabs
                  id="bottom"
                  selectedTabId={bottomTab}
                  onChange={(t) => setBottomTab(t as BottomTab)}
                  className="ffs-tabs"
                  renderActiveTabPanelOnly
                >
                  <Tab id="events" title="Event Log" panel={<Suspense fallback={fallback}><EventLog /></Suspense>} />
                  <Tab id="aar" title="AAR" panel={<Suspense fallback={fallback}><AarPanel /></Suspense>} />
                </Tabs>
              </Panel>
            </PanelGroup>
          </Panel>
          <PanelResizeHandle className="ffs-resize-h" />
          <Panel defaultSize={28} minSize={16} className="ffs-panel">
            <Tabs
              id="right"
              selectedTabId={rightTab}
              onChange={(t) => setRightTab(t as RightTab)}
              className="ffs-tabs"
              renderActiveTabPanelOnly
            >
              <Tab id="mc" title="Monte Carlo" panel={<Suspense fallback={fallback}><MonteCarloPanel /></Suspense>} />
              <Tab id="sens" title="Sensitivity" panel={<Suspense fallback={fallback}><SensitivityPanel /></Suspense>} />
              <Tab id="opt" title="Optimizer" panel={<Suspense fallback={fallback}><OptimizerPanel /></Suspense>} />
              <Tab id="dsm" title="Decisions" panel={<Suspense fallback={fallback}><DecisionSupportPanel /></Suspense>} />
              <Tab id="export" title="Export" panel={<Suspense fallback={fallback}><ExportPanel /></Suspense>} />
            </Tabs>
          </Panel>
        </PanelGroup>
      </div>
    </div>
  );
}
