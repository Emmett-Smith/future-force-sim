"""Robust force-design optimizer (NSGA-II via Optuna) with a Pareto front.

Genome (fixed-length so NSGA-II crossover/mutation works across seed designs)
    base        which seed design to start from (data/designs or --seed-designs)
    q<i>        quantity multiplier of element slot i   in {0, 0.5, 0.75, 1, 1.25, 1.5, 2}
    a<i>        autonomy of element slot i (uncrewed only) in {keep, hitl, hotl, auto}; ignored if the
                platform does not support the level or the scenario ROE forbids it
    template    position template for DEFEND elements: as_designed | forward | depth
                (swaps named battle positions BP_x2 <-> BP_x1 along each avenue)
    reserve     share of maneuver platforms held in reserve elements: keep | 0.0 | 0.15 | 0.3
                (only acts on designs that have reserve elements; platforms move between reserve
                and committed maneuver elements, total unchanged)
    add<j>      lots of add-on package j from a platform menu built from the Blue catalog
                (ISR, strike, fires, AD/C-UAS, EW, maneuver, engineer, maritime), each lot ~2% of
                the budget cap; only platforms that are fielded / near_term in data/fielding.yaml
                (five-year fieldability rule) are ever on the menu; add<j>_sector chooses NORTH | CENTRAL | SOUTH placement
Repair
    While the design exceeds the budget cap (or personnel cap) the element with the largest cost
    (personnel) contribution loses 10% of its platforms (at least 1).
Evaluation (common random numbers)
    Every candidate is run on the SAME list of (variant, COA, seed) cells -- ``runs_per_eval`` cells
    covering every variant -- through the parallel Monte Carlo runner. Robust score =
    mean(total) - lam * std(total) over those cells. Identical designs are evaluated once.
Objectives (NSGA-II, Pareto front)
    maximise robust score, minimise force cost (USD), minimise human risk (mean Blue casualties).
Outputs (results/optimizer/)
    designs/<opt_name_rank>.yaml   top designs (loadable by id in the MC runner / API)
    evidence/<id>.json             genome, objectives, per-cell scores, optional confirmation MC
    <name>_candidates.csv          every evaluated candidate
    latest.json                    OptimizerResults (ParetoPoint list + top design ids)

CLI (``make optimize``)::

    python -m sim.analytics.optimizer --generations 20 --population 24 [--runs-per-eval 10] [--lam 0.5]
        [--seed-designs a,b] [--confirm-seeds 2] [--name NAME] [--workers K] [--fake]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import logging
import math
import sys
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import numpy as np
import yaml

from sim.analytics import montecarlo as mc
from sim.analytics import results_db
from sim.core.contracts import AutonomyLevel, Category, Fidelity, LostLinkBehavior, MissionKind, RunSpec

log = logging.getLogger(__name__)

MULTS = [0.0, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0]
AUTONOMY = {"hitl": AutonomyLevel.HUMAN_IN_THE_LOOP, "hotl": AutonomyLevel.HUMAN_ON_THE_LOOP,
            "auto": AutonomyLevel.AUTONOMOUS}
TEMPLATES = ["as_designed", "forward", "depth"]
RESERVES = ["keep", "0.0", "0.15", "0.3"]
SECTORS = ["NORTH", "CENTRAL", "SOUTH"]
FORWARD = {"BP_N2": "BP_N1", "BP_C3": "BP_C2", "BP_C2": "BP_C1", "BP_S2": "BP_S1"}
DEPTH = {"BP_N1": "BP_N2", "BP_C1": "BP_C2", "BP_C2": "BP_C3", "BP_S1": "BP_S2"}
MAX_LOTS = 3
LOT_BUDGET_FRAC = 0.02
#: category -> (mission, named-position kind, area: "sector" | sector id | None)
MENU_CATS: dict[Category, tuple[MissionKind, str, str | None]] = {
    Category.ISR: (MissionKind.SCREEN, "observation_post", "sector"),
    Category.RECON: (MissionKind.SCREEN, "observation_post", "sector"),
    Category.STRIKE: (MissionKind.STRIKE, "launch_site", "EA_EAST"),
    Category.FIRES: (MissionKind.STRIKE, "firing_point", "EA_EAST"),
    Category.AIR_DEFENSE: (MissionKind.AIR_DEFENSE, "air_defense_site", None),
    Category.C_UAS: (MissionKind.AIR_DEFENSE, "air_defense_site", None),
    Category.EW: (MissionKind.EW_SUPPORT, "battle_position", "sector"),
    Category.MANEUVER: (MissionKind.DEFEND, "battle_position", None),
    Category.ENGINEER: (MissionKind.OBSTACLE, "obstacle_site", None),
    Category.MARITIME: (MissionKind.PATROL, "patrol_box", "LITTORAL"),
}


# --------------------------------------------------------------------------------------
# Design arithmetic
# --------------------------------------------------------------------------------------


def _crewed_personnel(p: Any) -> int:
    return int(p.crew + p.dismounts) if getattr(p, "crewed", False) else 0


def design_cost_personnel(design: Any, catalog: dict[str, Any]) -> tuple[float, int]:
    cost, pers = 0.0, 0
    for e in design.elements:
        p = catalog.get(e.platform)
        if p is None:
            continue
        cost += e.quantity * float(p.unit_cost_usd)
        pers += e.quantity * _crewed_personnel(p)
    for n in design.c2_nodes:
        p = catalog.get(n.platform) if n.platform else None
        if p is not None:
            cost += float(p.unit_cost_usd) * n.redundancy
            pers += _crewed_personnel(p) * n.redundancy
    return cost, pers


def menu_fieldable(platform_id: str, fielding: dict[str, dict[str, Any]]) -> bool:
    """Five-year fieldability gate for add-on packages (data/fielding.yaml): a platform may be
    proposed only if its status is ``fielded`` or ``near_term``. If the register exists, a platform
    missing from it is NOT proposed (fieldability unproven); with no register, nothing is filtered."""
    if not fielding:
        return True
    rec = fielding.get(platform_id)
    return rec is not None and rec.get("status") in ("fielded", "near_term")


def build_menu(catalog: dict[str, Any], budget_cap: float, max_items: int = 12,
               fielding: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Add-on packages: up to 2 Blue platforms per useful category (uncrewed first, then cheapest).
    Never proposes a platform that fails the five-year fieldability rule (``menu_fieldable``)."""
    from sim.core.design_tools import load_fielding

    if fielding is None:
        fielding = load_fielding()
    by_cat: dict[Category, list[Any]] = {}
    for p in catalog.values():
        if getattr(p, "side", "any") == "red" or not p.id.startswith("blue_") or p.category not in MENU_CATS:
            continue
        if "not_in_optimizer_menu" in p.tags or not menu_fieldable(p.id, fielding):  # keeps saved searches repeatable
            continue
        if p.unit_cost_usd <= 0:
            continue
        by_cat.setdefault(p.category, []).append(p)
    menu = []
    for cat in MENU_CATS:
        for p in sorted(by_cat.get(cat, []), key=lambda p: (p.crewed, p.unit_cost_usd, p.id))[:2]:
            lot = int(max(1, min(12, round(LOT_BUDGET_FRAC * budget_cap / float(p.unit_cost_usd)))))
            mission, kind, area = MENU_CATS[cat]
            menu.append({"platform": p.id, "category": cat.value, "mission": mission.value, "kind": kind,
                         "area": area, "lot": lot})
    return menu[:max_items]


