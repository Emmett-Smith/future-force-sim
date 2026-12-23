"""Red COA -> force allocation (which maneuver platforms go to which axis).

Plain-language model
--------------------
A Red COA says what *fraction* of the maneuver force (the three mechanized companies and the
tank company) attacks on each avenue of approach (``force_split``), how much is held back as a
reserve (``reserve_fraction``) and, optionally, what fraction conducts a feint (``feint``).

1. **Shares.** Groups are, in priority order: the main axis, the other axes in ``force_split``
   (largest first), the feint, the reserve. Reserve share = max(reserve_fraction,
   1 - sum(force_split) - feint fraction). Shares are normalised to sum to 1.
2. **Quotas.** With N maneuver platforms in total, each group gets round(share x N) platforms
   using the largest-remainder method, so the quotas always add up to exactly N.
3. **Filling.** Groups are filled in priority order. Each group pulls platforms from the
   companies whose start point is closest to the start of its route (the main axis takes the
   tank company first; supporting axes and feints prefer infantry companies); the reserve takes
   what is left. Inside a company platforms are taken in a fixed (id) order.
4. **Splitting.** In AGGREGATE fidelity a company is one entity with ``count`` platforms. If a
   company's platforms end up in more than one group, the entity is split into sub-entities
   ``<unit>-a``, ``<unit>-b``, ... (one per group, in fill order). Platform counts, personnel
   and cost are conserved exactly. In ENTITY fidelity every platform is already its own entity,
   so platforms are simply assigned; an "element" is then the set of platforms of one company
   that share a group (named the same way so both fidelities produce the same element ids).

Everything is deterministic (sorted ids, no randomness).
"""

from __future__ import annotations

import copy
import math
import string
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from sim.core.contracts import Entity, Side

MANEUVER_ROLES = ("maneuver", "armor")


# --------------------------------------------------------------------------------------
# Plain data
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Group:
    id: str  # route id for attack groups, "feint", "reserve"
    kind: str  # "main" | "support" | "feint" | "reserve"
    route_id: str | None
    share: float


@dataclass(frozen=True)
class Pool:
    """One maneuver company (all alive platforms of one OOB unit)."""

    unit_id: str
    role: str  # maneuver | armor
    start_xy: tuple[float, float]
    parts: tuple[tuple[str, int], ...]  # (entity id, count) sorted by entity id

    @property
    def count(self) -> int:
        return sum(c for _, c in self.parts)

    @property
    def armor(self) -> bool:
        return self.role == "armor"


@dataclass(frozen=True)
class Pull:
    unit_id: str
    group: str
    n: int


@dataclass(frozen=True)
class ElementSpec:
    """A maneuver element after allocation: platforms of one company assigned to one group."""

    id: str
    unit_id: str
    role: str
    group: str
    kind: str
    route_id: str | None
    n: int
    parts: tuple[tuple[str, int], ...]  # (source entity id, platforms taken) in take order


@dataclass
class AllocationPlan:
    groups: list[Group]
    quotas: dict[str, int]
    pulls: list[Pull]
    elements: list[ElementSpec] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        """JSON-friendly summary (published at ``world.blackboard["red.allocation"]``)."""
        return {
            "groups": [{"id": g.id, "kind": g.kind, "route": g.route_id, "share": round(g.share, 4),
                        "quota": self.quotas.get(g.id, 0)} for g in self.groups],
            "elements": [{"id": e.id, "unit": e.unit_id, "group": e.group, "route": e.route_id,
                          "n": e.n} for e in self.elements],
        }


# --------------------------------------------------------------------------------------
# Shares and quotas
# --------------------------------------------------------------------------------------


