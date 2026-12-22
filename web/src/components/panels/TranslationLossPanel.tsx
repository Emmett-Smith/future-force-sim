import { Button, HTMLSelect, HTMLTable, Icon } from "@blueprintjs/core";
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
import { studyLabel } from "./useMcSource";
import { ViewerLock } from "../shell/ViewerMode";

export const TL_VARIANT = "translation_loss";

type TlSource = { mc: MCResults | null; baseline: MCResults | null; tlStudy: string | null; baseStudy: string | null };

/**
 * Finds translation-loss results: the newest MC result with the translation_loss variant (latest run
 * first, then studies for the active scenario, most designs first). A study that ran ONLY the
 * translation variant is paired with the study that has the baseline variant for the same designs
 * (e.g. translation_official + production_official_v2), so the loss = baseline - translated.
 */
function useTranslationData(pick: string | null): TlSource & { searching: boolean; options: string[] } {
  const latest = useStore((s) => s.mc);
  const studies = useStore((s) => s.studies);
  const loadStudy = useStore((s) => s.loadStudy);
  const official = useStore((s) => !!s.scenario && !s.scenario.notional);
  const [found, setFound] = useState<TlSource>({ mc: null, baseline: null, tlStudy: null, baseStudy: null });
  const [searching, setSearching] = useState(false);
  const options = useMemo(() => {
    const tl = studies.filter((s) => s.variants.includes(TL_VARIANT));
    // multi-design studies first (a comparison is the point), then the active scenario, then size
    const multi = (x: (typeof tl)[number]) => (x.designs.length > 1 ? 1 : 0);
    const rank = (x: (typeof tl)[number]) => (x.study.includes("official") === official ? 1 : 0);
    return [...tl].sort((a, b) => multi(b) - multi(a) || rank(b) - rank(a) || b.designs.length - a.designs.length).map((s) => s.study);
  }, [studies, official]);
  const chosen = pick && options.includes(pick) ? pick : options[0] ?? null;
  useEffect(() => {
    if (!pick && latest?.variants.includes(TL_VARIANT) && latest.variants.includes("baseline") && latest.designs.length > 1) {
      setFound({ mc: latest, baseline: latest, tlStudy: latest.study ?? "latest", baseStudy: latest.study ?? "latest" });
      return;
    }
    if (!chosen) return;
    let alive = true;
    setSearching(true);
    void (async () => {
      const tl = await loadStudy(chosen);
      let base: MCResults | null = tl;
      let baseStudy: string | null = chosen;
      if (tl && !tl.variants.includes("baseline")) {
        const ids = new Set(tl.designs.map((d) => d.design_id));
        const partner = studies
          .filter((s) => s.study !== chosen && s.variants.includes("baseline"))
          .map((s) => ({ s, overlap: s.designs.filter((d) => ids.has(d)).length, same: s.study.includes("official") === chosen.includes("official") }))
          .filter((x) => x.overlap > 0)
          .sort((x, y) => Number(y.same) - Number(x.same) || y.overlap - x.overlap || String(y.s.created).localeCompare(String(x.s.created)))[0];
        baseStudy = partner?.s.study ?? null;
        base = partner ? await loadStudy(partner.s.study) : null;
      }
      if (alive) setFound({ mc: tl, baseline: base, tlStudy: chosen, baseStudy });
    })().finally(() => alive && setSearching(false));
    return () => {
      alive = false;
    };
  }, [latest, chosen, pick, studies, loadStudy]);
  return { ...found, searching, options };
}

export default function TranslationLossPanel() {
  const variants = useStore((s) => s.variants);
  const runAnalysis = useStore((s) => s.runAnalysis);
  const [pick, setPick] = useState<string | null>(null);
  const { mc, baseline, tlStudy, baseStudy, searching, options } = useTranslationData(pick);
  const available = variants.some((v) => v.id === TL_VARIANT);
  const data = (mc?.designs ?? [])
    .map((d) => {
      const bd = baseline?.designs.find((x) => x.design_id === d.design_id);
      const base = bd?.by_variant?.baseline?.mean_total;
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
        {options.length > 1 && (
          <div className="ffs-results-bar">
            <label className="ffs-inline-label">
              Result
              <HTMLSelect value={tlStudy ?? ""} onChange={(e) => setPick(e.target.value)} data-testid="translation-source">
                {options.map((o) => (
                  <option key={o} value={o}>
                    {studyLabel(o)}
                  </option>
                ))}
              </HTMLSelect>
            </label>
          </div>
        )}
        {searching && <div className="ffs-muted">Looking for translation-loss results…</div>}
        {data.length ? (
          <>
          <FigureCard
            title="Translation loss"
            subtitle={`Mean score with our capabilities (baseline) vs downgraded to generic equivalents; smallest loss first · ${tlStudy ?? ""}${baseStudy && baseStudy !== tlStudy ? ` vs baseline from ${baseStudy}` : ""}`}
            testId="fig-translation"
          >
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
          <HTMLTable compact className="ffs-table" data-testid="translation-table">
            <thead>
              <tr>
                <th>design</th>
                <th>our model</th>
                <th>generic translation</th>
                <th>loss (points)</th>
              </tr>
            </thead>
            <tbody>
              {data.map((r) => (
                <tr key={r.design}>
                  <td>{r.design}</td>
                  <td className="num">{fmtNum(r.baseline)}</td>
                  <td className="num">{fmtNum(r.translated)}</td>
                  <td className="num">{r.loss === undefined ? "baseline not run" : fmtNum(r.loss)}</td>
                </tr>
              ))}
            </tbody>
          </HTMLTable>
          </>
        ) : (
          !searching && (
            <div className="ffs-empty-cta" data-testid="translation-empty">
              <Icon icon="translate" size={32} />
              <h3>No translation-loss results yet</h3>
              {available ? (
                <>
                  <p>The backend offers the translation-loss variant. Run it for the design in the builder:</p>
                  <ViewerLock>
                    <Button
                      intent="primary"
                      icon="play"
                      text="Run baseline + translation loss"
                      onClick={() => void runAnalysis({ variants: ["baseline", TL_VARIANT], coas: "all", seeds: 3, goToResults: false })}
                    />
                  </ViewerLock>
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
