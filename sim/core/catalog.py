"""Cached loaders for scenario, platform catalog, designs, Red OOB/COAs and variants.

All loaders cache on (path, mtime) so repeated Monte Carlo runs in one process parse YAML once,
while edits on disk (e.g. a design saved from the UI) are picked up automatically.

``platform_runtime(pid)`` returns the immutable :class:`PlatformRuntime` shared by all entities
of that platform; ``default_autonomy(pid)`` returns the catalog default autonomy level (which
the runtime dataclass does not carry).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from sim.core.contracts import AutonomyLevel, PlatformRuntime
from sim.core.schemas import (
    DESIGN_DIR,
    PLATFORM_DIR,
    SCENARIO_DIR,
    VARIANTS_FILE,
    CatalogFile,
    ForceDesign,
    PlatformSpec,
    RedCOA,
    RedCOAFile,
    RedOOB,
    ScenarioSpec,
    Variant,
    VariantsFile,
    _read_yaml,
)

_cache: dict[tuple[str, str], tuple[Any, Any]] = {}


def _stamp(paths: list[Path]) -> tuple:
    out = []
    for p in paths:
        try:
            st = os.stat(p)
            out.append((str(p), st.st_mtime_ns, st.st_size))
        except FileNotFoundError:
            out.append((str(p), None, None))
    return tuple(out)


def _cached(kind: str, key: str, paths: list[Path], build):
    stamp = _stamp(paths)
    hit = _cache.get((kind, key))
    if hit is not None and hit[0] == stamp:
        return hit[1]
    val = build()
    _cache[(kind, key)] = (stamp, val)
    return val


def clear_cache() -> None:
    _cache.clear()


# ---- scenario ---------------------------------------------------------------------------
def scenario_path(scenario_id: str | None = None) -> Path:
    from sim.core.scenario_select import default_scenario_id

    scenario_id = scenario_id or default_scenario_id()
    p = Path(scenario_id)
    if p.suffix in (".yaml", ".yml") and p.exists():
        return p
    return SCENARIO_DIR / f"{scenario_id}.yaml"


def get_scenario(scenario_id: str | None = None) -> ScenarioSpec:
    p = scenario_path(scenario_id)

    def build() -> ScenarioSpec:
        raw = _read_yaml(p)
        return ScenarioSpec.model_validate(raw["scenario"] if "scenario" in raw else raw)

    return _cached("scenario", str(p), [p], build)


def get_red_oob(scenario: ScenarioSpec) -> RedOOB:
    p = SCENARIO_DIR / scenario.red_oob

    def build() -> RedOOB:
        raw = _read_yaml(p)
        return RedOOB.model_validate(raw["oob"] if "oob" in raw else raw)

    return _cached("oob", str(p), [p], build)


def get_coas(scenario: ScenarioSpec) -> dict[str, RedCOA]:
    p = SCENARIO_DIR / scenario.red_coas
    return _cached("coas", str(p), [p], lambda: {c.id: c for c in RedCOAFile.model_validate(_read_yaml(p)).coas})


def get_variants(path: str | Path | None = None) -> dict[str, Variant]:
    p = Path(path) if path else VARIANTS_FILE
    return _cached("variants", str(p), [p],
                   lambda: {v.id: v for v in VariantsFile.model_validate(_read_yaml(p)).variants})


# ---- platform catalog ---------------------------------------------------------------------
def _catalog_files(directory: Path) -> list[Path]:
    return sorted(directory.glob("*.yaml"))


def load_catalog_tolerant(directory: str | Path | None = None) -> tuple[dict[str, PlatformSpec], list[str]]:
    """Like ``schemas.load_catalog`` but skips files that fail validation (returns errors)."""
    d = Path(directory) if directory else PLATFORM_DIR
    out: dict[str, PlatformSpec] = {}
    errors: list[str] = []
    for f in _catalog_files(d):
        try:
            cat = CatalogFile.model_validate(_read_yaml(f))
        except Exception as ex:  # noqa: BLE001 - report and continue
            errors.append(f"{f.name}: {type(ex).__name__}: {str(ex).splitlines()[0][:200]}")
            continue
        for p in cat.platforms:
            if p.id in out:
                errors.append(f"{f.name}: duplicate platform id {p.id} (kept first)")
                continue
            out[p.id] = p
    return out, errors


def get_catalog(directory: str | Path | None = None, strict: bool = True) -> dict[str, PlatformSpec]:
    """Merged platform catalog. ``strict`` raises on any invalid file / duplicate id."""
    d = Path(directory) if directory else PLATFORM_DIR

    def build():
        cat, errs = load_catalog_tolerant(d)
        return cat, errs

    cat, errs = _cached("catalog", str(d), _catalog_files(d), build)
    if strict and errs:
        raise ValueError("platform catalog errors: " + "; ".join(errs))
    return cat


def catalog_errors(directory: str | Path | None = None) -> list[str]:
    d = Path(directory) if directory else PLATFORM_DIR
    return _cached("catalog", str(d), _catalog_files(d), lambda: load_catalog_tolerant(d))[1]


_runtime_cache: dict[int, tuple[PlatformSpec, PlatformRuntime]] = {}


def platform_runtime(spec: PlatformSpec) -> PlatformRuntime:
    """Immutable runtime mirror of a PlatformSpec (cached per spec object; the cache holds a
    reference to the spec so its ``id()`` cannot be reused while cached)."""
    hit = _runtime_cache.get(id(spec))
    if hit is not None and hit[0] is spec:
        return hit[1]
    rt = spec.to_runtime()
    _runtime_cache[id(spec)] = (spec, rt)
    return rt


def default_autonomy(spec: PlatformSpec) -> AutonomyLevel:
    return spec.default_autonomy


# ---- designs --------------------------------------------------------------------------------
def design_path(design_id: str, scenario_id: str | None = None) -> Path:
    """Design YAML: the scenario's own layout (data/designs/<scenario_id>/<id>.yaml, D-046) if present,
    else data/designs/<id>.yaml, else optimizer output. scenario_id defaults to FF_SCENARIO."""
    p = Path(design_id)
    if p.suffix in (".yaml", ".yml") and p.exists():
        return p
    from sim.core.scenario_select import default_scenario_id

    sid = Path(scenario_id or default_scenario_id()).stem
    layout = DESIGN_DIR / sid / f"{design_id}.yaml"
    if layout.exists():
        return layout
    p = DESIGN_DIR / f"{design_id}.yaml"
    if not p.exists():  # optimizer output (same lookup order as analytics.montecarlo.find_design_path)
        root = Path(os.environ.get("FFS_RESULTS_DIR", DESIGN_DIR.parent.parent / "results"))
        alt = root / "optimizer" / "designs" / f"{design_id}.yaml"
        if alt.exists():
            return alt
    return p


def get_design(design_id: str, scenario_id: str | None = None) -> ForceDesign:
    if "+" in design_id and not Path(design_id).suffix:  # what-if edits (sim/core/design_edits.py, D-055)
        from sim.core.design_edits import apply_edits

        base, *names = design_id.split("+")
        return apply_edits(get_design(base, scenario_id), names)
    p = design_path(design_id, scenario_id)
    if not p.exists():
        raise KeyError(f"design {design_id!r} not found ({p})")

    def build() -> ForceDesign:
        raw = _read_yaml(p)
        return ForceDesign.model_validate(raw["design"] if "design" in raw else raw)

    return _cached("design", str(p), [p], build)
