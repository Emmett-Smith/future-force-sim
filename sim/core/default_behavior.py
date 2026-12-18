"""Fallback behaviour (Phase.DECISION, name ``core.default_behavior``).

Only acts where no domain package installed a behaviour:
Blue entities of a domain are skipped if ``blackboard["land|air|maritime.behavior_installed"]``
(per domain: LAND / AIR / SEA+SUBSURFACE), the Red part if
``blackboard["red.behavior_installed"]`` (flags are read at setup, after all providers ran).

Blue: every non-reserve entity with a mission position moves there (path from
``world.pathing.route``; air flies straight) and, once within 150 m, becomes DEFENDING with
``posture_prepared`` growing linearly to 1 over ``prepare_time_h``. A DEFEND unit whose strength
(alive / initial platforms over all its entities) falls below ``blue_unit_breakpoint``
withdraws to the Camp supply point (status WITHDRAWING, then DEFENDING there).

Red: at H-hour (``coa.h_hour_h``) every maneuver / armor / recon unit follows the COA's main-axis
route (``world.pathing.follow_route``). A unit below ``red_unit_breakpoint`` halts and emits
``UnitCulminated`` (actor = unit id). When the Red maneuver + armor combat power
(count x combat_value) falls below ``coa.breakpoint`` (or ``red_force_breakpoint``) of its
initial value the attack culminates: ``UnitCulminated`` with actor ``"RED_FORCE"`` and all
advancing units stop (status CULMINATED).
"""

from __future__ import annotations

import math
from typing import Any

from sim.core.contracts import Domain, EntityStatus, EventType, Mission, MissionKind, Phase, Side
from sim.core.movement import set_path

ARRIVE_TOL_M = 150.0
_ADV_ROLES = ("role:maneuver", "role:armor", "role:recon")
_POWER_ROLES = ("role:maneuver", "role:armor")
_SERVICE = (Domain.SPACE, Domain.CYBER)


def red_advancing(world: Any) -> list[Any]:
    return [e for e in world.entities.values() if e.side is Side.RED and any(r in e.tags for r in _ADV_ROLES)]


