import { Button, Icon } from "@blueprintjs/core";
import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { MCResults } from "../../api/types";
import { INK, SERIES, STATUS } from "../../lib/colors";
import { fmtNum } from "../../lib/format";
import { useStore } from "../../store";
import { NeedsBackend } from "../common";
import { FigureCard } from "../help/ExportPng";
import { HelpTip } from "../help/HelpTip";
import { axisProps, tooltipStyle } from "./chartStyle";

export const TL_VARIANT = "translation_loss";

/** Finds the newest MC result that contains the translation_loss variant (latest first, then studies). */
function useTranslationData(): { mc: MCResults | null; searching: boolean } {
  const latest = useStore((s) => s.mc);
  const studies = useStore((s) => s.studies);
  const loadStudy = useStore((s) => s.loadStudy);
  const [found, setFound] = useState<MCResults | null>(null);
  const [searching, setSearching] = useState(false);
  const candidates = useMemo(() => studies.filter((s) => s.variants.includes(TL_VARIANT)).map((s) => s.study), [studies]);
  useEffect(() => {
    if (latest?.variants.includes(TL_VARIANT)) {
      setFound(latest);
      return;
    }
    if (!candidates.length) return;
    let alive = true;
    setSearching(true);
    void loadStudy(candidates[0])
      .then((r) => alive && setFound(r))
      .finally(() => alive && setSearching(false));
    return () => {
      alive = false;
    };
  }, [latest, candidates, loadStudy]);
  return { mc: found, searching };
}

export default function TranslationLossPanel() {
  const variants = useStore((s) => s.variants);
  const runAnalysis = useStore((s) => s.runAnalysis);
  const { mc, searching } = useTranslationData();
  const available = variants.some((v) => v.id === TL_VARIANT);
  const data = (mc?.designs ?? [])
    .map((d) => {
      const base = d.by_variant?.baseline?.mean_total;
      const tl = d.by_variant?.[TL_VARIANT]?.mean_total;
      return { design: d.design_id, baseline: base, translated: tl, loss: typeof base === "number" && typeof tl === "number" ? base - tl : undefined };
    })
    .filter((r) => r.translated !== undefined)
    .sort((a, b) => (a.loss ?? 0) - (b.loss ?? 0));

  return (
    <NeedsBackend>
      <div className="ffs-scroll ffs-pad" data-testid="translation-panel">
        <div className="ffs-panel-intro">
          <Icon icon="translate" /> The judges translate each design into their own simulator, possibly with generic parameters. This view shows
          how much each design&apos;s score depends on capabilities they might not model. <HelpTip k="translation_loss" />
        </div>
        {searching && <div className="ffs-muted">Looking for translation-loss results…</div>}
        {data.length ? (
          <FigureCard title="Translation loss" subtitle="Mean score with our capabilities (baseline) vs downgraded to generic equivalents; smallest loss first" testId="fig-translation">
            <ResponsiveContainer width="100%" height={Math.max(160, 34 * data.length + 40)}>
              <BarChart data={data} layout="vertical" margin={{ top: 4, right: 30, bottom: 4, left: 8 }}>
                <CartesianGrid horizontal={false} stroke={INK.grid} />
                <XAxis type="number" domain={[0, 100]} {...axisProps} />
                <YAxis type="category" dataKey="design" width={170} {...axisProps} tick={{ fill: INK.secondary, fontSize: 11 }} />
                <Tooltip {...tooltipStyle} formatter={(v) => fmtNum(Number(v))} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="baseline" name="our model" fill={SERIES[0]} barSize={10} isAnimationActive={false} />
                <Bar dataKey="translated" name="generic translation" fill={STATUS.warning} barSize={10} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </FigureCard>
        ) : (
          !searching && (
            <div className="ffs-empty-cta" data-testid="translation-empty">
              <Icon icon="translate" size={32} />
              <h3>No translation-loss results yet</h3>
              {available ? (
                <>
                  <p>The backend offers the translation-loss variant. Run it for the design in the builder:</p>
                  <Button
                    intent="primary"
                    icon="play"
                    text="Run baseline + translation loss"
                    onClick={() => void runAnalysis({ variants: ["baseline", TL_VARIANT], coas: "all", seeds: 3, goToResults: false })}
                  />
                </>
              ) : (
                <p>
                  The backend does not offer the <code>{TL_VARIANT}</code> model variant yet. When it is added (and a production run includes it),
                  results appear here automatically.
                </p>
              )}
            </div>
          )
        )}
      </div>
    </NeedsBackend>
  );
}