def coa_groups(coa: Any) -> list[Group]:
    """Ordered groups with normalised shares (see module docstring, step 1)."""
    split = {k: float(v) for k, v in dict(coa.force_split).items() if float(v) > 0}
    main = coa.main_axis
    if main not in split and split:
        # Main axis absent from the split: the largest split route acts as main effort route
        # for allocation purposes, but the COA's main_axis still names the main effort.
        split.setdefault(main, 0.0)
    feint_frac = 0.0
    feint_route = None
    if getattr(coa, "feint", None) is not None and float(coa.feint.fraction) > 0:
        feint_frac = float(coa.feint.fraction)
        feint_route = coa.feint.route
    reserve = max(float(coa.reserve_fraction), 1.0 - sum(split.values()) - feint_frac, 0.0)
    raw: list[tuple[str, str, str | None, float]] = [("main", main, main, split.get(main, 0.0))]
    others = sorted(((r, f) for r, f in split.items() if r != main), key=lambda rf: (-rf[1], rf[0]))
    raw += [("support", r, r, f) for r, f in others]
    if feint_route is not None:
        raw.append(("feint", "feint", feint_route, feint_frac))
    raw.append(("reserve", "reserve", None, reserve))
    total = sum(r[3] for r in raw)
    if total <= 0:
        raise ValueError(f"COA {coa.id}: no force allocated")
    return [Group(id=gid, kind=kind, route_id=route, share=f / total) for kind, gid, route, f in raw]


def largest_remainder(shares: Sequence[float], n: int) -> list[int]:
    """Integer quotas summing to n, proportional to shares (Hamilton method, ties -> earlier)."""
    if n <= 0:
        return [0] * len(shares)
    tot = sum(shares)
    exact = [s / tot * n for s in shares] if tot > 0 else [0.0] * len(shares)
    q = [math.floor(x) for x in exact]
    rem = n - sum(q)
    order = sorted(range(len(shares)), key=lambda i: (-(exact[i] - q[i]), i))
    for i in order[:rem]:
        q[i] += 1
    return q


# --------------------------------------------------------------------------------------
# Planning (pure)
# --------------------------------------------------------------------------------------


