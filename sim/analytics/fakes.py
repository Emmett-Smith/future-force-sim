"""Synthetic stand-in for ``sim.core.engine.run`` (tests, dry runs, CI without the engine).

``fake_run(spec, design=None)`` returns a deterministic :class:`RunResult` whose metrics respond
plausibly to the things analytics varies: the design (more/cheaper/uncrewed platforms), the
ensemble variant, ``param_overrides`` (sensitivity), ``force_scale`` (scalability) and the
resilience excursions. It is a *test double*, not a model: nothing here is evidence.

It lives in the package (not in tests/) so that it is importable -- and therefore picklable --
inside spawned ProcessPool workers.
"""

from __future__ import annotations

import hashlib
import math
import time
from typing import Any

import numpy as np

from sim.core.contracts import RunMetrics, RunResult, RunSpec

_VARIANT_PENALTY = {
    "baseline": 0.0,
    "attrition_heavy": 0.10,
    "sensor_dominant": -0.03,
    "ew_contested": 0.18,
    "conservative_autonomy": 0.12,
}
_OBJS = {"OBJ_CAMP": 0.35, "OBJ_PORT": 0.30, "OBJ_POWER": 0.10, "OBJ_AIRFIELD": 0.10,
         "OBJ_BRIDGE_C": 0.10, "OBJ_COMMS": 0.05}
_UNCREWED_HINTS = ("uas", "ugv", "usv", "uuv", "lm_", "swarm", "sensor", "service", "satcom", "pnt")


def _h(s: str) -> float:
    """Stable hash of a string -> [0, 1)."""
    return int(hashlib.sha256(s.encode()).hexdigest()[:12], 16) / float(16**12)


def _platform_traits(pid: str) -> tuple[float, float, bool]:
    """(combat value, unit cost USD, crewed) for a platform id -- deterministic pseudo-catalog."""
    crewed = not any(k in pid for k in _UNCREWED_HINTS)
    value = 0.5 + _h(pid + ":v")
    cost = (2e6 + 18e6 * _h(pid + ":c")) * (1.6 if crewed else 0.5)
    return value, cost, crewed


def design_traits(design: Any | None, design_id: str) -> dict[str, float]:
    if design is None:
        q = 60 + int(80 * _h(design_id))
        crewed_frac = 0.3 + 0.5 * _h(design_id + ":crew")
        value = q * (0.8 + 0.4 * _h(design_id + ":val"))
        cost = q * 9e6
        return {"quantity": q, "value": value, "cost": cost, "crewed_frac": crewed_frac, "c2": 3}
    q = value = cost = crewed_q = 0.0
    for e in design.elements:
        v, c, crewed = _platform_traits(e.platform)
        q += e.quantity
        value += e.quantity * v
        cost += e.quantity * c
        crewed_q += e.quantity if crewed else 0
    return {"quantity": q, "value": value, "cost": cost, "crewed_frac": crewed_q / q if q else 0.0,
            "c2": max(1, len(design.c2_nodes))}


def _param_effect(overrides: dict[str, Any]) -> float:
    """Sum of normalised parameter deviations x a per-parameter pseudo-coefficient."""
    from sim.core.schemas import ModelParams

    table = {r["param"]: r for r in ModelParams.assumption_table()}
    eff = 0.0
    for name, val in overrides.items():
        r = table.get(name)
        if r is None:
            continue
        lo, hi = r["bounds"]
        if hi <= lo:
            continue
        z = (float(val) - float(r["default"])) / (hi - lo)
        coef = (_h(name) - 0.5) * 2.0  # [-1, 1]
        coef *= 0.6 if _h(name + ":big") > 0.8 else 0.08  # a few influential params, many weak ones
        eff += coef * z
    return eff