class DefaultBehaviorSystem:
    name = "core.default_behavior"
    phase = Phase.DECISION

    def setup(self, world: Any) -> None:
        bb = world.blackboard
        # Per-domain hand-off: a domain package that installs its own Blue behaviour sets
        # "<pkg>.behavior_installed"; the default then ignores Blue entities of that domain.
        self.skip_domains: set[Domain] = set()
        if bb.get("land.behavior_installed"):
            self.skip_domains.add(Domain.LAND)
        if bb.get("air.behavior_installed"):
            self.skip_domains.add(Domain.AIR)
        if bb.get("maritime.behavior_installed"):
            self.skip_domains.update((Domain.SEA, Domain.SUBSURFACE))
        self.blue_on = len(self.skip_domains) < 3
        self.red_on = not bb.get("red.behavior_installed")
        self.red_adv = red_advancing(world)
        self.red_units = list(dict.fromkeys(e.unit_id for e in self.red_adv))
        self.power_ents = [e for e in self.red_adv if any(r in e.tags for r in _POWER_ROLES)]
        self.power0 = sum(e.health.initial * e.platform.combat_value for e in self.power_ents)
        self.h_hour = float(getattr(world.coa, "h_hour_h", 0.0) or 0.0) * 3600.0 if world.coa else 0.0
        self.started = False
        self.culminated = False
        self.halted: set[str] = set()
        self.withdrawn: set[str] = set()
        self.blue_defend_units = list(dict.fromkeys(
            e.unit_id for e in world.entities.values()
            if e.side is Side.BLUE and e.mission is not None and e.mission.kind is MissionKind.DEFEND))
        try:
            self.camp_xy = world.position_xy("SP_CAMP")
        except KeyError:
            self.camp_xy = world.position_xy(world.scenario.camp_objective)

    def step(self, world: Any, dt: float) -> None:
        if self.blue_on:
            self._blue(world, dt)
        if self.red_on:
            self._red(world)

    # ---- Blue ------------------------------------------------------------------------
    def _blue(self, world: Any, dt: float) -> None:
        rate = dt / (float(world.params.prepare_time_h) * 3600.0)
        bp = float(world.params.blue_unit_breakpoint)
        for uid in (self.blue_defend_units if Domain.LAND not in self.skip_domains else ()):
            if uid not in self.withdrawn and world.unit_strength(uid) < bp:
                self.withdrawn.add(uid)
                for e in world.units.get(uid, ()):
                    if e.alive and e.mobility is not None:
                        e.mission = Mission(kind=MissionKind.WITHDRAW, target_xy=self.camp_xy, issued_t=world.t)
                        if set_path(e, world.pathing.route((e.pos.x, e.pos.y), self.camp_xy, e.mobility.mclass)):
                            e.status = EntityStatus.WITHDRAWING
        for e in world.alive(Side.BLUE):
            mis = e.mission
            if mis is None or mis.target_xy is None or e.status is EntityStatus.RESERVE \
                    or e.platform.domain in self.skip_domains:
                continue
            m = e.mobility
            if m is not None and m.moving:
                continue
            tx, ty = mis.target_xy
            if e.status is EntityStatus.WITHDRAWING or math.hypot(e.pos.x - tx, e.pos.y - ty) <= ARRIVE_TOL_M \
                    or m is None or e.platform.domain in _SERVICE:
                if e.status is not EntityStatus.DEFENDING:
                    e.status = EntityStatus.DEFENDING
                e.posture_prepared = min(1.0, e.posture_prepared + rate)
                continue
            sc = e.scratch(self.name)
            if sc.get("routed_to") == (tx, ty):  # route ended short of the goal: hold where we are
                e.status = EntityStatus.DEFENDING
                e.posture_prepared = min(1.0, e.posture_prepared + rate)
                continue
            sc["routed_to"] = (tx, ty)
            route = world.pathing.route((e.pos.x, e.pos.y), (tx, ty), m.mclass)
            set_path(e, route if len(route) >= 2 else [(e.pos.x, e.pos.y), (tx, ty)])

    # ---- Red -------------------------------------------------------------------------
    def _red(self, world: Any) -> None:
        if self.culminated or world.t < self.h_hour - 1e-9:
            return
        if not self.started:
            self.started = True
            axis = getattr(world.coa, "main_axis", None)
            if axis:
                for e in self.red_adv:
                    if e.alive and e.mobility is not None and e.status is not EntityStatus.RESERVE:
                        e.mission = Mission(kind=MissionKind.ATTACK, route_id=axis, issued_t=world.t,
                                            params=dict(e.mission.params) if e.mission else {})
                        set_path(e, world.pathing.follow_route(axis, e.mobility.mclass, (e.pos.x, e.pos.y)))
        ubp = float(world.params.red_unit_breakpoint)
        for uid in self.red_units:
            if uid in self.halted:
                continue
            s = world.unit_strength(uid)
            if s < ubp:
                self.halted.add(uid)
                for e in world.units.get(uid, ()):
                    if e.alive:
                        if e.mobility is not None:
                            e.mobility.moving = False
                        e.status = EntityStatus.HALTED
                world.emit(EventType.UNIT_CULMINATED, side=Side.RED, actor=uid, strength=s)
        if self.power0 > 0:
            frac = sum(e.health.count * e.platform.combat_value for e in self.power_ents) / self.power0
            bp = getattr(world.coa, "breakpoint", None)
            bp = float(bp) if bp is not None else float(world.params.red_force_breakpoint)
            if frac < bp:
                self.culminated = True
                for e in self.red_adv:
                    if e.alive:
                        if e.mobility is not None:
                            e.mobility.moving = False
                        e.status = EntityStatus.CULMINATED
                world.emit(EventType.UNIT_CULMINATED, side=Side.RED, actor="RED_FORCE", strength=frac)
