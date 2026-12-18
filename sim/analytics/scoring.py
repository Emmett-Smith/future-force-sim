"""Cycle 2 scoring: turns one run's :class:`RunMetrics` into a per-criterion 0-100 breakdown.

Plain-language summary (also in docs/model_notes/analytics.md)
---------------------------------------------------------------
The judges weight six criteria (``contracts.CYCLE2_WEIGHTS``, fixed, never changed here):

    total = 50% Mission + 15% Human risk + 10% Resources + 10% Speed + 10% Resilience + 5% Scalability

Each criterion score is ``100 * sum_i w_i * s_i`` where every sub-metric ``s_i`` is normalised to
0..1 (1 = best) and the sub-metric weights ``w_i`` (from ``scoring.yaml``) sum to 1. Linear "ramp"
normalisation is used everywhere so the mapping is easy to explain: ``ramp(x, good, bad)`` is 1 at or
better than ``good``, 0 at or worse than ``bad`` and linear in between. Reference anchors come from
``scoring.yaml: refs`` and are overridden by ``scenario.scoring_refs``.

Mission accomplishment
    objective_control   sum_o weight_o * (time-avg fraction objective o was Blue-held) / sum_o weight_o
    red_penetration     1 - red_penetration_frac (0 = Red reached Camp Oland, 1 = no advance)
    end_state           0.6 * [Camp held at end] + 0.4 * [Port held at end]
    friendly_access     0.5 * loc_open_frac + 0.5 * port_throughput_frac
    red_culmination     1.0 if Red culminated before crossing PL DELTA;
                        up to 0.5 (decaying linearly with the delay) if it culminated after crossing;
                        0.5 if it never culminated but never crossed; 0.0 if it crossed and never culminated.
Human risk & survivability
    personnel_casualties     ramp(blue_personnel_cas, 0, personnel_cas_ref)         (weighted heaviest)
    crewed_platform_losses   ramp(blue_crewed_platforms_lost, 0, crewed_loss_ref)
    uncrewed_loss_share      uncrewed losses / all platform losses (1.0 if nothing was lost)
    combat_power_retained    blue_combat_power_final_frac
Resource efficiency
    force_cost              ramp(force_cost / budget_cap, force_cost_good_frac, force_cost_bad_frac)
    loss_and_expenditure    ramp((loss cost + munitions cost) / force cost, 0, loss_cost_ref_frac)
Speed & responsiveness
    sensor_to_shooter   ramp(median detection->first engagement latency, s2s_good_s, s2s_bad_s)
    time_to_defense     ramp(time_to_defense_s, defense_good_s, defense_bad_s) (never established -> 0)
    decision_latency    ramp(median decision-point latency, decision_good_s, decision_bad_s)
Resilience (run-level proxy; stats.py blends in the design-level degraded/nominal ratio)
    comms_uptime            comms_uptime_frac
    kill_chain_completion   kill_chain_completions / kill_chain_attempts
    c2_node_survival        1 - C2 nodes lost / C2 nodes in the design
Force efficiency & scalability (run-level proxy; stats.py blends in the +/-25% scaling score)
    mission_per_cost        (mission score 0..1 / normalised cost) / cost_eff_ref, capped at 1
    red_destroyed_per_cost  (Red combat power destroyed 0..1 / normalised cost) / attr_eff_ref, capped at 1
    where normalised cost = force cost / budget cap.

Missing data never crashes scoring: a sub-metric that cannot be measured (e.g. no engagements, so
no sensor-to-shooter latency) gets the neutral value ``refs.neutral`` (0.5) and a note.

Win (docs/PLAN.md §6): Blue holds Camp Oland AND the Port at the end AND (Red never crossed
PL DELTA OR Red culminated before crossing it). "Crossed" is as recorded by the engine in
``RunMetrics.phase_lines_crossed`` (first crossing by >= 1 Red maneuver company).
"""

from __future__ import annotations

import copy
import math
from functools import lru_cache
from pathlib import Path
from statistics import median
from typing import Any

import yaml

from sim.core.contracts import (
    CYCLE2_NAMES,
    CYCLE2_WEIGHTS,
    CriterionScore,
    RunMetrics,
    RunResult,
    ScoreBreakdown,
)

