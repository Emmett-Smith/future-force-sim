"""Adaptive worst-case Red: search over RedCOA parameters to MINIMISE a Blue design's score.

Plain-language model
--------------------
``evaluate(coa) -> float`` is supplied by the caller (normally ``sim.analytics`` running a few
Monte Carlo replications of the Blue design against ``coa`` and returning the mean Cycle 2
score). Red "wins" by making that number small. Two searchers:

* :func:`search_worst_coa` - a (mu + lambda) evolutionary algorithm. A candidate ("genome") is
  a full COA: main axis, relative weights of the avenues, reserve fraction, H-hour, hasty or
  deliberate, preparatory-fires duration, EW / UAS / cyber / maritime intensity, an optional
  feint (route, fraction, time offset) and a speed multiplier. Each generation picks parents
  by 2-way tournament, mixes two parents field by field (uniform crossover) half of the time,
  mutates (each field changes with probability ``p_mut``: Gaussian steps for numbers, random
  re-draw for choices) and keeps the best ``mu`` of parents + children. Duplicate genomes are
  never re-evaluated. ``budget`` = number of ``evaluate`` calls.
* :func:`select_coa_bandit` - UCB1 over a fixed COA library: try each once, then repeatedly
  play the COA with the best "mean damage to Blue + exploration bonus"; the bonus is scaled by
  the observed score range so it works for any score scale.

Both are deterministic given ``seed`` (``numpy.random.default_rng(seed)``; no global RNG).
All produced COAs validate against ``schemas.RedCOA`` (force_split within (0.5, 1], main axis
holds the largest share, reserve + feint <= 0.45).
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from sim.core.schemas import RedCOA

#: Search bounds (notional; chosen to span the COA library and plausible doctrine).
BOUNDS: dict[str, tuple[float, float]] = {
    "reserve_fraction": (0.0, 0.35),
    "h_hour_h": (2.0, 24.0),  # any hour of the first day, so night attacks can be found (was 2-12)
    "prep_fires_h": (0.0, 3.0),
    "ew_intensity": (0.0, 1.0),
    "uas_intensity": (0.0, 1.0),
    "cyber_intensity": (0.0, 1.0),
    "maritime_intensity": (0.0, 1.0),
    "speed_mult": (0.8, 1.25),
    "feint_fraction": (0.1, 0.3),
    "feint_t_offset_h": (-2.0, 0.0),
}
#: Plan settings carried through the search unchanged (they used to be dropped).
KEEP = ("breakpoint", "adapt_on_stall", "reserve_route", "helo_delay_h", "helo_axis", "enabler_arrivals_h")
MIN_SHARE = 0.05
MAX_RESERVE_PLUS_FEINT = 0.45


@dataclass
class AdaptiveResult:
    coa: RedCOA
    score: float
    history: list[dict[str, Any]] = field(default_factory=list)
    evaluations: int = 0


@dataclass
class BanditResult:
    coa: RedCOA
    score: float  # mean evaluated score of the selected COA
    counts: dict[str, int] = field(default_factory=dict)
    means: dict[str, float] = field(default_factory=dict)
    history: list[dict[str, Any]] = field(default_factory=list)


# --------------------------------------------------------------------------------------
# Genome <-> COA
# --------------------------------------------------------------------------------------


def _clip(name: str, v: float) -> float:
    lo, hi = BOUNDS[name]
    return float(min(hi, max(lo, v)))


def genome_from_coa(coa: RedCOA) -> dict[str, Any]:
    return {
        "main_axis": coa.main_axis,
        "weights": {k: float(v) for k, v in coa.force_split.items() if v > 0},
        "reserve_fraction": float(coa.reserve_fraction),
        "h_hour_h": float(coa.h_hour_h),
        "attack_type": coa.attack_type,
        "prep_fires_h": float(coa.prep_fires_h),
        "ew_intensity": float(coa.ew_intensity),
        "uas_intensity": float(coa.uas_intensity),
        "cyber_intensity": float(coa.cyber_intensity),
        "maritime_intensity": float(coa.maritime_intensity),
        "speed_mult": float(coa.speed_mult),
        "feint": None if coa.feint is None else {"route": coa.feint.route, "fraction": float(coa.feint.fraction),
                                                 "t_offset_h": float(coa.feint.t_offset_h)},
        "objective_priority": list(coa.objective_priority),
        "commit_reserve_on": coa.commit_reserve_on,
        "assignments": dict(coa.assignments),
        **{k: json.loads(json.dumps(getattr(coa, k))) for k in KEEP},
    }


def swap_main(assignments: dict[str, str], old: str, new: str) -> dict[str, str]:
    """Move the main effort: companies on the old main route and the new one trade places."""
    swap = {old: new, new: old}
    return {u: swap.get(g, g) for u, g in assignments.items()}


def _company(unit_id: str) -> str:
    """R_ME_IFV -> R_ME: a company's infantry, tanks and plow move together."""
    return unit_id.rsplit("_", 1)[0]