def _position_for(scenario: Any, kind: str, sector: str) -> dict[str, Any]:
    cands = [n for n in scenario.named_positions if n.kind == kind]
    in_sec = [n for n in cands if n.sector == sector]
    pick = (in_sec or cands or [None])[0]
    return {"named": pick.id} if pick is not None else {"sector": sector}


def apply_genome(base: Any, params: dict[str, Any], *, menu: list[dict[str, Any]], catalog: dict[str, Any],
                 scenario: Any, new_id: str) -> Any:
    """Build a candidate ForceDesign from a base design and a genome (see module docstring)."""
    from sim.core.schemas import DesignElement, ForceDesign

    d = base.model_copy(deep=True)
    lethal_max = scenario.roe.lethal_autonomy_max.ordinal if scenario is not None else 3
    for i, e in enumerate(d.elements):
        m = float(params.get(f"q{i}", 1.0))
        e.quantity = int(round(e.quantity * m))
        a = params.get(f"a{i}", "keep")
        p = catalog.get(e.platform)
        if a in AUTONOMY and p is not None and not p.crewed:
            lvl = AUTONOMY[a]
            if lvl in p.autonomy_levels and lvl.ordinal <= lethal_max:
                e.autonomy = lvl
                # lost-link autonomous engagement is only legal at the AUTONOMOUS level
                # (validate_design); below it the element holds weapons-tight on link loss
                if e.lost_link is LostLinkBehavior.AUTONOMOUS_ENGAGE and lvl is not AutonomyLevel.AUTONOMOUS:
                    e.lost_link = LostLinkBehavior.HOLD
    # position template
    tmpl = params.get("template", "as_designed")
    mapping = FORWARD if tmpl == "forward" else DEPTH if tmpl == "depth" else {}
    known = {n.id for n in scenario.named_positions} if scenario is not None else set()
    for e in d.elements:
        if e.mission is MissionKind.DEFEND and not e.reserve and e.position.named in mapping:
            tgt = mapping[e.position.named]
            if tgt in known:
                e.position = e.position.model_copy(update={"named": tgt})
    # reserve share among maneuver elements
    r = params.get("reserve", "keep")
    if r != "keep":
        man = [e for e in d.elements if (catalog.get(e.platform) is not None
                                         and catalog[e.platform].category is Category.MANEUVER)]
        res = [e for e in man if e.reserve]
        com = [e for e in man if not e.reserve]
        total = sum(e.quantity for e in man)
        if res and com and total > 0:
            want = int(round(float(r) * total))
            _redistribute(res, want)
            _redistribute(com, total - want)
    # add-on packages
    parent = d.c2_nodes[0].id if d.c2_nodes else None
    for j, item in enumerate(menu):
        lots = int(params.get(f"add{j}", 0))
        if lots <= 0:
            continue
        sector = params.get(f"add{j}_sector", "CENTRAL")
        area = item["area"]
        area = sector if area == "sector" else area
        taken = {e.id for e in d.elements} | {n.id for n in d.c2_nodes}
        aid, k = f"opt_add_{j}", 2
        while aid in taken:  # seed designs that are themselves optimizer output already carry opt_add_<j>
            aid, k = f"opt_add_{j}_{k}", k + 1
        d.elements.append(DesignElement.model_validate({
            "id": aid, "name": f"Add-on {item['platform']} ({sector.lower()})",
            "platform": item["platform"], "quantity": lots * item["lot"], "mission": item["mission"],
            "position": _position_for(scenario, item["kind"], sector), "area": area, "parent": parent,
            "notes": "added by optimizer"}))
    d.id = new_id
    d.name = f"{base.name} [optimized {new_id}]"
    d.tags = sorted(set(d.tags) | {"optimizer"})
    return ForceDesign.model_validate(d.model_dump())


