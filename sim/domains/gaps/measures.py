"""Measures per key task and an audit of who fired where (``task_measures``, D-055). Observes only: no events, no draws.

Written to ``RunMetrics.extra``:

* ``kt1.*`` reconnaissance: when Red's command posts were first seen, share of command, fires and maneuver units seen by
  H-hour and by the end. The model has no Red air-defence unit in the official order of battle, so "A2AD" has no measure.
* ``kt2.*`` targeting: median time from sighting to first shot, share of sighted units engaged, share of Red vehicle losses
  that fell more than 10 km from the Port.
* ``kt3.*`` working together: share of engagements cued by another unit's sensor, share that pair an uncrewed sensor with a
  crewed shooter or the reverse, share of decision points taken by the intended authority.
* ``kt4.*`` protection: share of time every defended site was held, port throughput, drone hits on infrastructure.
* ``kt5.*`` civilians: share of ground engagements that fell in a built-up area; harm index when civilians are modelled.
* ``roe.*`` audit of uncrewed shooters in autonomous mode: shots, shots into towns, shots with no link (nobody could veto).
* ``el.launched.<element>`` / ``el.kills.<element>``: what each Blue element did.
"""

from __future__ import annotations

import math
from statistics import median
from typing import Any

from sim.core.contracts import AutonomyLevel, Category, Domain, EventType, Phase, Side
from sim.domains.gaps.common import BuiltUp

FAR_M = 10_000.0


class MeasuresSystem:
    name = "gaps.measures"
    phase = Phase.CLEANUP

    def setup(self, world: Any) -> None:
        self.w = world
        sc = world.scenario
        zones = [[tuple(p) for p in s.polygon] for s in sc.sectors if s.id in (sc.roe.autonomous_engagement_zones if sc.roe else [])]
        self.towns, self.built_up = BuiltUp(sc, zones=zones), BuiltUp(sc)
        port = next((o for o in sc.objectives if o.kind == "port"), sc.objectives[0])
        self.port = (float(port.pos[0]), float(port.pos[1]))
        self.h = float(world.coa.h_hour_h) * 3600.0
        self.first: dict[str, float] = {}
        self.x: dict[str, float] = {k: 0.0 for k in (
            "roe.autonomous_shots", "roe.autonomous_shots_in_town", "roe.no_veto_shots", "roe.ground_engagements",
            "roe.built_up_engagements", "kt3.engagements", "kt3.cross_cued", "kt3.mixed_crew")}
        self.el: dict[str, float] = {}
        self.far = self.near = 0
        for t, f in ((EventType.DETECTED, self._seen), (EventType.ENGAGED, self._shot), (EventType.LAUNCHED, self._launch),
                     (EventType.DAMAGED, self._loss), (EventType.DESTROYED, self._loss)):
            world.bus.subscribe(t, f)

    def _seen(self, ev: Any) -> None:
        if ev.side is Side.BLUE and ev.target:
            self.first.setdefault(ev.target, ev.t)

    def _launch(self, ev: Any) -> None:
        if ev.side is Side.BLUE:
            u = self.w.entities[ev.actor].unit_id
            self.el[f"el.launched.{u}"] = self.el.get(f"el.launched.{u}", 0.0) + 1.0

    def _shot(self, ev: Any) -> None:
        if ev.side is not Side.BLUE or ev.data.get("intercept"):
            return
        w, x = self.w, self.x
        e, tg = w.entities.get(ev.actor), w.entities.get(ev.target)
        if e is None or tg is None:
            return
        self.el[f"el.kills.{e.unit_id}"] = self.el.get(f"el.kills.{e.unit_id}", 0.0) + float(ev.data.get("kills", 0))
        x["kt3.engagements"] += 1
        trk = w.tracks[Side.BLUE].get(ev.target)
        s = w.entities.get(trk.sensor_entity) if trk is not None else None
        if s is not None and s.unit_id != e.unit_id:
            x["kt3.cross_cued"] += 1
            x["kt3.mixed_crew"] += s.platform.crewed != e.platform.crewed
        if tg.platform.domain is not Domain.LAND:
            return
        x["roe.ground_engagements"] += 1
        x["roe.built_up_engagements"] += self.built_up.name_at(tg.pos.x, tg.pos.y) is not None
        if e.platform.crewed or e.autonomy is None or e.autonomy.level is not AutonomyLevel.AUTONOMOUS:
            return
        x["roe.autonomous_shots"] += 1
        x["roe.autonomous_shots_in_town"] += self.towns.name_at(tg.pos.x, tg.pos.y) is not None
        x["roe.no_veto_shots"] += e.comms is not None and not e.comms.connected

    def _loss(self, ev: Any) -> None:
        e = self.w.entities.get(ev.target or ev.actor or "")
        if e is None or e.side is not Side.RED or e.platform.domain is not Domain.LAND:
            return
        n = int(ev.data.get("killed", 0) or 0)
        if math.hypot(e.pos.x - self.port[0], e.pos.y - self.port[1]) > FAR_M:
            self.far += n
        else:
            self.near += n

    def step(self, world: Any, dt: float) -> None:
        if world.t + dt < world.t_end - 1e-9:
            return
        m, x = world.metrics, dict(self.x)
        red = [e for e in world.entities.values() if e.side is Side.RED]
        groups = {"c2": [e for e in red if e.platform.category is Category.C2],
                  "fires": [e for e in red if e.platform.category is Category.FIRES and e.platform.target_class.value != "none"],
                  "maneuver": [e for e in red if any(t in e.tags for t in ("role:maneuver", "role:armor"))]}
        for k, es in groups.items():
            if es:
                x[f"kt1.{k}_seen_by_h_hour"] = sum(self.first.get(e.id, math.inf) <= self.h for e in es) / len(es)
                x[f"kt1.{k}_seen"] = sum(e.id in self.first for e in es) / len(es)
        cps = sorted(self.first[e.id] for e in groups["c2"] if e.id in self.first)
        hq = [self.first[e.id] for e in groups["c2"] if "role:hq" in e.tags and e.id in self.first]
        if cps:
            x["kt1.first_command_post_seen_h"] = cps[0] / 3600.0
        if hq:
            x["kt1.battalion_hq_seen_h"] = hq[0] / 3600.0
        if m.sensor_to_shooter_s:
            x["kt2.sighting_to_shot_min"] = median(m.sensor_to_shooter_s) / 60.0
        x["kt2.sighted_units_engaged"] = sum(t in m.engaged for t in m.tracked) / max(1, len(m.tracked))
        x["kt2.losses_over_10km_from_port"] = self.far / max(1, self.far + self.near)
        n = max(1.0, x.pop("kt3.engagements"))
        x["kt3.cross_cued"] /= n
        x["kt3.mixed_crew"] /= n
        dps = m.decision_points_fired
        if dps:
            x["kt3.decided_as_planned"] = sum(d.get("mode") != "contingency" for d in dps) / len(dps)
        W = m.w_total or 1.0
        x["kt4.sites_held"] = min(m.held[o] / W for o in m.obj_ids)
        x["kt4.port_throughput"] = m.port / W
        x["kt4.drone_hits"] = float(m.extra.get("owa.hits", 0.0))
        x["kt5.built_up_share"] = x["roe.built_up_engagements"] / max(1.0, x["roe.ground_engagements"])
        if "civil.harm_index" in m.extra:
            x["kt5.harm_index"] = float(m.extra["civil.harm_index"])
        m.extra.update({k: float(v) for k, v in {**x, **self.el}.items()})
