"""Blue land manoeuvre behaviour (Phase.DECISION, name ``land.behavior``).

Plain language
--------------
Every Blue *land-domain* entity (manoeuvre, fires, engineers, UGVs, EW teams, C2 vehicles,
logistics) is driven by its current ``entity.mission``. Decision points in the C2 package change
missions (commit reserve, counterattack, reposition, withdraw); this system simply reacts to
whatever mission an entity holds:

* **Move to the mission position.** If the entity is not moving and is more than 150 m from
  ``mission.target_xy`` it gets an A* route (``world.pathing.route``) there. If a route has already
  been tried for that target and ended short, it holds where it is.
* **Dig in.** Once in position (and stationary) the entity's preparation grows linearly:
  ``posture_prepared += dt / (prepare_time_h x 3600)`` up to 1 [A-ATT-04]. Moving resets it to 0
  (``set_path``). The engine turns posture into protection
  (``Pk x (1 - (1 - prepared_defense_mult) x posture)``, [A-ATT-03]) -- not re-applied here.
  DEFEND / COUNTERATTACK / withdrawn units and armed UGVs show status DEFENDING.
* **RESERVE** units stay where they are (no digging) until a decision point changes their mission.
* **COUNTERATTACK.** The unit drives to the ordered point. Once there, if the side holds a Red land
  track within ``CA_RADIUS_M`` (3 km) of that point, it closes on the nearest one (re-routing when
  the track has moved > 500 m); otherwise it consolidates (DEFENDING) on the point.
* **Withdrawal.** A DEFEND or COUNTERATTACK unit whose strength (alive / initial platforms over all
  its entities, ``world.unit_strength``) falls below ``blue_unit_breakpoint`` [A-BLU-01] withdraws
  to the Camp supply point (mission WITHDRAW, status WITHDRAWING), then defends there.
* **ISR UGVs** (mission SCREEN) move to their screen position and keep their sensors on (sensing
  is generic). **Armed UGVs** defend like infantry; whether they may shoot is decided by the
  generic engagement system from ``autonomy.can_engage`` (maintained by C2 from ROE/link state).
* An OBSTACLE order for a site the emplacer has already finished is ignored (it holds).
* Entities under C2 lost-link control (status LOST_LINK / RTB, or ``mission.params["c2_lost_link"]``)
  are left alone; ``keep_position`` STRIKE missions (shift fires) fire from where they are; C2's
  WITHDRAW -> ``c2_next_mission`` chaining is done by C2 (this system only drives the movement).

Structural constants (listed for ASSUMPTIONS.md): arrival tolerance 150 m (same as the core),
counterattack search radius 3 km, counterattack re-route threshold 500 m.
"""

from __future__ import annotations

import math
from typing import Any

from sim.core.contracts import (
    Domain,
    EntityStatus,
    EventType,
    Mission,
    MissionKind,
    MobilityClass,
    Phase,
    Side,
)
from sim.core.movement import set_path

ARRIVE_TOL_M = 150.0
CA_RADIUS_M = 3000.0
CA_REROUTE_M = 500.0
_HANDS_OFF = (EntityStatus.LOST_LINK, EntityStatus.RTB, EntityStatus.GROUNDED, EntityStatus.DESTROYED)
_DEFENDING_KINDS = (MissionKind.DEFEND, MissionKind.COUNTERATTACK, MissionKind.WITHDRAW)
_BREAK_KINDS = (MissionKind.DEFEND, MissionKind.COUNTERATTACK)


def route_to(world: Any, e: Any, xy: tuple[float, float]) -> bool:
    """Give ``e`` an A* path to ``xy`` (straight line if the pathfinder returns nothing)."""
    if e.mobility is None:
        return False
    route = world.pathing.route((e.pos.x, e.pos.y), tuple(xy), e.mobility.mclass)
    return set_path(e, route if len(route) >= 2 else [(e.pos.x, e.pos.y), tuple(xy)])


def camp_xy(world: Any) -> tuple[float, float]:
    try:
        return world.position_xy("SP_CAMP")
    except KeyError:
        return world.position_xy(world.scenario.camp_objective)


