#!/usr/bin/env bash
# Wave-2 production run (DECISIONS D-019). Same protocol as overnight_production.sh, after the model-integrity
# fixes (autonomy split by side, uncrewed reliability, logistics resupply, comms cadence). Adds the hybrid design,
# adaptive Red against optimizer designs, and an optimizer run seeded with the hybrid. Logs to
# results/production_v2.log. v1 results (study "production") are kept for comparison.
# Usage: nohup bash scripts/production_v2.sh > results/production_v2.log 2>&1 &
set -u
cd "$(dirname "$0")/.."
PY=.venv/bin/python
DESIGNS=baseline_balanced,legacy_heavy,autonomy_max,sensor_strike_mesh,hybrid_resilient
RUNS=${RUNS:-6}
TOP_RUNS=${TOP_RUNS:-3}
echo "== $(date) START production_v2"
echo "== $(date) MC: 5 designs x 5 variants x 8 COAs x $RUNS seeds (+resilience/scalability)"
$PY -m sim.analytics.montecarlo --designs $DESIGNS --variants all --coas all --runs $RUNS --study production_v2 2>&1 | tail -40
echo "== $(date) SENSITIVITY (OAT + Sobol top-k) on baseline_balanced"
$PY -m sim.analytics.sensitivity --design baseline_balanced --method both --runs 3 --sobol-runs 2 --n-base 16 --top-k 6 2>&1 | tail -30
echo "== $(date) SENSITIVITY (OAT) on hybrid_resilient"
$PY -m sim.analytics.sensitivity --design hybrid_resilient --method oat --runs 3 2>&1 | tail -15
echo "== $(date) ADAPTIVE RED (worst-case COA per design, incl. v1 optimizer designs 03 and 05)"
$PY scripts/adaptive_red.py --designs $DESIGNS,opt_production_03,opt_production_05 --budget 24 --seeds 4 2>&1 | tail -12
echo "== $(date) OPTIMIZER v2 (robust objective, Pareto; seeded with all 5 designs)"
$PY -m sim.analytics.optimizer --generations 10 --population 12 --runs-per-eval 4 --seed-designs $DESIGNS --name production_v2 2>&1 | tail -30
echo "== $(date) MC on v2 optimizer top designs"
TOP=$(ls results/optimizer/designs/opt_production_v2_*.yaml 2>/dev/null | head -5 | xargs -n1 basename 2>/dev/null | sed 's/.yaml$//' | paste -sd, -)
if [ -n "$TOP" ]; then
  $PY -m sim.analytics.montecarlo --designs $TOP --variants all --coas all --runs $TOP_RUNS --study production_v2_top 2>&1 | tail -30
  TOP2=$(echo "$TOP" | cut -d, -f1-2)
  echo "== $(date) ADAPTIVE RED on v2 optimizer top-2: $TOP2"
  $PY scripts/adaptive_red.py --designs $TOP2 --budget 24 --seeds 4 2>&1 | tail -6
fi
echo "== $(date) MC production_v2 refresh (resumable: skips completed runs; makes it the 'latest' study for exports)"
$PY -m sim.analytics.montecarlo --designs $DESIGNS --variants all --coas all --runs $RUNS --study production_v2 2>&1 | tail -5
echo "== $(date) EXPORTS"
$PY -m sim.analytics.export all 2>&1 | tail -10
$PY scripts/build_model_reference.py
echo "== $(date) DONE production_v2"
