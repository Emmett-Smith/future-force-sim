#!/usr/bin/env python
"""Export a static, read-only copy of the API for the GitHub Pages viewer (web/ built with VITE_VIEWER=1).

How it works (plain language): the FastAPI app is started in-process (fastapi TestClient, no server,
no port) with FF_SCENARIO=official, every GET route the viewer needs is called, and each response is
written to a file whose path mirrors the URL. The web client in viewer mode reads those files instead
of calling /api (see web/src/api/viewer.ts for the exact mapping, which must match ``static_path``):

    /api/designs                    -> <out>/api/designs/index.json
    /api/designs/autonomy_max       -> <out>/api/designs/autonomy_max/index.json
    /api/scenario/terrain.png       -> <out>/api/scenario/terrain.png     (last segment has a file extension)

Results come from a small committed snapshot (``results/summary/viewer_snapshot``, a mini results root:
the official production Monte Carlo study, translation-loss and optimizer-confirm studies, sensitivity,
the official optimizer front + its designs, the official worst-case Red search, thesis figures), because
results/mc etc. are git-ignored and CI cannot see them. ``--refresh-snapshot`` rebuilds that snapshot
from the local results/ tree (run it on the machine that ran the studies, then commit it).

Replays are generated fresh (deterministic engine, fixed seed) for the top designs of the production
study against the scenario's standard Red COA, then stored in a compact delta format
(``ffs-replay-v1`` frames, ``ffs-events-v1`` events) that the viewer expands in the browser.

Usage:
    python scripts/export_static.py                       # -> web/.viewer-data (served at <base>data/)
    python scripts/export_static.py --refresh-snapshot    # first refresh the committed results snapshot
    python scripts/export_static.py --replays 0           # skip replays (fast)
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "results" / "summary" / "viewer_snapshot"
DEFAULT_OUT = ROOT / "web" / ".viewer-data"
SCENARIO = "official"
FILE_EXTS = {"png", "csv", "md", "svg", "jpg", "jpeg", "yaml", "xlsx", "pptx", "json"}

# Studies copied into the snapshot (first existing production study becomes mc/latest).
PRODUCTION_STUDIES = ("production_official_v4", "production_official_v3")
EXTRA_STUDIES = ("translation_official", "opt_official_v4_confirm", "opt_official_confirm")
# Optimizer fronts, newest first (the first that exists becomes optimizer/latest).
OPTIMIZER_RUNS = ("official_v4", "official")


# ---------------------------------------------------------------------------------------------------
# URL -> file mapping (mirror of web/src/api/viewer.ts staticDataPath)
# ---------------------------------------------------------------------------------------------------
def static_path(out: Path, url: str) -> Path:
    path = url.split("?", 1)[0].lstrip("/")
    last = path.rsplit("/", 1)[-1]
    if "." in last and last.rsplit(".", 1)[-1].lower() in FILE_EXTS:
        return out / path
    return out / path / "index.json"


def write_json(p: Path, data: Any) -> int:
    p.parent.mkdir(parents=True, exist_ok=True)
    txt = json.dumps(data, separators=(",", ":"), allow_nan=False)
    p.write_text(txt)
    return len(txt)


# ---------------------------------------------------------------------------------------------------
# Compact replay encoding
# ---------------------------------------------------------------------------------------------------
# Lists of dicts inside a frame, with the fields that identify one element across frames.
KEYED_LISTS: dict[str, tuple[str, ...]] = {
    "entities": ("id",),
    "links": ("a", "b", "kind"),
    "sensor_footprints": ("id", "kind"),
    "effects": ("id",),
}


def _r(v: Any) -> Any:
    """Round floats for transport: 0.1 m for coordinates-sized values, 3 decimals otherwise."""
    if isinstance(v, float):
        if not math.isfinite(v):
            return None
        out = round(v, 1) if abs(v) >= 100 else round(v, 3)
        return int(out) if out == int(out) and abs(out) < 2**53 else out
    if isinstance(v, list):
        return [_r(x) for x in v]
    if isinstance(v, dict):
        return {k: _r(x) for k, x in v.items()}
    return v


def _identity(el: dict[str, Any], keys: tuple[str, ...], seen: dict[tuple, int]) -> tuple:
    base = tuple(json.dumps(el.get(k), sort_keys=True) for k in keys)
    n = seen.get(base, 0)
    seen[base] = n + 1
    return (*base, n)


def compact_frames(frames: list[dict[str, Any]]) -> dict[str, Any]:
    """Encode frames as: per keyed list, a table of items (fields that never change for any item) plus
    per-frame delta rows [item_index, *dynamic_values] for items that appeared or changed and a list of
    item indices that disappeared; every other frame field is stored only at the frames where it changes.
    Floats are rounded (see _r). ``expand_frames`` is the exact inverse (up to that rounding)."""
    frames = [_r(f) for f in frames]
    out: dict[str, Any] = {"format": "ffs-replay-v1", "n": len(frames), "t": [f.get("t", 0) for f in frames],
                           "lists": {}, "changes": {}}
    for name, keys in KEYED_LISTS.items():
        if not all(isinstance(f.get(name), list) and all(isinstance(e, dict) for e in f[name]) for f in frames):
            continue
        ids: dict[tuple, int] = {}
        first: list[dict[str, Any]] = []
        per_frame: list[list[tuple[int, dict[str, Any]]]] = []
        varying: set[str] = set()
        fields: list[str] = []
        for f in frames:
            seen: dict[tuple, int] = {}
            rows = []
            for el in f[name]:
                ident = _identity(el, keys, seen)
                if ident not in ids:
                    ids[ident] = len(first)
                    first.append(el)
                idx = ids[ident]
                ref = first[idx]
                for k, v in el.items():
                    if k not in fields:
                        fields.append(k)
                    if k not in varying and ref.get(k, "\0missing") != v:
                        varying.add(k)
                for k in ref:
                    if k not in el:
                        varying.add(k)
                rows.append((idx, el))
            per_frame.append(rows)
        dyn = [k for k in fields if k in varying]
        items = [{k: v for k, v in el.items() if k not in varying} for el in first]
        enc_frames: list[list[Any]] = []
        prev: dict[int, list[Any]] = {}
        for rows in per_frame:
            cur: dict[int, list[Any]] = {}
            changed = []
            for idx, el in rows:
                vals = [el.get(k) for k in dyn]
                cur[idx] = vals
                if prev.get(idx) != vals:
                    changed.append([idx, *vals])
            gone = [i for i in prev if i not in cur]
            enc_frames.append([changed, gone])
            prev = cur
        out["lists"][name] = {"key": list(keys), "dyn": dyn, "items": items, "frames": enc_frames}
    other = sorted({k for f in frames for k in f} - set(out["lists"]) - {"t"})
    for k in other:
        pts: list[list[Any]] = []
        last: Any = "\0none"
        for i, f in enumerate(frames):
            v = f.get(k)
            if v != last:
                pts.append([i, v])
                last = v
        out["changes"][k] = pts
    return out


def expand_frames(c: dict[str, Any]) -> list[dict[str, Any]]:
    """Inverse of compact_frames (reference implementation; the browser uses web/src/api/viewer.ts)."""
    n = c["n"]
    frames: list[dict[str, Any]] = [{"t": c["t"][i]} for i in range(n)]
    for name, L in c["lists"].items():
        state: dict[int, list[Any]] = {}
        for i, (changed, gone) in enumerate(L["frames"]):
            for g in gone:
                state.pop(g, None)
            for row in changed:
                idx = row[0]
                if idx in state:
                    state[idx] = row[1:]
                else:
                    state[idx] = row[1:]
            frames[i][name] = [{**L["items"][idx], **{k: v for k, v in zip(L["dyn"], vals)}}
                               for idx, vals in state.items()]
    for k, pts in c["changes"].items():
        j = 0
        cur: Any = None
        for i in range(n):
            while j < len(pts) and pts[j][0] <= i:
                cur = pts[j][1]
                j += 1
            frames[i][k] = cur
    return frames


def compact_events(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Column-oriented events: one header of column names, event types as indices into a table."""
    cols = sorted({k for e in events for k in e} - {"type"})
    types: list[str] = []
    tix: dict[str, int] = {}
    rows = []
    for e in events:
        t = str(e.get("type", ""))
        if t not in tix:
            tix[t] = len(types)
            types.append(t)
        rows.append([tix[t], *[_r(e.get(k)) for k in cols]])
    return {"format": "ffs-events-v1", "cols": cols, "types": types, "rows": rows}


