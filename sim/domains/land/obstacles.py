"""Engineer obstacles (Phase.MOVEMENT, name ``land.obstacles``; runs after ``core.movement``).

Plain language
--------------
**Emplacement.** Blue platforms tagged ``obstacle_emplacer`` (engineer squads, scatterable
obstacle systems, obstacle UGVs) with an OBSTACLE mission emplace an obstacle belt at their site
once they have arrived (stationary, within the site radius or 150 m of the mission point) and
worked for ``emplace_h`` hours (platform tag ``emplace_h:<h>``). The site is the mission's named
obstacle site (``OBS_*``) or the nearest obstacle site within 1 km. The belt is an
``EffectKind.OBSTACLE`` zone (owner Blue, affects Red) with strength

    I_site = min(1, sum over finished emplacers of count x obstacle_intensity)

(tag ``obstacle_intensity:<i>``; e.g. four engineer squads at 0.25 = one full belt). Later
emplacers at the same site reinforce the belt. Decision points can request a belt through
``blackboard["land.obstacle_requests"]``; requests that name no elements are given to the
nearest idle emplacer.

**Crossing.** The first time a Red land unit enters a belt it is held (``state["land"]
["blocked_until"]``, the red.md handshake; it is also stopped at once) for

    delay = obstacle_delay_s [A-ENG-01] x I_site x (LANE_FRAC if a lane is already open)

and loses ``Binomial(count, obstacle_attrition [A-ENG-02] x I_site x lane factor)`` platforms
(stream ``land.obstacle/<id>``). Red engineers shorten the delay by ``RED_BREACH_MULT``: either
an alive Red engineer is within 1.5 km when the unit is held, or Red's
``blackboard["red.breach_requests"][element]["engineers_near"]`` is true while it waits. When the
first unit gets through, a lane is open: later units take ``LANE_FRAC`` of the delay and
attrition. Red units already inside a site when its belt is completed are not affected.
After finishing, emplacers pull back to the nearest battle position closer to Camp than the site.

Structural constants (ASSUMPTIONS.md): RED_BREACH_MULT 0.5, LANE_FRAC 0.25, engineer reach
1.5 km, site match radius 1 km, default belt radius 700 m.
"""

from __future__ import annotations

import math
from typing import Any

from sim.core.contracts import (
    Category,
    Domain,
    EffectKind,
    EffectZone,
    EntityStatus,
    EventType,
    Mission,
    MissionKind,
    MobilityClass,
    Phase,
    Side,
)
from sim.domains.land.behavior import ARRIVE_TOL_M, camp_xy, route_to

RED_BREACH_MULT = 0.5
LANE_FRAC = 0.25
ENGINEER_REACH_M = 1500.0
SITE_MATCH_M = 1000.0
DEFAULT_RADIUS_M = 700.0


def tag_value(platform: Any, key: str, default: float = 0.0) -> float:
    for t in platform.tags:
        if t.startswith(key + ":"):
            try:
                return float(t.split(":", 1)[1])
            except ValueError:
                return default
    return default


def is_emplacer(e: Any) -> bool:
    return "obstacle_emplacer" in e.platform.tags


