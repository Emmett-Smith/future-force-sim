import { Button, Drawer, InputGroup, Tab, Tabs } from "@blueprintjs/core";
import { useMemo, useState } from "react";
import { CYCLE2_WEIGHTS } from "../../api/types";
import { HELP, type HelpEntry } from "../../content/help";
import { STEPS } from "../../layout/steps";
import { useStore } from "../../store";

const GROUPS: NonNullable<HelpEntry["group"]>[] = ["Cycle 2 criteria", "Mission conditions", "Concepts", "Analysis"];

function Glossary() {
  const [q, setQ] = useState("");
  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return Object.entries(HELP)
      .filter(([, h]) => h.glossary)
      .filter(([, h]) => !needle || `${h.term} ${h.what} ${h.why ?? ""}`.toLowerCase().includes(needle))
      .sort((a, b) => a[1].term.localeCompare(b[1].term));
  }, [q]);
  return (
    <div className="ffs-glossary" data-testid="glossary">
      <InputGroup leftIcon="search" placeholder="Search terms (e.g. Sobol, FLET, kill chain)…" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
      {GROUPS.map((g) => {
        const items = rows.filter(([, h]) => h.group === g);
        if (!items.length) return null;
        return (
          <section key={g}>
            <h3 className="ffs-gl-group">{g}</h3>
            <dl>
              {items.map(([k, h]) => (
                <div key={k} className="ffs-gl-item" data-testid={`gl-${k}`}>
                  <dt>{h.term}</dt>
                  <dd>
                    {h.what}
                    {h.why && <div className="ffs-help-why">Why it matters: {h.why}</div>}
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        );
      })}
      {!rows.length && <p className="ffs-muted">No term matches “{q}”.</p>}
    </div>
  );
}

function HelpPage() {
  const goStep = useStore((s) => s.goStep);
  const openTour = useStore((s) => s.openTour);
  const setDrawer = useStore((s) => s.setHelpDrawer);
  return (
    <div className="ffs-helppage" data-testid="help-content">
      <p className="ffs-lede">
        This workstation tests a Blue force design for the Vanderbilt Future Force Challenge against simulated Red attacks, and scores it
        the way the Cycle 2 judges will. Work left to right along the numbered steps at the top.
      </p>
      <ol className="ffs-help-steps">
        {STEPS.map((s) => (
          <li key={s.id}>
            <button
              type="button"
              className="ffs-linklike"
              onClick={() => {
                goStep(s.id);
                setDrawer(null);
              }}
            >
              {HELP[s.help].term}
            </button>
            <span> {HELP[s.help].what}</span>
          </li>
        ))}
      </ol>
      <h3>How the score works</h3>
      <p>
        The Cycle 2 score is a weighted sum of six criteria (0-100 each):{" "}
        {Object.entries(CYCLE2_WEIGHTS)
          .map(([k, w]) => `${HELP[k]?.term.replace(/ \(\d+%\)/, "") ?? k} ${Math.round(w * 100)}%`)
          .join(", ")}
        . Mission Accomplishment is judged against four conditions: retain Camp Oland and the Port, defeat the Red offensive, preserve Blue
        combat power, and preserve mission-critical infrastructure. The judges average only three runs, so check the 3-run average and its
        unlucky-draw P10, not just the mean.
      </p>
      <h3>Tips</h3>
      <ul>
        <li>Hover any control or number for a plain-English explanation, or open the Glossary.</li>
        <li>Every chart has a PNG button (2x / 3x) for slides and the CONOPS.</li>
        <li>Every Monte Carlo anyone runs is kept. The <b>Result</b> picker on Results and Compare shows who ran it, when and on which scenario; the newest is shown by default.</li>
        <li>In the Force Builder, <b>Save</b> keeps the design&apos;s ID and asks before overwriting an existing one; <b>Save As…</b> stores a copy under a new ID.</li>
        <li>Layout presets (top right) rearrange the panels; right-click any tab to move it to another dock.</li>
        <li>Expert mode shows every model parameter with its assumption ID, bounds and source, and lets you override them for a replay.</li>
        <li>Numbers marked notional are reasonable placeholders, not sourced facts. The official scenario tags each value with its package page.</li>
      </ul>
      <Button icon="route" text="Replay the guided tour" onClick={() => { setDrawer(null); openTour(); }} />
    </div>
  );
}

export function HelpDrawer() {
  const which = useStore((s) => s.helpDrawer);
  const set = useStore((s) => s.setHelpDrawer);
  return (
    <Drawer isOpen={!!which} onClose={() => set(null)} size={460} title="Help" icon="help" className="bp5-dark ffs-help-drawer">
      <div className="ffs-drawer-body">
        <Tabs id="help-tabs" selectedTabId={which ?? "help"} onChange={(t) => set(t as "glossary" | "help")}>
          <Tab id="help" title="How to use" panel={<HelpPage />} />
          <Tab id="glossary" title="Glossary" panel={<Glossary />} />
        </Tabs>
      </div>
    </Drawer>
  );
}
