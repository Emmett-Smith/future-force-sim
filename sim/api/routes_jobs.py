"""Background job API: Monte Carlo, sensitivity and optimizer jobs (analytics-owned router).

Jobs run one at a time in a background thread (each job itself fans out over a process pool with
one worker per CPU core, so running two at once would only oversubscribe the machine). Progress is
exposed through ``GET /api/jobs/{id}`` and the WebSocket ``/ws/jobs/{id}``, which streams
``{"type": "progress", job_id, done, total, status, message}`` messages and ends with
``{"type": "done", job_id, status, result}`` (or ``{"type": "error", job_id, message}``).

Endpoints: ``POST /api/mc``, ``GET /api/jobs``, ``GET /api/jobs/{id}``, ``POST /api/jobs/{id}/cancel``,
``WS /ws/jobs/{id}``, ``GET /api/mc/latest``, ``POST /api/sensitivity``, ``GET /api/sensitivity/latest``,
``POST /api/optimize``, ``GET /api/optimize/latest``.

API Monte Carlo jobs store runs in the study ``api_<git short hash>`` so identical requests are served
from the resumable store, while a new commit of the model starts a fresh study.
"""

from __future__ import annotations

import asyncio
import threading
import traceback
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from sim.api.schema import JobCreated, JobOut, MCRequest, OptimizeRequest, SensitivityRequest

router = APIRouter()

TERMINAL = ("done", "error", "cancelled")


@dataclass
class Job:
    id: str
    kind: str
    status: str = "queued"
    done: int = 0
    total: int = 0
    message: str = ""
    result: dict[str, Any] | None = None
    created: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None

    def out(self, with_result: bool = True) -> JobOut:
        return JobOut(job_id=self.id, kind=self.kind, status=self.status, done=self.done, total=self.total,
                      message=self.message, result=self.result if with_result else None, created=self.created)

    def progress(self, done: int, total: int) -> None:
        self.done, self.total = int(done), int(total)


class JobManager:
    """Thread-based job runner. ``target(job) -> dict`` does the work and returns the result JSON."""

    def __init__(self, max_concurrent: int = 1) -> None:
        self.jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._slots = threading.Semaphore(max_concurrent)

    def submit(self, kind: str, target: Callable[[Job], dict[str, Any] | None]) -> Job:
        job = Job(id=uuid.uuid4().hex[:12], kind=kind)

        def runner() -> None:
            with self._slots:
                if job.cancel.is_set():
                    job.status = "cancelled"
                    return
                job.status = "running"
                try:
                    job.result = target(job)
                    job.status = "cancelled" if job.cancel.is_set() else "done"
                except Exception as exc:  # report, never kill the server
                    job.status = "error"
                    job.message = f"{type(exc).__name__}: {exc}"
                    job.result = {"traceback": traceback.format_exc(limit=10)}

        job.thread = threading.Thread(target=runner, name=f"job-{kind}-{job.id}", daemon=True)
        with self._lock:
            self.jobs[job.id] = job
        job.thread.start()
        return job

    def get(self, job_id: str) -> Job:
        job = self.jobs.get(job_id)
        if job is None:
            raise HTTPException(404, f"job {job_id} not found")
        return job

    def list(self) -> list[Job]:
        return sorted(self.jobs.values(), key=lambda j: j.created, reverse=True)


MANAGER = JobManager()


def _code_tag() -> str:
    """Short git HEAD hash (no subprocess); 'dev' if unavailable."""
    from sim.core.schemas import REPO_ROOT

    try:
        head = (REPO_ROOT / ".git" / "HEAD").read_text().strip()
        if head.startswith("ref:"):
            ref = REPO_ROOT / ".git" / head.split(" ", 1)[1]
            if ref.exists():
                return ref.read_text().strip()[:8]
            packed = REPO_ROOT / ".git" / "packed-refs"
            for line in packed.read_text().splitlines() if packed.exists() else []:
                if line.endswith(head.split(" ", 1)[1]):
                    return line[:8]
            return "dev"
        return head[:8]
    except OSError:
        return "dev"


def _ws_url(job_id: str) -> str:
    return f"/ws/jobs/{job_id}"


# --------------------------------------------------------------------------------------
# Monte Carlo
# --------------------------------------------------------------------------------------


@router.post("/api/mc", response_model=JobCreated)
def post_mc(req: MCRequest) -> JobCreated:
    from sim.analytics import montecarlo

    if not req.design_ids:
        raise HTTPException(400, "design_ids is empty")
    missing = [d for d in req.design_ids if montecarlo.find_design_path(d) is None]
    if missing:
        raise HTTPException(404, f"unknown design(s): {', '.join(missing)}")
    if req.n_runs < 1 or req.n_runs > 10_000:
        raise HTTPException(400, "n_runs must be in 1..10000")
    study = f"api_{_code_tag()}"

    def target(job: Job) -> dict[str, Any]:
        rep, res = montecarlo.run_study(
            req.design_ids, req.coa_ids, req.variants, req.n_runs, study=study, fidelity=req.fidelity,
            seed0=req.seed0, include_resilience=req.include_resilience, on_progress=job.progress,
            cancel_event=job.cancel, job_id=job.id,
        )
        job.message = (f"ran {rep.n_done}, reused {rep.n_skipped}, failed {rep.n_failed} "
                       f"({rep.runs_per_min:.0f} runs/min)")
        if rep.errors:
            job.message += f"; first error: {rep.errors[0]['error']}"
        return res.model_dump()

    job = MANAGER.submit("mc", target)
    return JobCreated(job_id=job.id, ws_url=_ws_url(job.id))


