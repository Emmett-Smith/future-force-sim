#!/usr/bin/env bash
# Official production v2 (after D-036 repositioned designs + D-037 DS/GS fires). Resumable: re-running skips
# completed MC runs. Stages: MC on 8 designs -> summary/rescore -> adaptive Red on repositioned designs ->
# NSGA-II optimizer on the official scenario (fieldability enforced in the menu) -> MC on optimizer top designs.
# Usage: nohup bash scripts/production_official_v2.sh > results/production_official_v2.log 2>&1 &
set -u
cd "$(dirname "$0")/.."
export FF_SCENARIO=official
PY=.venv/bin/python
DESIGNS=baseline_balanced,legacy_heavy,autonomy_max,sensor_strike_mesh,hybrid_resilient,hybrid_resilient_official,autonomy_max_official,baseline_balanced_official
RUNS=${RUNS:-6}
echo "== $(date) START production_official_v2"
$PY scripts/ingest_scenario.py check oland_official || exit 1
echo "== $(date) MC: 8 designs x 5 variants x 8 official COAs x $RUNS seeds"
$PY -m sim.analytics.montecarlo --designs $DESIGNS --variants all --coas all --runs $RUNS --study production_official_v2 2>&1 | grep -v progress | tail -40
echo "== $(date) SUMMARY"
$PY scripts/summarize_study.py --studies production_official_v2 --out official_v2 2>&1 | tail -12
$PY -m sim.analytics.rescore --study production_official_v2 2>&1 | tail -12
echo "== $(date) ADAPTIVE RED on repositioned designs"
$PY scripts/adaptive_red.py --designs hybrid_resilient_official,autonomy_max_official,baseline_balanced_official,legacy_heavy --budget 16 --seeds 3 2>&1 | tail -6
echo "== $(date) OPTIMIZER (official)"
$PY -m sim.analytics.optimizer --generations 6 --population 10 --runs-per-eval 2 --variants baseline,conservative_autonomy --coas official_standard,official_hasty --seed-designs hybrid_resilient_official,autonomy_max_official,baseline_balanced_official,legacy_heavy --name official 2>&1 | tail -25
echo "== $(date) MC on optimizer top designs"
TOP=$(ls results/optimizer/designs/opt_official_*.yaml 2>/dev/null | head -3 | xargs -n1 basename 2>/dev/null | sed 's/.yaml$//' | paste -sd, -)
if [ -n "$TOP" ]; then
  $PY -m sim.analytics.montecarlo --designs $TOP --variants all --coas all --runs 3 --study production_official_v2_top 2>&1 | grep -v progress | tail -20
fi
echo "== $(date) DONE production_official_v2"
