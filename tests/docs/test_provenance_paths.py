"""Every per-field provenance key in a platform catalog must match at least one numeric field of that
platform (exactly or as a dotted prefix). Catches citations that are silently ignored because the key
uses a list index or an enum repr instead of the weapon id / sensor kind (found in wave 2: land.yaml
used ``weapons.0.range_m``)."""

from __future__ import annotations

from sim.core.catalog import get_catalog
from sim.core.schemas import numeric_leaves


def test_provenance_field_keys_match_real_fields():
    bad = []
    for pid, spec in get_catalog().items():
        prov = getattr(spec, "provenance", None)
        if prov is None or not prov.fields:
            continue
        leaves = [k for k, _ in numeric_leaves(spec)]
        top_fields = set(type(spec).model_fields)
        for key in prov.fields:
            if key in top_fields:  # whole field, incl. non-numeric ones such as numeric-valued tags
                continue
            if not any(leaf == key or leaf.startswith(key + ".") for leaf in leaves):
                bad.append(f"{pid}: {key}")
    assert not bad, "provenance keys that match no numeric field: " + ", ".join(bad)


def test_numeric_leaves_uses_plain_enum_values():
    for spec in get_catalog().values():
        for k, _ in numeric_leaves(spec):
            assert "Kind." not in k and "Class." not in k, k