def _repair_assignments(assign: dict[str, str], main: str, feint: str | None,
                        reach: dict[str, list[str]] | None = None) -> dict[str, str]:
    """Somebody must be on the main route, only a plan with a feint can assign one, and (``reach``: company -> routes)
    no company may be sent to a route it could only get to by driving through Blue's defence."""

    def ok(u: str, route: str | None) -> bool:
        return reach is None or _company(u) not in reach or route in reach[_company(u)]

    out = {}
    for u, g in assign.items():
        if g == "feint":
            g = "feint" if feint and ok(u, feint) else "reserve"
        elif g != "reserve" and not ok(u, g):
            g = main if ok(u, main) else reach[_company(u)][0]  # its own nearest route
        if g == "reserve" and not ok(u, main):  # a reserve is committed to the main route, so it must reach it
            g = reach[_company(u)][0]
        out[u] = g
    if out and main not in out.values():
        first = min((_company(u) for u in out if ok(u, main)), default=min(_company(u) for u in out))
        out = {u: (main if _company(u) == first else g) for u, g in out.items()}
    return out


def _reserve_route(g: dict[str, Any], assign: dict[str, str], reach: dict[str, list[str]] | None) -> dict[str, Any]:
    """Drop a planned reserve route that a reserve company could not reach."""
    rr = g.get("reserve_route")
    bad = rr and reach and any(v == "reserve" and rr not in reach.get(_company(u), [rr]) for u, v in assign.items())
    return {"reserve_route": None if bad else rr}