def _d(a: Sequence[float], b: Sequence[float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _suffixes(k: int) -> list[str]:
    letters = string.ascii_lowercase
    out = []
    for i in range(k):
        out.append(letters[i] if i < 26 else letters[i // 26 - 1] + letters[i % 26])
    return out


def plan_allocation(
    coa: Any,
    pools: Iterable[Pool],
    route_starts: dict[str, tuple[float, float]],
    *,
    existing_ids: set[str] | None = None,
) -> AllocationPlan:
    """Pure allocation of maneuver platforms to COA groups (module docstring steps 1-3)."""
    pools = sorted(pools, key=lambda p: p.unit_id)
    assign = dict(getattr(coa, "assignments", None) or {})
    if assign:
        return _plan_assigned(coa, pools, assign, existing_ids or set())
    groups = coa_groups(coa)
    n_total = sum(p.count for p in pools)
    q = largest_remainder([g.share for g in groups], n_total)
    quotas = {g.id: qi for g, qi in zip(groups, q)}
    remaining = {p.unit_id: p.count for p in pools}
    main_start = route_starts.get(coa.main_axis, pools[0].start_xy if pools else (0.0, 0.0))
    pulls: list[Pull] = []
    for g in groups:
        need = quotas[g.id]
        if need <= 0:
            continue
        anchor = route_starts.get(g.route_id, main_start) if g.route_id else main_start
        if g.kind == "main":
            key = lambda p, a=anchor: (0 if p.armor else 1, round(_d(p.start_xy, a), 1), p.unit_id)  # noqa: E731
        elif g.kind in ("support", "feint"):
            key = lambda p, a=anchor: (1 if p.armor else 0, round(_d(p.start_xy, a), 1), p.unit_id)  # noqa: E731
        else:
            key = lambda p, a=anchor: (round(_d(p.start_xy, a), 1), p.unit_id)  # noqa: E731
        for p in sorted(pools, key=key):
            if need <= 0:
                break
            take = min(need, remaining[p.unit_id])
            if take > 0:
                pulls.append(Pull(p.unit_id, g.id, take))
                remaining[p.unit_id] -= take
                need -= take
    plan = AllocationPlan(groups=groups, quotas=quotas, pulls=pulls)
    plan.elements = _element_specs(plan, pools, existing_ids or set())
    return plan


def _plan_assigned(coa: Any, pools: list[Pool], assign: dict[str, str], existing: set[str]) -> AllocationPlan:
    """Explicit task organisation (``coa.assignments``): whole units to named groups.

    Group ids are route ids (attack groups), ``"feint"`` (uses ``coa.feint``) or ``"reserve"``; the COA's main axis is the "main"
    group, other routes are "support". Shares are the actual platform fractions. Unlisted units
    go to the reserve.
    """
    main = coa.main_axis
    feint = getattr(coa, "feint", None)
    if "feint" in assign.values() and feint is None:
        raise ValueError(f"COA {coa.id}: units assigned to a feint but no feint is defined")
    counts: dict[str, int] = {}
    pulls: list[Pull] = []
    for p in pools:
        gid = assign.get(p.unit_id, "reserve")
        if p.count > 0:
            pulls.append(Pull(p.unit_id, gid, p.count))
            counts[gid] = counts.get(gid, 0) + p.count
    total = max(1, sum(counts.values()))
    order = [main] + sorted(g for g in counts if g not in (main, "reserve")) + ["reserve"]
    groups = []
    for gid in order:
        kind = "main" if gid == main else (gid if gid in ("reserve", "feint") else "support")
        route = None if gid == "reserve" else (feint.route if gid == "feint" else gid)
        groups.append(Group(id=gid, kind=kind, route_id=route,
                            share=counts.get(gid, 0) / total))
    plan = AllocationPlan(groups=groups, quotas={g.id: counts.get(g.id, 0) for g in groups}, pulls=pulls)
    plan.elements = _element_specs(plan, pools, existing)
    return plan


def _element_specs(plan: AllocationPlan, pools: list[Pool], existing: set[str]) -> list[ElementSpec]:
    gmap = {g.id: g for g in plan.groups}
    out: list[ElementSpec] = []
    for p in pools:
        my = [pl for pl in plan.pulls if pl.unit_id == p.unit_id]
        if not my:
            continue
        # walk the company's platforms in fixed order, cutting at pull boundaries
        cursor = [list(part) for part in p.parts]
        ci = 0
        if len(my) == 1:
            ids = [p.unit_id]
        else:
            ids = [f"{p.unit_id}-{s}" for s in _suffixes(len(my))]
        for pl, eid in zip(my, ids):
            need = pl.n
            taken: list[tuple[str, int]] = []
            while need > 0 and ci < len(cursor):
                ent, avail = cursor[ci]
                k = min(avail, need)
                taken.append((ent, k))
                cursor[ci][1] -= k
                need -= k
                if cursor[ci][1] == 0:
                    ci += 1
            g = gmap[pl.group]
            out.append(ElementSpec(id=eid, unit_id=p.unit_id, role=p.role, group=g.id, kind=g.kind,
                                   route_id=g.route_id, n=pl.n, parts=tuple(taken)))
    return out


# --------------------------------------------------------------------------------------
# Applying to a world (entity splitting)
# --------------------------------------------------------------------------------------


def _split_int(total: int, counts: Sequence[int]) -> list[int]:
    """Distribute an integer total proportionally to counts (largest remainder), exact sum."""
    return largest_remainder([float(c) for c in counts], total) if total > 0 else [0] * len(counts)


def split_entity(world: Any, e: Entity, counts: Sequence[int], new_ids: Sequence[str]) -> list[Entity]:
    """Replace entity ``e`` by sub-entities with the given platform counts and ids.

    Conserves platform count, initial count, personnel and initial personnel exactly (cost is
    per platform, so it is conserved automatically). Each part is a deep copy of ``e`` (the
    immutable platform runtime is shared). The original id is removed from the world.
    """
    counts = [int(c) for c in counts]
    if sum(counts) != e.health.count or any(c <= 0 for c in counts):
        raise ValueError(f"split of {e.id}: counts {counts} do not partition count {e.health.count}")
    if len(counts) != len(new_ids):
        raise ValueError("counts / ids length mismatch")
    if len(counts) == 1 and new_ids[0] == e.id:
        return [e]
    init = _split_int(e.health.initial, counts)
    pers = _split_int(e.health.personnel, counts)
    pers0 = _split_int(e.health.personnel_initial, counts)
    parts: list[Entity] = []
    for i, (nid, c) in enumerate(zip(new_ids, counts)):
        ne = copy.deepcopy(e, memo={id(e.platform): e.platform})
        ne.id = nid
        suffix = nid.rsplit("-", 1)[-1] if "-" in nid else str(i)
        ne.name = f"{e.name} ({suffix})"
        ne.health.count = c
        ne.health.initial = init[i]
        ne.health.personnel = pers[i]
        ne.health.personnel_initial = pers0[i]
        for w in ne.weapons:
            w.expended = w.expended * c / max(e.health.count, 1)
        if ne.comms is not None and ne.comms.node_id == e.id:
            ne.comms.node_id = nid
        parts.append(ne)
    remove_entity(world, e.id)
    for ne in parts:
        add_entity(world, ne)
    return parts


def remove_entity(world: Any, eid: str) -> None:
    fn = getattr(world, "remove_entity", None)
    if callable(fn):
        fn(eid)
        return
    e = world.entities.pop(eid, None)
    units = getattr(world, "units", None)  # sim-core World keeps unit_id -> [entities]
    if e is not None and isinstance(units, dict) and e.unit_id in units:
        units[e.unit_id] = [x for x in units[e.unit_id] if x.id != eid]
    inv = getattr(world, "invalidate", None)
    if callable(inv):
        inv()


def add_entity(world: Any, e: Entity) -> None:
    fn = getattr(world, "add_entity", None)
    if callable(fn):
        fn(e)
    else:
        world.entities[e.id] = e


def realize_elements(world: Any, plan: AllocationPlan) -> dict[str, list[str]]:
    """Apply ``plan`` to the world: split aggregate entities where a company is shared between
    groups; return {element id: [entity ids]} (deterministic order)."""
    # Which parts of each source entity go to which element
    by_entity: dict[str, list[tuple[str, int]]] = {}
    for el in plan.elements:
        for ent, k in el.parts:
            by_entity.setdefault(ent, []).append((el.id, k))
    members: dict[str, list[str]] = {el.id: [] for el in plan.elements}
    for ent_id in sorted(by_entity):
        shares = by_entity[ent_id]
        e = world.entities.get(ent_id)
        if e is None:
            continue
        if len(shares) == 1 and shares[0][1] == e.health.count:
            members[shares[0][0]].append(ent_id)
            continue
        # aggregate split: new ids = element ids (unique per element); if one element takes
        # several parts of different entities (rare: mixed counts) suffix with the entity id
        new_ids = []
        for el_id, _k in shares:
            nid = el_id if el_id not in world.entities or el_id == ent_id else f"{el_id}.{ent_id}"
            if any(nid == x for x in new_ids):
                nid = f"{el_id}.{ent_id}"
            new_ids.append(nid)
        parts = split_entity(world, e, [k for _, k in shares], new_ids)
        for (el_id, _k), ne in zip(shares, parts):
            members[el_id].append(ne.id)
    return members


def red_pools(world: Any, roles: dict[str, str], unit_ids: Iterable[str] | None = None) -> list[Pool]:
    """Build maneuver pools from the world's live Red entities, grouped by ``unit_id``."""
    want = set(unit_ids) if unit_ids is not None else None
    groups: dict[str, list[Entity]] = {}
    for e in world.entities.values():
        if e.side is not Side.RED or not e.alive:
            continue
        role = roles.get(e.unit_id)
        if role not in MANEUVER_ROLES:
            continue
        if want is not None and e.unit_id not in want:
            continue
        groups.setdefault(e.unit_id, []).append(e)
    pools = []
    for uid in sorted(groups):
        ents = sorted(groups[uid], key=lambda x: x.id)
        n = sum(x.health.count for x in ents)
        cx = sum(x.pos.x * x.health.count for x in ents) / n
        cy = sum(x.pos.y * x.health.count for x in ents) / n
        pools.append(Pool(unit_id=uid, role=roles[uid], start_xy=(cx, cy),
                          parts=tuple((x.id, x.health.count) for x in ents)))
    return pools
