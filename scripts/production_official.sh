#!/usr/bin/env bash
# Wave-3 production on the OFFICIAL scenario (D-029..D-035). Same designs and protocol as production_v2
# (5 designs x 5 variants x all official COAs x RUNS seeds + resilience/scalability), study
# "production_official", scored with the eval_framework_2026 profile; then adaptive worst-case Red and summaries.
# Usage: nohup bash scripts/production_official.sh > results/production_official.log 2>&1 &
set -u
cd "$(dirname "$0")/.."
export FF_SCENARIO=official
PY=.venv/bin/python
DESIGNS=baseline_balanced,legacy_heavy,autonomy_max,sensor_strike_mesh,hybrid_resilient
RUNS=${RUNS:-6}
echo "== $(date) START production_official"
$PY scripts/ingest_scenario.py check oland_official || exit 1
echo "== $(date) MC: 5 designs x 5 variants x 8 official COAs x $RUNS seeds (+resilience/scalability)"
$PY -m sim.analytics.montecarlo --designs $DESIGNS --variants all --coas all --runs $RUNS --study production_official 2>&1 | tail -40
echo "== $(date) SUMMARY"
$PY scripts/summarize_study.py --studies production_official --out official 2>&1 | tail -10
$PY -m sim.analytics.rescore --study production_official 2>&1 | tail -12
echo "== $(date) ADAPTIVE RED (official)"
$PY scripts/adaptive_red.py --designs $DESIGNS --budget 16 --seeds 3 2>&1 | tail -12
echo "== $(date) DONE production_official"