def coa_from_genome(g: dict[str, Any], coa_id: str, name: str | None = None,
                    reach: dict[str, list[str]] | None = None) -> RedCOA:
    """Repair constraints and build a validated RedCOA."""
    main = g["main_axis"]
    feint = g.get("feint")
    if feint is not None and feint["route"] == main:
        feint = None
    r = _clip("reserve_fraction", g["reserve_fraction"])
    f = _clip("feint_fraction", feint["fraction"]) if feint else 0.0
    assign = _repair_assignments(dict(g.get("assignments") or {}), main, feint["route"] if feint else None, reach)
    if r + f > MAX_RESERVE_PLUS_FEINT:
        k = MAX_RESERVE_PLUS_FEINT / (r + f)
        r, f = r * k, f * k
    w = {k: max(0.0, float(v)) for k, v in g["weights"].items()}
    for r_ in set(assign.values()) - {"reserve", "feint"}:
        w.setdefault(r_, 0.1)
    w[main] = max(w.get(main, 0.0), max(w.values(), default=0.0), 1e-6)
    # main axis must strictly hold the largest share
    others = {k: v for k, v in w.items() if k != main}
    if others and max(others.values()) >= w[main]:
        w[main] = max(others.values()) * 1.05
    tot = sum(w.values())
    avail = 1.0 - r - f
    split = {k: v / tot * avail for k, v in w.items()}
    used = set(assign.values())  # a route with a company on it must stay in the plan
    small = [k for k, v in split.items() if v < MIN_SHARE and k != main and k not in used]
    if small:
        for k in small:
            del split[k]
        s = sum(split.values())
        split = {k: v / s * avail for k, v in split.items()}
    split = {k: round(v, 4) for k, v in sorted(split.items())}
    drift = round(avail - sum(split.values()), 4)
    split[main] = round(split[main] + drift, 4)
    data = {
        "id": coa_id,
        "name": name or f"Adaptive Red {coa_id}",
        "description": "Generated by the adaptive worst-case Red search (sim/red/adaptive.py).",
        "main_axis": main,
        "force_split": split,
        "reserve_fraction": round(r, 4),
        "h_hour_h": round(_clip("h_hour_h", g["h_hour_h"]), 3),
        "attack_type": g["attack_type"],
        "prep_fires_h": round(_clip("prep_fires_h", g["prep_fires_h"]), 3),
        "ew_intensity": round(_clip("ew_intensity", g["ew_intensity"]), 3),
        "uas_intensity": round(_clip("uas_intensity", g["uas_intensity"]), 3),
        "cyber_intensity": round(_clip("cyber_intensity", g["cyber_intensity"]), 3),
        "maritime_intensity": round(_clip("maritime_intensity", g["maritime_intensity"]), 3),
        "speed_mult": round(_clip("speed_mult", g["speed_mult"]), 3),
        "feint": None if not feint else {"route": feint["route"], "fraction": round(f, 4),
                                         "t_offset_h": round(_clip("feint_t_offset_h", feint["t_offset_h"]), 3)},
        "objective_priority": list(g.get("objective_priority") or []),
        "commit_reserve_on": g.get("commit_reserve_on", "main_axis_success"),
        "assignments": assign,
        **{k: g[k] for k in KEEP if k in g},
        **_reserve_route(g, assign, reach),
        "tags": ["adaptive"],
    }
    return RedCOA.model_validate(data)


def _key(coa: RedCOA) -> str:
    d = coa.model_dump(exclude={"id", "name", "description", "tags"})
    return json.dumps(d, sort_keys=True, default=str)


# --------------------------------------------------------------------------------------
# Evolutionary search
# --------------------------------------------------------------------------------------