# ---------------------------------------------------------------------------------------------------
# Snapshot of results (committed, so CI can export without the git-ignored results/ tree)
# ---------------------------------------------------------------------------------------------------
def refresh_snapshot(src: Path = ROOT / "results", dst: Path = SNAPSHOT) -> None:
    def cp(rel_src: str, rel_dst: str | None = None) -> None:
        s = src / rel_src
        if s.exists():
            d = dst / (rel_dst or rel_src)
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, d)

    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    prod = next((s for s in PRODUCTION_STUDIES if (src / "mc" / s / "summary.json").exists()), None)
    if prod is None:
        raise SystemExit(f"no production study summary under {src / 'mc'} ({', '.join(PRODUCTION_STUDIES)})")
    for s in (prod, *EXTRA_STUDIES):
        cp(f"mc/{s}/summary.json")
    cp(f"mc/{prod}/summary.json", "mc/latest.json")
    for p in sorted((src / "sensitivity").glob("*.json")):
        cp(f"sensitivity/{p.name}")
    opt = next((o for o in OPTIMIZER_RUNS if (src / "optimizer" / f"{o}.json").exists()), None)
    cp(f"optimizer/{opt}.json", "optimizer/latest.json") if opt else cp("optimizer/latest.json")
    for p in sorted((src / "optimizer" / "designs").glob("opt_official_*.yaml")):
        cp(f"optimizer/designs/{p.name}")
    for p in sorted((src / "adaptive_official").glob("*.json")):
        cp(f"adaptive_official/{p.name}")
    for p in sorted((src / "figures").glob("*")):
        if p.suffix in (".png", ".svg", ".json"):
            cp(f"figures/{p.name}")
    (dst / "README.md").write_text(
        "# Viewer snapshot (generated: `python scripts/export_static.py --refresh-snapshot`)\n\n"
        "A mini results root (same layout as results/) read by scripts/export_static.py through\n"
        f"FFS_RESULTS_DIR so CI can build the GitHub Pages viewer. Production study: `{prod}`;\n"
        f"optimizer front: `{opt or 'latest'}`.\n"
        "Do not edit by hand.\n")
    total = sum(p.stat().st_size for p in dst.rglob("*") if p.is_file())
    print(f"snapshot: {dst.relative_to(ROOT)} ({total / 1e6:.2f} MB, production study {prod})")


