"""Assemble docs/MODEL_REFERENCE.md from the per-area notes in docs/model_notes/ (run: make model-reference)."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORDER = ["core", "terrain", "red", "land", "air", "maritime", "space", "cyber_ew", "c2", "analytics"]
TITLES = {"core": "Engine, detection and attrition", "terrain": "Terrain, line of sight, movement and daylight",
          "red": "Red force doctrine and adaptive Red", "land": "Land domain", "air": "Air domain",
          "maritime": "Maritime domain", "space": "Space domain", "cyber_ew": "Cyber and electronic warfare",
          "c2": "Command, control and autonomy", "analytics": "Scoring, Monte Carlo, sensitivity and optimisation"}

INTRO = """# Model Reference — Future Force Simulator

This document explains every model in plain language so the team can defend it in front of an
expert panel. It is assembled from the per-area notes in `docs/model_notes/` (`make model-reference`).

## How to read this model (one page)

* **What it is.** A representative-abstraction combat model of the notional Oland area defense
  (36 hours from 18 Nov 2026). Units detect each other with probability tables, fight with
  probability-of-kill tables and Lanchester-style attrition, move over a synthetic Baltic-littoral
  terrain, and are commanded through a communications network with explicit human-machine
  authority rules. It is *not* an engineering model of any weapon (PROMPT §1.3).
* **One engine, two resolutions.** In *aggregate* mode a company or platoon is one block with a
  count of platforms; detection is by area and attrition is stochastic Lanchester: aimed fire behaves
  like the square law, area (indirect) fire like the linear law. In *entity* mode every platform is
  separate and line of sight is checked on the terrain. Both use the same tables, events and scoring,
  so they should agree on direction (tested in `tests/golden/`).
* **Model ensemble.** Because the judges' engine is unknown, every design is scored in five
  variants (baseline, attrition-heavy, sensor-dominant, EW-contested, conservative-autonomy). Each
  variant is just a set of parameter overrides (`sim/fidelity/variants.yaml`), and every parameter has
  an assumption ID in `ASSUMPTIONS.md`. A design is *robust* when it still wins in its worst variant.
* **Scoring.** Mirrors the published Cycle 2 weights exactly: Mission Accomplishment 50%, Human Risk
  & Survivability 15%, Resource Efficiency 10%, Speed & Responsiveness 10%, Resilience 10%, Force
  Efficiency & Scalability 5% (see the Analytics section).
* **Determinism.** Every random draw comes from a named child stream of one seed, so a run is exactly
  reproducible (same seed → byte-identical event log).

## Contents
"""


def main() -> None:
    notes = ROOT / "docs" / "model_notes"
    parts = [INTRO]
    present = [k for k in ORDER if (notes / f"{k}.md").exists()]
    extra = sorted(p.stem for p in notes.glob("*.md") if p.stem not in ORDER)
    for i, k in enumerate(present + extra, 1):
        parts.append(f"{i}. [{TITLES.get(k, k)}](#{i}-{TITLES.get(k, k).lower().replace(' ', '-').replace(',', '')})")
    parts.append("")
    for i, k in enumerate(present + extra, 1):
        body = (notes / f"{k}.md").read_text().strip().splitlines()
        if body and body[0].startswith("# "):
            body = body[1:]
        body = [("#" + ln if ln.startswith("#") else ln) for ln in body]  # demote headings one level
        parts.append(f"## {i}. {TITLES.get(k, k)}\n")
        parts.append("\n".join(body).strip() + "\n")
    out = ROOT / "docs" / "MODEL_REFERENCE.md"
    out.write_text("\n".join(parts))
    print(f"wrote {out} ({sum(1 for _ in out.open())} lines)")


if __name__ == "__main__":
    main()