class _Ops:
    def __init__(self, base: Sequence[RedCOA], rng: np.random.Generator, p_mut: float):
        routes: set[str] = set()
        for c in base:
            routes.add(c.main_axis)
            routes.update(c.force_split)
            if c.feint:
                routes.add(c.feint.route)
        self.routes = sorted(routes)
        self.prio = {}
        for c in base:  # objective priority follows the main axis (first base COA using it)
            self.prio.setdefault(c.main_axis, list(c.objective_priority))
        self.rng = rng
        self.p = p_mut

    def mutate(self, g: dict[str, Any]) -> dict[str, Any]:
        g = json.loads(json.dumps(g))
        rng, p = self.rng, self.p
        if rng.random() < p:
            old = g["main_axis"]
            g["main_axis"] = self.routes[int(rng.integers(len(self.routes)))]
            if g.get("assignments"):
                g["assignments"] = swap_main(g["assignments"], old, g["main_axis"])
            if g["main_axis"] in self.prio:
                g["objective_priority"] = list(self.prio[g["main_axis"]])
        if rng.random() < p:  # perturb avenue weights on the simplex
            w = {r: float(g["weights"].get(r, 0.0)) for r in self.routes}
            for r in self.routes:
                if w[r] <= 0 and rng.random() < 0.3:
                    w[r] = float(rng.uniform(0.05, 0.3))
                elif w[r] > 0:
                    w[r] *= float(math.exp(rng.normal(0.0, 0.35)))
                    if rng.random() < 0.1:
                        w[r] = 0.0
            g["weights"] = {k: v for k, v in w.items() if v > 0} or {g["main_axis"]: 1.0}
        for name in ("reserve_fraction", "h_hour_h", "prep_fires_h", "ew_intensity", "uas_intensity",
                     "cyber_intensity", "maritime_intensity", "speed_mult"):
            if rng.random() < p:
                lo, hi = BOUNDS[name]
                g[name] = _clip(name, g[name] + float(rng.normal(0.0, 0.2 * (hi - lo))))
        if g.get("assignments") and rng.random() < p:  # send one company somewhere else
            cos = sorted({_company(u) for u in g["assignments"]})
            co = cos[int(rng.integers(len(cos)))]
            opts = [*self.routes, "reserve", *(["feint"] if g.get("feint") else [])]
            to = opts[int(rng.integers(len(opts)))]
            g["assignments"] = {u: (to if _company(u) == co else r) for u, r in g["assignments"].items()}
        if rng.random() < p * 0.5:
            g["attack_type"] = "hasty" if g["attack_type"] == "deliberate" else "deliberate"
        if rng.random() < p * 0.5:  # feint on/off / re-route
            alts = [r for r in self.routes if r != g["main_axis"]]
            if g.get("feint") is None and alts:
                g["feint"] = {"route": alts[int(rng.integers(len(alts)))],
                              "fraction": float(rng.uniform(*BOUNDS["feint_fraction"])),
                              "t_offset_h": float(rng.uniform(*BOUNDS["feint_t_offset_h"]))}
            else:
                g["feint"] = None
        elif g.get("feint") is not None and rng.random() < p:
            g["feint"]["fraction"] = _clip("feint_fraction", g["feint"]["fraction"] + float(rng.normal(0, 0.05)))
            g["feint"]["t_offset_h"] = _clip("feint_t_offset_h", g["feint"]["t_offset_h"] + float(rng.normal(0, 0.4)))
        return g

    def crossover(self, a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
        child = {}
        for k in sorted(a):
            child[k] = json.loads(json.dumps(a[k] if self.rng.random() < 0.5 else b.get(k, a[k])))
        if child["objective_priority"] != a["objective_priority"] and child["main_axis"] in self.prio:
            child["objective_priority"] = list(self.prio[child["main_axis"]])
        src = a if child["main_axis"] == a["main_axis"] else b  # task organisation goes with the main effort
        child["assignments"] = dict(src.get("assignments") or {})
        return child


def search_worst_coa(
    evaluate: Callable[[RedCOA], float],
    base: list[RedCOA],
    *,
    budget: int,
    seed: int,
    mu: int = 6,
    lam: int = 12,
    p_mut: float = 0.3,
    reach: dict[str, list[str]] | None = None,
) -> AdaptiveResult:
    """(mu+lambda) evolutionary search minimising ``evaluate`` (Blue score) over RedCOAs."""
    if not base:
        raise ValueError("search_worst_coa needs at least one base COA")
    rng = np.random.default_rng(seed)
    ops = _Ops(base, rng, p_mut)
    cache: dict[str, float] = {}
    history: list[dict[str, Any]] = []
    best: tuple[float, RedCOA] | None = None
    n_eval = 0

    def ev(coa: RedCOA) -> float | None:
        nonlocal n_eval, best
        k = _key(coa)
        if k in cache:
            return cache[k]
        if n_eval >= budget:
            return None
        score = float(evaluate(coa))
        n_eval += 1
        cache[k] = score
        if best is None or score < best[0]:
            best = (score, coa)
        history.append({"eval": n_eval, "coa_id": coa.id, "score": score, "best": best[0],
                        "main_axis": coa.main_axis, "h_hour_h": coa.h_hour_h, "attack_type": coa.attack_type,
                        "ew_intensity": coa.ew_intensity, "uas_intensity": coa.uas_intensity})
        return score

    pop: list[tuple[float, int, dict[str, Any], RedCOA]] = []
    uid = 0
    for c in base:
        s = ev(c)
        if s is not None:
            pop.append((s, uid, genome_from_coa(c), c))
            uid += 1
    tries = 0
    while len(pop) < mu and n_eval < budget and tries < 50 * mu:
        tries += 1
        g = ops.mutate(genome_from_coa(base[int(rng.integers(len(base)))]))
        c = coa_from_genome(g, f"adaptive-{uid:04d}", reach=reach)
        s = ev(c)
        if s is not None:
            pop.append((s, uid, g, c))
            uid += 1
    pop.sort(key=lambda x: (x[0], x[1]))
    pop = pop[:mu]
    stall = 0
    while n_eval < budget and stall < 20 * lam and pop:
        kids = []
        for _ in range(lam):
            if n_eval >= budget:
                break

            def pick(pop=pop):
                i, j = rng.integers(len(pop)), rng.integers(len(pop))
                return pop[min(i, j)]  # pop is sorted: lower index = better

            p1 = pick()
            g = ops.crossover(p1[2], pick()[2]) if rng.random() < 0.5 else p1[2]
            g = ops.mutate(g)
            c = coa_from_genome(g, f"adaptive-{uid:04d}", reach=reach)
            before = n_eval
            s = ev(c)
            if s is None:
                break
            stall = stall + 1 if n_eval == before else 0
            kids.append((s, uid, g, c))
            uid += 1
        pop = sorted(pop + kids, key=lambda x: (x[0], x[1]))[:mu]
    assert best is not None
    return AdaptiveResult(coa=best[1], score=best[0], history=history, evaluations=n_eval)


# --------------------------------------------------------------------------------------
# UCB1 bandit over the discrete COA library
# --------------------------------------------------------------------------------------


def select_coa_bandit(
    evaluate: Callable[[RedCOA], float],
    coas: Sequence[RedCOA],
    budget: int,
    seed: int,
    c: float = 1.0,
) -> BanditResult:
    """UCB1 minimising the mean Blue score. Ties are broken by a seeded random permutation."""
    if not coas:
        raise ValueError("no COAs")
    rng = np.random.default_rng(seed)
    order = [int(i) for i in rng.permutation(len(coas))]
    n = [0] * len(coas)
    tot = [0.0] * len(coas)
    hist: list[dict[str, Any]] = []
    scores: list[float] = []
    for step in range(max(budget, 0)):
        if step < len(coas):
            i = order[step]
        else:
            span = (max(scores) - min(scores)) or 1.0
            N = sum(n)

            def ucb(k: int, span: float = span, N: int = N) -> float:
                return -tot[k] / n[k] + c * span * math.sqrt(2.0 * math.log(N) / n[k])

            i = max(order, key=lambda k: (ucb(k), -order.index(k)))
        s = float(evaluate(coas[i]))
        n[i] += 1
        tot[i] += s
        scores.append(s)
        hist.append({"step": step + 1, "coa_id": coas[i].id, "score": s})
    played = [k for k in range(len(coas)) if n[k] > 0] or [order[0]]
    best = min(played, key=lambda k: (tot[k] / n[k] if n[k] else math.inf, -n[k], order.index(k)))
    return BanditResult(
        coa=coas[best], score=tot[best] / n[best] if n[best] else math.nan,
        counts={coas[k].id: n[k] for k in range(len(coas))},
        means={coas[k].id: (tot[k] / n[k] if n[k] else math.nan) for k in range(len(coas))},
        history=hist,
    )


def seeded(fn: Callable[[RedCOA, int], float], base_seed: int) -> Callable[[RedCOA], float]:
    """Wrap ``fn(coa, seed)`` into ``evaluate(coa)`` that uses seeds base_seed, base_seed+1, ...
    (deterministic sequence of fresh replications, as UCB1 needs a stochastic evaluator)."""
    counter = [0]

    def evaluate(coa: RedCOA) -> float:
        s = base_seed + counter[0]
        counter[0] += 1
        return float(fn(coa, s))

    return evaluate
