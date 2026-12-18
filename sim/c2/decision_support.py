"""API entry point for the Decision Support matrix (used by sim/api designs route)."""

from __future__ import annotations

from typing import Any

from sim.c2.export import decision_matrix, decision_matrix_csv, decision_tree_mermaid


def decision_matrix_rows(design: Any, scenario: Any = None) -> list[dict[str, Any]]:
    """One row per decision point (columns: see ``sim.c2.export.MATRIX_COLUMNS``)."""
    return decision_matrix(design, scenario)


__all__ = ["decision_matrix_rows", "decision_matrix_csv", "decision_tree_mermaid"]