def fake_run(spec: RunSpec, *, design: Any | None = None, on_frame: Any = None,
             providers: Any = None, delay_s: float = 0.0) -> RunResult:
    if spec.tag == "fail":
        raise RuntimeError("fake_run: forced failure (tag=fail)")
    t0 = time.perf_counter()
    if delay_s:
        time.sleep(delay_s)
    rng = np.random.default_rng(int(hashlib.sha256(spec.key().encode()).hexdigest()[:15], 16))
    tr = design_traits(design, spec.design_id)
    scale = float(spec.force_scale)
    value = tr["value"] * scale
    cost = tr["cost"] * scale

    strength = 1.0 - math.exp(-value / 70.0)  # saturating combat strength 0..1
    strength -= _VARIANT_PENALTY.get(spec.variant, 0.05)
    strength += 0.04 * (_h(spec.coa_id) - 0.5)
    strength += _param_effect(spec.param_overrides)
    if spec.param_overrides.get("excursion_blue_cp_loss_h", -1.0) >= 0:
        strength -= 0.08
    strength -= 0.12 * float(spec.param_overrides.get("excursion_isr_loss_frac", 0.0))
    strength += rng.normal(0.0, 0.08)

    s = 1.0 / (1.0 + math.exp(-7.0 * (strength - 0.62)))  # Blue success propensity 0..1
    dur = (spec.duration_h or 36.0) * 3600.0
    ctl = {o: float(np.clip(s + rng.normal(0, 0.08) + (0.1 if w < 0.2 else 0.0), 0, 1)) for o, w in _OBJS.items()}
    final = {o: ("blue" if c > 0.45 else "red") for o, c in ctl.items()}
    pen = float(np.clip(1.0 - s + rng.normal(0, 0.05), 0, 1))
    crossed = {"PL_ALPHA": 3600.0 * 7}
    if pen > 0.35:
        crossed["PL_BRAVO"] = 3600.0 * 10
    if pen > 0.55:
        crossed["PL_CHARLIE"] = 3600.0 * 14
    if pen > 0.7:
        crossed["PL_DELTA"] = 3600.0 * 18
    culm = 3600.0 * (12 + 10 * (1 - s)) if s > 0.4 else None
    personnel = 400 + 600 * tr["crewed_frac"]
    cas = int(rng.binomial(int(personnel * scale), float(np.clip(0.02 + 0.15 * (1 - s), 0, 1)) * tr["crewed_frac"]))
    q = int(tr["quantity"] * scale)
    lost = int(rng.binomial(max(q, 1), float(np.clip(0.1 + 0.3 * (1 - s), 0, 1))))
    lost_c = int(round(lost * tr["crewed_frac"] * 0.7))
    s2s = list(rng.gamma(2.0, 60.0 + 200.0 * (1 - s), size=12))
    m = RunMetrics(
        duration_s=dur,
        objective_control=ctl,
        objective_final=final,
        objective_lost_t={o: (None if f == "blue" else dur * 0.6) for o, f in final.items()},
        red_max_penetration_m=pen * 31000.0,
        red_penetration_frac=pen,
        phase_lines_crossed=crossed,
        red_culminated_t=culm,
        loc_open_frac=float(np.clip(0.6 + 0.4 * s, 0, 1)),
        port_throughput_frac=float(np.clip(0.5 + 0.5 * s + rng.normal(0, 0.05), 0, 1)),
        blue_personnel_cas=cas,
        blue_personnel_exposed=int(personnel * scale),
        blue_crewed_platforms_lost=lost_c,
        blue_uncrewed_platforms_lost=lost - lost_c,
        blue_platforms_initial=q,
        blue_combat_power_final_frac=float(np.clip(1 - lost / max(q, 1), 0, 1)),
        red_platforms_lost=int(150 * s),
        red_personnel_cas=int(400 * s),
        red_combat_power_final_frac=float(np.clip(1 - 0.7 * s, 0, 1)),
        blue_force_cost_usd=cost,
        blue_loss_cost_usd=cost * lost / max(q, 1),
        blue_munitions_cost_usd=2e7 * s,
        sensor_to_shooter_s=[float(x) for x in s2s],
        time_to_defense_s=float(3600 * (2 + 3 * (1 - s))),
        decision_latency_s=[float(300 + 600 * (1 - s))],
        comms_uptime_frac=float(np.clip(0.95 - _VARIANT_PENALTY.get(spec.variant, 0) + rng.normal(0, 0.02), 0, 1)),
        kill_chain_attempts=40,
        kill_chain_completions=int(40 * np.clip(0.3 + 0.6 * s, 0, 1)),
        blue_c2_nodes_lost=int(spec.param_overrides.get("excursion_blue_cp_loss_h", -1.0) >= 0),
    )
    return RunResult(spec=spec, metrics=m, event_hash=hashlib.sha256(repr(m).encode()).hexdigest(),
                     events=[], wall_time_s=time.perf_counter() - t0, n_ticks=int(dur / 60))


def fake_run_slow(spec: RunSpec, *, design: Any | None = None, **kw: Any) -> RunResult:
    """fake_run with a 50 ms delay (cancellation / progress tests)."""
    return fake_run(spec, design=design, delay_s=0.05)
