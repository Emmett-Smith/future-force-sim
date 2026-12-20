"""Force-design endpoints: list/get/yaml/save/validate and the Decision Support matrix export."""

from __future__ import annotations

import csv
import io
import json
import logging
from typing import Any

import yaml
from fastapi import APIRouter, Body, HTTPException, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import ValidationError

from sim.api.routes_scenario import platform_catalog, scenario
from sim.api.schema import DesignOut, DesignSummary, ValidationOut
from sim.core import catalog as cat
from sim.core.design_tools import _ID_RE, summarize_design, validate_design
from sim.core.schemas import DESIGN_DIR, ForceDesign, list_designs

router = APIRouter()
log = logging.getLogger(__name__)


def load_design_or_404(design_id: str) -> ForceDesign:
    if not _ID_RE.match(design_id):
        raise HTTPException(404, f"design {design_id!r} not found")
    try:
        return cat.get_design(design_id)
    except KeyError as e:
        raise HTTPException(404, f"design {design_id!r} not found") from e
    except (ValidationError, ValueError) as e:
        raise HTTPException(422, f"design {design_id!r} is invalid: {e}") from e


def _summary(design: ForceDesign, file_id: str | None = None) -> DesignSummary:
    s = summarize_design(design, platform_catalog(), scenario())
    if file_id:
        s.id = file_id  # lookup id = file stem
    return s


def _parse(body: dict[str, Any]) -> tuple[ForceDesign | None, list[str]]:
    raw = body.get("design", body) if isinstance(body, dict) else body
    try:
        return ForceDesign.model_validate(raw), []
    except ValidationError as e:
        return None, [f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()]


@router.get("/api/designs", response_model=list[DesignSummary])
def get_designs() -> list[DesignSummary]:
    out = []
    for stem in list_designs():
        try:
            out.append(_summary(cat.get_design(stem), stem))
        except Exception as e:  # noqa: BLE001 - one broken file must not break the list
            log.warning("skipping design %s: %s", stem, e)
    return out


@router.post("/api/designs/validate", response_model=ValidationOut)
def post_validate(body: dict[str, Any] = Body(...)) -> ValidationOut:
    design, errs = _parse(body)
    if design is None:
        return ValidationOut(valid=False, errors=errs, warnings=[], summary=None)
    errors, warnings = validate_design(design, platform_catalog(), scenario())
    return ValidationOut(valid=not errors, errors=errors, warnings=warnings, summary=_summary(design))


