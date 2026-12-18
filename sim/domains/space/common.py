"""Shared helpers for the space domain (parameters, random streams, purchased services).

The space domain is a set of *effect layers*: it owns no combat entities. Blue buys space
services by including an element with one of the catalog ids below in its force design; the
builder places such "service" platforms as static, non-targetable entities at the main CP, and
the systems in this package look them up by platform id.

Model constants live in ``sim/domains/space/params.yaml`` (each one notional with a one-line
rationale). :func:`space_param` first looks for a ``ModelParams`` field named
``space_<group>_<key>`` so that any constant can be promoted to a global, sensitivity-tested
parameter without code changes.
"""

from __future__ import annotations

import zlib
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from sim.core.contracts import ModChannel, Side

PKG = "space"

#: Canonical Blue space-service platform ids (docs/PLAN.md §8, data/platforms/space.yaml).
ISR_SERVICE_ID = "blue_space_isr_service"
PLEO_SATCOM_ID = "blue_pleo_satcom"
ALT_PNT_ID = "blue_alt_pnt"

#: Actor / sensor-entity label for space passes not tied to a purchased service entity
#: (Blue baseline national/commercial access, Red national assets). Not an entity id.
SPACE_ACTOR = "SPACE"

PARAMS_FILE = Path(__file__).with_name("params.yaml")


# --------------------------------------------------------------------------------------
# Parameters
# --------------------------------------------------------------------------------------


@lru_cache(maxsize=4)
def load_params(path: str | None = None) -> dict[str, dict[str, Any]]:
    """Load and provenance-check ``params.yaml`` -> ``{group: {key: value}}``.

    Numeric entries must be ``{value, notional: true, rationale}`` or ``{value, source}``
    (validated with :class:`sim.core.schemas.Provenance`); lists / bools are switches.
    """
    from sim.core.schemas import Provenance  # local import: schemas imports pydantic

    with open(path or PARAMS_FILE) as f:
        raw = yaml.safe_load(f)["space"]
    out: dict[str, dict[str, Any]] = {}
    for group, entries in raw.items():
        g: dict[str, Any] = {}
        for key, v in entries.items():
            if isinstance(v, dict):
                if "value" not in v:
                    raise ValueError(f"space params {group}.{key}: missing 'value'")
                Provenance(**{k: x for k, x in v.items() if k != "value"})  # raises if missing
                val = v["value"]
                g[key] = tuple(float(x) for x in val) if isinstance(val, list) else float(val)
            elif isinstance(v, (list, bool, str)):
                g[key] = tuple(v) if isinstance(v, list) else v
            else:
                raise ValueError(
                    f"space params {group}.{key}: numeric values need provenance "
                    "({value, notional: true, rationale} or {value, source})"
                )
        out[group] = g
    return out


def space_param(world: Any, group: str, key: str) -> Any:
    """Space-domain constant: ``ModelParams.space_<group>_<key>`` if that field exists, else
    the YAML value."""
    params = getattr(world, "params", None)
    name = f"space_{group}_{key}"
    if params is not None and hasattr(params, name):
        return getattr(params, name)
    return load_params()[group][key]


def param(world: Any, name: str, default: float) -> float:
    """Global ``ModelParams`` field with a fallback (robust to fakes / older params)."""
    params = getattr(world, "params", None)
    if params is None:
        return float(default)
    return float(getattr(params, name, default))


def clamp01(x: float) -> float:
    return 0.0 if x <= 0.0 else 1.0 if x >= 1.0 else float(x)


# --------------------------------------------------------------------------------------
# Randomness
# --------------------------------------------------------------------------------------


def rng_stream(world: Any, *names: str) -> np.random.Generator:
    """Named random stream from the world's RNG tree (``RngTree.stream``: created once per
    world, successive calls continue it). Callers cache the generator. Falls back to
    ``child`` and, for unit tests, to an integer seed."""
    rng = getattr(world, "rng", None)
    for meth in ("stream", "child"):
        fn = getattr(rng, meth, None)
        if callable(fn):
            g = fn(PKG, *names)
            if hasattr(g, "random"):
                return g
    if isinstance(rng, (int, np.integer)):
        key = zlib.crc32("\x1f".join((PKG, *names)).encode())
        return np.random.default_rng(np.random.SeedSequence([int(rng), key]))
    raise TypeError(f"world.rng {type(rng)!r} does not provide named streams")


