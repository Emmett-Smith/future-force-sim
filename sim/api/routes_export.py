"""Export API (analytics-owned router): evidence Markdown, figures, CSV tables.

  GET  /api/export/{design_id}/evidence.md   -> text/markdown (generated on request)
  GET  /api/export/figures                   -> list[FigureOut]
  POST /api/export/figures                   -> list[FigureOut] (re-render from latest results)
  GET  /api/export/figures/{name}            -> image/png | image/svg+xml  (name[.png|.svg], ?fmt=png|svg)
  GET  /api/export/tables/{name}.csv         -> text/csv (designs_summary | by_variant | by_coa)
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse

from sim.api.schema import FigureOut

router = APIRouter()


@router.get("/api/export/figures", response_model=list[FigureOut])
def list_figures() -> list[FigureOut]:
    from sim.analytics import figures

    return [FigureOut(**f) for f in figures.list_figures()]


@router.post("/api/export/figures", response_model=list[FigureOut])
def render_figures() -> list[FigureOut]:
    from sim.analytics import export, figures

    figures.make_all()
    export.write_tables()
    return [FigureOut(**f) for f in figures.list_figures()]


@router.get("/api/export/figures/{name}")
def get_figure(name: str, fmt: str = "png") -> FileResponse:
    from sim.analytics import figures

    if "." in name:
        name, fmt = name.rsplit(".", 1)
    if fmt not in ("png", "svg"):
        raise HTTPException(400, "fmt must be png or svg")
    known = {f["name"] for f in figures.list_figures()}
    if name not in known:  # also blocks path traversal
        raise HTTPException(404, f"figure {name} not found")
    path = figures.fig_dir() / f"{name}.{fmt}"
    if not path.exists():
        raise HTTPException(404, f"figure {name}.{fmt} not found")
    return FileResponse(path, media_type="image/png" if fmt == "png" else "image/svg+xml")


@router.get("/api/export/tables/{name}.csv")
def get_table(name: str) -> FileResponse:
    from sim.analytics import export

    if name not in ("designs_summary", "by_variant", "by_coa"):
        raise HTTPException(404, f"table {name} not found")
    path = export.tables_dir() / f"{name}.csv"
    if not path.exists():
        export.write_tables()
    if not path.exists():
        raise HTTPException(404, "no Monte Carlo results yet")
    return FileResponse(path, media_type="text/csv", filename=f"{name}.csv")


@router.get("/api/export/{design_id}/evidence.md")
def get_evidence(design_id: str) -> PlainTextResponse:
    from sim.analytics import export, montecarlo

    if not design_id.replace("_", "").replace("-", "").isalnum():
        raise HTTPException(400, "bad design id")
    if montecarlo.find_design_path(design_id) is None and export._find_design_stats(design_id) is None:
        raise HTTPException(404, f"unknown design {design_id}")
    return PlainTextResponse(export.evidence_markdown(design_id), media_type="text/markdown")


# ---- Final products (step 8): the committed submission exports under exports/ -----------------
_PRODUCT_EXT = {".md", ".png", ".pptx", ".xlsx", ".pdf", ".json", ".csv", ".mp4"}


def _exports_dir():
    from pathlib import Path

    return Path(__file__).resolve().parents[2] / "exports"


@router.get("/api/products")
def list_products() -> list[dict]:
    """Same rows as the viewer's data/exports/index.json: path (exports/...), design_id, name, bytes."""
    root = _exports_dir()
    rows = []
    if root.is_dir():
        for p in sorted(root.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in _PRODUCT_EXT or p.name.startswith("."):
                continue
            rel = p.relative_to(root.parent).as_posix()
            parts = rel.split("/")
            rows.append({"path": rel, "design_id": parts[1] if len(parts) > 2 else "", "name": p.name,
                         "bytes": p.stat().st_size})
    return rows


@router.get("/api/products/file/{path:path}")
def get_product(path: str) -> FileResponse:
    root = _exports_dir().resolve()
    p = (root / path).resolve()
    if root not in p.parents or not p.is_file() or p.suffix.lower() not in _PRODUCT_EXT:
        raise HTTPException(404, "not found")
    return FileResponse(p, filename=p.name if p.suffix.lower() in (".pptx", ".xlsx", ".pdf") else None)