def _redistribute(elems: list[Any], total: int) -> None:
    w = np.array([max(e.quantity, 1) for e in elems], dtype=float)
    q = np.floor(total * w / w.sum()).astype(int)
    q[: total - q.sum()] += 1
    for e, n in zip(elems, q):
        e.quantity = int(n)


def repair(design: Any, catalog: dict[str, Any], budget_cap: float, personnel_cap: float | None) -> Any:
    """Trim the biggest cost (or personnel) contributor by 10% until within the caps."""
    d = design
    for _ in range(2000):
        cost, pers = design_cost_personnel(d, catalog)
        over_cost = cost > budget_cap
        over_pers = personnel_cap is not None and pers > personnel_cap
        if not (over_cost or over_pers):
            break

        def contrib(e: Any, by_cost: bool = over_cost) -> float:
            p = catalog.get(e.platform)
            if p is None or e.quantity <= 0:
                return -1.0
            return e.quantity * (float(p.unit_cost_usd) if by_cost else _crewed_personnel(p))

        e = max(d.elements, key=contrib)
        if contrib(e) <= 0:
            break
        e.quantity = max(0, e.quantity - max(1, int(math.ceil(0.1 * e.quantity))))
    return d


def _content_hash(design: Any) -> str:
    return hashlib.sha256(design.model_dump_json(exclude={"id", "name"}).encode()).hexdigest()[:16]


