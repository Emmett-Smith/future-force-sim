"""Results store: one row per run in Parquet part files, queried with DuckDB.

Layout::

    results/mc/<study>/parts/part-<ms>-<pid>-<rand>.parquet   one file per flush (append-only)
    results/mc/<study>/errors.jsonl                           failed runs (retried on resume)
    results/mc/<study>/summary.json                           latest MCResults for the study
    results/mc/latest.json                                    latest MCResults over all studies

Part files are written atomically (temp file + rename), so an interrupted Monte Carlo never
leaves a half-written part. Resuming = skipping every ``RunSpec.key()`` already present.
Run identity = ``RunSpec.key()`` + design content hash (column ``run_id``). If the same run is ever
written twice (e.g. two concurrent jobs), readers keep the first row.

The root directory defaults to ``<repo>/results`` and can be redirected with the
``FFS_RESULTS_DIR`` environment variable (tests use a temp dir).
"""

from __future__ import annotations

import json
import os
import time
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from sim.core.schemas import REPO_ROOT


def results_root(root: str | Path | None = None) -> Path:
    if root is not None:
        return Path(root)
    env = os.environ.get("FFS_RESULTS_DIR")
    return Path(env) if env else REPO_ROOT / "results"


def study_dir(study: str, root: str | Path | None = None) -> Path:
    return results_root(root) / "mc" / study


def parts_dir(study: str, root: str | Path | None = None) -> Path:
    return study_dir(study, root) / "parts"


def _parts_glob(study: str, root: str | Path | None = None) -> str | None:
    d = parts_dir(study, root)
    if not d.exists() or not any(d.glob("*.parquet")):
        return None
    return str(d / "*.parquet")


def write_part(study: str, rows: list[dict[str, Any]], root: str | Path | None = None) -> Path | None:
    """Append ``rows`` as a new Parquet part file (atomic). Returns the path (None if no rows)."""
    if not rows:
        return None
    d = parts_dir(study, root)
    d.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows)
    # Object columns that mix None and numbers -> float; keep strings as strings.
    for c in df.columns:
        if df[c].dtype == object:
            non_null = df[c].dropna()
            if len(non_null) and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in non_null):
                df[c] = df[c].astype(float)
            elif len(non_null) == 0:
                df[c] = df[c].astype(float)
    table = pa.Table.from_pandas(df, preserve_index=False)
    name = f"part-{int(time.time() * 1000)}-{os.getpid()}-{uuid.uuid4().hex[:6]}.parquet"
    tmp = d / f".{name}.tmp"
    pq.write_table(table, tmp)
    final = d / name
    os.replace(tmp, final)
    return final


def open_db(root: str | Path | None = None) -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB connection with one view per study (``runs_<study>``) for ad-hoc SQL."""
    con = duckdb.connect()
    for s in list_studies(root):
        g = _parts_glob(s, root)
        if g:
            safe = "".join(ch if ch.isalnum() else "_" for ch in s)
            con.execute(
                f"CREATE OR REPLACE VIEW runs_{safe} AS SELECT * FROM read_parquet('{g}', union_by_name=true)"
            )
    return con


def list_studies(root: str | Path | None = None) -> list[str]:
    d = results_root(root) / "mc"
    if not d.exists():
        return []
    return sorted(p.name for p in d.iterdir() if p.is_dir() and (p / "parts").exists())


def load_runs(study: str, root: str | Path | None = None, where: str | None = None) -> pd.DataFrame:
    """All runs of a study as a DataFrame (one row per unique RunSpec key; first written wins)."""
    g = _parts_glob(study, root)
    if g is None:
        return pd.DataFrame()
    con = duckdb.connect()
    try:
        q = f"SELECT * FROM read_parquet('{g}', union_by_name=true)"
        if where:
            q += f" WHERE {where}"
        q += " QUALIFY row_number() OVER (PARTITION BY run_id ORDER BY created_ts, wall_time_s) = 1"
        df = con.execute(q).df()
    finally:
        con.close()
    return df


def completed_keys(study: str, root: str | Path | None = None) -> set[str]:
    """Run identities already stored: ``RunSpec.key() + '-' + design content hash`` (see
    ``montecarlo.run_id``), so a design edited under the same id is re-run, not reused."""
    g = _parts_glob(study, root)
    if g is None:
        return set()
    con = duckdb.connect()
    try:
        rows = con.execute(f"SELECT DISTINCT run_id FROM read_parquet('{g}', union_by_name=true)").fetchall()
    finally:
        con.close()
    return {r[0] for r in rows}


def append_errors(study: str, errors: Iterable[dict[str, Any]], root: str | Path | None = None) -> None:
    errors = list(errors)
    if not errors:
        return
    d = study_dir(study, root)
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "errors.jsonl", "a") as f:
        for e in errors:
            f.write(json.dumps(e, default=str) + "\n")


def save_json(path: Path, obj: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=2, default=str)
    os.replace(tmp, path)
    return path


def load_json(path: Path) -> Any | None:
    if not path.exists():
        return None
    with open(path) as f:
        return json.load(f)
