"""Simulation clock and discrete-event scheduler.

The engine is *hybrid*: a fixed time step ``dt`` (aggregate 60 s, entity 10 s by default) drives
all systems, and a priority queue holds discrete callbacks scheduled for arbitrary times
(e.g. a track reaching the C2 network after a processing delay, an order arriving).

Scheduling rule: a callback scheduled for time ``t_cb`` runs at the *start* of the tick whose
interval ``[t, t + dt)`` contains ``t_cb`` (or immediately at the next tick start if ``t_cb`` is
already in the past), before any system steps. Ties are broken by the monotonically increasing
sequence number assigned at scheduling time, so execution order is deterministic.
"""

from __future__ import annotations

import heapq
import itertools
import math
from collections.abc import Callable
from typing import Any


class Clock:
    """Tick counter. ``t = tick * dt`` (no floating accumulation drift)."""

    __slots__ = ("dt", "tick", "t_end")

    def __init__(self, dt: float, t_end: float):
        if dt <= 0:
            raise ValueError("dt must be > 0")
        self.dt = float(dt)
        self.tick = 0
        self.t_end = float(t_end)

    @property
    def t(self) -> float:
        return self.tick * self.dt

    @property
    def n_ticks(self) -> int:
        """Ticks needed to cover [0, t_end)."""
        return max(0, math.ceil(self.t_end / self.dt - 1e-9))


class Scheduler:
    """Priority queue of ``(t, seq, fn, args)``; ``fn(world, *args)`` is called when due."""

    def __init__(self) -> None:
        self._heap: list[tuple[float, int, Callable[..., Any], tuple[Any, ...]]] = []
        self._seq = itertools.count()
        self._cancelled: set[int] = set()

    def __len__(self) -> int:
        return len(self._heap)

    def schedule(self, t: float, fn: Callable[..., Any], *args: Any) -> int:
        seq = next(self._seq)
        heapq.heappush(self._heap, (float(t), seq, fn, args))
        return seq

    def cancel(self, seq: int) -> None:
        self._cancelled.add(seq)

    def peek_t(self) -> float | None:
        return self._heap[0][0] if self._heap else None

    def run_due(self, t_limit: float, world: Any) -> int:
        """Run every callback with t < t_limit (including ones scheduled while running)."""
        n = 0
        heap = self._heap
        while heap and heap[0][0] < t_limit - 1e-9:
            _t, seq, fn, args = heapq.heappop(heap)
            if seq in self._cancelled:
                self._cancelled.discard(seq)
                continue
            fn(world, *args)
            n += 1
        return n