# ---------------------------------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------------------------------
def _setup_env(results_dir: Path, runs_dir: Path) -> Any:
    os.environ["FF_SCENARIO"] = SCENARIO
    os.environ["FFS_RESULTS_DIR"] = str(results_dir)
    os.environ.setdefault("MPLBACKEND", "Agg")
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from sim.api import routes_runs

    routes_runs.RUNS_DIR = runs_dir  # never write replay runs into the repo's results/runs
    from fastapi.testclient import TestClient

    from sim.api.app import create_app

    return TestClient(create_app())


class Exporter:
    def __init__(self, client: Any, out: Path) -> None:
        self.c = client
        self.out = out
        self.bytes = 0
        self.files = 0
        self.skipped: list[str] = []

    def get(self, url: str, required: bool = False) -> Any:
        r = self.c.get(url)
        if r.status_code != 200:
            msg = f"{url} -> HTTP {r.status_code}: {r.text[:160]}"
            if required:
                raise SystemExit(f"export failed: {msg}")
            self.skipped.append(msg)
            return None
        p = static_path(self.out, url)
        p.parent.mkdir(parents=True, exist_ok=True)
        ctype = r.headers.get("content-type", "")
        if "json" in ctype:
            data = r.json()
            self.bytes += write_json(p, data)
            self.files += 1
            return data
        p.write_bytes(r.content)
        self.bytes += len(r.content)
        self.files += 1
        return r.text if ctype.startswith("text/") else r.content

    def put(self, url: str, data: Any) -> None:
        self.bytes += write_json(static_path(self.out, url), data)
        self.files += 1