# --------------------------------------------------------------------------------------
# Evaluation
# --------------------------------------------------------------------------------------


def eval_cells(variants: list[str], coas: list[str], n: int, seed: int, seed0: int = 9000) -> list[tuple[str, str, int]]:
    """Balanced, fixed (variant, COA, seed) cells shared by all candidates (common random numbers)."""
    rng = np.random.default_rng(seed)
    n = max(n, len(variants))
    order = [c for c in coas]
    rng.shuffle(order)
    return [(variants[i % len(variants)], order[(i // len(variants) + i) % len(order)], seed0 + i) for i in range(n)]


def pareto_mask(points: np.ndarray) -> np.ndarray:
    """Non-dominated mask for minimisation of every column."""
    n = len(points)
    mask = np.ones(n, dtype=bool)
    for i in range(n):
        if not mask[i]:
            continue
        dom = np.all(points <= points[i], axis=1) & np.any(points < points[i], axis=1)
        if dom.any():
            mask[i] = False
    return mask


def run_optimizer(req: Any, *, on_progress: Any = None, cancel_event: Any = None, job_id: str = "",
                  name: str | None = None, workers: int | None = None, run_fn: Any = None,
                  base_designs: dict[str, Any] | None = None, catalog: dict[str, Any] | None = None,
                  confirm_seeds: int = 0, top_n: int = 10, fidelity: str = "aggregate",
                  duration_h: float | None = None, root: Any = None) -> Any:
    """Run NSGA-II over the genome. ``req`` is a ``sim.api.schema.OptimizeRequest``."""
    import optuna

    from sim.api.schema import OptimizerResults, ParetoPoint
    from sim.core.schemas import list_designs, load_catalog, load_scenario

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    scenario = load_scenario()
    catalog = catalog if catalog is not None else load_catalog()
    cap = float(req.budget_cap_usd or scenario.blue_constraints.get("budget_cap_usd", 1.5e9))
    pcap = scenario.blue_constraints.get("personnel_cap")
    if base_designs is None:
        ids = list(req.seed_designs) or list_designs()
        base_designs = {k: v for k, v in mc.load_designs(ids).items() if v is not None}
    from sim.core.design_tools import load_fielding

    fielding = load_fielding()
    def _platforms(d: Any) -> set[str]:
        return {e.platform for e in d.elements} | {n.platform for n in d.c2_nodes if n.platform}

    unfieldable = {b: sorted(pid for pid in _platforms(d) if fielding.get(pid, {}).get("status") == "beyond_5yr")
                   for b, d in base_designs.items()}
    unfieldable = {b: v for b, v in unfieldable.items() if v}
    if unfieldable:  # never propose (descendants of) designs with beyond_5yr platforms
        log.warning("optimizer: skipping seed designs with beyond_5yr platforms: %s", unfieldable)
        base_designs = {b: d for b, d in base_designs.items() if b not in unfieldable}
    if not base_designs:
        raise ValueError("optimizer needs at least one seed design (data/designs/*.yaml or seed_designs)"
                         " that passes the five-year fieldability rule")
    bases = sorted(base_designs)
    n_slots = max(len(base_designs[b].elements) for b in bases)
    menu = build_menu(catalog, cap, fielding=fielding)
    variants = mc.resolve_variants(req.variants)
    coas = mc.resolve_coas(req.coas, scenario)
    cells = eval_cells(variants, coas, int(req.runs_per_eval), int(req.seed))
    name = name or f"opt{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}"
    study_name = f"opt_{name}"
    fid = Fidelity(fidelity)

    sampler = optuna.samplers.NSGAIISampler(population_size=int(req.population), seed=int(req.seed))
    study = optuna.create_study(directions=["maximize", "minimize", "minimize"], sampler=sampler)
    for b in bases:
        p: dict[str, Any] = {"template": "as_designed", "reserve": "keep"}
        if len(bases) > 1:
            p["base"] = b
        p.update({f"q{i}": 1.0 for i in range(n_slots)})
        p.update({f"a{i}": "keep" for i in range(n_slots)})
        p.update({f"add{j}": 0 for j in range(len(menu))})
        p.update({f"add{j}_sector": "CENTRAL" for j in range(len(menu))})
        study.enqueue_trial(p)

    def suggest(trial: Any) -> dict[str, Any]:
        p = {}
        p["base"] = trial.suggest_categorical("base", bases) if len(bases) > 1 else bases[0]
        for i in range(n_slots):
            p[f"q{i}"] = trial.suggest_categorical(f"q{i}", MULTS)
            p[f"a{i}"] = trial.suggest_categorical(f"a{i}", ["keep", *AUTONOMY])
        p["template"] = trial.suggest_categorical("template", TEMPLATES)
        p["reserve"] = trial.suggest_categorical("reserve", RESERVES)
        for j in range(len(menu)):
            p[f"add{j}"] = trial.suggest_int(f"add{j}", 0, MAX_LOTS)
            p[f"add{j}_sector"] = trial.suggest_categorical(f"add{j}_sector", SECTORS)
        return p

    cache: dict[str, dict[str, Any]] = {}
    records: list[dict[str, Any]] = []
    total = int(req.generations) * int(req.population)
    t0 = time.perf_counter()
    for gen in range(int(req.generations)):
        if cancel_event is not None and cancel_event.is_set():
            break
        trials, cands = [], []
        for _ in range(int(req.population)):
            tr = study.ask()
            params = suggest(tr)
            cid = f"{name}_g{gen:02d}_t{tr.number:04d}"
            dsg = apply_genome(base_designs[params["base"]], params, menu=menu, catalog=catalog,
                               scenario=scenario, new_id=cid)
            dsg = repair(dsg, catalog, cap, pcap)
            trials.append(tr)
            cands.append((cid, params, dsg, _content_hash(dsg)))
        new = {h: (cid, dsg) for cid, _, dsg, h in cands if h not in cache}
        specs = [RunSpec(design_id=cid, coa_id=c, variant=v, seed=s, fidelity=fid, keep_events=False,
                         duration_h=duration_h, tag="opt")
                 for h, (cid, _) in new.items() for (v, c, s) in cells]
        designs = {cid: dsg for h, (cid, dsg) in new.items()}
        if specs:
            mc.execute(specs, study=study_name, designs=designs, run_fn=run_fn, workers=workers,
                       cancel_event=cancel_event, root=root)
            df = results_db.load_runs(study_name, root, where=None)
            for h, (cid, dsg) in new.items():
                sub = df[df["design_id"] == cid]
                tots = sub["total"].to_numpy(dtype=float)
                if len(tots) == 0:
                    continue
                std = float(tots.std(ddof=1)) if len(tots) > 1 else 0.0
                cost, pers = design_cost_personnel(dsg, catalog)
                if cost <= 0 and "blue_force_cost_usd" in sub:
                    cost = float(sub["blue_force_cost_usd"].mean())
                cache[h] = {"mean": float(tots.mean()), "std": std, "robust": float(tots.mean()) - req.lam * std,
                            "cost": cost, "personnel": pers, "p_win": float(sub["win"].astype(float).mean()),
                            "human_risk": float(sub["blue_personnel_cas"].mean()),
                            "cells": {f"{r.variant}|{r.coa_id}|{r.seed}": float(r.total) for r in sub.itertuples()},
                            "first_id": cid}
        for tr, (cid, params, dsg, h) in zip(trials, cands):
            ev = cache.get(h)
            if ev is None:  # cancelled before evaluation
                study.tell(tr, state=optuna.trial.TrialState.FAIL)
                continue
            study.tell(tr, [ev["robust"], ev["cost"], ev["human_risk"]])
            records.append({"design_id": cid, "gen": gen, "trial": tr.number, "hash": h, "params": params,
                            "design": dsg, **{k: v for k, v in ev.items() if k != "cells"}})
        if on_progress:
            on_progress(min(total, (gen + 1) * int(req.population)), total)
        best = max((r["robust"] for r in records), default=float("nan"))
        print(f"  gen {gen + 1}/{req.generations}: evaluated {len(new)} new designs, best robust {best:.1f}, "
              f"{time.perf_counter() - t0:.0f}s", file=sys.stderr, flush=True)

    return _finalise(records, cache, name, job_id, top_n, confirm_seeds, req, run_fn, workers, fidelity, root,
                     OptimizerResults, ParetoPoint)


def _finalise(records, cache, name, job_id, top_n, confirm_seeds, req, run_fn, workers, fidelity, root,
              OptimizerResults, ParetoPoint):
    out_dir = results_db.results_root(root) / "optimizer"
    (out_dir / "designs").mkdir(parents=True, exist_ok=True)
    (out_dir / "evidence").mkdir(parents=True, exist_ok=True)
    uniq: dict[str, dict[str, Any]] = {}
    for r in records:
        uniq.setdefault(r["hash"], r)
    rows = list(uniq.values())
    if not rows:
        res = OptimizerResults(job_id=job_id or name, created=_now(), points=[], top_designs=[])
        results_db.save_json(out_dir / "latest.json", res.model_dump())
        return res
    pts = np.array([[-r["robust"], r["cost"], r["human_risk"]] for r in rows])
    front = pareto_mask(pts)
    order = sorted(range(len(rows)), key=lambda i: -rows[i]["robust"])
    top_idx = order[:top_n]
    saved: dict[int, str] = {}
    for rank, i in enumerate(top_idx, 1):
        r = rows[i]
        new_id = f"opt_{name}_{rank:02d}"
        dsg = r["design"].model_copy(deep=True)
        dsg.id = new_id
        dsg.description = (f"Optimizer output ({name}, rank {rank}): robust {r['robust']:.1f}, mean {r['mean']:.1f}, "
                           f"std {r['std']:.1f}, cost ${r['cost'] / 1e6:.0f}M. {dsg.description}")[:2000]
        with open(out_dir / "designs" / f"{new_id}.yaml", "w") as f:
            yaml.safe_dump({"design": dsg.model_dump(mode="json", exclude_none=True)}, f, sort_keys=False)
        ev = {k: v for k, v in r.items() if k not in ("design",)}
        ev.update({"saved_id": new_id, "rank": rank, "on_front": bool(front[i]), "lam": req.lam,
                   "cells": cache[r["hash"]]["cells"]})
        results_db.save_json(out_dir / "evidence" / f"{new_id}.json", ev)
        saved[i] = new_id
    if confirm_seeds > 0 and saved:
        designs = {sid: _load_saved(out_dir, sid) for sid in saved.values()}
        _, mcres = mc.run_study(list(designs), req.coas, req.variants, confirm_seeds, study=f"opt_{name}_confirm",
                                fidelity=fidelity, run_fn=run_fn, workers=workers, designs=designs, root=root,
                                save_latest=False)
        for ds in mcres.designs:
            p = out_dir / "evidence" / f"{ds.design_id}.json"
            ev = results_db.load_json(p) or {}
            ev["confirmation_mc"] = ds.model_dump()
            results_db.save_json(p, ev)
    points = [ParetoPoint(design_id=saved.get(i, r["design_id"]), robust_score=r["robust"], mean_score=r["mean"],
                          cost_usd=r["cost"], human_risk=r["human_risk"], personnel=int(r["personnel"]),
                          on_front=bool(front[i])) for i, r in enumerate(rows)]
    res = OptimizerResults(job_id=job_id or name, created=_now(), points=points,
                           top_designs=[saved[i] for i in top_idx])
    results_db.save_json(out_dir / "latest.json", res.model_dump())
    results_db.save_json(out_dir / f"{name}.json", res.model_dump())
    with open(out_dir / f"{name}_candidates.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["design_id", "gen", "robust", "mean", "std", "p_win", "cost_usd", "personnel", "human_risk",
                    "on_front", "genome"])
        for i, r in enumerate(rows):
            w.writerow([saved.get(i, r["design_id"]), r["gen"], f"{r['robust']:.2f}", f"{r['mean']:.2f}",
                        f"{r['std']:.2f}", f"{r['p_win']:.3f}", f"{r['cost']:.0f}", r["personnel"],
                        f"{r['human_risk']:.1f}", int(front[i]),
                        ";".join(f"{k}={v}" for k, v in r["params"].items() if v not in (0, 1.0, "keep"))])
    return res


def _load_saved(out_dir: Any, sid: str) -> Any:
    from sim.core.schemas import load_design

    return load_design(out_dir / "designs" / f"{sid}.yaml")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def main(argv: Sequence[str] | None = None) -> int:
    from sim.api.schema import OptimizeRequest

    ap = argparse.ArgumentParser(prog="python -m sim.analytics.optimizer")
    ap.add_argument("--generations", type=int, default=20)
    ap.add_argument("--population", type=int, default=24)
    ap.add_argument("--runs-per-eval", type=int, default=10)
    ap.add_argument("--lam", type=float, default=0.5)
    ap.add_argument("--variants", default="all")
    ap.add_argument("--coas", default="all")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--seed-designs", default="", help="comma list (default: all data/designs)")
    ap.add_argument("--budget-cap", type=float, default=None)
    ap.add_argument("--confirm-seeds", type=int, default=2, help="seeds/cell for the top-design confirmation MC")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--name", default=None)
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--fake", action="store_true", help="synthetic fake engine (smoke test only)")
    a = ap.parse_args(argv)
    req = OptimizeRequest(
        budget_cap_usd=a.budget_cap, generations=a.generations, population=a.population,
        runs_per_eval=a.runs_per_eval, lam=a.lam,
        variants="all" if a.variants == "all" else a.variants.split(","),
        coas=a.coas if a.coas in ("all", "standard") else a.coas.split(","),
        seed=a.seed, seed_designs=[s for s in a.seed_designs.split(",") if s],
    )
    res = run_optimizer(req, name=a.name, workers=a.workers, confirm_seeds=a.confirm_seeds, top_n=a.top,
                        run_fn="sim.analytics.fakes:fake_run" if a.fake else None)
    print(f"{'design':<32} {'robust':>7} {'mean':>6} {'cost $M':>8} {'risk':>6} {'front':>5}")
    by_id = {p.design_id: p for p in res.points}
    for d in res.top_designs:
        p = by_id[d]
        print(f"{d:<32} {p.robust_score:>7.1f} {p.mean_score:>6.1f} {p.cost_usd / 1e6:>8.0f} {p.human_risk:>6.1f} "
              f"{'yes' if p.on_front else 'no':>5}")
    print(f"{len(res.points)} unique designs evaluated; {sum(p.on_front for p in res.points)} on the Pareto front")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
