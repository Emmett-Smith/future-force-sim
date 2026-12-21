"""Runtime C2 state published as ``world.c2`` plus the C2 model constants.

``world.c2`` is a small object other systems (and the replay/AAR) may read:

* ``root_id``            - the command post currently exercising command (succession aware)
* ``entity_link[eid]``   - per-entity link state (connected, quality, latency_s, hops, via)
* ``node_status[nid]``   - per C2-node status (alive, denied/degraded/delay by cyber, role)
* ``links``              - usable links this update, ``{a, b, quality, kind}`` (also in
                           ``world.blackboard["c2.links"]`` for the replay)
* ``connected_frac``     - fraction of Blue comms nodes connected to the root
* ``operator_load``      - HITL engagement-approval queue latency factor (>= 1)
* ``supervision_load``   - operator span-of-control latency factor (>= 1, HITL/HOTL uncrewed)
* ``red_hq_alive``       - Red battalion HQ functioning (drives Red decision latency)
* ``graph``              - NetworkX graph of the usable links (built lazily on access)
* ``stats()``            - graph statistics incl. articulation points (single points of failure)

C2 model constants (not in ModelParams because they are structural choices rather than
sensitivity knobs) are collected in :data:`C2_CONSTANTS` with assumption IDs ``A-C2-1x`` so
docs-evidence can list them in ASSUMPTIONS.md (:func:`c2_assumption_rows`). All are NOTIONAL.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import networkx as nx

# NOTIONAL: comms-graph refresh cadence (s of simulated time). Tactical network topology changes
# on minute scales (a ground unit moves ~1-2 km in 2 min, well inside 10-30 km radio ranges);
# 120 s equals lost_link_timeout_s so lost-link timing is unchanged, and discrete topology events
# (C2 node/relay loss, cyber/jamming/SATCOM-outage zone on/off, CP displacement or handover,
# EMCON orders) force an immediate refresh. Cuts the dominant aggregate-mode C2 cost in half.
COMMS_UPDATE_S: float = 120.0


@dataclass(frozen=True)
class C2Constants:
    comms_update_s: float = COMMS_UPDATE_S
    coverage_cache_s: float = 60.0  # ISR-coverage trigger cache (policy.py); kept at the old 60 s
    range_fade: float = 0.4
    relay_height_bonus_per_m: float = 1.0 / 400.0
    relay_height_bonus_max: float = 0.5
    satcom_latency_s: float = 1.0
    satcom_quality: float = 0.85
    satcom_jam_susceptibility: float = 0.5
    debounce_updates: int = 2
    lost_link_timeout_s: float = 120.0
    cyber_delay_default_s: float = 180.0
    cyber_degrade_mult: float = 0.5
    reachback_latency_s: float = 5.0
    red_share_latency_s: float = 120.0
    red_hq_loss_latency_mult: float = 2.0
    red_hq_degraded_latency_mult: float = 1.5
    hitl_capacity_main: float = 8.0
    hitl_capacity_other: float = 4.0
    pid_min_quality: float = 0.5
    order_expiry_s: float = 7200.0
    alt_cp_decision_mult: float = 1.5
    contingency_delay_mult: float = 2.0
    isr_footprint_frac: float = 0.5
    isr_grid_m: float = 1000.0
    emcon_range_mult: float = 0.5
    emcon_latency_mult: float = 2.0
    emcon_signature_mult: float = 0.6
    cp_setup_s: float = 900.0
    command_handover_s: float = 600.0
    dp_eval_interval_s: float = 30.0
    default_cp_range_m: float = 30_000.0
    dp_rearm_s: float = 1800.0


C2_CONSTANTS = C2Constants()

_ROWS: list[tuple[str, str, str, str]] = [
    ("A-C2-10", "comms_update_s", "Comms graph recomputed every 120 s of simulated time, and immediately when a C2 node "
     "or relay is lost, a jamming/cyber/SATCOM-outage zone starts or ends, a CP displaces or hands over, or EMCON is ordered; "
     "between refreshes links, quality and latency are held",
     "Network state changes on minute scales; 120 s = lost-link timeout; keeps aggregate Monte Carlo within budget"),
    ("A-C2-11", "range_fade", "Radio link quality falls with range: q = 1 - 0.4 (d/R)^2 (0.6 at maximum range)",
     "Signal margin shrinks with distance, so jamming bites hardest on long links"),
    ("A-C2-12", "relay_height_bonus_per_m", "Relay range x (1 + min(0.5, antenna height above sea level / 400 m))",
     "Relays on high ground or aloft see further (radio horizon)"),
    ("A-C2-13", "satcom_latency_s", "One-way latency added by a SATCOM hop incl. terminal processing (1 s)",
     "Order of magnitude for GEO/LEO paths with processing; conservative"),
    ("A-C2-14", "satcom_quality", "SATCOM link quality 0.85, half as susceptible to ground jamming as line-of-sight radio",
     "Directional satellite terminals resist ground jammers better than omni radios"),
    ("A-C2-15", "debounce_updates", "CommsLost/CommsRestored events require 2 consecutive comms updates in the new state",
     "Avoids flapping event spam from momentary dropouts"),
    ("A-C2-16", "lost_link_timeout_s", "Uncrewed systems execute their lost-link behaviour after 120 s without a link",
     "Typical lost-link timers on uncrewed systems are tens of seconds to minutes"),
    ("A-C2-17", "cyber_delay_default_s", "Cyber 'delay' adds 180 s at the node; 'degrade' halves link quality; 'deny' removes the node",
     "Notional cyber effect magnitudes (brief)"),
    ("A-C2-18", "reachback_latency_s", "Space/cyber services reach the main CP over strategic reach-back with 5 s latency",
     "Services in sanctuary are not on the tactical radio net"),
    ("A-C2-19", "red_share_latency_s", "Red shares tracks with a fixed 120 s latency (x2 if the Red HQ is lost)",
     "Simplified Red C2; Red network modelled only as a latency"),
    ("A-C2-20", "red_hq_loss_latency_mult", "Red decision latency x2 after loss of the battalion HQ (x1.5 if cyber-degraded)",
     "Loss of the HQ disrupts coordination (brief)"),
    ("A-C2-21", "hitl_capacity_main", "Concurrent HITL engagement approvals per CP: 8 at a main CP, 4 at other CPs",
     "Operator span of control is limited; latency grows linearly when demand exceeds capacity"),
    ("A-C2-22", "pid_min_quality", "Shared track quality >= 0.5 needed for positive identification",
     "PID requires a reasonably confident classification (brief)"),
    ("A-C2-23", "order_expiry_s", "Undelivered orders expire after 2 h",
     "Stale orders are superseded by events"),
    ("A-C2-24", "alt_cp_decision_mult", "Decision time x1.5 when a successor (non-primary) CP has command",
     "Reduced staff and picture rebuild after succession"),
    ("A-C2-25", "contingency_delay_mult", "If the decision authority is cut off, subordinates execute the default branch after 2x the decision time",
     "Mission command: act on intent when the commander is unreachable"),
    ("A-C2-26", "isr_footprint_frac", "ISR coverage counts the area within 50% of each sensor's nominal range",
     "Detection probability drops toward max range; half-range is a 'reliable' footprint"),
    ("A-C2-27", "emcon_range_mult", "EMCON: comms range x0.5, latency x2, signature x0.6",
     "Low-power burst transmission trades connectivity for survivability"),
    ("A-C2-28", "cp_setup_s", "A displaced CP needs 15 min to re-establish; command handover to another CP takes 10 min",
     "Tear-down/set-up and handover drills"),
    ("A-C2-29", "dp_eval_interval_s", "Decision-point triggers evaluated every 30 s (or every tick if longer)",
     "Trigger detection granularity well below staff decision times"),
    ("A-C2-30", "default_cp_range_m", "C2 node without a catalog platform: 30 km comms range, SATCOM-capable",
     "Typical CP with elevated antennas and SATCOM"),
]


def c2_assumption_rows() -> list[dict[str, Any]]:
    """Rows for ASSUMPTIONS.md (all notional)."""
    out = []
    for aid, attr, desc, rationale in _ROWS:
        out.append({
            "assumption": aid,
            "param": f"sim.c2.{attr}",
            "default": getattr(C2_CONSTANTS, attr),
            "description": desc,
            "rationale": rationale,
            "notional": True,
            "source": None,
            "group": "c2",
        })
    return out


@dataclass(slots=True)
class LinkState:
    connected: bool = False
    quality: float = 0.0
    latency_s: float = math.inf
    hops: int = 0
    via: str | None = None  # next node toward the root (None for the root itself)
    satcom: bool = False  # path uses a SATCOM hop
    cause: str = ""  # reason if disconnected


@dataclass
class C2Runtime:
    """State of the Blue (and simplified Red) C2 system; installed as ``world.c2``."""

    t_updated: float = -math.inf
    n_updates: int = 0
    root_id: str | None = None
    primary_root: str | None = None
    root_override: str | None = None
    succession: list[str] = field(default_factory=list)
    node_kind: dict[str, str] = field(default_factory=dict)
    node_status: dict[str, dict[str, Any]] = field(default_factory=dict)
    links: list[dict[str, Any]] = field(default_factory=list)
    entity_link: dict[str, LinkState] = field(default_factory=dict)
    connected_frac: float = 1.0
    mean_quality: float = 1.0
    n_nodes: int = 0
    n_edges: int = 0
    operator_load: float = 1.0
    operator_demand: float = 0.0
    operator_capacity: float = 0.0
    supervision_load: float = 1.0  # operator span-of-control latency factor (>= 1), A-C2-31..33
    supervision_demand: float = 0.0  # HITL-equivalent supervised uncrewed systems
    supervision_capacity: float = 0.0  # operators x uxs_per_operator
    supervision_load_max: float = 0.0
    red_hq_alive: bool = True
    red_c2_factor: float = 1.0
    root_changes: list[dict[str, Any]] = field(default_factory=list)
    connected_since: dict[str, float] = field(default_factory=dict)
    disconnected_since: dict[str, float] = field(default_factory=dict)
    lost_link: dict[str, str] = field(default_factory=dict)  # entity id -> behaviour being executed
    pending_effects: dict[str, dict[str, Any]] = field(default_factory=dict)  # order/message id -> DP record
    counters: dict[str, float] = field(default_factory=dict)
    roe_ctx: Any = None
    topology_epoch: int = 0  # bumped by C2 actions that change the network (forces a comms refresh)
    _graph: nx.Graph | None = None

    def invalidate_comms(self) -> None:
        """Ask the comms system to rebuild the graph on its next step (EMCON, CP move/handover)."""
        self.topology_epoch += 1

    # ---- queries ---------------------------------------------------------------------
    def link(self, eid: str) -> LinkState | None:
        return self.entity_link.get(eid)

    def is_connected(self, eid: str) -> bool:
        ls = self.entity_link.get(eid)
        return bool(ls and ls.connected)

    def node_available(self, nid: str) -> bool:
        st = self.node_status.get(nid)
        return bool(st and st.get("alive") and not st.get("denied") and not st.get("displacing"))

    @property
    def graph(self) -> nx.Graph:
        if self._graph is None:
            g = nx.Graph()
            g.add_nodes_from(sorted(self.entity_link))
            for lk in self.links:
                g.add_edge(lk["a"], lk["b"], quality=lk["quality"], kind=lk.get("kind", "radio"))
            self._graph = g
        return self._graph

    def stats(self) -> dict[str, Any]:
        g = self.graph
        comps = list(nx.connected_components(g)) if g.number_of_nodes() else []
        root_comp = next((c for c in comps if self.root_id in c), set())
        sub = g.subgraph(root_comp) if root_comp else g.subgraph([])
        arts = sorted(nx.articulation_points(sub)) if sub.number_of_nodes() > 2 else []
        return {
            "t": self.t_updated,
            "root": self.root_id,
            "nodes": g.number_of_nodes(),
            "edges": g.number_of_edges(),
            "components": len(comps),
            "root_component_size": len(root_comp),
            "connected_frac": self.connected_frac,
            "mean_quality": self.mean_quality,
            "single_points_of_failure": arts,
            "operator_load": self.operator_load,
            "supervision_load": self.supervision_load,
            "red_hq_alive": self.red_hq_alive,
        }

    def bump(self, key: str, by: float = 1.0) -> None:
        self.counters[key] = self.counters.get(key, 0.0) + by
