"""Analyst-workstation helper routes (frontend Wave 3 UX). Additive and backward compatible.

Everything here is read-only over files the rest of the system writes, except two small controls the
step-flow UI needs:

  GET  /api/scenarios                  -> list of scenario ids from scenario/*.yaml (+ which is active)
  POST /api/scenarios/active  {"id"}   -> switch the API process's default scenario (sets FF_SCENARIO
                                          in THIS process only; refuses while a job is running). Runs,
                                          Monte Carlo and every other route then use it, exactly as if
                                          the server had been started with FF_SCENARIO=<id>.
  GET  /api/scenario/provenance        -> the active scenario's provenance tags
                                          (source / note p.N / assumption / notional / rationale)
  GET  /api/params                     -> ModelParams assumption table (id, bounds, source/notional)
  POST /api/runs/expert                -> like POST /api/runs plus ``param_overrides`` (ModelParams)
  GET  /api/mc/studies                 -> list of Monte Carlo studies (results/mc/*/summary.json)
  GET  /api/mc/studies/{study}         -> MCResults of one study
  GET  /api/adaptive                   -> worst-case (adaptive) Red search results, results/adaptive*/*.json
"""

from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, HTTPException
from pydantic import BaseModel, Field

from sim.api.schema import RunCreated, RunRequest
from sim.core import catalog as cat
from sim.core.schemas import REPO_ROOT, ModelParams

router = APIRouter()

SCENARIO_DIR = REPO_ROOT / "scenario"
_SAFE = re.compile(r"^[A-Za-z0-9_.-]+$")


def _results_root() -> Path:
    env = os.environ.get("FFS_RESULTS_DIR")
    return Path(env) if env else REPO_ROOT / "results"


def _active_id() -> str:
    from sim.core.scenario_select import default_scenario_id

    return default_scenario_id()


def _scenario_files() -> list[Path]:
    out = []
    for p in sorted(SCENARIO_DIR.glob("*.yaml")):
        # scenario files are the ones that load as a ScenarioSpec; red_* / variants are not
        if p.stem.startswith(("red_", "variants")):
            continue
        out.append(p)
    return out


@router.get("/api/scenarios")
def list_scenarios() -> list[dict[str, Any]]:
    active = _active_id()
    rows = []
    for p in _scenario_files():
        try:
            s = cat.get_scenario(p.stem)
        except Exception as e:  # noqa: BLE001 - list what loads, flag what does not
            rows.append({"id": p.stem, "name": p.stem, "description": f"(does not load: {type(e).__name__})",
                         "notional": True, "official": False, "active": p.stem == active, "loads": False})
            continue
        prov = s.provenance or {}
        rows.append({
            "id": p.stem, "name": s.name, "description": s.description, "notional": bool(s.notional),
            "official": "official" in p.stem, "active": p.stem == active, "loads": True,
            "duration_h": s.duration_h, "standard_coa": s.standard_coa,
            "n_objectives": len(s.objectives), "n_phase_lines": len(s.phase_lines),
            "n_provenance": len(prov),
            "n_assumptions": sum(1 for v in prov.values() if v.assumption),
            "n_sourced": sum(1 for v in prov.values() if v.source and not v.assumption and not v.notional),
        })
    return rows


class ScenarioSelect(BaseModel):
    id: str


def _job_running() -> bool:
    try:
        from sim.api.routes_jobs import MANAGER
    except Exception:  # noqa: BLE001 - jobs router optional
        return False
    return any(j.status in ("queued", "running") for j in MANAGER.list())


@router.post("/api/scenarios/active")
def select_scenario(body: ScenarioSelect) -> dict[str, Any]:
    sid = body.id.strip()
    if not _SAFE.match(sid) or not (SCENARIO_DIR / f"{sid}.yaml").exists():
        raise HTTPException(404, f"unknown scenario {sid!r}")
    try:
        cat.get_scenario(sid)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, f"scenario {sid!r} does not load: {e}") from e
    if sid != _active_id() and _job_running():
        raise HTTPException(409, "a Monte Carlo / sensitivity / optimizer job is running; switch scenarios after it ends")
    os.environ["FF_SCENARIO"] = sid
    return {"active": sid}


@router.get("/api/scenario/provenance")
def scenario_provenance() -> dict[str, Any]:
    s = cat.get_scenario()
    rows = []
    for key, p in sorted((s.provenance or {}).items()):
        kind = "assumption" if p.assumption else "notional" if p.notional else "source"
        rows.append({"key": key, "kind": kind, **p.model_dump(mode="json")})
    return {"scenario_id": s.id, "notional": bool(s.notional), "items": rows}


