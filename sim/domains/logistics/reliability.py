"""Uncrewed-system reliability (``logistics.reliability``, Phase.LOGISTICS).

Plain-language model
====================
* **Who.** Uncrewed, non-expendable platforms of both sides: every entity whose platform is not
  crewed, is not a space/cyber service, and is not a single-use effector (loitering munitions,
  one-way attack craft -- tagged ``consumable`` / ``one_way_attack`` or carrying a LOITERING
  weapon; those are munitions). Crewed platforms are excluded: their mechanical reliability is
  already folded into the availability / quantity assumptions of the design and the catalog.
* **Failure law.** Each platform fails independently at a constant rate (exponential life,
  the textbook "random failure" model)::

      MTBF_eff = MTBF x m x F_rel,     m = uxs_reliability_mult [A-AUT-03] for Blue, 1.0 for Red
      P(one platform fails during dt) = 1 - exp(-dt_op / MTBF_eff)

  ``MTBF`` is the catalog ``reliability_mtbf_h`` (operating hours) or ``uxs_default_mtbf_h``
  [A-AUT-06] when the catalog has none; ``F_rel`` is the product of RELIABILITY-channel modifiers
  (none registered by default). ``dt_op`` counts *operating* hours only: an aircraft flying
  sorties operates for its airborne fraction ``E / (E + T)`` of the time (air.sortie) and not at
  all while GROUNDED; everything else operates continuously from scenario start (simplest).
* **Implementation.** Equivalent to a per-tick binomial draw over the alive platforms, but done
  with an exponential "next failure" clock per entity: with ``n`` platforms alive the operating
  time to the next failure is ``Exp(mean = MTBF_eff / n)``; the clock is redrawn whenever ``n``
  changes (memoryless property), so the result has the same distribution at a fraction of the
  cost. Each entity draws from its own RNG stream ``("reliability", entity id)``.
* **Effect.** A failure is a permanent mission abort for the rest of the scenario: ``count`` drops
  by one (``Health.count`` stays monotonic), a ``PlatformFailure`` event is emitted and the entity
  records ``state["reliability"]["failed"]``. Metrics treat failed platforms like expended
  munitions (DECISIONS D-016): *not* a combat loss, casualty or loss cost; the platform is assumed
  recovered after the battle. Totals appear in ``metrics.extra["logistics.<side>_uxs_failures"]``.
* **Cadence.** Evaluated every ``LOG_INTERVAL_S`` of simulated time in both fidelities.
"""

from __future__ import annotations

from typing import Any

from sim.core.contracts import Domain, EntityStatus, EventType, ModChannel, Phase, Side, WeaponKind

NS = "reliability"  # entity scratch namespace read by sim.core.metrics
LOG_INTERVAL_S = 300.0  # NOTIONAL (LOG-00): logistics bookkeeping cadence; 5 min << MTBF and << resupply times
_NO_FAIL = (Domain.SPACE, Domain.CYBER)


def is_eligible(e: Any) -> bool:
    """Uncrewed, non-expendable, physical platform."""
    pf = e.platform
    if pf.crewed or pf.domain in _NO_FAIL:
        return False
    tags = e.tags
    if "consumable" in tags or "one_way_attack" in tags or "service" in tags:
        return False
    return not any(ws.spec.kind is WeaponKind.LOITERING for ws in e.weapons)


def mtbf_h(world: Any, e: Any) -> float:
    """Effective MTBF in operating hours (catalog or default) x side multiplier x RELIABILITY mods."""
    p = world.params
    base = e.platform.reliability_mtbf_h or float(p.uxs_default_mtbf_h)
    m = float(p.uxs_reliability_mult) if e.side is Side.BLUE else 1.0
    return max(1e-6, float(base) * m * world.modifiers.factor(ModChannel.RELIABILITY, e))


def duty_fraction(world: Any, e: Any) -> float:
    """Fraction of wall-clock time the platform is operating (accumulates failure exposure)."""
    if e.platform.domain is not Domain.AIR:
        return 1.0
    if e.status is EntityStatus.GROUNDED:
        return 0.0
    from sim.domains.air.sortie import airborne_fraction

    return airborne_fraction(e.platform, world.params)


class ReliabilitySystem:
    name = "logistics.reliability"
    phase = Phase.LOGISTICS

    def setup(self, world: Any) -> None:
        self.last_t = float(world.t)
        self.next_t = self.last_t + LOG_INTERVAL_S
        self.clock: dict[str, list[float]] = {}  # id -> [op_h, next_fail_op_h, n_at_draw]
        self._n_seen = -1
        self.ids: list[str] = []

    def _scan(self, world: Any) -> None:
        self._n_seen = len(world.entities)
        self.ids = sorted(eid for eid, e in world.entities.items() if is_eligible(e))
        for eid in self.ids:
            world.entities[eid].state.setdefault(NS, {"failed": 0})

    def step(self, world: Any, dt: float) -> None:
        t = world.t
        if t < self.next_t - 1e-9:
            return
        if len(world.entities) != self._n_seen:
            self._scan(world)
        span_h = (t - self.last_t) / 3600.0
        self.last_t = t
        self.next_t = t + max(LOG_INTERVAL_S, dt)
        ents = world.entities
        for eid in self.ids:
            e = ents[eid]
            if not e.alive:
                continue
            ck = self.clock.get(eid)
            if ck is None:
                ck = self.clock[eid] = [0.0, 0.0, -1.0]
            ck[0] += span_h * duty_fraction(world, e)
            n = e.health.count
            if n != ck[2]:
                ck[1] = ck[0] + world.rng.stream(NS, eid).exponential(mtbf_h(world, e) / n)
                ck[2] = n
            if ck[0] < ck[1]:
                continue
            self._fail(world, e, ck)

    def _fail(self, world: Any, e: Any, ck: list[float]) -> None:
        h = e.health
        mt = mtbf_h(world, e)
        rng = world.rng.stream(NS, e.id)
        k = 0
        while h.count - k > 0 and ck[0] >= ck[1]:
            k += 1
            if h.count - k > 0:
                ck[1] += rng.exponential(mt / (h.count - k))
        h.count -= k
        ck[2] = h.count
        sc = e.state.setdefault(NS, {"failed": 0})
        sc["failed"] = int(sc.get("failed", 0)) + k
        if h.count == 0:
            e.status = EntityStatus.DESTROYED
            world.invalidate()
        world.emit(EventType.PLATFORM_FAILURE, side=e.side, actor=e.id, lost=k, remaining=h.count,
                   mtbf_h=mt, cause="reliability", unit=e.unit_id)
