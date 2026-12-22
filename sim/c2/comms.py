"""Comms connectivity model (``c2.comms``, Phase.C2).

Plain-language model
--------------------
Every ``COMMS_UPDATE_S`` (120 s) of simulated time - and immediately on the tick a discrete
topology change is seen (C2 node / relay destroyed, displacing or grounded; a jamming, cyber-C2
or SATCOM-outage zone starting or ending; SATCOM service lost; command handover; EMCON order;
Red HQ lost) - the Blue tactical network is rebuilt as a graph. Between refreshes every entity
keeps its last ``connected`` / ``quality`` / ``latency_s``:

* **Nodes** - every alive Blue entity with a ``comms`` component, plus the command posts and
  relays of the design (``ForceDesign.c2_nodes``), plus one virtual "SATCOM" node.
* **Who can relay** - command posts and entities flagged ``mesh_relay`` form the *backbone*
  and carry other nodes' traffic. Everything else is a *leaf*: it talks to the nearest useful
  backbone node but never relays for others.
* **Radio links** exist between two nodes closer than ``min(range_a, range_b)``. Relays on high
  ground or aloft get a range bonus ``x (1 + min(0.5, antenna height / 400 m))``.
* **Link quality** (0..1) =
  ``(1 - 0.4 (d/R)^2)``                 range fade (0.6 at max range)
  ``x (1 - jam_comms_effect x J)``       J = worst jamming intensity at either end (a two-way
                                         link is only as good as its worse receiver)
  ``x min(COMMS modifier of both ends)``  other degradations registered by other domains
  ``x 0.5`` per end under a cyber *degrade* effect.
  A link is usable when quality >= ``jam_link_loss_threshold`` and it passes this refresh's
  availability draw (probability ``comms_base_reliability``; held until the next refresh).
* **SATCOM links** connect SATCOM-capable nodes through the virtual SATCOM node when space
  reports SATCOM available (``world.blackboard["space.satcom_available"]``), each terminal
  available with probability ``satcom_availability x (1 - SATCOM_OUTAGE intensity)``; quality
  0.85, half as sensitive to ground jamming; +1 s latency.
* **Root** - the highest surviving command post in succession order (main CPs in design order,
  then TAC CP, ship, fires cell). Cyber *deny* removes a node for the duration (unless the node
  has ``redundancy >= 2``, then it is only degraded); a displacing CP is off the net.
* **Path** - each node uses the lowest-latency path to the root. Each hop costs
  ``comms_hop_latency_s / quality`` (degraded links need retransmissions) plus any cyber
  *delay* at the node being passed through. ``latency_s`` = path cost (x2 under EMCON),
  ``quality`` = worst link on the path, ``connected`` = a path exists.

Events: COMMS_LOST / COMMS_RESTORED once a node has been in the new state for 2 consecutive
updates (prevents flapping spam). The ``connected`` flag itself is instantaneous.

Red side (simplified): Red HQ alive => Red coordination normal; HQ destroyed => Red decision
latency x2 (x1.5 if Blue cyber degrades/delays it), via ``ModChannel.DECISION_LATENCY``. Red
entities' ``comms.connected`` reflects Blue jamming at their position only.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.sparse.csgraph import csgraph_from_dense, dijkstra

from sim.c2._util import base_seed, counter_uniform, pair_keys, run_metrics, stable_u64
from sim.c2.runtime import C2_CONSTANTS, COMMS_UPDATE_S, C2Runtime, LinkState
from sim.core.contracts import (
    Category,
    Comms,
    Domain,
    EffectKind,
    EntityStatus,
    EventType,
    ModChannel,
    Phase,
    Side,
)

CP_RANK = {"main_cp": 0, "tac_cp": 1, "ship": 2, "fires_cell": 3}
REACHBACK_DOMAINS = (Domain.SPACE, Domain.CYBER)
#: Effect kinds whose zones starting/ending change the network immediately (forced refresh).
TOPOLOGY_EFFECTS = (EffectKind.JAMMING_COMMS, EffectKind.CYBER_C2, EffectKind.SATCOM_OUTAGE)
__all__ = ["COMMS_UPDATE_S", "CommsSystem", "TOPOLOGY_EFFECTS", "comms_factor", "cyber_state", "red_c2_modifier"]


def _safe_factor(world: Any, channel: ModChannel, e: Any) -> float:
    try:
        return float(world.modifiers.factor(channel, e))
    except Exception:  # noqa: BLE001 - registry may not exist in light test worlds
        return 1.0


#: COMMS-channel modifiers that already represent JAMMING_COMMS (applied here directly, per link
#: end) and must not be applied twice.
JAMMING_MODIFIER_NAMES = {"cyber_ew.jamming"}


def comms_factor(world: Any, e: Any) -> float:
    """Product of the ModChannel.COMMS modifiers except the jamming ones listed above."""
    try:
        parts = world.modifiers.breakdown(ModChannel.COMMS, e)
    except Exception:  # noqa: BLE001
        return _safe_factor(world, ModChannel.COMMS, e)
    f = 1.0
    for name in sorted(parts):
        if name not in JAMMING_MODIFIER_NAMES:
            f *= float(parts[name])
    return f


def _intensity(world: Any, kind: EffectKind, x: float, y: float, side: Side) -> float:
    try:
        return float(world.effects.intensity(kind, x, y, side, world.t))
    except Exception:  # noqa: BLE001
        return 0.0


def _elevation(world: Any, x: float, y: float) -> float:
    try:
        return float(world.terrain.elevation_at(x, y))
    except Exception:  # noqa: BLE001
        return 0.0


def cyber_state(world: Any, nid: str, x: float, y: float, side: Side) -> dict[str, Any]:
    """Combined CYBER_C2 effects on node ``nid``: {deny: bool, degrade: bool, delay_s: float}.

    A zone applies to a node if its ``data`` names it (``node``/``target``/``target_id`` or the
    ``entities`` list); zones naming no node apply by geometry (theatre-wide zones hit every node)."""
    out = {"deny": False, "degrade": False, "delay_s": 0.0}
    try:
        zones = world.effects.zones(EffectKind.CYBER_C2, world.t)
    except Exception:  # noqa: BLE001
        return out
    for z in zones:
        if z.affects is not side or not z.active(world.t):
            continue
        named = z.data.get("node") or z.data.get("target") or z.data.get("target_id")
        ents = z.data.get("entities")
        if named is not None or ents:
            if nid != named and nid not in (ents or ()):
                continue
        elif not z.covers(x, y):
            continue
        mode = str(z.data.get("mode", "degrade"))
        if mode == "deny":
            out["deny"] = True
        elif mode == "delay":
            out["delay_s"] += float(z.data.get("delay_s", C2_CONSTANTS.cyber_delay_default_s)) * max(z.intensity, 0.0)
        else:
            out["degrade"] = True
    return out


def weather_grounded(world: Any, e: Any) -> bool:
    """Air relay (e.g. aerostat) grounded by its platform weather limits or status."""
    if e.status is EntityStatus.GROUNDED:
        return True
    lim = e.platform.weather_limits or {}
    env = getattr(world, "env", None)
    if not lim or env is None:
        return False
    if "wind_mps" in lim and getattr(env, "wind_mps", 0.0) > lim["wind_mps"]:
        return True
    if "ceiling_m" in lim and getattr(env, "ceiling_m", 1e9) < lim["ceiling_m"]:
        return True
    return False


class CommsSystem:
    name = "c2.comms"
    phase = Phase.C2

    def __init__(self, runtime: C2Runtime, after_update: list | None = None):
        self.rt = runtime
        self.after_update = after_update if after_update is not None else []
        self.c = C2_CONSTANTS
        self.next_t = -math.inf
        self._keys: dict[str, int] = {}
        self._debounced: dict[str, bool] = {}
        self._streak: dict[str, int] = {}
        self._redundancy: dict[str, int] = {}
        self._sig: tuple | None = None
        self._n_ents = -1
        self._watch: list[str] = []
        self._blue: list[str] = []
        self._red: list[str] = []
        self._ll_next = math.inf
        self.n_forced = 0

    # ------------------------------------------------------------------------------
    def setup(self, world: Any) -> None:
        design = getattr(world, "design", None)
        nodes = list(getattr(design, "c2_nodes", []) or [])
        self.rt.node_kind = {n.id: n.kind for n in nodes}
        self._redundancy = {n.id: n.redundancy for n in nodes}
        cps = [(CP_RANK[n.kind], i, n.id) for i, n in enumerate(nodes) if n.kind in CP_RANK]
        self.rt.succession = [nid for _, _, nid in sorted(cps)]
        self.rt.primary_root = self.rt.succession[0] if self.rt.succession else None
        for n in nodes:  # every C2 node must be on the network
            e = world.entities.get(n.id)
            if e is not None and e.comms is None:
                e.comms = Comms(node_id=n.id, range_m=self.c.default_cp_range_m, satcom=True, mesh_relay=True)
        self.seed = base_seed(world, "c2.comms.links")
        self.red_hq_ids = sorted(
            e.id for e in world.entities.values()
            if e.side is Side.RED and (e.unit_id == "RHQ" or e.platform.id == "red_hq_vehicle" or e.category is Category.C2)
        )
        world.blackboard["c2.links"] = []
        world.blackboard["c2.red_hq_alive"] = True

    def _key(self, eid: str) -> int:
        k = self._keys.get(eid)
        if k is None:
            k = self._keys[eid] = stable_u64(eid)
        return k

    def step(self, world: Any, dt: float) -> None:
        """Refresh every ``COMMS_UPDATE_S`` or at once when the topology signature changes.

        Between refreshes the last links/quality/latency are held. If an entity's lost-link
        timer (``disconnected_since + lost_link_timeout_s``) expires between refreshes, the
        after-update hooks (autonomy authority / lost-link) still run on that tick."""
        sig = self._signature(world)
        due = world.t >= self.next_t - 1e-6
        if not due and sig == self._sig:
            if world.t >= self._ll_next - 1e-6:
                self._schedule_lost_link(world.t)
                for fn in self.after_update:
                    fn(world)
            return
        if not due:
            self.n_forced += 1
        self._sig = sig
        self.next_t = world.t + max(self.c.comms_update_s, dt)
        self.update(world)
        self._schedule_lost_link(world.t)
        for fn in self.after_update:
            fn(world)

    def _schedule_lost_link(self, t: float) -> None:
        """Earliest lost-link timer expiry strictly after ``t`` (inf if none)."""
        to = self.c.lost_link_timeout_s
        self._ll_next = min((s + to for s in self.rt.disconnected_since.values() if s + to > t + 1e-6), default=math.inf)

    def _lists(self, world: Any) -> dict[str, Any]:
        """Sorted id lists (Blue/Red comms entities, watched C2 nodes/relays), rebuilt only when
        the entity count changes (entities are only added during a run; comms components are
        assigned at build/setup)."""
        ents = world.entities
        if len(ents) != self._n_ents:
            self._n_ents = len(ents)
            kinds, red_hq = self.rt.node_kind, set(getattr(self, "red_hq_ids", ()))
            ids = sorted(eid for eid, e in ents.items() if e.comms is not None)
            self._blue = [eid for eid in ids if ents[eid].side is Side.BLUE]
            self._red = [eid for eid in ids if ents[eid].side is Side.RED]
            self._watch = [eid for eid in ids if eid in red_hq or (ents[eid].side is Side.BLUE
                                                                   and (eid in kinds or ents[eid].comms.mesh_relay))]
            self._watch += sorted(red_hq - set(ids))
        return ents

    def _signature(self, world: Any) -> tuple:
        """Cheap per-tick fingerprint of the discrete network state: C2 nodes / relays alive,
        displacing or grounded; active jamming / cyber / SATCOM-outage zones (ids only, so a
        jammer moving does not force a refresh); SATCOM service; Red HQ alive; C2 actions
        (``topology_epoch``: EMCON, CP handover/relocation)."""
        ents = self._lists(world)
        nodes = []
        for eid in self._watch:
            e = ents.get(eid)
            if e is None:
                nodes.append(None)
            else:
                nodes.append((e.alive, "c2_displacing" in e.tags, e.status is EntityStatus.GROUNDED))
        t = world.t
        try:
            zones = tuple(sorted(z.id for z in world.effects.zones(None, t) if z.kind in TOPOLOGY_EFFECTS))
        except Exception:  # noqa: BLE001 - light test worlds
            zones = ()
        return (self._n_ents, tuple(nodes), zones, bool(world.blackboard.get("space.satcom_available", True)),
                self.rt.root_override, self.rt.topology_epoch)

    # ------------------------------------------------------------------------------
    def _root(self, world: Any, status: dict[str, dict[str, Any]]) -> str | None:
        order = list(self.rt.succession)
        if self.rt.root_override and self.rt.root_override in status:
            order.insert(0, self.rt.root_override)
        for nid in order:
            st = status.get(nid)
            if st and st["alive"] and not st["denied"] and not st["displacing"]:
                return nid
        return None

    def update(self, world: Any) -> None:  # noqa: C901 - one readable pass
        rt, c, p = self.rt, self.c, world.params
        t = world.t
        counter = int(round(t))
        thr = float(p.jam_link_loss_threshold)
        jam_e = float(p.jam_comms_effect)
        burn = float(getattr(p, "jam_burnthrough", 0.0))
        hop = float(p.comms_hop_latency_s)

        status: dict[str, dict[str, Any]] = {}
        nodes: list[Any] = []
        reach: list[Any] = []
        links_out: dict[str, LinkState] = {}
        ents = self._lists(world)
        for eid in self._blue:
            e = ents[eid]
            is_c2 = eid in rt.node_kind
            if not e.alive:
                links_out[eid] = LinkState(cause="destroyed")
                if is_c2:
                    status[eid] = {"kind": rt.node_kind[eid], "alive": False, "denied": False, "degraded": False,
                                   "delay_s": 0.0, "displacing": False}
                continue
            if e.domain in REACHBACK_DOMAINS and not is_c2:
                reach.append(e)
                continue
            cy = cyber_state(world, eid, e.pos.x, e.pos.y, Side.BLUE) if is_c2 else {"deny": False, "degrade": False, "delay_s": 0.0}
            if cy["deny"] and self._redundancy.get(eid, 1) >= 2:
                cy["deny"], cy["degrade"] = False, True  # hot-standby alternate takes over, degraded
            if is_c2:
                status[eid] = {"kind": rt.node_kind[eid], "alive": True, "denied": cy["deny"], "degraded": cy["degrade"],
                               "delay_s": cy["delay_s"], "displacing": "c2_displacing" in e.tags}
            if cy["deny"]:
                links_out[eid] = LinkState(cause="cyber_denied")
                continue
            nodes.append((e, is_c2, cy))

        root = self._root(world, status)
        if root != rt.root_id:
            if rt.n_updates > 0:
                rt.root_changes.append({"t": t, "from": rt.root_id, "to": root})
                rt.bump("root_changes")
                world.emit(EventType.NOTE, side=Side.BLUE, actor=root, target=rt.root_id,
                           text=f"Command passes from {rt.root_id} to {root}", kind="c2_succession")
            rt.root_id = root
        for nid, st in status.items():
            st["role"] = "root" if nid == root else ("cp" if st["kind"] in CP_RANK else "relay")

        # ---- per-node attributes -------------------------------------------------------
        n = len(nodes)
        ids = [e.id for e, _, _ in nodes]
        X = np.array([e.pos.x for e, _, _ in nodes], dtype=float)
        Y = np.array([e.pos.y for e, _, _ in nodes], dtype=float)
        R = np.zeros(n)
        H = np.ones(n)
        J = np.zeros(n)
        CF = np.ones(n)
        DEG = np.ones(n)
        DELAY = np.zeros(n)
        SAT = np.zeros(n, dtype=bool)
        RELAY = np.zeros(n, dtype=bool)
        EMC = np.ones(n)
        for i, (e, is_c2, cy) in enumerate(nodes):
            emcon = "emcon" in e.tags
            R[i] = e.comms.range_m * (c.emcon_range_mult if emcon else 1.0)
            EMC[i] = c.emcon_latency_mult if emcon else 1.0
            displacing = is_c2 and "c2_displacing" in e.tags
            relay = (is_c2 or e.comms.mesh_relay) and not displacing
            if relay and e.domain is Domain.AIR and weather_grounded(world, e):
                relay = False
                R[i] *= 0.5
            RELAY[i] = relay
            if relay:
                height = _elevation(world, e.pos.x, e.pos.y) + max(e.pos.z, e.platform.cruise_alt_m if e.domain is Domain.AIR else 0.0)
                H[i] = 1.0 + min(c.relay_height_bonus_max, max(0.0, height) * c.relay_height_bonus_per_m)
            J[i] = _intensity(world, EffectKind.JAMMING_COMMS, e.pos.x, e.pos.y, Side.BLUE)
            CF[i] = max(0.0, min(1.0, comms_factor(world, e)))
            DEG[i] = c.cyber_degrade_mult if cy["degrade"] else 1.0
            DELAY[i] = cy["delay_s"]
            SAT[i] = bool(e.comms.satcom)
        if root is not None and root in ids:
            RELAY[ids.index(root)] = True
        keys = np.array([self._key(i) for i in ids], dtype=np.uint64)
        sat_up_global = bool(world.blackboard.get("space.satcom_available", True))
        sat_p = np.zeros(n)
        if n:
            for i, (e, _, _) in enumerate(nodes):
                if SAT[i]:
                    out_i = _intensity(world, EffectKind.SATCOM_OUTAGE, e.pos.x, e.pos.y, Side.BLUE)
                    sat_p[i] = float(p.satcom_availability) * (1.0 - out_i)
        sat_u = counter_uniform(self.seed ^ 0x5A7, keys, counter) if n else np.zeros(0)
        SATQ = c.satcom_quality * (1.0 - c.satcom_jam_susceptibility * jam_e * J) * CF * DEG
        SAT_OK = SAT & sat_up_global & (sat_u < sat_p) & (SATQ >= thr)

        def link_matrix(ia: np.ndarray, ib: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            dx = X[ia][:, None] - X[ib][None, :]
            dy = Y[ia][:, None] - Y[ib][None, :]
            d = np.hypot(dx, dy)
            rng = np.minimum(R[ia][:, None], R[ib][None, :]) * np.maximum(H[ia][:, None], H[ib][None, :])
            rng = np.maximum(rng, 1.0)
            q = (1.0 - c.range_fade * np.minimum(d / rng, 1.0) ** 2)
            jam = np.maximum(J[ia][:, None], J[ib][None, :])
            if burn > 0.0:  # A-EW-12 link budget: short links burn through, long links fail first
                jam = jam * ((1.0 - burn) + burn * np.minimum(d / rng, 1.0) ** 2)
            q = q * (1.0 - jam_e * jam)
            q = q * np.minimum(CF[ia][:, None], CF[ib][None, :]) * DEG[ia][:, None] * DEG[ib][None, :]
            pk = pair_keys(np.broadcast_to(keys[ia][:, None], d.shape).ravel(),
                           np.broadcast_to(keys[ib][None, :], d.shape).ravel())
            u = counter_uniform(self.seed, pk, counter).reshape(d.shape)
            ok = (d <= rng) & (u < float(p.comms_base_reliability)) & (q >= thr)
            return np.where(ok, q, 0.0), d <= rng

        bb = np.flatnonzero(RELAY)
        lf = np.flatnonzero(~RELAY)
        nb = len(bb)
        hub = nb  # virtual SATCOM node index in the backbone matrix
        links: list[dict[str, Any]] = []
        dist = np.full(nb + 1, np.inf)
        qb = np.zeros(nb + 1)
        hops = np.zeros(nb + 1, dtype=int)
        via = np.full(nb + 1, -1)
        satflag = np.zeros(nb + 1, dtype=bool)
        root_b = None
        if root is not None and root in ids:
            root_b = int(np.flatnonzero(bb == ids.index(root))[0])
        if nb and root_b is not None:
            Q, _ = link_matrix(bb, bb)
            np.fill_diagonal(Q, 0.0)
            Qf = np.zeros((nb + 1, nb + 1))
            Qf[:nb, :nb] = Q
            sq = np.where(SAT_OK[bb], SATQ[bb], 0.0)
            Qf[:nb, hub] = sq
            Qf[hub, :nb] = sq
            W = np.full((nb + 1, nb + 1), np.inf)
            lat = np.full((nb + 1, nb + 1), hop)
            lat[:, hub] = c.satcom_latency_s / 2
            lat[hub, :] = c.satcom_latency_s / 2
            delay_b = np.append(DELAY[bb], 0.0)
            pos = Qf > 0
            W[pos] = (lat / np.where(pos, Qf, 1.0) + delay_b[:, None])[pos]
            G = csgraph_from_dense(W, null_value=np.inf)
            dist, pred = dijkstra(G, directed=True, indices=root_b, return_predecessors=True)
            order = np.argsort(dist, kind="stable")
            qb[root_b] = 1.0
            for v in order:
                if v == root_b or not np.isfinite(dist[v]):
                    continue
                u = pred[v]
                qb[v] = min(qb[u], Qf[u, v])
                hops[v] = hops[u] + 1
                via[v] = u
                satflag[v] = satflag[u] or u == hub or v == hub
            fin = np.isfinite(dist[:nb])
            ua, ub = np.nonzero(np.triu(Q > 0, 1) & fin[:, None] & fin[None, :])  # row-major = old loop order
            for a, b in zip(ua.tolist(), ub.tolist(), strict=True):
                links.append({"a": ids[bb[a]], "b": ids[bb[b]], "quality": round(float(Q[a, b]), 3), "kind": "radio"})
            if np.isfinite(dist[hub]):
                for a in range(nb):
                    if sq[a] > 0 and np.isfinite(dist[a]) and (via[a] == hub or via[hub] == a):
                        links.append({"a": ids[bb[a]], "b": root, "quality": round(float(sq[a]), 3), "kind": "satcom"})

        # ---- backbone results ----------------------------------------------------------
        for k, i in enumerate(bb):
            eid = ids[i]
            if np.isfinite(dist[k]):
                links_out[eid] = LinkState(True, float(qb[k]), float(dist[k]) * EMC[i], int(hops[k]),
                                           ids[bb[via[k]]] if 0 <= via[k] < nb else (None if eid == root else "SATCOM"),
                                           bool(satflag[k]))
            else:
                links_out[eid] = LinkState(cause=self._cause(root, J[i], False))
        # ---- leaves attach to the best reachable backbone node ------------------------------
        if len(lf):
            if nb and root_b is not None:
                QL, inr = link_matrix(lf, bb)
                reach_b = np.isfinite(dist[:nb])
                cost = np.where((QL > 0) & reach_b[None, :],
                                dist[:nb][None, :] + DELAY[bb][None, :] + hop / np.where(QL > 0, QL, 1.0), np.inf)
                best = np.argmin(cost, axis=1) if nb else np.zeros(len(lf), dtype=int)
                best_cost = cost[np.arange(len(lf)), best]
                any_in_range = inr.any(axis=1)
            else:
                best = np.zeros(len(lf), dtype=int)
                best_cost = np.full(len(lf), np.inf)
                any_in_range = np.zeros(len(lf), dtype=bool)
                QL = np.zeros((len(lf), max(nb, 1)))
            sat_cost = np.where(SAT_OK[lf] & np.isfinite(dist[hub]), dist[hub] + c.satcom_latency_s / 2 / np.maximum(SATQ[lf], 1e-6), np.inf)
            for k, i in enumerate(lf):
                eid = ids[i]
                if np.isfinite(best_cost[k]) and best_cost[k] <= sat_cost[k]:
                    b = best[k]
                    q = min(float(qb[b]), float(QL[k, b]))
                    links_out[eid] = LinkState(True, q, float(best_cost[k]) * EMC[i], int(hops[b]) + 1, ids[bb[b]], bool(satflag[b]))
                    links.append({"a": eid, "b": ids[bb[b]], "quality": round(float(QL[k, b]), 3), "kind": "radio"})
                elif np.isfinite(sat_cost[k]):
                    q = min(float(qb[hub]), float(SATQ[i]))
                    links_out[eid] = LinkState(True, q, float(sat_cost[k]) * EMC[i], int(hops[hub]) + 1, "SATCOM", True)
                    links.append({"a": eid, "b": root, "quality": round(float(SATQ[i]), 3), "kind": "satcom"})
                else:
                    links_out[eid] = LinkState(cause=self._cause(root, J[i], not bool(any_in_range[k])))
        for e in reach:
            links_out[e.id] = LinkState(True, 1.0, c.reachback_latency_s, 1, root, False) if root else LinkState(cause="no_command_post")

        self._write(world, links_out)
        rt.links = links
        rt._graph = None
        world.blackboard["c2.links"] = links
        live = [ls for eid, ls in links_out.items() if ls.cause != "destroyed"]
        rt.n_nodes = len(live)
        rt.n_edges = len(links)
        conn = [ls for ls in live if ls.connected]
        rt.connected_frac = len(conn) / len(live) if live else 1.0
        rt.mean_quality = float(np.mean([ls.quality for ls in conn])) if conn else 0.0
        rt.node_status = status
        rt.t_updated = t
        rt.n_updates += 1
        self._update_red(world)
        m = run_metrics(world)
        if m is not None:
            m.extra["c2.root_changes"] = rt.counters.get("root_changes", 0.0)
            m.extra["c2.comms_lost_events"] = rt.counters.get("comms_lost", 0.0)
            m.extra["c2.final_root"] = rt.root_id

    @staticmethod
    def _cause(root: str | None, jam: float, out_of_range: bool) -> str:
        if root is None:
            return "no_command_post"
        if jam >= 0.3:
            return "jamming"
        if out_of_range:
            return "out_of_range"
        return "link_outage"

    def _write(self, world: Any, links_out: dict[str, LinkState]) -> None:
        rt, t = self.rt, world.t
        for eid in sorted(links_out):
            ls = links_out[eid]
            rt.entity_link[eid] = ls
            e = world.entities[eid]
            cm = e.comms
            cm.connected = ls.connected
            cm.quality = ls.quality if ls.connected else 0.0
            cm.latency_s = ls.latency_s if ls.connected else math.inf
            if ls.connected:
                cm.last_contact_t = t
                rt.disconnected_since.pop(eid, None)
                rt.connected_since.setdefault(eid, t)
            else:
                rt.connected_since.pop(eid, None)
                rt.disconnected_since.setdefault(eid, t)
            if ls.cause == "destroyed":
                continue
            deb = self._debounced.get(eid, True)
            if ls.connected != deb:
                s = self._streak.get(eid, 0) + 1
                if s >= self.c.debounce_updates:
                    self._debounced[eid] = ls.connected
                    self._streak[eid] = 0
                    if ls.connected:
                        world.emit(EventType.COMMS_RESTORED, side=Side.BLUE, actor=eid, latency_s=ls.latency_s, via=ls.via)
                    else:
                        rt.bump("comms_lost")
                        world.emit(EventType.COMMS_LOST, side=Side.BLUE, actor=eid, cause=ls.cause)
                else:
                    self._streak[eid] = s
            else:
                self._streak[eid] = 0

    def _update_red(self, world: Any) -> None:
        rt, p, c = self.rt, world.params, self.c
        alive = [world.entities[i] for i in self.red_hq_ids if world.entities[i].alive]
        if not self.red_hq_ids:
            hq_ok, factor = True, 1.0
        elif not alive:
            hq_ok, factor = False, c.red_hq_loss_latency_mult
        else:
            hq_ok, factor = True, 1.0
            for e in alive:
                cy = cyber_state(world, e.id, e.pos.x, e.pos.y, Side.RED)
                if cy["deny"]:
                    factor = max(factor, c.red_hq_loss_latency_mult)
                elif cy["degrade"] or cy["delay_s"] > 0:
                    factor = max(factor, c.red_hq_degraded_latency_mult)
        rt.red_hq_alive = hq_ok
        rt.red_c2_factor = factor
        world.blackboard["c2.red_hq_alive"] = hq_ok
        thr, jam_e = float(p.jam_link_loss_threshold), float(p.jam_comms_effect)
        ents = self._lists(world)
        for eid in self._red:
            e = ents[eid]
            if not e.alive:
                continue
            q = 1.0 - jam_e * _intensity(world, EffectKind.JAMMING_COMMS, e.pos.x, e.pos.y, Side.RED)
            e.comms.connected = q >= thr
            e.comms.quality = q
            e.comms.latency_s = c.red_share_latency_s * factor


def red_c2_modifier(world: Any, entity: Any, spec: Any = None) -> float:
    """ModChannel.DECISION_LATENCY 'c2.red_hq': Red decisions slow down without a working HQ."""
    if entity.side is not Side.RED or getattr(world, "c2", None) is None:
        return 1.0
    return float(world.c2.red_c2_factor)
