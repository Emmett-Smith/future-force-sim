"""Single-run endpoints: launch a run in a background thread, stream frames over a WebSocket,
and serve frames / events / after-action review (AAR) afterwards.

Threading model: ``POST /api/runs`` starts a daemon thread that calls
``sim.core.engine.run(spec, design=..., on_frame=cb)``. The callback appends each frame to the run
record and forwards it to every WebSocket subscriber through ``loop.call_soon_threadsafe`` into an
``asyncio.Queue`` -- the event loop is never blocked. Late WebSocket joiners first receive the
buffered frames, then live ones. The registry keeps the last 20 runs in memory; every finished run
is also persisted to ``results/runs/<run_id>/`` (frames.json, events.jsonl, result.json) and can
be served from disk after eviction.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import asdict, is_dataclass
from enum import Enum
from typing import Any

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect

from sim.api.routes_scenario import scenario
from sim.api.schema import AAROut, RunCreated, RunOut, RunRequest
from sim.core import catalog as cat
from sim.core.contracts import Fidelity, RunSpec
from sim.core.schemas import REPO_ROOT, ForceDesign

router = APIRouter()
log = logging.getLogger(__name__)

RUNS_DIR = REPO_ROOT / "results" / "runs"
MAX_RUNS = 20
_REG: OrderedDict[str, RunRecord] = OrderedDict()
_REG_LOCK = threading.Lock()
_RUN_SLOTS = threading.BoundedSemaphore(2)  # concurrent engine runs


def _engine_run(spec: RunSpec, design: ForceDesign | None = None, on_frame: Any = None) -> Any:
    """Indirection so tests can monkeypatch the engine."""
    from sim.core.engine import run

    return run(spec, design=design, on_frame=on_frame)


def _jsonable(v: Any) -> Any:
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, Enum):
        return v.value
    if isinstance(v, dict):
        return {str(k.value if isinstance(k, Enum) else k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, (set, frozenset)):
        return sorted(_jsonable(x) for x in v)
    if is_dataclass(v) and not isinstance(v, type):
        return _jsonable(asdict(v))
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        return _jsonable(v.item())
    if hasattr(v, "model_dump"):
        return v.model_dump(mode="json")
    return v


class RunRecord:
    def __init__(self, run_id: str, spec: RunSpec, design: ForceDesign | None, duration_s: float,
                 realtime_factor: float = 0.0) -> None:
        self.run_id = run_id
        self.spec = spec
        self.design = design
        self.duration_s = max(duration_s, 1.0)
        self.realtime_factor = realtime_factor
        self.status = "queued"
        self.progress = 0.0
        self.frames: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.metrics: dict[str, Any] | None = None
        self.score: dict[str, Any] | None = None
        self.error: str | None = None
        self.terminal: dict[str, Any] | None = None  # done/error message once finished
        self.lock = threading.Lock()
        self.subs: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = []

    def spec_dict(self) -> dict[str, Any]:
        return _jsonable(asdict(self.spec))

    def publish_locked(self, msg: dict[str, Any]) -> None:
        for loop, q in list(self.subs):
            try:
                loop.call_soon_threadsafe(q.put_nowait, msg)
            except RuntimeError:  # loop closed
                self.subs.remove((loop, q))

    def out(self) -> RunOut:
        return RunOut(run_id=self.run_id, status=self.status, spec=self.spec_dict(), progress=self.progress,
                      score=self.score, metrics=self.metrics, n_events=len(self.events),
                      n_frames=len(self.frames), error=self.error)


def _register(rec: RunRecord) -> None:
    with _REG_LOCK:
        _REG[rec.run_id] = rec
        while len(_REG) > MAX_RUNS:
            oldest = next(iter(_REG))
            if _REG[oldest].status in ("queued", "running"):
                break
            _REG.popitem(last=False)


def _score(result: Any, design: ForceDesign | None) -> dict[str, Any] | None:
    try:
        from sim.analytics.scoring import score_run
    except Exception:  # noqa: BLE001 - analytics optional
        return None
    try:
        sb = score_run(result, design, scenario())
        return {"total": float(sb.total), "win": bool(sb.win),
                "criteria": [{"key": c.key, "name": c.name, "weight": c.weight, "score": float(c.score),
                              "submetrics": _jsonable(dict(c.submetrics))} for c in sb.criteria.values()]}
    except Exception as e:  # noqa: BLE001
        log.warning("scoring failed: %s", e)
        return None


def _persist(rec: RunRecord, extra: dict[str, Any]) -> None:
    try:
        d = RUNS_DIR / rec.run_id
        d.mkdir(parents=True, exist_ok=True)
        (d / "frames.json").write_text(json.dumps(rec.frames, separators=(",", ":")))
        with open(d / "events.jsonl", "w") as f:
            for e in rec.events:
                f.write(json.dumps(e, sort_keys=True, separators=(",", ":")) + "\n")
        res = {"run_id": rec.run_id, "status": rec.status, "spec": rec.spec_dict(), "metrics": rec.metrics,
               "score": rec.score, "error": rec.error, **extra}
        (d / "result.json").write_text(json.dumps(_jsonable(res), indent=1))
    except OSError as e:
        log.warning("could not persist run %s: %s", rec.run_id, e)


def _worker(rec: RunRecord) -> None:
    spec = rec.spec
    with _RUN_SLOTS:
        rec.status = "running"
        pace = spec.frame_interval_s / rec.realtime_factor if rec.realtime_factor > 0 else 0.0

        def on_frame(frame: dict[str, Any]) -> None:
            f = _jsonable(frame)
            with rec.lock:
                rec.frames.append(f)
                rec.progress = min(1.0, float(f.get("t", 0.0) or 0.0) / rec.duration_s)
                rec.publish_locked({"type": "frame", "data": f})
            if pace:
                time.sleep(pace)

        try:
            result = _engine_run(spec, design=rec.design, on_frame=on_frame)
            events = [e.to_record() for e in getattr(result, "events", [])]
            metrics = _jsonable(asdict(result.metrics)) if result.metrics is not None else None
            score = _score(result, rec.design)
            with rec.lock:
                if not rec.frames and getattr(result, "frames", None):  # engine did not stream
                    for fr in result.frames:
                        f = _jsonable(fr)
                        rec.frames.append(f)
                        rec.publish_locked({"type": "frame", "data": f})
                rec.events, rec.metrics, rec.score = events, metrics, score
                rec.status, rec.progress = "done", 1.0
                rec.terminal = {"type": "done", "data": {
                    "run_id": rec.run_id, "score": score, "metrics": metrics, "n_events": len(events),
                    "n_frames": len(rec.frames), "event_hash": getattr(result, "event_hash", ""),
                    "wall_time_s": getattr(result, "wall_time_s", 0.0)}}
                rec.publish_locked(rec.terminal)
            _persist(rec, {"event_hash": getattr(result, "event_hash", ""),
                           "wall_time_s": getattr(result, "wall_time_s", 0.0),
                           "n_ticks": getattr(result, "n_ticks", 0)})
        except Exception as e:  # noqa: BLE001 - report to clients
            log.exception("run %s failed", rec.run_id)
            with rec.lock:
                rec.status, rec.error = "error", f"{type(e).__name__}: {e}"
                rec.terminal = {"type": "error", "data": {"run_id": rec.run_id, "message": rec.error}}
                rec.publish_locked(rec.terminal)
            _persist(rec, {})


# ---- endpoints -----------------------------------------------------------------------
@router.post("/api/runs", response_model=RunCreated)
def post_run(req: RunRequest) -> RunCreated:
    s = scenario()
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
        except Exception as e:  # noqa: BLE001
            raise HTTPException(422, f"design {req.design_id!r} invalid: {e}") from e
    else:
        raise HTTPException(422, "design_id or design is required")
    if req.coa_id not in cat.get_coas(s):
        raise HTTPException(422, f"unknown coa_id {req.coa_id!r}")
    if req.variant not in cat.get_variants():
        raise HTTPException(422, f"unknown variant {req.variant!r}")
    spec = RunSpec(design_id=req.design_id or design.id, coa_id=req.coa_id, variant=req.variant, seed=req.seed,
                   fidelity=Fidelity(req.fidelity), scenario_id=s.id, duration_h=req.duration_h,
                   record_frames=True, frame_interval_s=req.frame_interval_s)
    duration_s = (req.duration_h or s.duration_h) * 3600.0
    rec = RunRecord(uuid.uuid4().hex[:12], spec, design, duration_s, req.realtime_factor)
    _register(rec)
    threading.Thread(target=_worker, args=(rec,), name=f"run-{rec.run_id}", daemon=True).start()
    return RunCreated(run_id=rec.run_id, ws_url=f"/ws/runs/{rec.run_id}")


def _from_disk(run_id: str) -> dict[str, Any] | None:
    if not run_id.isalnum():
        return None
    d = RUNS_DIR / run_id
    if not (d / "result.json").exists():
        return None
    res = json.loads((d / "result.json").read_text())
    frames = json.loads((d / "frames.json").read_text()) if (d / "frames.json").exists() else []
    events = []
    if (d / "events.jsonl").exists():
        events = [json.loads(line) for line in (d / "events.jsonl").read_text().splitlines() if line.strip()]
    return {"result": res, "frames": frames, "events": events}


def _lookup(run_id: str) -> tuple[RunRecord | None, dict[str, Any] | None]:
    with _REG_LOCK:
        rec = _REG.get(run_id)
    if rec is not None:
        return rec, None
    disk = _from_disk(run_id)
    if disk is None:
        raise HTTPException(404, f"run {run_id!r} not found")
    return None, disk


@router.get("/api/runs/{run_id}", response_model=RunOut)
def get_run(run_id: str) -> RunOut:
    rec, disk = _lookup(run_id)
    if rec is not None:
        with rec.lock:
            return rec.out()
    r = disk["result"]  # type: ignore[index]
    return RunOut(run_id=run_id, status=r.get("status", "done"), spec=r.get("spec", {}), progress=1.0,
                  score=r.get("score"), metrics=r.get("metrics"), n_events=len(disk["events"]),  # type: ignore[index]
                  n_frames=len(disk["frames"]), error=r.get("error"))  # type: ignore[index]


@router.get("/api/runs/{run_id}/frames")
def get_frames(run_id: str) -> list[dict[str, Any]]:
    rec, disk = _lookup(run_id)
    if rec is not None:
        with rec.lock:
            return list(rec.frames)
    return disk["frames"]  # type: ignore[index]


def _filter_events(events: list[dict[str, Any]], type: str | None, side: str | None) -> list[dict[str, Any]]:
    out = events
    if type:
        types = set(type.split(","))
        out = [e for e in out if e["type"] in types]
    if side:
        out = [e for e in out if e.get("side") == side]
    return out


@router.get("/api/runs/{run_id}/events")
def get_events(run_id: str, type: str | None = None, side: str | None = None,
               limit: int = Query(1000, ge=1, le=100000), offset: int = Query(0, ge=0)) -> list[dict[str, Any]]:
    rec, disk = _lookup(run_id)
    events = rec.events if rec is not None else disk["events"]  # type: ignore[index]
    return _filter_events(events, type, side)[offset: offset + limit]


@router.get("/api/runs/{run_id}/aar", response_model=AAROut)
def get_aar(run_id: str) -> AAROut:
    rec, disk = _lookup(run_id)
    if rec is not None:
        if rec.status in ("queued", "running"):
            raise HTTPException(409, "run not finished")
        return build_aar(run_id, rec.events, rec.metrics or {}, rec.frames, rec.spec_dict(), rec.score)
    r = disk["result"]  # type: ignore[index]
    return build_aar(run_id, disk["events"], r.get("metrics") or {}, disk["frames"], r.get("spec", {}),  # type: ignore[index]
                     r.get("score"))


@router.websocket("/ws/runs/{run_id}")
async def ws_run(ws: WebSocket, run_id: str) -> None:
    await ws.accept()
    with _REG_LOCK:
        rec = _REG.get(run_id)
    if rec is None:
        await ws.send_json({"type": "error", "data": {"run_id": run_id, "message": "unknown run"}})
        await ws.close()
        return
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()
    with rec.lock:
        backlog = list(rec.frames)
        terminal = rec.terminal
        if terminal is None:
            rec.subs.append((loop, q))
        meta = {"run_id": run_id, "status": rec.status, "spec": rec.spec_dict(), "duration_s": rec.duration_s,
                "frame_interval_s": rec.spec.frame_interval_s, "scenario_id": rec.spec.scenario_id}
    try:
        await ws.send_json({"type": "meta", "data": meta})
        for f in backlog:
            await ws.send_json({"type": "frame", "data": f})
        if terminal is not None:
            await ws.send_json(terminal)
        else:
            while True:
                msg = await q.get()
                await ws.send_json(msg)
                if msg["type"] in ("done", "error"):
                    break
        await ws.close()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        with rec.lock:
            if (loop, q) in rec.subs:
                rec.subs.remove((loop, q))


# ---- AAR -------------------------------------------------------------------------------
_KEY_WEIGHT = {"ObjectiveStatus": 100, "UnitCulminated": 90, "PhaseLineCrossed": 80, "DecisionPoint": 75,
               "Destroyed": 60, "CommsLost": 30, "EffectStarted": 25, "ScenarioEnd": 20}


def _hms(t: float) -> str:
    t = int(t or 0)
    return f"T+{t // 3600:02d}:{(t % 3600) // 60:02d}"


def build_aar(run_id: str, events: list[dict[str, Any]], metrics: dict[str, Any], frames: list[dict[str, Any]],
              spec: dict[str, Any], score: dict[str, Any] | None = None) -> AAROut:
    """Automatic after-action summary from the event log + metrics (plain markdown)."""
    side_of: dict[str, str] = {}
    name_of: dict[str, str] = {}
    for fr in frames[:1] + frames[-1:]:
        for e in fr.get("entities", []):
            side_of.setdefault(e["id"], e.get("side", ""))
            name_of.setdefault(e["id"], e.get("name", e["id"]))

    def nm(eid: str | None) -> str:
        return name_of.get(eid or "", eid or "?")

    losses: dict[str, dict[str, int]] = {}
    for e in events:
        if e["type"] in ("Damaged", "Destroyed"):
            side = side_of.get(e.get("target") or "", "") or ("red" if e.get("side") == "blue" else "blue")
            L = losses.setdefault(side, {"platforms": 0, "personnel": 0, "units_destroyed": 0})
            L["platforms"] += int(e["data"].get("killed", 0) or 0)
            L["personnel"] += int(e["data"].get("personnel_lost", 0) or 0)
            if e["type"] == "Destroyed":
                L["units_destroyed"] += 1
    objs = [e for e in events if e["type"] == "ObjectiveStatus"]
    pls = [e for e in events if e["type"] == "PhaseLineCrossed"]
    dps = [{"t": e["t"], "decision_point": e["data"].get("decision_point"), "option": e["data"].get("option"),
            "authority": e["data"].get("authority")} for e in events if e["type"] == "DecisionPoint"]
    culm_t = metrics.get("red_culminated_t")

    # key moments: weighted importance, first detection / first engagement per side
    cands: list[tuple[float, dict[str, Any]]] = []
    seen_first: set[tuple[str, str | None]] = set()
    for e in events:
        w = _KEY_WEIGHT.get(e["type"], 0)
        if e["type"] in ("Detected", "Engaged") and (e["type"], e.get("side")) not in seen_first:
            seen_first.add((e["type"], e.get("side")))
            w = 55
        if w:
            cands.append((w, e))
    cands.sort(key=lambda we: (-we[0], we[1]["t"], we[1]["seq"]))
    top = sorted([e for _, e in cands[:10]], key=lambda e: (e["t"], e["seq"]))

    def title(e: dict[str, Any]) -> tuple[str, str]:
        d, ty = e["data"], e["type"]
        if ty == "ObjectiveStatus":
            return f"{d.get('objective')} now held by {d.get('controller')}", ""
        if ty == "PhaseLineCrossed":
            return f"{(e.get('side') or 'red').capitalize()} crossed {d.get('phase_line')}", nm(e.get("actor"))
        if ty == "DecisionPoint":
            return f"Decision point {d.get('decision_point')}: {d.get('option')}", f"authority {d.get('authority')}"
        if ty == "UnitCulminated":
            return f"{nm(e.get('actor') or e.get('target'))} culminated", f"strength {d.get('strength')}"
        if ty == "Destroyed":
            return f"{nm(e.get('target'))} destroyed", f"by {nm(e.get('actor'))} ({d.get('cause')})"
        if ty == "Detected":
            return f"First {e.get('side')} detection: {nm(e.get('target'))}", f"by {nm(e.get('actor'))}"
        if ty == "Engaged":
            return f"First {e.get('side')} engagement", f"{nm(e.get('actor'))} -> {nm(e.get('target'))} ({d.get('kind')})"
        if ty == "CommsLost":
            return f"{nm(e.get('actor') or e.get('target'))} lost comms", str(d.get("cause", ""))
        if ty == "EffectStarted":
            return f"{d.get('kind')} effect started", str(d.get("effect", ""))
        return ty, ""

    key_moments = []
    for e in top:
        t_, det = title(e)
        key_moments.append({"t": e["t"], "title": t_, "detail": det, "event_seq": e["seq"], "type": e["type"]})

    md = [f"# After-Action Review - run {run_id}", ""]
    md.append(f"Design **{spec.get('design_id')}** vs Red COA **{spec.get('coa_id')}**, variant "
              f"`{spec.get('variant')}`, seed {spec.get('seed')}, {spec.get('fidelity')} fidelity.")
    if score:
        md.append(f"\n**Score {score.get('total', 0):.1f} / 100 - {'WIN' if score.get('win') else 'not a win'}**")
    md += ["", "## Outcome"]
    fin = metrics.get("objective_final") or {}
    if fin:
        md.append("Objectives at end: " + ", ".join(f"{k}: {v}" for k, v in sorted(fin.items())))
    md.append(f"- Red furthest penetration: {metrics.get('red_max_penetration_m', 0) / 1000:.1f} km "
              f"({100 * (metrics.get('red_penetration_frac') or 0):.0f}% of the way to Camp Oland)")
    md.append(f"- Red culminated: {_hms(culm_t) if culm_t is not None else 'no'}")
    md += ["", "## Losses", "| Side | Platforms | Personnel | Units destroyed |", "|---|---|---|---|"]
    for side in sorted(losses):
        L = losses[side]
        md.append(f"| {side} | {L['platforms']} | {L['personnel']} | {L['units_destroyed']} |")
    if not losses:
        md.append("| - | 0 | 0 | 0 |")
    md += ["", "## Objective control changes"]
    md += [f"- {_hms(e['t'])} {e['data'].get('objective')} -> {e['data'].get('controller')}" for e in objs] or ["- none"]
    md += ["", "## Phase-line crossings"]
    md += [f"- {_hms(e['t'])} {e['data'].get('phase_line')} by {nm(e.get('actor'))}" for e in pls] or ["- none"]
    md += ["", "## Decision points fired"]
    md += [f"- {_hms(d['t'])} {d['decision_point']}: {d['option']} ({d['authority']})" for d in dps] or ["- none"]
    md += ["", "## Key moments"]
    md += [f"{i + 1}. {_hms(k['t'])} - {k['title']}" + (f" ({k['detail']})" if k["detail"] else "")
           for i, k in enumerate(key_moments)] or ["- none"]
    return AAROut(run_id=run_id, markdown="\n".join(md), key_moments=key_moments, red_culminated_t=culm_t,
                  decision_points=dps, losses=losses)