@router.get("/api/params")
def model_params() -> list[dict[str, Any]]:
    return ModelParams.assumption_table()


class ExpertRunRequest(RunRequest):
    param_overrides: dict[str, float | bool] = Field(default_factory=dict)


@router.post("/api/runs/expert", response_model=RunCreated)
def post_expert_run(req: ExpertRunRequest = Body(...)) -> RunCreated:
    """Single replay run with ModelParams overrides (expert mode). Same validation as /api/runs."""
    from sim.api import routes_runs
    from sim.core.contracts import Fidelity, RunSpec
    from sim.core.schemas import ForceDesign

    fields = ModelParams.model_fields
    unknown = sorted(set(req.param_overrides) - set(fields))
    if unknown:
        raise HTTPException(422, f"unknown ModelParams field(s): {', '.join(unknown)}")
    try:
        ModelParams.model_validate({**ModelParams().model_dump(), **req.param_overrides})
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, f"invalid parameter override: {e}") from e
    s = routes_runs.scenario()
    if req.design is not None:
        try:
            design = ForceDesign.model_validate(req.design.get("design", req.design))
        except Exception as e:  # noqa: BLE001
            raise HTTPException(422, f"invalid inline design: {e}") from e
    elif req.design_id:
        try:
            design = cat.get_design(req.design_id)
        except KeyError as e:
            raise HTTPException(404, f"design {req.design_id!r} not found") from e
    else:
        raise HTTPException(422, "design_id or design is required")
    if req.coa_id not in cat.get_coas(s):
        raise HTTPException(422, f"unknown coa_id {req.coa_id!r}")
    if req.variant not in cat.get_variants():
        raise HTTPException(422, f"unknown variant {req.variant!r}")
    spec = RunSpec(design_id=req.design_id or design.id, coa_id=req.coa_id, variant=req.variant, seed=req.seed,
                   fidelity=Fidelity(req.fidelity), scenario_id=s.id, duration_h=req.duration_h,
                   record_frames=True, frame_interval_s=req.frame_interval_s,
                   param_overrides=dict(req.param_overrides), tag="expert_overrides")
    duration_s = (req.duration_h or s.duration_h) * 3600.0
    rec = routes_runs.RunRecord(uuid.uuid4().hex[:12], spec, design, duration_s, req.realtime_factor)
    routes_runs._register(rec)  # noqa: SLF001 - same package
    import threading

    threading.Thread(target=routes_runs._worker, args=(rec,), name=f"run-{rec.run_id}", daemon=True).start()  # noqa: SLF001
    return RunCreated(run_id=rec.run_id, ws_url=f"/ws/runs/{rec.run_id}")


def _read_json(p: Path) -> Any | None:
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return None


@router.get("/api/mc/studies")
def list_studies() -> list[dict[str, Any]]:
    root = _results_root() / "mc"
    rows = []
    for p in sorted(root.glob("*/summary.json")):
        d = _read_json(p)
        if not isinstance(d, dict) or not isinstance(d.get("designs"), list):
            continue
        rows.append({
            "study": p.parent.name, "created": d.get("created", ""), "n_runs_total": d.get("n_runs_total", 0),
            "designs": [x.get("design_id") for x in d["designs"] if isinstance(x, dict)],
            "variants": d.get("variants", []), "coas": d.get("coas", []),
        })
    rows.sort(key=lambda r: str(r["created"]), reverse=True)
    return rows


@router.get("/api/mc/studies/{study}")
def get_study(study: str) -> dict[str, Any]:
    if not _SAFE.match(study):
        raise HTTPException(404, "unknown study")
    d = _read_json(_results_root() / "mc" / study / "summary.json")
    if not isinstance(d, dict):
        raise HTTPException(404, f"no summary for study {study!r}")
    d.setdefault("study", study)
    return d


@router.get("/api/adaptive")
def list_adaptive() -> list[dict[str, Any]]:
    root = _results_root()
    rows = []
    for d in sorted([*root.glob("adaptive"), *root.glob("adaptive_*")]):
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.json")):
            x = _read_json(p)
            if not isinstance(x, dict) or "worst_score" not in x:
                continue
            rows.append({"set": d.name, "file": p.name, **{k: x.get(k) for k in (
                "design", "standard_coa", "standard_score", "worst_score", "worst_coa", "evaluations",
                "seeds_per_eval", "wall_s", "history")}})
    return rows
