# Future Force Simulator
PY := .venv/bin/python
UV := uv
PORT ?= 8000
WEB_PORT ?= 5173

.PHONY: help setup dev api web test test-fast lint mc optimize sensitivity assumptions model-reference report clean bench production-v2 summary

help:
	@echo "make setup | dev | api | web | test | test-fast | lint | mc | optimize | sensitivity | assumptions | bench | production-v2 | summary"

setup:
	test -d .venv || $(UV) venv --python 3.12 .venv
	$(UV) pip install --python $(PY) -e ".[dev]"
	cd web && npm install

dev:  ## backend + frontend together (Ctrl-C stops both)
	@trap 'kill 0' INT TERM; \
	$(PY) -m uvicorn sim.api.app:app --host 127.0.0.1 --port $(PORT) & \
	(cd web && npm run dev -- --port $(WEB_PORT)) & \
	wait

api:
	$(PY) -m uvicorn sim.api.app:app --host 127.0.0.1 --port $(PORT) --reload

web:
	cd web && npm run dev -- --port $(WEB_PORT)

test:
	$(PY) -m pytest -n auto

test-fast:
	$(PY) -m pytest -n auto -m "not slow"

lint:
	$(PY) -m ruff check sim tests

mc:  ## Monte Carlo: all sample designs x all variants x all COAs
	$(PY) -m sim.analytics.montecarlo --designs all --variants all --coas all --runs 20

optimize:  ## force-design optimizer (robust objective, Pareto front)
	$(PY) -m sim.analytics.optimizer --generations 20 --population 24

sensitivity:
	$(PY) -m sim.analytics.sensitivity --design baseline_balanced --method oat

assumptions:  ## regenerate ASSUMPTIONS.md from code + data
	$(PY) -m sim.analytics.export assumptions

model-reference:  ## assemble docs/MODEL_REFERENCE.md from docs/model_notes/
	$(PY) scripts/build_model_reference.py

bench:  ## aggregate-mode throughput benchmark (runs/min)
	$(PY) scripts/bench_aggregate.py

production-v2:  ## full wave-2 evidence pipeline (detached; log results/production_v2.log)
	nohup bash scripts/production_v2.sh > results/production_v2.log 2>&1 &

summary:  ## git-tracked summary tables for the v2 studies -> results/summary/v2/
	$(PY) scripts/summarize_study.py --studies production_v2,production_v2_top --out v2

clean:
	rm -rf .pytest_cache .ruff_cache results/runs results/mc
