"""Event bus (implements :class:`sim.core.contracts.EventBusLike`).

* Every event gets a monotonically increasing ``seq`` and the current simulation time.
* The canonical log hash is a streaming SHA-256 over ``Event.to_json()`` lines (identical to
  :func:`sim.core.contracts.event_log_hash` over the kept list), so determinism can be checked
  even when ``keep_events=False`` (Monte Carlo mode keeps only the hash).
* Required ``data`` keys per type (``contracts.EVENT_SCHEMA``) are validated at emission.
* Subscribers (``subscribe(type_or_None, fn)``) are called synchronously after recording, in
  subscription order. ``None`` subscribes to every type.

Event field conventions used by sim-core (domain packages should follow them):
``side`` = side of the entity the event is *about* (observer for Detected/TrackLost/TrackShared,
shooter for Engaged, the damaged entity for Damaged/Destroyed/Suppressed, the mover for Arrived,
the Red entity for PhaseLineCrossed); ``actor`` = entity that acted (shooter, observer, mover);
``target`` = entity acted upon.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import Any

from sim.core.contracts import EVENT_SCHEMA, Event, EventType, Side


class EventBus:
    def __init__(self, clock: Callable[[], float] | None = None, keep_events: bool = True,
                 validate: bool = True):
        self._clock = clock or (lambda: 0.0)
        self.keep_events = keep_events
        self.validate = validate
        self._events: list[Event] = []
        self._seq = 0
        self._sha = hashlib.sha256()
        self._subs: dict[EventType | None, list[Callable[[Event], None]]] = {}
        self.counts: dict[EventType, int] = {}

    # ---- EventBusLike ------------------------------------------------------------------
    def emit(self, type: EventType, *, side: Side | None = None, actor: str | None = None,
             target: str | None = None, **data: Any) -> Event:
        if self.validate:
            req = EVENT_SCHEMA.get(type, ())
            missing = [k for k in req if k not in data]
            if missing:
                raise ValueError(f"event {type.value} missing data keys {missing}")
        self._seq += 1
        ev = Event(t=float(self._clock()), type=type, side=side, actor=actor, target=target,
                   data=data, seq=self._seq)
        self._sha.update(ev.to_json().encode())
        self._sha.update(b"\n")
        if self.keep_events:
            self._events.append(ev)
        self.counts[type] = self.counts.get(type, 0) + 1
        subs = self._subs
        if subs:
            for fn in subs.get(type, ()):
                fn(ev)
            for fn in subs.get(None, ()):
                fn(ev)
        return ev

    def subscribe(self, type: EventType | None, fn: Callable[[Event], None]) -> None:
        self._subs.setdefault(type, []).append(fn)

    @property
    def events(self) -> list[Event]:
        return self._events

    # ---- extras ------------------------------------------------------------------------
    @property
    def n_events(self) -> int:
        return self._seq

    def hexdigest(self) -> str:
        """Canonical log hash so far (== contracts.event_log_hash(events))."""
        return self._sha.copy().hexdigest()
