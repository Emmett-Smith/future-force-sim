"""Cyber system: probabilistic cyber attacks on enemy command-and-control nodes.

Plain-language model
--------------------
Each tick (Phase.C2), for each attacking side that has a live offensive cyber capability:

* **Attack tempo** T = sum over attacking cyber teams of (intensity x platforms), where Red's
  intensity is the mission's ``params["cyber_intensity"]`` (default: the COA's
  ``cyber_intensity``) times the COA activity profile (low before preparatory fires, full from
  H-hour), and Blue's comes from teams tagged ``offensive_cyber`` (mission param, platform tag
  ``cyber_intensity:<x>``, or 0.5).
* **Attempts** on every enemy C2 node (entities of category C2, grouped by unit) arrive as a
  Poisson process with rate  lambda = cyber_attempt_rate_per_h x T  per node.
* **Success probability** per attempt  p = cyber_success_prob x (1 - D), where the defender's
  cyber defense  D = min(cyber_defense_cap, 1 - (1 - cyber_defense_per_team)^n)  for n live
  defensive cyber teams (platforms tagged ``cyber_defense``).
* A success on a node that is not already affected creates a CYBER_C2 effect zone on it with
  ``data["mode"]`` drawn delay 50% / degrade 35% / deny 15% lasting U(30, 120) minutes. The c2
  domain interprets the mode (delay: slower orders/tracks; degrade: worse link quality; deny: node
  offline). EFFECT_STARTED / EFFECT_ENDED are logged once per effect.
* Red C2 degradation from Blue offensive cyber is summarised in
  ``world.blackboard["cyber_ew.red_c2_degraded"]`` = coordination-effectiveness factor in (0, 1]
  (1 = unaffected; worst active mode on any Red C2 node: delay 0.8, degrade 0.6, deny 0.3), for
  the red domain to scale Red coordination (e.g. order latency, reserve commitment).

Randomness: one child stream per (attacking side, node) keyed ``cyber_ew.cyber:<side>:<node>``;
exactly four uniforms are drawn per node per tick (attempts, successes, mode, duration) so the
streams stay aligned regardless of outcomes, and adding a node does not perturb other nodes.

Assumptions (CE-08..CE-11, notional): mode mix 0.50/0.35/0.15; duration U(30,120) min; Red
coordination factors delay 0.8 / degrade 0.6 / deny 0.3; Blue offensive cyber default
intensity 0.5. A node already under a cyber effect cannot receive a second one (the attacker
already has access); further successes are counted but have no extra effect.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from sim.core.contracts import Category, EffectKind, EffectZone, Entity, EventType, Phase, Side

from .common import (
    add_zone,
    binom_inv,
    child_rng,
    clamp01,
    has_tag,
    param,
    poisson_inv,
    red_activity,
    remove_zone,
    tag_value,
)
from .ew import stats

MODES: tuple[tuple[str, float], ...] = (("delay", 0.50), ("degrade", 0.35), ("deny", 0.15))  # CE-08
DURATION_MIN_S = 30 * 60.0  # CE-09
DURATION_MAX_S = 120 * 60.0
MODE_SEVERITY = {"delay": 0.3, "degrade": 0.6, "deny": 1.0}  # zone intensity (display / generic use)
RED_C2_FACTOR = {"delay": 0.8, "degrade": 0.6, "deny": 0.3}  # CE-10
DEFAULT_BLUE_OFFENSIVE_INTENSITY = 0.5  # CE-11
CYBER_ZONE_RADIUS_M = 300.0  # footprint marker on the node (map display); c2 matches by data


def draw_mode(u: float) -> str:
    c = 0.0
    for mode, p in MODES:
        c += p
        if u < c:
            return mode
    return MODES[-1][0]


def is_defensive_team(e: Entity) -> bool:
    return e.alive and has_tag(e, "cyber_defense")


def is_offensive_team(e: Entity) -> bool:
    """Red: any live CYBER-category platform that is not purely defensive.
    Blue: only platforms explicitly tagged ``offensive_cyber`` (a design choice)."""
    if not e.alive:
        return False
    if has_tag(e, "offensive_cyber"):
        return True
    return e.side is Side.RED and e.platform.category is Category.CYBER and not has_tag(e, "cyber_defense")


def _iter(world: Any, ids: list[str] | None) -> list[Entity]:
    if ids is None:
        return [world.entities[i] for i in sorted(world.entities)]
    return [world.entities[i] for i in ids if i in world.entities]


def cyber_defense(world: Any, side: Side, ids: list[str] | None = None) -> float:
    """D = min(cap, 1 - (1 - per_team)^n) for the n live defensive cyber teams of ``side``."""
    n = sum(e.health.count for e in _iter(world, ids) if e.side is side and is_defensive_team(e))
    if n <= 0:
        return 0.0
    per = clamp01(param(world, "cyber_defense_per_team", 0.3))
    cap = clamp01(param(world, "cyber_defense_cap", 0.8))
    return min(cap, 1.0 - (1.0 - per) ** n)


def success_probability(world: Any, defender: Side, ids: list[str] | None = None) -> float:
    return clamp01(param(world, "cyber_success_prob", 0.25) * (1.0 - cyber_defense(world, defender, ids)))


def attack_tempo(world: Any, attacker: Side, t: float, ids: list[str] | None = None) -> tuple[float, str | None]:
    """T = sum(intensity x count) over the attacker's live offensive cyber teams, and the id of
    the first such team (for event attribution)."""
    tempo = 0.0
    first: str | None = None
    coa = getattr(world, "coa", None)
    for e in _iter(world, ids):
        if e.side is not attacker or not is_offensive_team(e):
            continue
        mp = e.mission.params if e.mission is not None else {}
        if attacker is Side.RED:
            base = float(mp.get("cyber_intensity", coa.cyber_intensity if coa is not None else 0.3))
            act = float(mp["activity"]) if "activity" in mp else red_activity(world, t)
        else:
            base = float(
                mp.get("cyber_intensity", tag_value(e, "cyber_intensity", DEFAULT_BLUE_OFFENSIVE_INTENSITY))
            )
            act = float(mp.get("activity", 1.0))
        contrib = clamp01(base) * clamp01(act) * e.health.count
        if contrib > 0.0:
            tempo += contrib
            first = first or e.id
    return tempo, first


def is_c2_node(e: Entity) -> bool:
    return e.platform.category is Category.C2 or has_tag(e, "c2_node")


def c2_nodes(world: Any, side: Side, ids: list[str] | None = None) -> dict[str, list[Entity]]:
    """Live C2 nodes of ``side``: category-C2 entities (or tag ``c2_node``) grouped by unit id
    (one node per design C2 element / OOB HQ unit, whatever the fidelity)."""
    out: dict[str, list[Entity]] = {}
    for e in _iter(world, ids):
        if e.side is not side or not e.alive:
            continue
        if is_c2_node(e):
            out.setdefault(e.unit_id or e.id, []).append(e)
    return out


class CyberSystem:
    """Cyber attempts on C2 nodes (both sides). Name ``cyber_ew.cyber``, Phase.C2."""

    name = "cyber_ew.cyber"
    phase = Phase.C2

    def __init__(self) -> None:
        self._rngs: dict[str, np.random.Generator] = {}
        self._active: dict[str, EffectZone] = {}  # node key "<side>:<node>" -> zone
        self._n = 0
        self._ids: list[str] = []
        self._ids_n = -1

    def setup(self, world: Any) -> None:
        self._rngs = {}
        self._active = {}
        self._n = 0
        self._ids, self._ids_n = [], -1
        stats(world)
        world.blackboard["cyber_ew.red_c2_degraded"] = 1.0
        world.blackboard["cyber_ew.c2_effects"] = {}

    def _relevant(self, world: Any) -> list[str]:
        """Sorted ids of cyber teams and C2 nodes; refreshed when the entity set changes size."""
        n = len(world.entities)
        if n != self._ids_n:
            self._ids = sorted(
                eid
                for eid, e in world.entities.items()
                if e.platform.category is Category.CYBER
                or has_tag(e, "cyber_defense")
                or has_tag(e, "offensive_cyber")
                or is_c2_node(e)
            )
            self._ids_n = n
        return self._ids

    def _rng(self, world: Any, key: str) -> np.random.Generator:
        g = self._rngs.get(key)
        if g is None:
            g = self._rngs[key] = child_rng(world, key)
        return g

    def _expire(self, world: Any, t: float) -> None:
        for key in sorted(self._active):
            z = self._active[key]
            ents = [world.entities.get(i) for i in z.data.get("entities", [])]
            live = [e for e in ents if e is not None and e.alive]
            if t >= z.t_end:
                remove_zone(world, z, "expired")
                del self._active[key]
            elif not live:
                remove_zone(world, z, "node_destroyed")
                del self._active[key]
            else:
                z.center = (float(live[0].pos.x), float(live[0].pos.y))

    def step(self, world: Any, dt: float) -> None:
        t = float(world.t)
        self._expire(world, t)
        st = stats(world)
        rate_h = param(world, "cyber_attempt_rate_per_h", 0.2)
        ids = self._relevant(world)
        for attacker in (Side.RED, Side.BLUE):
            tempo, team = attack_tempo(world, attacker, t, ids)
            if tempo <= 0.0:
                continue
            defender = attacker.enemy
            p_succ = success_probability(world, defender, ids)
            lam = rate_h / 3600.0 * tempo * dt
            for node, ents in c2_nodes(world, defender, ids).items():
                u = self._rng(world, f"cyber_ew.cyber:{attacker.value}:{node}").random(4)
                n_att = poisson_inv(float(u[0]), lam)
                if n_att == 0:
                    continue
                n_succ = binom_inv(float(u[1]), n_att, p_succ)
                st["cyber_attempts"][attacker.value] += n_att
                st["cyber_successes"][attacker.value] += n_succ
                key = f"{defender.value}:{node}"
                if n_succ == 0 or key in self._active:
                    continue
                mode = draw_mode(float(u[2]))
                dur = DURATION_MIN_S + float(u[3]) * (DURATION_MAX_S - DURATION_MIN_S)
                self._n += 1
                lead = ents[0]
                z = EffectZone(
                    id=f"cyber:{defender.value}:{node}:{self._n}",
                    kind=EffectKind.CYBER_C2,
                    owner=attacker,
                    affects=defender,
                    intensity=MODE_SEVERITY[mode],
                    t_start=t,
                    t_end=t + dur,
                    center=(float(lead.pos.x), float(lead.pos.y)),
                    radius_m=CYBER_ZONE_RADIUS_M,
                    source_entity=None,  # effect persists even if the (remote) attacker is lost
                    data={
                        "mode": mode,
                        "node": node,
                        "entities": [e.id for e in ents],
                        "attacker": team,
                        "duration_s": round(dur, 1),
                    },
                )
                self._active[key] = z
                st["cyber_effects_by_mode"][mode] += 1
                add_zone(world, z, mode=mode, node=node, duration_s=round(dur, 1))
                world.emit(EventType.NOTE, side=attacker, actor=team, target=lead.id,
                           text=f"cyber effect on {node}: {mode} for {dur / 60:.0f} min",
                           effect=z.id, mode=mode, node=node)
        self._publish(world)

    def _publish(self, world: Any) -> None:
        effects: dict[str, str] = {}
        red_factor = 1.0
        for key in sorted(self._active):
            z = self._active[key]
            mode = z.data["mode"]
            effects[z.data["node"]] = mode
            for eid in z.data.get("entities", []):
                effects[eid] = mode
            if z.affects is Side.RED:
                red_factor = min(red_factor, RED_C2_FACTOR[mode])
        world.blackboard["cyber_ew.c2_effects"] = effects
        world.blackboard["cyber_ew.red_c2_degraded"] = red_factor
