"""Deterministic random-number tree.

Every random draw in the simulator comes from a stream identified by a tuple of *stable names*
(strings / ints), e.g. ``("fire", "MECH_C1-03")``. A stream's seed is derived from the run seed
and a SHA-256 hash of its names via :class:`numpy.random.SeedSequence` ``spawn_key`` -- never
from Python's salted ``hash()`` -- so:

* the same (seed, names) always gives the same stream (byte-identical replays);
* adding or removing an entity does not change any *other* entity's stream (common random
  numbers across paired design comparisons).

Three access patterns:

``child(*names)``
    A *fresh* ``np.random.Generator`` positioned at the start of the stream (pure function of
    seed + names). Creating one costs ~60 us, so use it for one-off draws (builder dispersion).
``stream(*names)``
    The same generator, but created once per world and cached; successive calls continue the
    stream. Used for per-entity streams that are consumed tick after tick (fire resolution).
``hash_uniform(stream, a_keys, b_keys, counter)``
    Counter-based uniforms in [0,1): a vectorised SplitMix64 hash of (seed, stream, a, b,
    counter). Used for the observer x target detection matrix so that every (observer, target,
    tick) cell gets an independent draw without any sequential state.
"""

from __future__ import annotations

import hashlib
from typing import Any

import numpy as np

_MASK64 = (1 << 64) - 1
_GOLDEN = np.uint64(0x9E3779B97F4A7C15)
_M1 = np.uint64(0xBF58476D1CE4E5B9)
_M2 = np.uint64(0x94D049BB133111EB)
_S30, _S27, _S31, _S11 = np.uint64(30), np.uint64(27), np.uint64(31), np.uint64(11)
_INV53 = 1.0 / float(1 << 53)


def _name_bytes(names: tuple[Any, ...]) -> bytes:
    return "\x1f".join(str(n) for n in names).encode()


def stable_hash(names: tuple[Any, ...], n_words: int = 4) -> tuple[int, ...]:
    """SHA-256 of the names -> ``n_words`` 32-bit ints (a SeedSequence spawn_key)."""
    d = hashlib.sha256(_name_bytes(names)).digest()
    return tuple(int.from_bytes(d[4 * i : 4 * i + 4], "little") for i in range(n_words))


def stable_key64(*names: Any) -> int:
    """64-bit stable key for a name tuple (SHA-256 based)."""
    return int.from_bytes(hashlib.sha256(_name_bytes(names)).digest()[:8], "little")


def _mix64(z: np.ndarray) -> np.ndarray:
    """SplitMix64 finaliser on a uint64 array (wrapping arithmetic)."""
    z = (z ^ (z >> _S30)) * _M1
    z = (z ^ (z >> _S27)) * _M2
    return z ^ (z >> _S31)


class RngTree:
    """Root of all randomness for one run (see module docstring)."""

    def __init__(self, seed: int):
        self.seed = int(seed)
        self._streams: dict[tuple[Any, ...], np.random.Generator] = {}
        self._keys: dict[str, int] = {}
        self._stream_keys: dict[str, np.uint64] = {}

    # ---- generators ------------------------------------------------------------------
    def child(self, *names: Any) -> np.random.Generator:
        """Fresh generator for ``names`` (same names -> same stream, always from its start)."""
        if not names:
            raise ValueError("RngTree.child() needs at least one name")
        ss = np.random.SeedSequence(self.seed, spawn_key=stable_hash(names))
        return np.random.Generator(np.random.PCG64(ss))

    def stream(self, *names: Any) -> np.random.Generator:
        """Cached generator for ``names``; successive calls continue the same stream."""
        g = self._streams.get(names)
        if g is None:
            g = self.child(*names)
            self._streams[names] = g
        return g

    # ---- counter-based uniforms --------------------------------------------------------
    def key(self, name: str) -> int:
        """Stable 64-bit key of a single name (cached), e.g. an entity id."""
        k = self._keys.get(name)
        if k is None:
            k = stable_key64(self.seed, "key", name)
            self._keys[name] = k
        return k

    def keys(self, names: list[str]) -> np.ndarray:
        return np.fromiter((self.key(n) for n in names), dtype=np.uint64, count=len(names))

    def hash_uniform(self, stream: str, a: np.ndarray, b: np.ndarray, counter: int) -> np.ndarray:
        """Uniform [0,1) array, broadcast over uint64 key arrays ``a`` and ``b``.

        u = mix(mix(a ^ K) ^ b) >> 11 / 2^53 with K = key(seed, stream) ^ counter * golden.
        """
        sk = self._stream_keys.get(stream)
        if sk is None:
            sk = np.uint64(stable_key64(self.seed, "stream", stream))
            self._stream_keys[stream] = sk
        with np.errstate(over="ignore"):
            k = sk ^ (np.uint64(counter & _MASK64) * _GOLDEN)
            z = _mix64(np.asarray(a, dtype=np.uint64) ^ k)
            z = _mix64(z ^ np.asarray(b, dtype=np.uint64))
        return (z >> _S11).astype(np.float64) * _INV53
