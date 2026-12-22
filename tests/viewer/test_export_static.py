"""scripts/export_static.py: URL -> file mapping and the compact replay formats (round trip)."""

from __future__ import annotations

import importlib.util
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("export_static", ROOT / "scripts" / "export_static.py")
assert _spec and _spec.loader
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)


def test_static_path_mapping(tmp_path: Path) -> None:
    assert es.static_path(tmp_path, "/api/designs") == tmp_path / "api/designs/index.json"
    assert es.static_path(tmp_path, "/api/designs/a_b/yaml") == tmp_path / "api/designs/a_b/yaml/index.json"
    assert es.static_path(tmp_path, "/api/scenario/terrain.png") == tmp_path / "api/scenario/terrain.png"
    assert es.static_path(tmp_path, "/api/runs/x/events?limit=5") == tmp_path / "api/runs/x/events/index.json"
    assert es.static_path(tmp_path, "/api/export/figures/pareto_front.svg") == tmp_path / "api/export/figures/pareto_front.svg"


def _frames(n: int, seed: int = 3) -> list[dict]:
    rng = random.Random(seed)
    frames = []
    alive = {f"u{i}" for i in range(8)}
    for k in range(n):
        if k == n // 2:
            alive.discard("u3")  # an entity disappears
        if k == n // 3:
            alive.add("u9")  # and one appears
        ents = [{"id": u, "side": "blue" if u < "u5" else "red", "x": round(rng.uniform(0, 5e4), 1),
                 "y": round(rng.uniform(0, 5e4), 1), "health": 1.0 if k < 3 else round(rng.random(), 3)}
                for u in sorted(alive)]
        links = [{"a": "u0", "b": "u1", "kind": "comms", "q": round(rng.random(), 3)}] if k % 2 else []
        frames.append({"t": 300.0 * k, "entities": ents, "links": links, "phase": "A" if k < n / 2 else "B"})
    return frames


def test_compact_frames_round_trip() -> None:
    frames = _frames(12)
    back = es.expand_frames(es.compact_frames(frames))
    assert len(back) == len(frames)
    for a, b in zip(frames, back):
        assert a["t"] == b["t"] and a["phase"] == b["phase"]
        for name in ("entities", "links"):
            norm = lambda xs: sorted((tuple(sorted(x.items())) for x in xs))  # noqa: E731
            assert norm(a[name]) == norm(b[name]), name


def test_compact_is_smaller_and_events_round_trip() -> None:
    frames = _frames(40)
    import json

    assert len(json.dumps(es.compact_frames(frames))) < len(json.dumps(frames))
    events = [{"seq": i, "t": 10.0 * i, "type": "detect" if i % 2 else "engage", "side": "blue", "actor": "u1",
               "target": None, "data": {"p": 0.5}} for i in range(20)]
    c = es.compact_events(events)
    rebuilt = [{"type": c["types"][r[0]], **dict(zip(c["cols"], r[1:]))} for r in c["rows"]]
    assert rebuilt == events
