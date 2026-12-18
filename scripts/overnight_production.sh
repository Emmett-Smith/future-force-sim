#!/usr/bin/env bash
# Overnight production run (Phase 7). Detached; logs to results/production.log.
set -u
cd "$(dirname "$0")/.."
PY=.venv/bin/python
DESIGNS=baseline_balanced,legacy_heavy,autonomy_max,sensor_strike_mesh
echo "== $(date) START production"
echo "== $(date) MC: 4 designs x 5 variants x 8 COAs x 6 seeds (+resilience/scalability)"
$PY -m sim.analytics.montecarlo --designs $DESIGNS --variants all --coas all --runs 6 --study production 2>&1 | tail -40
echo "== $(date) SENSITIVITY (OAT + Sobol top-k) on baseline_balanced"
$PY -m sim.analytics.sensitivity --design baseline_balanced --method both --runs 3 --sobol-runs 2 --n-base 16 --top-k 6 2>&1 | tail -30
echo "== $(date) ADAPTIVE RED (worst-case COA per design)"
$PY scripts/adaptive_red.py --designs $DESIGNS --budget 24 --seeds 4 2>&1 | tail -10
echo "== $(date) OPTIMIZER (robust objective, Pareto)"
$PY -m sim.analytics.optimizer --generations 10 --population 12 --runs-per-eval 4 --seed-designs $DESIGNS --name production 2>&1 | tail -30
echo "== $(date) MC on optimizer top designs"
TOP=$(ls results/optimizer/designs/*.yaml 2>/dev/null | head -5 | xargs -n1 basename 2>/dev/null | sed 's/.yaml$//' | paste -sd, -)
if [ -n "$TOP" ]; then $PY -m sim.analytics.montecarlo --designs $TOP --variants all --coas all --runs 4 --study production_top 2>&1 | tail -30; fi
echo "== $(date) EXPORTS"
$PY -m sim.analytics.export all 2>&1 | tail -10
$PY scripts/build_model_reference.py
echo "== $(date) DONE production"