CONFIG_PATH = Path(__file__).with_name("scoring.yaml")
CRITERIA = tuple(CYCLE2_WEIGHTS)


# --------------------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------------------


@lru_cache(maxsize=8)
def _load_config_cached(path: str) -> dict[str, Any]:
    with open(path) as f:
        cfg = yaml.safe_load(f)
    validate_config(cfg)
    return cfg


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Load (and validate) the scoring configuration. Returns a deep copy (safe to mutate)."""
    return copy.deepcopy(_load_config_cached(str(path or CONFIG_PATH)))


def validate_config(cfg: dict[str, Any]) -> None:
    crit = cfg.get("criteria", {})
    if set(crit) != set(CYCLE2_WEIGHTS):
        raise ValueError(f"scoring.yaml criteria {sorted(crit)} != CYCLE2_WEIGHTS {sorted(CYCLE2_WEIGHTS)}")
    for k, c in crit.items():
        s = sum(float(w) for w in c["submetrics"].values())
        if abs(s - 1.0) > 1e-6:
            raise ValueError(f"scoring.yaml: sub-metric weights of {k} sum to {s}, expected 1")
        if any(float(w) < 0 for w in c["submetrics"].values()):
            raise ValueError(f"scoring.yaml: negative sub-metric weight in {k}")


@lru_cache(maxsize=4)
def _default_scenario(scenario_id: str = "oland_notional") -> Any:
    from sim.core.schemas import SCENARIO_DIR, load_scenario

    p = SCENARIO_DIR / f"{scenario_id}.yaml"
    try:
        return load_scenario(p if p.exists() else None)
    except Exception:  # pragma: no cover - scoring must still work without a scenario file
        return None


def resolve_refs(cfg: dict[str, Any], scenario: Any | None) -> dict[str, float]:
    """Reference anchors: scoring.yaml refs, overridden by scenario.scoring_refs and the scenario
    budget cap (``blue_constraints.budget_cap_usd``)."""
    refs = {k: float(v) for k, v in cfg.get("refs", {}).items()}
    if scenario is not None:
        refs.update({k: float(v) for k, v in (getattr(scenario, "scoring_refs", None) or {}).items()})
        cap = (getattr(scenario, "blue_constraints", None) or {}).get("budget_cap_usd")
        if cap:
            refs["budget_cap_usd"] = float(cap)
    return refs


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------


def clip01(x: float) -> float:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return 0.0
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else float(x)


def ramp(x: float, good: float, bad: float) -> float:
    """1 at/below ``good``, 0 at/above ``bad`` (requires good < bad), linear in between."""
    if bad <= good:
        return 1.0 if x <= good else 0.0
    return clip01((bad - x) / (bad - good))


def _finite(xs: Any) -> list[float]:
    out = []
    for x in xs or []:
        try:
            v = float(x)
        except (TypeError, ValueError):
            continue
        if math.isfinite(v) and v >= 0:
            out.append(v)
    return out


def _objective_weights(scenario: Any | None, metrics: RunMetrics) -> dict[str, float]:
    if scenario is not None and getattr(scenario, "objectives", None):
        return {o.id: float(o.weight) for o in scenario.objectives}
    ids = set(metrics.objective_control) | set(metrics.objective_final) | set(metrics.objective_lost_t)
    return {i: 1.0 for i in sorted(ids)}


def _camp_port_ids(scenario: Any | None) -> tuple[str, str | None]:
    if scenario is None:
        return "OBJ_CAMP", "OBJ_PORT"
    camp = scenario.camp_objective
    port = next((o.id for o in scenario.objectives if o.kind == "port"), None)
    return camp, port


def objective_held(metrics: RunMetrics, oid: str | None) -> bool:
    """Blue holds ``oid`` at the end. Falls back to 'never lost' when the engine did not record a
    final controller (Blue starts in control of every objective in this area defense)."""
    if oid is None:
        return True
    if oid in metrics.objective_final:
        return str(metrics.objective_final[oid]).lower() == "blue"
    return metrics.objective_lost_t.get(oid) is None


def _objective_control(metrics: RunMetrics, oid: str) -> tuple[float, bool]:
    """(time-avg Blue control fraction, measured?)."""
    if oid in metrics.objective_control:
        return clip01(float(metrics.objective_control[oid])), True
    lost_t = metrics.objective_lost_t.get(oid)
    if lost_t is None:
        return (1.0 if objective_held(metrics, oid) else 0.0), False
    dur = metrics.duration_s or 0.0
    return (clip01(float(lost_t) / dur) if dur > 0 else 0.0), False


def phase_limit_crossing_t(metrics: RunMetrics, limit: str = "PL_DELTA") -> float | None:
    t = metrics.phase_lines_crossed.get(limit)
    return None if t is None else float(t)


def is_win(metrics: RunMetrics, scenario: Any | None = None, config: dict[str, Any] | None = None) -> bool:
    """PLAN §6 win: Camp AND Port Blue-held at end AND (no PL DELTA crossing OR Red culminated first)."""
    cfg = config or load_config()
    if scenario is None:
        scenario = _default_scenario()
    camp, port = _camp_port_ids(scenario)
    if not (objective_held(metrics, camp) and objective_held(metrics, port)):
        return False
    t_cross = phase_limit_crossing_t(metrics, cfg.get("phase_line_limit", "PL_DELTA"))
    if t_cross is None:
        return True
    return metrics.red_culminated_t is not None and float(metrics.red_culminated_t) <= t_cross


def design_cost_usd(design: Any, catalog: dict[str, Any] | None) -> float:
    """Sum of quantity x unit cost over elements and C2-node platforms (0 if unknown)."""
    if design is None or not catalog:
        return 0.0
    total = 0.0
    for e in design.elements:
        p = catalog.get(e.platform)
        if p is not None:
            total += e.quantity * float(p.unit_cost_usd)
    for n in getattr(design, "c2_nodes", []) or []:
        if n.platform and n.platform in catalog:
            total += float(catalog[n.platform].unit_cost_usd) * max(1, int(getattr(n, "redundancy", 1)))
    return total


def _crit(key: str, subs: dict[str, float], cfg: dict[str, Any], notes: list[str]) -> CriterionScore:
    weights = cfg["criteria"][key]["submetrics"]
    score = 100.0 * sum(float(w) * clip01(subs.get(name, 0.0)) for name, w in weights.items())
    return CriterionScore(
        key=key,
        name=CYCLE2_NAMES[key],
        weight=CYCLE2_WEIGHTS[key],
        score=float(min(100.0, max(0.0, score))),
        submetrics={k: float(v) for k, v in subs.items()},
        notes="; ".join(notes),
    )


def total_from_criteria(criteria: dict[str, CriterionScore]) -> float:
    return float(sum(CYCLE2_WEIGHTS[k] * criteria[k].score for k in CYCLE2_WEIGHTS))


# --------------------------------------------------------------------------------------
# Criterion scorers
# --------------------------------------------------------------------------------------


def _mission(m: RunMetrics, scenario: Any, refs: dict[str, float], cfg: dict[str, Any]) -> CriterionScore:
    notes: list[str] = []
    weights = _objective_weights(scenario, m)
    wsum = sum(weights.values())
    unmeasured = []
    if wsum > 0:
        acc = 0.0
        for oid, w in weights.items():
            c, measured = _objective_control(m, oid)
            if not measured:
                unmeasured.append(oid)
            acc += w * c
        obj_ctl = acc / wsum
    else:
        obj_ctl = refs.get("neutral", 0.5)
        notes.append("no objectives defined")
    if unmeasured:
        notes.append(f"objective_control inferred from lost time for {','.join(unmeasured)}")

    camp, port = _camp_port_ids(scenario)
    end_state = refs.get("camp_end_weight", 0.6) * objective_held(m, camp) + refs.get(
        "port_end_weight", 0.4
    ) * objective_held(m, port)

    access = 0.5 * clip01(m.loc_open_frac) + 0.5 * clip01(m.port_throughput_frac)

    limit = cfg.get("phase_line_limit", "PL_DELTA")
    t_cross = phase_limit_crossing_t(m, limit)
    t_c = None if m.red_culminated_t is None else float(m.red_culminated_t)
    if t_c is not None and (t_cross is None or t_c <= t_cross):
        culm = 1.0
    elif t_c is not None:  # culminated after crossing the limit of advance
        span = max(float(m.duration_s or 0.0) - t_cross, 1.0)
        culm = refs.get("culm_after_cross_max", 0.5) * clip01(1.0 - (t_c - t_cross) / span)
        notes.append(f"Red culminated {(t_c - t_cross) / 60:.0f} min after crossing {limit}")
    elif t_cross is None:
        culm = refs.get("culm_none_no_cross", 0.5)
    else:
        culm = 0.0
        notes.append(f"Red crossed {limit} and never culminated")

    subs = {
        "objective_control": clip01(obj_ctl),
        "red_penetration": clip01(1.0 - clip01(m.red_penetration_frac)),
        "end_state": clip01(end_state),
        "friendly_access": clip01(access),
        "red_culmination": clip01(culm),
    }
    return _crit("mission_accomplishment", subs, cfg, notes)


def _human(m: RunMetrics, refs: dict[str, float], cfg: dict[str, Any]) -> CriterionScore:
    notes: list[str] = []
    lost_c = max(0, int(m.blue_crewed_platforms_lost))
    lost_u = max(0, int(m.blue_uncrewed_platforms_lost))
    share = 1.0 if lost_c + lost_u == 0 else lost_u / (lost_c + lost_u)
    if lost_c + lost_u == 0:
        notes.append("no Blue platform losses")
    subs = {
        "personnel_casualties": ramp(max(0, m.blue_personnel_cas), 0.0, refs.get("personnel_cas_ref", 150.0)),
        "crewed_platform_losses": ramp(lost_c, 0.0, refs.get("crewed_loss_ref", 20.0)),
        "uncrewed_loss_share": clip01(share),
        "combat_power_retained": clip01(m.blue_combat_power_final_frac),
    }
    return _crit("human_risk_survivability", subs, cfg, notes)


def _force_cost(m: RunMetrics, design: Any, catalog: Any, notes: list[str]) -> float:
    cost = float(m.blue_force_cost_usd or 0.0)
    if cost <= 0.0:
        cost = design_cost_usd(design, catalog)
        if cost > 0:
            notes.append("force cost computed from design + catalog")
    return cost


def _resources(m: RunMetrics, cost: float, refs: dict[str, float], cfg: dict[str, Any],
               notes: list[str]) -> CriterionScore:
    neutral = refs.get("neutral", 0.5)
    cap = refs.get("budget_cap_usd", 1.5e9)
    if cost > 0 and cap > 0:
        frac = cost / cap
        fc = ramp(frac, refs.get("force_cost_good_frac", 0.3), refs.get("force_cost_bad_frac", 1.0))
        if frac > 1.0:
            notes.append(f"OVER BUDGET: force cost {frac:.0%} of cap")
        spent = max(0.0, m.blue_loss_cost_usd) + max(0.0, m.blue_munitions_cost_usd)
        le = ramp(spent / cost, 0.0, refs.get("loss_cost_ref_frac", 0.5))
    else:
        fc = le = neutral
        notes.append("force cost unknown -> neutral resource sub-scores")
    return _crit("resource_efficiency", {"force_cost": fc, "loss_and_expenditure": le}, cfg, notes)


def _speed(m: RunMetrics, refs: dict[str, float], cfg: dict[str, Any]) -> CriterionScore:
    notes: list[str] = []
    neutral = refs.get("neutral", 0.5)
    s2s = _finite(m.sensor_to_shooter_s)
    if s2s:
        s2s_score = ramp(median(s2s), refs.get("s2s_good_s", 60.0), refs.get("s2s_bad_s", 900.0))
    else:
        s2s_score = neutral
        notes.append("no engagements -> neutral sensor-to-shooter score")
    if m.time_to_defense_s is None:
        ttd = refs.get("defense_none_score", 0.0)
        notes.append("defense never established (time_to_defense_s is None)")
    else:
        ttd = ramp(float(m.time_to_defense_s), refs.get("defense_good_s", 7200.0), refs.get("defense_bad_s", 21600.0))
    dl = _finite(m.decision_latency_s)
    if dl:
        dl_score = ramp(median(dl), refs.get("decision_good_s", 120.0), refs.get("decision_bad_s", 1800.0))
    else:
        dl_score = neutral
        notes.append("no decision points fired -> neutral decision-latency score")
    subs = {"sensor_to_shooter": s2s_score, "time_to_defense": ttd, "decision_latency": dl_score}
    return _crit("speed_responsiveness", subs, cfg, notes)


def _resilience(m: RunMetrics, design: Any, refs: dict[str, float], cfg: dict[str, Any]) -> CriterionScore:
    notes: list[str] = []
    neutral = refs.get("neutral", 0.5)
    if m.kill_chain_attempts > 0:
        kc = clip01(m.kill_chain_completions / m.kill_chain_attempts)
    else:
        kc = neutral
        notes.append("no kill-chain attempts -> neutral")
    n_nodes = len(getattr(design, "c2_nodes", []) or []) if design is not None else 0
    if n_nodes <= 0:
        n_nodes = int(refs.get("c2_nodes_ref", 3))
    c2 = clip01(1.0 - max(0, m.blue_c2_nodes_lost) / max(1, n_nodes))
    subs = {"comms_uptime": clip01(m.comms_uptime_frac), "kill_chain_completion": kc, "c2_node_survival": c2}
    notes.append("run-level proxy (design-level degraded ratio blended in MC stats)")
    return _crit("resilience", subs, cfg, notes)


def _scalability(m: RunMetrics, mission01: float, cost: float, refs: dict[str, float],
                 cfg: dict[str, Any]) -> CriterionScore:
    notes: list[str] = []
    cap = refs.get("budget_cap_usd", 1.5e9)
    if cost > 0 and cap > 0:
        c = max(cost / cap, refs.get("min_cost_frac", 0.05))
        mpc = clip01(mission01 / c / refs.get("cost_eff_ref", 2.0))
        rpc = clip01(clip01(1.0 - m.red_combat_power_final_frac) / c / refs.get("attr_eff_ref", 1.5))
    else:
        mpc = rpc = refs.get("neutral", 0.5)
        notes.append("force cost unknown -> neutral efficiency sub-scores")
    notes.append("run-level proxy (design-level +/-25% scaling score blended in MC stats)")
    return _crit("force_efficiency_scalability", {"mission_per_cost": mpc, "red_destroyed_per_cost": rpc},
                 cfg, notes)


# --------------------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------------------


def score_metrics(
    metrics: RunMetrics,
    design: Any | None = None,
    scenario: Any | None = None,
    *,
    config: dict[str, Any] | None = None,
    catalog: dict[str, Any] | None = None,
) -> ScoreBreakdown:
    """Score a :class:`RunMetrics` (see module docstring for every formula)."""
    cfg = config or load_config()
    if scenario is None:
        scenario = _default_scenario()
    refs = resolve_refs(cfg, scenario)
    res_notes: list[str] = []
    cost = _force_cost(metrics, design, catalog, res_notes)

    crit: dict[str, CriterionScore] = {}
    crit["mission_accomplishment"] = _mission(metrics, scenario, refs, cfg)
    crit["human_risk_survivability"] = _human(metrics, refs, cfg)
    crit["resource_efficiency"] = _resources(metrics, cost, refs, cfg, res_notes)
    crit["speed_responsiveness"] = _speed(metrics, refs, cfg)
    crit["resilience"] = _resilience(metrics, design, refs, cfg)
    crit["force_efficiency_scalability"] = _scalability(
        metrics, crit["mission_accomplishment"].score / 100.0, cost, refs, cfg
    )
    crit = {k: crit[k] for k in CRITERIA}  # canonical order
    return ScoreBreakdown(total=total_from_criteria(crit), criteria=crit, win=is_win(metrics, scenario, cfg))


def score_run(
    result: RunResult,
    design: Any | None = None,
    scenario: Any | None = None,
    *,
    config: dict[str, Any] | None = None,
    catalog: dict[str, Any] | None = None,
) -> ScoreBreakdown:
    """Score one :class:`RunResult`. ``design`` refines C2-node counts / cost fallback; ``scenario``
    supplies objective weights and reference overrides (default: the RunSpec's scenario)."""
    if scenario is None:
        scenario = _default_scenario(getattr(result.spec, "scenario_id", "oland_notional"))
    return score_metrics(result.metrics, design, scenario, config=config, catalog=catalog)


# --------------------------------------------------------------------------------------
# Design-level blending (criteria 5 and 6)
# --------------------------------------------------------------------------------------


def blend(run_proxy_score: float, design_value01: float | None, config: dict[str, Any] | None = None) -> float:
    """Final criterion score (0-100) = p * run proxy + (1-p) * 100 * design-level value (0..1).
    If the design-level value is unavailable, the run proxy is returned unchanged."""
    if design_value01 is None or (isinstance(design_value01, float) and math.isnan(design_value01)):
        return float(run_proxy_score)
    cfg = config or load_config()
    p = float(cfg.get("design_level", {}).get("run_proxy_weight", 0.5))
    return float(p * run_proxy_score + (1.0 - p) * 100.0 * clip01(design_value01))


def scaling_score(m_low: float | None, m_nom: float | None, m_high: float | None,
                  config: dict[str, Any] | None = None) -> float | None:
    """Design-level scalability from mission scores (0-100) at force_scale 0.75 / 1.0 / 1.25.

    retained_down = min(1, M(0.75) / M(1.0))                    (graceful degradation when cut 25%)
    headroom_up   = (M(1.25) - M(1.0)) / (100 - M(1.0)), in [0,1] (share of the gap to a perfect
                    score closed by adding 25%; 1 if there is < 1 point of headroom)
    score         = 0.6 * retained_down + 0.4 * headroom_up      (weights in scoring.yaml design_level)
    """
    if m_nom is None or (m_low is None and m_high is None):
        return None
    cfg = config or load_config()
    dl = cfg.get("design_level", {})
    wd, wu = float(dl.get("scaling_down_weight", 0.6)), float(dl.get("scaling_up_weight", 0.4))
    parts, weights = [], []
    if m_low is not None:
        parts.append(1.0 if m_nom <= 1e-9 else clip01(m_low / m_nom))
        weights.append(wd)
    if m_high is not None:
        headroom = 100.0 - m_nom
        parts.append(1.0 if headroom < 1.0 else clip01((m_high - m_nom) / headroom))
        weights.append(wu)
    return float(sum(p * w for p, w in zip(parts, weights)) / sum(weights))


def blend_design_level(
    breakdown: ScoreBreakdown,
    resilience_ratio: float | None = None,
    scalability: float | None = None,
    config: dict[str, Any] | None = None,
) -> ScoreBreakdown:
    """Return a copy of ``breakdown`` with criteria 5 & 6 blended with design-level values."""
    crit = {k: copy.copy(v) for k, v in breakdown.criteria.items()}
    for key, val, label in (
        ("resilience", resilience_ratio, "design_degraded_ratio"),
        ("force_efficiency_scalability", scalability, "design_scaling_score"),
    ):
        if val is None:
            continue
        c = crit[key]
        subs = dict(c.submetrics)
        subs["run_proxy"] = c.score / 100.0
        subs[label] = clip01(val)
        crit[key] = CriterionScore(key=c.key, name=c.name, weight=c.weight, score=blend(c.score, val, config),
                                   submetrics=subs, notes=c.notes)
    return ScoreBreakdown(total=total_from_criteria(crit), criteria=crit, win=breakdown.win)


# --------------------------------------------------------------------------------------
# Serialisation helpers
# --------------------------------------------------------------------------------------


def flatten_breakdown(bd: ScoreBreakdown) -> dict[str, float]:
    """Flat columns for the results store: total, win, crit_<key>, sub_<key>__<submetric>."""
    out: dict[str, float] = {"total": float(bd.total), "win": bool(bd.win)}
    for k, c in bd.criteria.items():
        out[f"crit_{k}"] = float(c.score)
        for s, v in c.submetrics.items():
            out[f"sub_{k}__{s}"] = float(v)
    return out


def breakdown_to_dict(bd: ScoreBreakdown) -> dict[str, Any]:
    """JSON shape of ``sim.api.schema.ScoreOut``."""
    return {
        "total": float(bd.total),
        "win": bool(bd.win),
        "criteria": [
            {"key": c.key, "name": c.name, "weight": c.weight, "score": float(c.score),
             "submetrics": {k: float(v) for k, v in c.submetrics.items()}, "notes": c.notes}
            for c in bd.criteria.values()
        ],
    }
