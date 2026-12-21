"""Read-only helper routes for the workstation UI (no simulation, no writes).

* ``GET /api/sensitivity/saved``        every saved sensitivity result in ``results/sensitivity/``
  (one file per design x method, e.g. ``baseline_balanced_sobol.json``), newest first, so the UI
  can show the Sobol bars next to an OAT tornado even when ``latest.json`` is an OAT study.
* ``GET /api/sensitivity/saved/{name}`` one of them (same shape as ``/api/sensitivity/latest``).
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from sim.core.schemas import REPO_ROOT

router = APIRouter()
_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")


def _sens_dir() -> Path:
    env = os.environ.get("FFS_RESULTS_DIR")
    return (Path(env) if env else REPO_ROOT / "results") / "sensitivity"


def _read(p: Path) -> dict[str, Any] | None:
    try:
        d = json.loads(p.read_text())
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and isinstance(d.get("params"), list) else None


@router.get("/api/sensitivity/saved")
def list_saved_sensitivity() -> list[dict[str, Any]]:
    rows = []
    for p in _sens_dir().glob("*.json"):
        if p.stem == "latest":
            continue
        d = _read(p)
        if d is None:
            continue
        rows.append({
            "name": p.stem, "design_id": d.get("design_id"), "method": d.get("method"),
            "baseline_score": d.get("baseline_score"), "n_params": len(d["params"]),
            "modified": datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds"),
        })
    rows.sort(key=lambda r: (r["modified"], r["name"]), reverse=True)
    return rows


@router.get("/api/sensitivity/saved/{name}")
def get_saved_sensitivity(name: str) -> dict[str, Any]:
    if not _NAME.match(name) or name == "latest":
        raise HTTPException(404, "unknown sensitivity result")
    d = _read(_sens_dir() / f"{name}.json")
    if d is None:
        raise HTTPException(404, f"no sensitivity result {name!r}")
    return d
