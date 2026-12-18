"""Lightweight fake world for Red unit tests (no engine): entities from the Red OOB + catalog,
a straight-line kinematic mover, event capture and a modifier registry. Test support only."""

from __future__ import annotations

import math
from types import SimpleNamespace

from sim.core.contracts import (
    Entity,
    EventType,
    Fidelity,
    Health,
    Mobility,
    ModChannel,
    Position,
    Side,
    WeaponState,
)
from sim.core.schemas import load_catalog, load_coas, load_red_oob, load_scenario, make_params

SCEN = load_scenario()
CAT = load_catalog()
OOB = load_red_oob(SCEN)
COAS = load_coas(SCEN)


class Mods:
    def __init__(self):
        self.fns = {}

    def register(self, ch, name, fn):
        self.fns[(ch, name)] = fn

    def factor(self, ch, e, spec=None):
        f = 1.0
        for (c, _n), fn in self.fns.items():
            if c is ch:
                f *= fn(None, e, spec)
        return f


class FakeWorld(SimpleNamespace):
    def emit(self, type, *, side=None, actor=None, target=None, **data):
        ev = SimpleNamespace(t=self.t, type=type, side=side, actor=actor, target=target, data=data)
        self.events.append(ev)
        return ev

    def add_entity(self, e):
        self.entities[e.id] = e

    def alive(self, side=None):
        return [e for e in self.entities.values() if e.alive and (side is None or e.side is side)]

    def move(self, dt):
        """Kinematic mover: speed = road speed x red.formation factor (no terrain)."""
        for e in self.entities.values():
            m = e.mobility
            if m is None or not m.path or m.path_idx >= len(m.path) or not e.alive:
                continue
            v = m.speed_road_mps * self.modifiers.factor(ModChannel.SPEED, e)
            budget = v * dt
            while budget > 0 and m.path_idx < len(m.path):
                tx, ty = m.path[m.path_idx]
                d = math.hypot(tx - e.pos.x, ty - e.pos.y)
                if d <= budget:
                    e.pos.x, e.pos.y = tx, ty
                    budget -= d
                    m.path_idx += 1
                else:
                    e.pos.x += (tx - e.pos.x) / d * budget
                    e.pos.y += (ty - e.pos.y) / d * budget
                    budget = 0


def make_entities(fidelity: Fidelity) -> dict[str, Entity]:
    out = {}
    for u in OOB.units:
        p = CAT[u.platform]
        rt = p.to_runtime()
        xy = SCEN.position(u.start.named).pos
        n_ent, cnt = (1, u.quantity) if fidelity is Fidelity.AGGREGATE else (u.quantity, 1)
        for i in range(n_ent):
            eid = u.id if n_ent == 1 else f"{u.id}-{i:02d}"
            pers = cnt * (p.crew + p.dismounts)
            e = Entity(id=eid, name=u.name, side=Side.RED, platform=rt, unit_id=u.id,
                       pos=Position(xy[0] + (i % 5) * 20.0, xy[1] + (i // 5) * 20.0),
                       health=Health(count=cnt, initial=cnt, personnel=pers, personnel_initial=pers),
                       mobility=Mobility(rt.mobility_class, rt.speed_road_mps, rt.speed_xc_mps),
                       weapons=[WeaponState(spec=w, ammo=w.ammo or math.inf) for w in rt.weapons])
            out[eid] = e
    return out


def make_world(coa_id="frontal_central", fidelity=Fidelity.AGGREGATE, coa=None, **param_over) -> FakeWorld:
    w = FakeWorld(
        t=0.0, dt=60.0 if fidelity is Fidelity.AGGREGATE else 10.0, fidelity=fidelity,
        entities=make_entities(fidelity), tracks={Side.RED: {}, Side.BLUE: {}},
        params=make_params(overrides=param_over), scenario=SCEN, coa=coa or COAS[coa_id],
        blackboard={}, events=[], modifiers=Mods(), pathing=None, terrain=None, rng=None,
    )
    return w


def run(w: FakeWorld, systems, until_s: float, hook=None):
    for s in systems:
        s.setup(w)
    while w.t < until_s:
        for s in systems:
            s.step(w, w.dt)
        if hook:
            hook(w)
        w.move(w.dt)
        w.t += w.dt
    return w


def culm_events(w, actor=None):
    return [e for e in w.events if e.type is EventType.UNIT_CULMINATED and (actor is None or e.actor == actor)]