def export_routes(ex: Exporter) -> dict[str, Any]:
    health = ex.get("/api/health", required=True)
    if isinstance(health, dict):
        health["viewer"] = True
        ex.put("/api/health", health)
    scen = ex.get("/api/scenario", required=True)
    ex.get("/api/scenario/terrain.png")
    for u in ("/api/catalog", "/api/red/oob", "/api/red/coas", "/api/variants", "/api/scenarios",
              "/api/scenario/provenance", "/api/params", "/api/views/constellations"):
        ex.get(u)
    designs = ex.get("/api/designs", required=True) or []
    latest = ex.get("/api/mc/latest")
    opt = ex.get("/api/optimize/latest")
    studies = ex.get("/api/mc/studies") or []
    study_data = [ex.get(f"/api/mc/studies/{s['study']}") for s in studies]
    # designs the results refer to that are not in data/designs (optimizer output): export them too
    listed = {d["id"] for d in designs}
    extra = [d["design_id"] for r in (latest, *study_data) for d in (r or {}).get("designs", [])]
    extra += [t for t in (opt or {}).get("top_designs", []) if isinstance(t, str)]
    ids = [d["id"] for d in designs] + sorted({x for x in extra if x and x not in listed})
    resolved: list[dict[str, Any]] = []
    for did in ids:
        out = ex.get(f"/api/designs/{did}")
        if out is None:
            continue
        resolved.append(out.get("summary") or {"id": did, "name": did})
        ex.get(f"/api/designs/{did}/yaml")
        ex.get(f"/api/designs/{did}/decision-matrix.csv")
        ex.get(f"/api/designs/{did}/decision-matrix.png")
        ex.get(f"/api/export/{did}/evidence.md")
    ex.put("/api/jobs", [])
    ex.put("/api/mc/runs", [])  # ad-hoc API runs are local-only; the viewer lists the curated studies
    ex.get("/api/sensitivity/latest")
    for s in ex.get("/api/sensitivity/saved") or []:
        name = s.get("name") if isinstance(s, dict) else None
        if name:
            ex.get(f"/api/sensitivity/saved/{name}")
    ex.get("/api/adaptive")
    for f in ex.get("/api/export/figures") or []:
        for fmt in f.get("formats", ["png"]):
            ex.get(f"/api/export/figures/{f['name']}.{fmt}")
    overlays = ex.get("/api/georef/overlays") or []
    for o in overlays:
        if o.get("image_url"):
            ex.get(o["image_url"])
    return {"scenario": scen, "designs": resolved, "latest": latest}


# Replays shown on the site: our final design (layered_v1), then hybrid_resilient (the only production design that
# wins under both Red calibrations), the best optimizer design on the recalibrated model, then the production ranking.
REPLAY_FIRST = ["layered_v1", "hybrid_resilient", "opt_official_v4_01"]


def pick_replay_designs(latest: dict[str, Any] | None, designs: list[dict[str, Any]], n: int,
                        first: list[str] | None = None) -> list[str]:
    known = {d["id"] for d in designs}
    if not n:
        return []
    out = [d for d in (REPLAY_FIRST if first is None else first) if d in known]
    ranked = sorted((latest or {}).get("designs", []), key=lambda d: -(d.get("mean_total") or 0.0))
    for d in ranked:
        if len(out) >= n:
            break
        if d["design_id"] in known and d["design_id"] not in out:
            out.append(d["design_id"])
    if "baseline_balanced" in known and "baseline_balanced" not in out:
        out.append("baseline_balanced")  # the sample design the builder opens with
    return out


def _replay_worker(args: tuple[str, str, int, float, str, str, str]) -> dict[str, Any]:
    design_id, coa, seed, interval, results_dir, runs_dir, out = args
    c = _setup_env(Path(results_dir), Path(runs_dir))
    t0 = time.time()
    r = c.post("/api/runs", json={"design_id": design_id, "coa_id": coa, "variant": "baseline", "seed": seed,
                                  "fidelity": "entity", "frame_interval_s": interval, "realtime_factor": 0})
    r.raise_for_status()
    rid = r.json()["run_id"]
    while True:
        o = c.get(f"/api/runs/{rid}").json()
        if o["status"] in ("done", "error"):
            break
        time.sleep(1.0)
    if o["status"] != "done":
        return {"design_id": design_id, "error": o.get("error") or "run failed"}
    frames = c.get(f"/api/runs/{rid}/frames").json()
    events: list[dict[str, Any]] = []
    while True:  # the route pages at most 100k events per call
        page = c.get(f"/api/runs/{rid}/events", params={"limit": 100_000, "offset": len(events)})
        page.raise_for_status()
        batch = page.json()
        events.extend(batch)
        if len(batch) < 100_000:
            break
    aar = c.get(f"/api/runs/{rid}/aar")
    vid = f"replay_{design_id}_{coa}_s{seed}"
    o["run_id"] = vid
    root = Path(out)
    sizes = {
        "run": write_json(static_path(root, f"/api/runs/{vid}"), o),
        "frames": write_json(static_path(root, f"/api/runs/{vid}/frames"), compact_frames(frames)),
        "events": write_json(static_path(root, f"/api/runs/{vid}/events"), compact_events(events)),
    }
    if aar.status_code == 200:
        a = aar.json()
        if isinstance(a, dict) and "run_id" in a:
            a["run_id"] = vid
        sizes["aar"] = write_json(static_path(root, f"/api/runs/{vid}/aar"), a)
    score = o.get("score") or {}
    return {"run_id": vid, "design_id": design_id, "coa_id": coa, "variant": "baseline", "seed": seed,
            "fidelity": "entity", "frame_interval_s": interval, "n_frames": len(frames), "n_events": len(events),
            "score": score.get("total"), "win": score.get("win"), "bytes": sum(sizes.values()),
            "wall_s": round(time.time() - t0, 1)}


