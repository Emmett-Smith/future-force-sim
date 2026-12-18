"""Model-ensemble variants -> ModelParams.

A variant (``sim/fidelity/variants.yaml``) is nothing but a set of :class:`ModelParams`
overrides. The parameters for a run are built in this order (later wins):

    ModelParams defaults  <-  variant.overrides  <-  RunSpec.param_overrides

so a sensitivity sweep can perturb one parameter on top of any variant. Unknown variant ids or
unknown parameter names raise (a typo must never silently fall back to defaults).
"""

from __future__ import annotations

from typing import Any

from sim.core.catalog import get_variants
from sim.core.schemas import ModelParams, Variant, make_params


def variant_ids() -> list[str]:
    return list(get_variants())


def get_variant(variant_id: str) -> Variant:
    vs = get_variants()
    if variant_id not in vs:
        raise KeyError(f"unknown model variant {variant_id!r}; known: {sorted(vs)}")
    return vs[variant_id]


def params_for(spec: Any) -> ModelParams:
    """ModelParams for a RunSpec (variant + param_overrides)."""
    overrides = dict(getattr(spec, "param_overrides", None) or {})
    unknown = set(overrides) - set(ModelParams.model_fields)
    if unknown:
        raise KeyError(f"unknown ModelParams fields in param_overrides: {sorted(unknown)}")
    return make_params(get_variant(spec.variant), overrides)


def apply_coa_overrides(coa: Any, overrides: dict[str, Any] | None) -> Any:
    """Return a validated copy of a RedCOA with field overrides applied."""
    if not overrides:
        return coa
    unknown = set(overrides) - set(type(coa).model_fields)
    if unknown:
        raise KeyError(f"unknown RedCOA fields in coa_overrides: {sorted(unknown)}")
    data = coa.model_dump()
    data.update(overrides)
    return type(coa).model_validate(data)
