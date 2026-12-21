#!/usr/bin/env bash
# Official production v3: after realism P1 (D-039..D-041) and the s2s-latency fix (D-042). 9 designs (8 + optimizer
# top) x 6 variants (incl. translation_loss) x 8 official COAs x RUNS seeds, then adaptive Red on the top designs.
# Usage: nohup bash scripts/production_official_v3.sh > results/production_official_v3.log 2>&1 &
set -u
cd "$(dirname "$0")/.."
export FF_SCENARIO=official
PY=.venv/bin/python
DESIGNS=baseline_balanced,legacy_heavy,autonomy_max,sensor_strike_mesh,hybrid_resilient,hybrid_resilient_official,autonomy_max_official,baseline_balanced_official,opt_official_01
RUNS=${RUNS:-6}
echo "== $(date) START production_official_v3"
$PY scripts/ingest_scenario.py check oland_official || exit 1
$PY -m sim.analytics.montecarlo --designs $DESIGNS --variants all --coas all --runs $RUNS --study production_official_v3 2>&1 | grep -v progress | tail -45
$PY scripts/summarize_study.py --studies production_official_v3 --out official_v3 2>&1 | grep -v "^{" | tail -12
$PY -m sim.analytics.rescore --study production_official_v3 2>&1 | tail -12
echo "== $(date) ADAPTIVE RED"
$PY scripts/adaptive_red.py --designs hybrid_resilient_official,baseline_balanced_official,legacy_heavy,opt_official_01 --budget 16 --seeds 3 2>&1 | tail -6
echo "== $(date) DONE production_official_v3"