class LandBehaviorSystem:
    name = "land.behavior"
    phase = Phase.DECISION

    def __init__(self, obstacles: Any = None):
        self.obstacles = obstacles  # ObstacleSystem (to recognise already-emplaced sites)

    def setup(self, world: Any) -> None:
        self.camp = camp_xy(world)
        self.withdrawn: set[str] = set()

    # ------------------------------------------------------------------------------------
    def step(self, world: Any, dt: float) -> None:
        rate = dt / max(1e-9, float(world.params.prepare_time_h) * 3600.0)
        blue = [e for e in world.alive(Side.BLUE) if e.platform.domain is Domain.LAND]
        self._breakpoints(world, blue)
        for e in blue:
            if e.status in _HANDS_OFF or e.mission is None:
                continue
            self._act(world, e, rate)

    def _breakpoints(self, world: Any, blue: list[Any]) -> None:
        bp = float(world.params.blue_unit_breakpoint)
        units = sorted({e.unit_id for e in blue if e.mission is not None and e.mission.kind in _BREAK_KINDS
                        and e.unit_id not in self.withdrawn})
        for uid in units:
            s = world.unit_strength(uid)
            if s >= bp:
                continue
            self.withdrawn.add(uid)
            for e in world.units.get(uid, ()):
                if not e.alive:
                    continue
                e.mission = Mission(kind=MissionKind.WITHDRAW, target_xy=self.camp, issued_t=world.t,
                                    params={"reason": "breakpoint", "land_withdraw": True})
                e.scratch("land").pop("routed_to", None)
                if e.mobility is not None and route_to(world, e, self.camp):
                    e.status = EntityStatus.WITHDRAWING
            world.emit(EventType.NOTE, side=Side.BLUE, actor=uid, text=f"{uid} below breakpoint ({s:.2f}): withdraws to Camp",
                       kind="withdraw", strength=s)

    def _act(self, world: Any, e: Any, rate: float) -> None:
        mis, m = e.mission, e.mobility
        if e.status is EntityStatus.RESERVE or mis.kind is MissionKind.RESERVE or mis.params.get("c2_lost_link"):
            return
        if mis.kind is MissionKind.OBSTACLE and self.obstacles is not None and self.obstacles.already_done(e):
            site = self.obstacles.site_of(mis)[0]
            if m is not None:
                m.path, m.path_idx, m.dest, m.moving = [], 0, None, False
            e.mission = Mission(MissionKind.MOVE, target_xy=(e.pos.x, e.pos.y), issued_t=world.t,
                                params={"obstacle_done": site})
            world.emit(EventType.NOTE, side=Side.BLUE, actor=e.id, target=site, kind="obstacle_already_emplaced",
                       text=f"{e.id}: obstacle at {site} already emplaced, holds position")
            return
        if m is not None and m.moving:
            return
        sc = e.scratch("land")
        tgt = None if mis.params.get("keep_position") else mis.target_xy  # shift_fires: fire from where we are
        if mis.kind is MissionKind.COUNTERATTACK:
            tgt = self._counterattack_goal(world, e, sc)
        static = m is None or m.mclass is MobilityClass.STATIC
        if tgt is not None and not static and math.hypot(e.pos.x - tgt[0], e.pos.y - tgt[1]) > ARRIVE_TOL_M:
            key = (round(tgt[0], 1), round(tgt[1], 1), mis.kind.value, mis.issued_t)
            if sc.get("routed_to") != key:
                sc["routed_to"] = key
                route_to(world, e, tgt)
                return
        # in position (or the route ended short): hold and dig in
        want = EntityStatus.DEFENDING if (mis.kind in _DEFENDING_KINDS or "armed_ugv" in e.platform.tags) \
            else EntityStatus.ACTIVE
        if e.status is not want and e.status is not EntityStatus.ENGAGING:
            e.status = want
        e.posture_prepared = min(1.0, e.posture_prepared + rate)

    def _counterattack_goal(self, world: Any, e: Any, sc: dict[str, Any]) -> tuple[float, float] | None:
        """Counterattack goal: the nearest Red land track within CA_RADIUS_M of the ordered point
        (kept until that track moves > CA_REROUTE_M), else the ordered point itself."""
        obj = e.mission.target_xy
        if obj is None:
            return None
        best, bd = None, math.inf
        tracks = world.tracks[Side.BLUE]
        for tid in sorted(tracks):
            trk = tracks[tid]
            tg = world.entities.get(trk.target_id)
            if tg is None or not tg.alive or tg.platform.domain is not Domain.LAND:
                continue
            if math.hypot(trk.x - obj[0], trk.y - obj[1]) > CA_RADIUS_M:
                continue
            d = math.hypot(trk.x - e.pos.x, trk.y - e.pos.y)
            if d < bd:
                best, bd = (trk.x, trk.y), d
        last = sc.get("ca_goal")
        if best is None:
            sc.pop("ca_goal", None)
            return obj
        if last is not None and math.hypot(last[0] - best[0], last[1] - best[1]) <= CA_REROUTE_M:
            return last
        sc["ca_goal"] = best
        return best
