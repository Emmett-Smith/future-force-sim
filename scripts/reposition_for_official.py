#!/usr/bin/env python
"""Make an official-scenario variant of a notional design, repositioned for the package's axis.

The notional designs mass on the CENTRAL avenue (the notional standard Red main effort). In the
official package the Red main effort comes down the eastern E20 avenue (sector SOUTH / route
AA_SOUTH) to the Port, with a supporting attack on the airport (NORTH). This script applies one
documented, reproducible remap (D-036) and writes data/designs/oland_official/<id>.yaml (the official-scenario layout, D-046):

  positions  BP_C1 -> BP_S2 (E20 suburbs: main defensive belt on the main-effort axis)
             BP_C2 -> BP_C3 (city river crossings: reserve/depth on the chokepoint)
             BP_S1 -> BP_C1 (valley road: economy of force on the unused avenue)
             OP_C <-> OP_S, OBS_C <-> OBS_S;  NORTH (airport) positions unchanged
  areas      CENTRAL <-> SOUTH
  triggers   AA_CENTRAL <-> AA_SOUTH, sector ids remapped as above
  raw xy     notional camp-area points -> the official Camp area
Quantities, platforms, autonomy and C2 are unchanged, so any score change is placement only.
Usage: python scripts/reposition_for_official.py hybrid_resilient autonomy_max
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
POS = {"BP_C1": "BP_S2", "BP_C2": "BP_C3", "BP_S1": "BP_C1", "BP_S2": "BP_C2",
       "OP_C": "OP_S", "OP_S": "OP_C", "OBS_C": "OBS_S", "OBS_S": "OBS_C",
       "CENTRAL": "SOUTH", "SOUTH": "CENTRAL", "AA_CENTRAL": "AA_SOUTH", "AA_SOUTH": "AA_CENTRAL",
       "OBS_CENTRAL": "OBS_SOUTH", "OBS_SOUTH": "OBS_CENTRAL"}
XY = (22500.0, 9000.0)  # official Camp area (island south), replaces notional raw coordinates


def remap(o):
    if isinstance(o, dict):
        out = {}
        for k, v in o.items():
            if k == "xy" and isinstance(v, list) and len(v) == 2:
                out[k] = list(XY)
            else:
                out[k] = remap(v)
        return out
    if isinstance(o, list):
        return [remap(x) for x in o]
    if isinstance(o, str):
        return POS.get(o, o)
    return o


def main(ids: list[str]) -> None:
    for did in ids:
        src = ROOT / "data" / "designs" / f"{did}.yaml"
        raw = yaml.safe_load(src.read_text())
        d = raw.get("design", raw)
        keep = {k: d[k] for k in ("id", "name", "description") if k in d}
        d = remap(d)
        d["id"] = keep["id"]
        d["name"] = f"{keep.get('name', did)} — official-scenario layout"
        d["description"] = (keep.get("description", "") + "\nREPOSITIONED by scripts/reposition_for_official.py (D-036): "
                            "main belt on the eastern E20 avenue (Red main effort), reserve on the city crossings, "
                            "airport defence unchanged. Same force as the original.")
        out = ROOT / "data" / "designs" / "oland_official" / f"{d['id']}.yaml"  # D-046: scenario layout
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("# GENERATED from data/designs/%s.yaml by scripts/reposition_for_official.py (D-036)\n" % did
                       + yaml.safe_dump({"design": d}, sort_keys=False, allow_unicode=True, width=120))
        print("wrote", out)


if __name__ == "__main__":
    main(sys.argv[1:] or ["hybrid_resilient", "autonomy_max"])