@router.get("/api/mc/latest")
def get_mc_latest() -> dict[str, Any]:
    from sim.analytics import results_db

    data = results_db.load_json(results_db.results_root() / "mc" / "latest.json")
    if data is None:
        raise HTTPException(404, "no Monte Carlo results yet")
    return data


@router.get("/api/mc/runs")
def list_mc_runs() -> list[dict[str, Any]]:
    """Every saved Monte Carlo result (newest first): run_id, study, scenario, who, when, designs."""
    from sim.analytics import results_db

    idx = results_db.load_json(results_db.results_root() / "mc" / "runs" / "index.json") or []
    return sorted(idx, key=lambda m: m.get("created", ""), reverse=True)


@router.get("/api/mc/runs/{run_id}")
def get_mc_run(run_id: str) -> dict[str, Any]:
    import re

    from sim.analytics import results_db

    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise HTTPException(422, "bad run id")
    data = results_db.load_json(results_db.results_root() / "mc" / "runs" / f"{run_id}.json")
    if data is None:
        raise HTTPException(404, f"no Monte Carlo run {run_id}")
    return data


# --------------------------------------------------------------------------------------
# Jobs
# --------------------------------------------------------------------------------------


@router.get("/api/jobs", response_model=list[JobOut])
def list_jobs() -> list[JobOut]:
    return [j.out(with_result=False) for j in MANAGER.list()]


@router.get("/api/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: str) -> JobOut:
    return MANAGER.get(job_id).out()


@router.post("/api/jobs/{job_id}/cancel", response_model=JobOut)
def cancel_job(job_id: str) -> JobOut:
    job = MANAGER.get(job_id)
    if job.status not in TERMINAL:
        job.cancel.set()
        job.message = "cancel requested"
    return job.out(with_result=False)


@router.websocket("/ws/jobs/{job_id}")
async def ws_job(ws: WebSocket, job_id: str) -> None:
    await ws.accept()
    job = MANAGER.jobs.get(job_id)
    if job is None:
        await ws.send_json({"type": "error", "job_id": job_id, "message": "job not found"})
        await ws.close()
        return
    try:
        last: tuple[Any, ...] | None = None
        while job.status not in TERMINAL:
            cur = (job.done, job.total, job.status, job.message)
            if cur != last:
                await ws.send_json({"type": "progress", "job_id": job.id, "done": job.done, "total": job.total,
                                    "status": job.status, "message": job.message})
                last = cur
            await asyncio.sleep(0.5)
        if job.status == "error":
            await ws.send_json({"type": "error", "job_id": job.id, "message": job.message})
        else:
            await ws.send_json({"type": "progress", "job_id": job.id, "done": job.done, "total": job.total,
                                "status": job.status, "message": job.message})
            await ws.send_json({"type": "done", "job_id": job.id, "status": job.status, "result": job.result})
        await ws.close()
    except WebSocketDisconnect:
        return


# --------------------------------------------------------------------------------------
# Sensitivity
# --------------------------------------------------------------------------------------


@router.post("/api/sensitivity", response_model=JobCreated)
def post_sensitivity(req: SensitivityRequest) -> JobCreated:
    try:
        from sim.analytics import sensitivity
    except ImportError as exc:  # pragma: no cover
        raise HTTPException(501, f"sensitivity analysis not available: {exc}") from exc
    from sim.analytics import montecarlo

    if montecarlo.find_design_path(req.design_id) is None:
        raise HTTPException(404, f"unknown design: {req.design_id}")

    def target(job: Job) -> dict[str, Any]:
        res = sensitivity.run_sensitivity(
            req.design_id, method=req.method, params=req.params, coas=req.coa_ids, n_base=req.n_base,
            runs_per_point=req.runs_per_point, on_progress=job.progress, cancel_event=job.cancel, job_id=job.id,
        )
        return res.model_dump()

    job = MANAGER.submit("sensitivity", target)
    return JobCreated(job_id=job.id, ws_url=_ws_url(job.id))


@router.get("/api/sensitivity/latest")
def get_sensitivity_latest() -> dict[str, Any]:
    from sim.analytics import results_db

    data = results_db.load_json(results_db.results_root() / "sensitivity" / "latest.json")
    if data is None:
        raise HTTPException(404, "no sensitivity results yet")
    return data


# --------------------------------------------------------------------------------------
# Optimizer
# --------------------------------------------------------------------------------------


@router.post("/api/optimize", response_model=JobCreated)
def post_optimize(req: OptimizeRequest) -> JobCreated:
    try:
        from sim.analytics import optimizer
    except ImportError as exc:  # pragma: no cover
        raise HTTPException(501, f"optimizer not available: {exc}") from exc

    def target(job: Job) -> dict[str, Any]:
        res = optimizer.run_optimizer(req, on_progress=job.progress, cancel_event=job.cancel, job_id=job.id)
        return res.model_dump()

    job = MANAGER.submit("optimize", target)
    return JobCreated(job_id=job.id, ws_url=_ws_url(job.id))


@router.get("/api/optimize/latest")
def get_optimize_latest() -> dict[str, Any]:
    from sim.analytics import results_db

    data = results_db.load_json(results_db.results_root() / "optimizer" / "latest.json")
    if data is None:
        raise HTTPException(404, "no optimizer results yet")
    return data
