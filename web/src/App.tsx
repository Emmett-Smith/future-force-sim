import { OverlayToaster } from "@blueprintjs/core";
import { useEffect } from "react";
import { OfflineBanner } from "./components/common";
import { HelpDrawer } from "./components/help/HelpDrawer";
import { SaveDialogs } from "./components/builder/SaveDialogs";
import { QuickStartDialog } from "./components/QuickStart";
import { JobBanner } from "./components/shell/JobBanner";
import { RunLocallyPage, ViewerBanner } from "./components/shell/ViewerMode";
import { StepBar, TopBar } from "./components/TopBar";
import { Tour } from "./components/tour/Tour";
import { BriefingPlayer } from "./components/BriefingPlayer";
import { Workspace } from "./layout/Workspace";
import { FINAL_HASH } from "./lib/finalDesign";
import { setToaster } from "./lib/toast";
import { useStore } from "./store";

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
  const openTour = useStore((s) => s.openTour);
  const tourDone = useStore((s) => s.tourDone);
  const goStep = useStore((s) => s.goStep);

  useEffect(() => {
    // a shared link to the final drafts (…/#final) opens them straight away, without the tour
    const openFinal = () => {
      if (window.location.hash === FINAL_HASH) goStep("products");
    };
    window.addEventListener("hashchange", openFinal);
    if (window.location.hash === FINAL_HASH) {
      openFinal();
      return () => window.removeEventListener("hashchange", openFinal);
    }
    // first visit: start on step 1 and offer the guided tour (replayable from Help)
    goStep("scenario");
    if (!tourDone() && !new URLSearchParams(window.location.search).has("briefing")) openTour();
    return () => window.removeEventListener("hashchange", openFinal);
  }, [goStep, openTour, tourDone]);

  return (
    <div className="ffs-app bp5-dark">
      <OverlayToaster ref={setToaster} position="top-right" maxToasts={4} />
      <TopBar />
      <ViewerBanner />
      <StepBar />
      <OfflineBanner />
      <JobBanner />
      <QuickStartDialog />
      <HelpDrawer />
      <Tour />
      <SaveDialogs />
      <RunLocallyPage />
      <Workspace />
      <BriefingPlayer />
    </div>
  );
}