@router.post("/api/designs", response_model=DesignSummary)
def post_design(body: dict[str, Any] = Body(...), overwrite: bool = False, save_as: str | None = None) -> Any:
    """Save a design under the id the user chose (``design.id``, or ``save_as`` for a copy).

    * New id -> new file ``data/designs/<id>.yaml``.
    * Existing id -> 409 unless ``overwrite=true`` (the UI asks first). The existing file is updated
      in place with a comment-preserving round trip (ruamel.yaml), so hand-written comments survive.
    * ``_``-prefixed ids (the template) are read-only.
    """
    design, errs = _parse(body)
    if design is None:
        return JSONResponse(status_code=422, content=ValidationOut(valid=False, errors=errs, warnings=[],
                                                                   summary=None).model_dump())
    new_id = save_as or design.id
    if not _ID_RE.match(new_id):
        raise HTTPException(422, "design id must be letters, digits, '_' or '-'")
    if new_id.startswith("_"):
        raise HTTPException(403, "ids starting with '_' are reserved (templates); choose another name")
    design = design.model_copy(update={"id": new_id})
    errors, warnings = validate_design(design, platform_catalog(), scenario())
    if errors:
        return JSONResponse(status_code=422, content=ValidationOut(
            valid=False, errors=errors, warnings=warnings, summary=_summary(design)).model_dump())
    path = (DESIGN_DIR / f"{new_id}.yaml").resolve()
    if path.parent != DESIGN_DIR.resolve():
        raise HTTPException(403, "refusing to write outside data/designs/")
    if path.exists() and not overwrite:
        raise HTTPException(409, f"design '{new_id}' already exists: overwrite it, or use Save As with a new name")
    DESIGN_DIR.mkdir(parents=True, exist_ok=True)
    data = {"design": json.loads(design.model_dump_json(exclude_none=True))}
    path.write_text(_roundtrip_yaml(path, data) if path.exists() else
                    yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    cat.clear_cache()
    return _summary(design, new_id)


def _merge(old: Any, new: Any) -> Any:
    """Merge plain data ``new`` into ruamel's commented ``old`` keeping comments on unchanged parts.

    Dicts: update keys, drop removed ones. Lists of dicts with ``id``: match items by id. Else replace.
    """
    from ruamel.yaml.comments import CommentedMap, CommentedSeq

    if isinstance(old, CommentedMap) and isinstance(new, dict):
        for k in [k for k in old if k not in new]:
            del old[k]
        for k, v in new.items():
            old[k] = _merge(old[k], v) if k in old else v
        return old
    if isinstance(old, CommentedSeq) and isinstance(new, list) and new and \
            all(isinstance(x, dict) and "id" in x for x in new) and \
            all(isinstance(x, dict) and "id" in x for x in old):
        by_id = {x["id"]: x for x in old}
        out = CommentedSeq([_merge(by_id[x["id"]], x) if x["id"] in by_id else x for x in new])
        out.fa.set_flow_style() if old.fa.flow_style() else None
        if hasattr(old, "ca"):
            out._yaml_comment = old.ca  # keep comments attached to the list
        return out
    return new


def _roundtrip_yaml(path: Any, data: dict[str, Any]) -> str:
    from ruamel.yaml import YAML

    ry = YAML()
    ry.preserve_quotes = True
    ry.width = 4096
    old = ry.load(path.read_text())
    if old is None:
        old = {}
    key = "design" if "design" in old else None
    merged = _merge(old[key], data["design"]) if key else _merge(old, data["design"])
    if key:
        old[key] = merged
    else:
        old = merged
    buf = io.StringIO()
    ry.dump(old, buf)
    return buf.getvalue()


@router.get("/api/designs/{design_id}", response_model=DesignOut)
def get_design(design_id: str) -> DesignOut:
    d = load_design_or_404(design_id)
    return DesignOut(design=d.model_dump(mode="json"), summary=_summary(d, design_id))


@router.get("/api/designs/{design_id}/yaml")
def get_design_yaml(design_id: str) -> PlainTextResponse:
    load_design_or_404(design_id)
    return PlainTextResponse(cat.design_path(design_id).read_text(), media_type="text/yaml")


# ---- Decision Support matrix ---------------------------------------------------------
MATRIX_COLUMNS = ["DP", "Decision point", "Trigger", "Authority", "Decision time (s)", "Option",
                  "Default", "Actions", "Contingency"]


def _fmt_params(p: dict[str, Any]) -> str:
    return ", ".join(f"{k}={v}" for k, v in p.items())


def decision_matrix_rows(design: ForceDesign) -> list[dict[str, Any]]:
    """One row per (decision point, option). Uses the c2-autonomy exporter when available."""
    try:  # pragma: no cover - optional richer exporter from sim.c2
        from sim.c2.decision_support import decision_matrix_rows as c2_rows  # type: ignore

        return list(c2_rows(design))
    except Exception:  # noqa: BLE001
        pass
    rows = []
    for dp in design.decision_points:
        trig = f"{dp.trigger.kind}({_fmt_params(dp.trigger.params)})"
        for opt in dp.options:
            acts = "; ".join(f"{a.kind}({_fmt_params(a.params)})" for a in opt.actions) or "none"
            rows.append({
                "DP": dp.id, "Decision point": dp.name, "Trigger": trig, "Authority": dp.authority,
                "Decision time (s)": dp.decision_time_s, "Option": f"{opt.id}: {opt.name}",
                "Default": "yes" if opt.id == dp.default_option else "", "Actions": acts,
                "Contingency": dp.contingency,
            })
    return rows


@router.get("/api/designs/{design_id}/decision-matrix.csv")
def get_matrix_csv(design_id: str) -> Response:
    rows = decision_matrix_rows(load_design_or_404(design_id))
    buf = io.StringIO()
    cols = list(rows[0].keys()) if rows else MATRIX_COLUMNS
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    w.writerows(rows)
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{design_id}_decision_matrix.csv"'})


@router.get("/api/designs/{design_id}/decision-matrix.png")
def get_matrix_png(design_id: str) -> Response:
    import textwrap

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    d = load_design_or_404(design_id)
    rows = decision_matrix_rows(d)
    cols = list(rows[0].keys()) if rows else MATRIX_COLUMNS
    widths = {"Trigger": 28, "Actions": 34, "Option": 24, "Decision point": 22, "Contingency": 26, "Authority": 16}
    cells = [["\n".join(textwrap.wrap(str(r.get(c, "")), widths.get(c, 12))) or "" for c in cols] for r in rows] \
        or [["(no decision points)"] + [""] * (len(cols) - 1)]
    nlines = sum(max(cell.count("\n") + 1 for cell in row) for row in cells)
    fig, ax = plt.subplots(figsize=(16, 1.2 + 0.22 * (nlines + 2)))
    ax.axis("off")
    ax.set_title(f"Decision Support Matrix - {d.name}", fontsize=11, loc="left")
    tab = ax.table(cellText=cells, colLabels=cols, loc="upper center", cellLoc="left")
    tab.auto_set_font_size(False)
    tab.set_fontsize(7)
    for (r, _c), cell in tab.get_celld().items():
        if r == 0:
            cell.set_facecolor("#1f2d3d")
            cell.get_text().set_color("white")
            cell.set_height(0.05)
        else:
            lines = max(x.count("\n") + 1 for x in cells[r - 1])
            cell.set_height(0.9 * lines / max(nlines + 2, 1))
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    return Response(buf.getvalue(), media_type="image/png")
