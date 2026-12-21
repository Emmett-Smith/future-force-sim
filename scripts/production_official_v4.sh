#!/usr/bin/env bash
# Official production v3: after recalibration D-043..D-046 (official layouts canonical). 6 designs x 7 variants x 8 COAs.
# top) x 6 variants (incl. translation_loss) x 8 official COAs x RUNS seeds, then adaptive Red on the top designs.
# Usage: nohup bash scripts/production_official_v4.sh > results/production_official_v4.log 2>&1 &
set -u
cd "$(dirname "$0")/.."
export FF_SCENARIO=official
PY=.venv/bin/python
DESIGNS=hybrid_resilient,baseline_balanced,autonomy_max,legacy_heavy,sensor_strike_mesh,opt_official_01
RUNS=${RUNS:-6}
echo "== $(date) START production_official_v4"
$PY scripts/ingest_scenario.py check oland_official || exit 1
$PY -m sim.analytics.montecarlo --designs $DESIGNS --variants all --coas all --runs $RUNS --study production_official_v4 2>&1 | grep -v progress | tail -45
$PY scripts/summarize_study.py --studies production_official_v4 --out official_v4 2>&1 | grep -v "^{" | tail -12
$PY -m sim.analytics.rescore --study production_official_v4 2>&1 | tail -12
echo "== $(date) ADAPTIVE RED"
$PY scripts/adaptive_red.py --designs hybrid_resilient,baseline_balanced,legacy_heavy,opt_official_01 --budget 16 --seeds 3 2>&1 | tail -6
echo "== $(date) OPTIMIZER (official, recalibrated)"
$PY -m sim.analytics.optimizer --generations 6 --population 10 --runs-per-eval 3 --variants baseline,conservative_autonomy,attrition_heavy --coas official_standard,official_hasty,official_se1_main --seed-designs hybrid_resilient,baseline_balanced,autonomy_max,legacy_heavy,opt_official_01 --name official_v4 2>&1 | tail -16
TOP=$(ls results/optimizer/designs/opt_official_v4_*.yaml 2>/dev/null | head -2 | xargs -n1 basename 2>/dev/null | sed 's/.yaml$//' | paste -sd, -)
if [ -n "$TOP" ]; then
  $PY -m sim.analytics.montecarlo --designs $TOP --variants all --coas all --runs 3 --study production_official_v4_top 2>&1 | grep -v progress | tail -16
fi
echo "== $(date) DONE production_official_v4"