class ObstacleSystem:
    name = "land.obstacles"
    phase = Phase.MOVEMENT

    def setup(self, world: Any) -> None:
        self.site_meta: dict[str, tuple[tuple[float, float], float]] = {
            p.id: ((float(p.pos[0]), float(p.pos[1])), float(p.radius_m))
            for p in world.scenario.named_positions if p.kind == "obstacle_site"}
        self.sites: dict[str, dict[str, Any]] = {}  # site -> {"zone", "intensity", "lanes", "by"}
        self.n_requests = 0
        self.red_installed = bool(world.blackboard.get("red.behavior_installed"))
        world.blackboard.setdefault("land.obstacles", {})

    # ------------------------------------------------------------------------------------
    def step(self, world: Any, dt: float) -> None:
        self._requests(world)
        self._emplace(world)
        self._cross(world)

    def site_of(self, mission: Any) -> tuple[str, tuple[float, float], float]:
        if mission.area_id in self.site_meta:
            xy, r = self.site_meta[mission.area_id]
            return mission.area_id, xy, r
        x, y = mission.target_xy
        best = min(((math.hypot(x - xy[0], y - xy[1]), sid) for sid, (xy, _) in self.site_meta.items()), default=None)
        if best is not None and best[0] <= SITE_MATCH_M:
            xy, r = self.site_meta[best[1]]
            return best[1], xy, r
        return f"OBS@{x:.0f},{y:.0f}", (x, y), DEFAULT_RADIUS_M

    def _requests(self, world: Any) -> None:
        reqs = world.blackboard.get("land.obstacle_requests") or []
        while self.n_requests < len(reqs):
            r = reqs[self.n_requests]
            self.n_requests += 1
            site, pos = r.get("site"), r.get("pos")
            if site and pos is not None and site not in self.site_meta:
                self.site_meta[site] = ((float(pos[0]), float(pos[1])), float(r.get("radius_m") or DEFAULT_RADIUS_M))
            if r.get("elements") or site not in self.site_meta:
                continue  # C2 already sent OBSTACLE missions to the named elements
            xy, _ = self.site_meta[site]
            idle = [e for e in world.alive(Side.BLUE) if is_emplacer(e) and e.mobility is not None and self._idle(e)]
            if not idle:
                world.emit(EventType.NOTE, side=Side.BLUE, actor=site, text=f"no engineers free for obstacle {site}",
                           kind="obstacle_request_unfilled")
                continue
            e = min(idle, key=lambda q: (math.hypot(q.pos.x - xy[0], q.pos.y - xy[1]), q.id))
            e.mission = Mission(MissionKind.OBSTACLE, target_xy=xy, area_id=site, issued_t=world.t,
                                params={"ordered_by": r.get("decision_point")})
            if e.status is EntityStatus.RESERVE:
                e.status = EntityStatus.ACTIVE
            route_to(world, e, xy)

    def already_done(self, e: Any) -> bool:
        m = e.mission
        return is_emplacer(e) and m is not None and m.target_xy is not None and \
            self.site_of(m)[0] in e.state.get("land", {}).get("emplaced_sites", [])

    def _idle(self, e: Any) -> bool:
        m = e.mission
        if m is None or m.kind is not MissionKind.OBSTACLE or m.target_xy is None:
            return True
        return self.site_of(m)[0] in e.scratch("land").get("emplaced_sites", [])

    def _emplace(self, world: Any) -> None:
        t = world.t
        for e in world.alive(Side.BLUE):
            if not is_emplacer(e) or e.mission is None or e.mission.kind is not MissionKind.OBSTACLE \
                    or e.mission.target_xy is None:
                continue
            sc = e.scratch("land")
            if e.mobility is not None and e.mobility.moving:
                sc.pop("emplacing", None)
                continue
            site, xy, radius = self.site_of(e.mission)
            if site in sc.setdefault("emplaced_sites", []):
                continue
            mx, my = e.mission.target_xy
            near = math.hypot(e.pos.x - xy[0], e.pos.y - xy[1]) <= radius or \
                math.hypot(e.pos.x - mx, e.pos.y - my) <= ARRIVE_TOL_M
            if not near and e.mobility is not None and e.mobility.mclass is not MobilityClass.STATIC:
                continue
            job = sc.get("emplacing")
            if job is None or job.get("site") != site:
                sc["emplacing"] = job = {"site": site, "t_start": t}
            if t - job["t_start"] + 1e-9 < tag_value(e.platform, "emplace_h", 2.0) * 3600.0:
                continue
            sc.pop("emplacing", None)
            sc["emplaced_sites"].append(site)
            self._add_belt(world, e, site, xy, radius, e.health.count * tag_value(e.platform, "obstacle_intensity", 0.25))
            self._fall_back(world, e, site, xy)

    def _fall_back(self, world: Any, e: Any, site: str, xy: tuple[float, float]) -> None:
        """After emplacing, pull back to the nearest battle position that is closer to Camp than
        the site (engineers do not stay in front of the defence), else to Camp."""
        if e.mobility is None or e.mobility.mclass is MobilityClass.STATIC:
            return
        camp = camp_xy(world)
        d_site = math.hypot(xy[0] - camp[0], xy[1] - camp[1])
        bps = [(math.hypot(p.pos[0] - xy[0], p.pos[1] - xy[1]), p.id, (float(p.pos[0]), float(p.pos[1])))
               for p in world.scenario.named_positions if p.kind == "battle_position"
               and math.hypot(p.pos[0] - camp[0], p.pos[1] - camp[1]) < d_site]
        goal = min(bps)[2] if bps else camp
        e.mission = Mission(MissionKind.MOVE, target_xy=goal, issued_t=world.t, params={"after_obstacle": site})
        route_to(world, e, goal)

    def _add_belt(self, world: Any, e: Any, site: str, xy: tuple[float, float], radius: float, add: float) -> None:
        st = self.sites.get(site)
        if st is None:
            zone = EffectZone(id=f"land.obstacle.{site}", kind=EffectKind.OBSTACLE, owner=Side.BLUE, affects=Side.RED,
                              intensity=min(1.0, add), t_start=world.t, center=xy, radius_m=radius,
                              data={"site": site, "emplaced_by": [e.id]})
            st = self.sites[site] = {"zone": zone, "intensity": zone.intensity, "lanes": 0}
            for r in world.alive(Side.RED):  # already inside: not affected
                if math.hypot(r.pos.x - xy[0], r.pos.y - xy[1]) <= radius:
                    r.scratch("land").setdefault("crossed", []).append(site)
            world.effects.add(zone)
        else:
            st["intensity"] = min(1.0, st["intensity"] + add)
            st["zone"].intensity = st["intensity"]
            st["zone"].data["emplaced_by"].append(e.id)
        world.blackboard["land.obstacles"][site] = {"intensity": st["intensity"], "x": xy[0], "y": xy[1],
                                                    "radius_m": radius, "t": world.t}
        world.emit(EventType.NOTE, side=Side.BLUE, actor=e.id, target=site,
                   text=f"obstacle belt at {site} strength {st['intensity']:.2f}", kind="obstacle_emplaced",
                   site=site, intensity=st["intensity"])

    def _cross(self, world: Any) -> None:
        t, p = world.t, world.params
        breach = world.blackboard.get("red.breach_requests") or {}
        red = [e for e in world.alive(Side.RED) if e.platform.domain is Domain.LAND]  # positions after movement
        movers = [e for e in red if e.mobility is not None and e.mobility.mclass is not MobilityClass.STATIC]
        engineers = [e for e in red if e.platform.category is Category.ENGINEER]
        for site in sorted(self.sites):
            st = self.sites[site]
            z = st["zone"]
            if not z.active(t) or st["intensity"] <= 0.0:
                continue
            cx, cy, rz = z.center[0], z.center[1], z.radius_m
            for e in movers:
                if math.hypot(e.pos.x - cx, e.pos.y - cy) > rz:
                    continue
                sc = e.scratch("land")
                crossed = sc.setdefault("crossed", [])
                if site in crossed:
                    continue
                crossed.append(site)
                lane = LANE_FRAC if st["lanes"] > 0 else 1.0
                delay = float(p.obstacle_delay_s) * st["intensity"] * lane
                eng = any(math.hypot(r.pos.x - e.pos.x, r.pos.y - e.pos.y) <= ENGINEER_REACH_M for r in engineers)
                if eng:
                    delay *= RED_BREACH_MULT
                q = min(1.0, float(p.obstacle_attrition) * st["intensity"] * lane)
                killed = int(world.rng.stream("land.obstacle", e.id).binomial(e.health.count, q)) if q > 0 else 0
                sc.update({"blocked_until": t + delay, "blocked_site": site, "blocked_t": t, "breached": eng,
                           "paused": bool(e.mobility.moving)})
                e.mobility.moving = False
                if killed > 0:
                    world.queue_damage(e.id, killed, actor=z.id, cause="obstacle")
                world.emit(EventType.NOTE, side=Side.RED, actor=e.id, target=site,
                           text=f"{e.id} held at obstacle {site} for {delay / 60:.0f} min", kind="obstacle_crossing",
                           site=site, delay_s=delay, killed=killed, lane=lane < 1.0, engineers=eng)
        # waiting units: Red engineers arriving shorten the breach; release when done
        for e in world.alive(Side.RED):
            sc = e.state.get("land")
            if not sc or "blocked_site" not in sc:
                continue
            if sc["blocked_until"] > t:
                el = (e.state.get("red") or {}).get("element", e.unit_id)
                if not sc.get("breached") and (breach.get(el) or {}).get("engineers_near"):
                    sc["breached"] = True
                    sc["blocked_until"] = sc["blocked_t"] + (sc["blocked_until"] - sc["blocked_t"]) * RED_BREACH_MULT
                continue
            st = self.sites.get(sc.pop("blocked_site"))
            if st is not None:
                st["lanes"] += 1
            if sc.pop("paused", False) and not self.red_installed and e.mobility is not None \
                    and e.mobility.path_idx < len(e.mobility.path):
                e.mobility.moving = True