# --------------------------------------------------------------------------------------
# Scenario helpers
# --------------------------------------------------------------------------------------


def scenario_spec(world: Any) -> Any:
    """``ScenarioSpec`` from ``world.scenario`` (a runtime wrapper with ``.spec`` or the spec)."""
    sc = getattr(world, "scenario", None)
    return getattr(sc, "spec", sc)


def named_position(world: Any, pid: str) -> tuple[float, float] | None:
    spec = scenario_spec(world)
    try:
        p = spec.position(pid)
    except Exception:
        return None
    return (float(p.pos[0]), float(p.pos[1]))


def env_state(world: Any) -> tuple[bool, float, str]:
    """(is_night, ceiling_m, precip) of the current environment (clear day if unknown)."""
    env = getattr(world, "env", None)
    is_night = bool(getattr(env, "is_night", False))
    ceiling = getattr(env, "ceiling_m", None)
    precip = getattr(env, "precip", "none") or "none"
    return is_night, float("inf") if ceiling is None else float(ceiling), str(precip)


def metrics_extra(world: Any) -> dict[str, Any] | None:
    """``RunMetrics.extra`` dict if the metrics collector exposes one (else None)."""
    m = getattr(world, "metrics", None)
    if m is None:
        return None
    for obj in (m, getattr(m, "metrics", None), getattr(m, "run", None), getattr(m, "m", None)):
        d = getattr(obj, "extra", None) if obj is not None else None
        if isinstance(d, dict):
            return d
    return None


def publish_metric(world: Any, key: str, value: Any) -> None:
    """Write ``space.<key>`` into RunMetrics.extra (if available) and the blackboard."""
    full = f"{PKG}.{key}"
    world.blackboard[full] = value
    extra = metrics_extra(world)
    if extra is not None:
        extra[full] = value


def modifier_names(world: Any, channel: ModChannel) -> list[str]:
    fn = getattr(getattr(world, "modifiers", None), "names", None)
    if not callable(fn):
        return []
    try:
        return list(fn(channel))
    except Exception:  # pragma: no cover - defensive
        return []


# --------------------------------------------------------------------------------------
# Purchased services
# --------------------------------------------------------------------------------------


class ServiceProbe:
    """Is a Blue space service purchased and available?

    A service is active when an alive Blue entity with the service's platform id exists (the
    builder places service platforms as static entities at the main CP). If the builder did not
    create any entity for that platform id, the force design is checked instead (an element
    with that platform and quantity > 0). Entity ids are cached at the first lookup; the check
    itself is O(number of service entities).
    """

    def __init__(self, platform_id: str, side: Side = Side.BLUE):
        self.platform_id = platform_id
        self.side = side
        self._ids: list[str] | None = None

    def _scan(self, world: Any) -> list[str]:
        return sorted(
            eid for eid, e in world.entities.items()
            if e.platform.id == self.platform_id and e.side is self.side
        )

    def entity_ids(self, world: Any) -> list[str]:
        if not self._ids:
            self._ids = self._scan(world)
        return self._ids

    def actor(self, world: Any) -> str | None:
        """Id of the first alive service entity (event actor), or None."""
        for eid in self.entity_ids(world):
            e = world.entities.get(eid)
            if e is not None and e.alive:
                return eid
        return None

    def active(self, world: Any) -> bool:
        ids = self.entity_ids(world)
        if ids:
            return self.actor(world) is not None
        return self.in_design(world)

    def in_design(self, world: Any) -> bool:
        if self.side is not Side.BLUE:
            return False
        design = getattr(world, "design", None)
        for el in getattr(design, "elements", None) or ():
            if getattr(el, "platform", None) == self.platform_id and int(getattr(el, "quantity", 0)) > 0:
                return True
        return False
