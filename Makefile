# Future Force Simulator
PY := .venv/bin/python
UV := uv
PORT ?= 8000
WEB_PORT ?= 5173

.PHONY: help setup dev api web test test-fast lint mc optimize sensitivity assumptions model-reference report clean

help:
	@echo "make setup | dev | api | web | test | test-fast | lint | mc | optimize | sensitivity | assumptions"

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

clean:
	rm -rf .pytest_cache .ruff_cache results/runs results/mc
