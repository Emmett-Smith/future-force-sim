"""Scenario, terrain image, catalog, Red OOB/COAs and variants endpoints (+ shared loaders)."""

from __future__ import annotations

import hashlib
import math
from typing import Any

from fastapi import APIRouter, Request, Response

from sim.api.schema import API_VERSION, Health, PlatformOut, ScenarioOut
from sim.core import catalog as cat
from sim.core.contracts import CONTRACTS_VERSION
from sim.core.schemas import PlatformSpec, ScenarioSpec, numeric_leaves

router = APIRouter()
_PNG_CACHE: dict[str, tuple[bytes, str]] = {}


# ---- shared loaders (used by the other routers) -------------------------------------
def scenario() -> ScenarioSpec:
    return cat.get_scenario()


def platform_catalog() -> dict[str, PlatformSpec]:
    return cat.get_catalog(strict=False)


def lonlat(spec: ScenarioSpec, x: float, y: float) -> tuple[float, float]:
    """Local metres -> lon/lat (formula in sim/api/schema.py docstring)."""
    lat0 = spec.georef.sw_lat + spec.extent.height_m / 2 / 110540
    lon = spec.georef.sw_lon + x / (111320 * math.cos(math.radians(lat0)))
    lat = spec.georef.sw_lat + y / 110540
    return lon, lat


def platform_out(p: PlatformSpec) -> PlatformOut:
    leaves = numeric_leaves(p)
    n_notional = 0
    sources: set[str] = set()
    for path, _ in leaves:
        prov = p.provenance.lookup(path)
        if prov is None or prov.notional or not prov.source:
            n_notional += 1
        else:
            sources.add(prov.source)
    for prov in [p.provenance.default, *p.provenance.fields.values()]:
        if prov is not None and prov.source:
            sources.add(prov.source)
    d = p.model_dump(mode="json")
    return PlatformOut(
        id=p.id, name=p.name, side=p.side, description=p.description, domain=p.domain.value,
        category=p.category.value, target_class=p.target_class.value, mobility_class=p.mobility_class.value,
        crewed=p.crewed, crew=p.crew, dismounts=p.dismounts, unit_cost_usd=p.unit_cost_usd,
        autonomy_levels=[a.value for a in p.autonomy_levels], default_autonomy=p.default_autonomy.value,
        endurance_h=p.endurance_h, sensors=d["sensors"], weapons=d["weapons"], tags=list(p.tags),
        notional_fraction=round(n_notional / len(leaves), 4) if leaves else 1.0,
        sources=sorted(sources),
    )


# ---- endpoints ---------------------------------------------------------------------
@router.get("/api/health", response_model=Health)
def health() -> Health:
    return Health(status="ok", version=API_VERSION, contracts_version=CONTRACTS_VERSION)


@router.get("/api/scenario", response_model=ScenarioOut)
def get_scenario() -> ScenarioOut:
    s = scenario()
    W, H = s.extent.width_m, s.extent.height_m
    w, so = lonlat(s, 0, 0)
    e, n = lonlat(s, W, H)
    dump = s.model_dump(mode="json")
    return ScenarioOut(
        id=s.id, name=s.name, description=s.description, notional=s.notional,
        start_time=s.start_time.isoformat(), duration_h=s.duration_h,
        georef=dump["georef"], extent=dump["extent"],
        bounds_lonlat=[[w, so], [e, n]],
        terrain_image_url="/api/scenario/terrain.png",
        terrain_image_corners=[[w, n], [e, n], [e, so], [w, so]],
        landcover_classes=dump["landcover_classes"], objectives=dump["objectives"],
        phase_lines=dump["phase_lines"], named_positions=dump["named_positions"], routes=dump["routes"],
        roads=dump["roads"], bridges=dump["bridges"], sectors=dump["sectors"], weather=dump["weather"],
        roe=dump["roe"], standard_coa=s.standard_coa, blue_constraints=dict(s.blue_constraints),
    )


def terrain_png(s: ScenarioSpec) -> tuple[bytes, str]:
    from sim.core.terrain import TerrainGrid, terrain_cache_key

    key = terrain_cache_key(s)
    hit = _PNG_CACHE.get(key)
    if hit is None:
        png = TerrainGrid.from_scenario(s).render_png()
        hit = (png, '"' + hashlib.sha256(png).hexdigest()[:20] + '"')
        _PNG_CACHE[key] = hit
    return hit


@router.get("/api/scenario/terrain.png")
def get_terrain_png(request: Request) -> Response:
    png, etag = terrain_png(scenario())
    headers = {"Cache-Control": "public, max-age=3600", "ETag": etag}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=png, media_type="image/png", headers=headers)


@router.get("/api/catalog", response_model=list[PlatformOut])
def get_catalog() -> list[PlatformOut]:
    return [platform_out(p) for _, p in sorted(platform_catalog().items())]


@router.get("/api/red/oob")
def get_red_oob() -> dict[str, Any]:
    return cat.get_red_oob(scenario()).model_dump(mode="json")


@router.get("/api/red/coas")
def get_red_coas() -> list[dict[str, Any]]:
    return [c.model_dump(mode="json") for c in cat.get_coas(scenario()).values() if not c.excursion]


@router.get("/api/variants")
def get_variants() -> list[dict[str, Any]]:
    return [v.model_dump(mode="json") for v in cat.get_variants().values()]