def export_replays(ex: Exporter, ctx: dict[str, Any], n: int, seed: int, interval: float, workers: int,
                   results_dir: Path, runs_dir: Path) -> list[dict[str, Any]]:
    scen = ctx["scenario"]
    coa = scen.get("standard_coa") or "official_standard"
    ids = pick_replay_designs(ctx["latest"], ctx["designs"], n)
    names = {d["id"]: d.get("name", d["id"]) for d in ctx["designs"]}
    jobs = [(d, coa, seed, interval, str(results_dir), str(runs_dir), str(ex.out)) for d in ids]
    rows: list[dict[str, Any]] = []
    if jobs:
        print(f"replays: {', '.join(ids)} vs {coa}, seed {seed}, frame interval {interval:.0f} s, {workers} worker(s)")
        with ProcessPoolExecutor(max_workers=max(1, min(workers, len(jobs)))) as pool:
            for row in pool.map(_replay_worker, jobs):
                if "error" in row:
                    print(f"  replay {row['design_id']} FAILED: {row['error']}")
                    continue
                row["design_name"] = names.get(row["design_id"], row["design_id"])
                rows.append(row)
                ex.bytes += row["bytes"]
                ex.files += 4
                print(f"  {row['run_id']}: {row['n_frames']} frames, {row['n_events']} events, "
                      f"{row['bytes'] / 1e6:.1f} MB, score {row['score']}, {row['wall_s']} s")
    order = {d: i for i, d in enumerate(ids)}
    rows.sort(key=lambda r: order[r["design_id"]])
    ex.put("/replays", {"scenario_id": scen.get("id"), "coa_id": coa, "replays": rows})
    return rows


def export_site_files(out: Path) -> int:
    """Committed submission exports (DSM workbook, CONOPS deck + PNGs) and their index."""
    try:
        tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "exports"], capture_output=True, text=True,
                                 check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        tracked = [str(p.relative_to(ROOT)) for p in (ROOT / "exports").rglob("*") if p.is_file()]
    rows = []
    for rel in sorted(tracked):
        p = ROOT / rel
        if not p.is_file() or p.stat().st_size > 15e6:
            continue
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst)
        parts = Path(rel).parts
        rows.append({"path": rel, "design_id": parts[1] if len(parts) > 2 else "", "name": p.name,
                     "bytes": p.stat().st_size})
    write_json(out / "exports" / "index.json", rows)
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output directory (default web/.viewer-data)")
    ap.add_argument("--results-dir", type=Path, default=SNAPSHOT, help="results root to read (default: snapshot)")
    ap.add_argument("--refresh-snapshot", action="store_true", help="rebuild the snapshot from results/ first")
    ap.add_argument("--replays", type=int, default=3, help="number of top designs to replay (0 = none)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--frame-interval", type=float, default=300.0)
    ap.add_argument("--workers", type=int, default=max(1, min(4, (os.cpu_count() or 2) // 2)))
    args = ap.parse_args(argv)

    if args.refresh_snapshot:
        refresh_snapshot()
    results_dir = args.results_dir.resolve()
    if not results_dir.exists():
        raise SystemExit(f"results dir {results_dir} not found (run with --refresh-snapshot locally)")
    out = args.out.resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix="ffs_viewer_runs_") as runs_dir:
        client = _setup_env(results_dir, Path(runs_dir))
        ex = Exporter(client, out)
        ctx = export_routes(ex)
        replays = export_replays(ex, ctx, args.replays, args.seed, args.frame_interval, args.workers,
                                 results_dir, Path(runs_dir))
    n_exports = export_site_files(out)
    manifest = {"scenario": SCENARIO, "results_dir": os.path.relpath(results_dir, ROOT),
                "production_study": (ctx["latest"] or {}).get("study"), "n_files": ex.files,
                "n_replays": len(replays), "n_export_files": n_exports, "skipped": ex.skipped}
    write_json(out / "manifest.json", manifest)
    print(f"wrote {ex.files} files ({ex.bytes / 1e6:.1f} MB JSON/binary) + {n_exports} export files to "
          f"{out} in {time.time() - t0:.0f} s")
    for s in ex.skipped:
        print(f"  skipped: {s}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
