"""Shared runtime contracts for the Future Force Simulator.

ORCHESTRATOR-OWNED. Agents implement *against* these interfaces. Any change here must be
listed under "CONTRACT CHANGES" in the agent's report and reviewed by the Orchestrator before
it is committed. Prefer additive changes (new optional fields, new enum members).

Design summary (see docs/PLAN.md and docs/MODEL_REFERENCE.md):

* One engine, two resolutions. An :class:`Entity` carries a ``count`` of identical platforms.
  - AGGREGATE fidelity: a Blue design element or Red OOB unit is ONE entity with count=N
    (e.g. a mech company = 1 entity, count=10 IFVs). Detection is area/probabilistic without
    line-of-sight; attrition is stochastic Lanchester (aimed fire ~ square law, area fire ~ linear law).
  - ENTITY fidelity: the same elements are expanded to count=1 entities; detection uses LOS on the
    terrain raster; attrition is per-shot Bernoulli with the same Pk tables.
* Systems run in a fixed :class:`Phase` order each tick. Domains contribute systems through
  ``provide_systems(world) -> list[System]`` in their package ``__init__``.
* Cross-domain effects are decoupled through two mechanisms:
  - :class:`EffectZone` objects in ``world.effects`` (jamming, GNSS denial, space ISR passes,
    SATCOM outage, cyber effects on C2, obstacles, sea mines, smoke).
  - Named multiplicative modifiers registered per :class:`ModChannel` in ``world.modifiers``.
    Every modifier has a name so that its contribution is explainable in the model reference.
* Every state change of interest is an :class:`Event` on ``world.bus``. Scoring, AAR and replay
  read the event log + :class:`RunMetrics`. The event log is canonical JSON lines, so the same
  seed must give a byte-identical log (determinism test).

Units: SI everywhere (metres, seconds, m/s, USD). Positions are local tactical grid metres,
x = east, y = north, origin = SW corner of the scenario extent (see ScenarioSpec.georef).
Time ``t`` = seconds since scenario start.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from enum import Enum, IntEnum
from typing import Any, Protocol, runtime_checkable

CONTRACTS_VERSION = "1.0.0"


# --------------------------------------------------------------------------------------
# Enumerations
# --------------------------------------------------------------------------------------


class Side(str, Enum):
    BLUE = "blue"
    RED = "red"
    NEUTRAL = "neutral"

    @property
    def enemy(self) -> Side:
        if self is Side.BLUE:
            return Side.RED
        if self is Side.RED:
            return Side.BLUE
        return Side.NEUTRAL


class Fidelity(str, Enum):
    AGGREGATE = "aggregate"
    ENTITY = "entity"


class Domain(str, Enum):
    LAND = "land"
    AIR = "air"
    SEA = "sea"  # surface
    SUBSURFACE = "subsurface"
    SPACE = "space"
    CYBER = "cyber"  # includes EM-spectrum-only services


class Category(str, Enum):
    """Functional category of a platform (drives default behaviour and scoring rollups)."""

    MANEUVER = "maneuver"  # armour / mechanised / infantry close combat
    RECON = "recon"
    ISR = "isr"
    FIRES = "fires"  # indirect fire (tube / rocket)
    STRIKE = "strike"  # loitering munitions, armed UAS, attack aviation
    AIR_DEFENSE = "air_defense"
    C_UAS = "c_uas"
    EW = "ew"
    CYBER = "cyber"
    C2 = "c2"
    LOGISTICS = "logistics"
    ENGINEER = "engineer"
    MARITIME = "maritime"
    SPACE = "space"


class TargetClass(str, Enum):
    """Vulnerability class used as the column key in Pk tables."""

    PERSONNEL = "personnel"  # dismounted teams
    SOFT_VEHICLE = "soft_vehicle"
    LIGHT_ARMOR = "light_armor"  # IFV / APC / recon vehicles
    HEAVY_ARMOR = "heavy_armor"  # MBT
    STRUCTURE = "structure"  # fortified positions, C2 nodes, infrastructure
    AIR_SMALL = "air_small"  # Group 1-2 UAS, small loitering munitions
    AIR_MEDIUM = "air_medium"  # Group 3-5 UAS, large loitering munitions, cruise-missile-like
    AIR_ROTARY = "air_rotary"
    AIR_FIXED = "air_fixed"
    SURFACE_VESSEL = "surface_vessel"  # boats, USVs
    SUBSURFACE = "subsurface"  # UUVs
    NONE = "none"  # not targetable (space services, cyber teams in sanctuary)


class MobilityClass(str, Enum):
    STATIC = "static"
    FOOT = "foot"
    WHEELED = "wheeled"
    TRACKED = "tracked"
    ROTARY = "rotary"
    FIXED_WING = "fixed_wing"
    UAS = "uas"  # small/medium uncrewed aircraft (ignores ground terrain)
    SURFACE_VESSEL = "surface_vessel"
    SUBSURFACE = "subsurface"


class SensorKind(str, Enum):
    VISUAL = "visual"  # human eye / daylight optics (night-limited)
    EO_IR = "eo_ir"  # electro-optical + thermal
    GMTI_RADAR = "gmti_radar"  # ground moving target indicator radar
    AIR_RADAR = "air_radar"  # air surveillance / fire-control radar
    SURFACE_RADAR = "surface_radar"  # maritime surface search
    ACOUSTIC = "acoustic"  # ground acoustic / unattended ground sensor
    ESM = "esm"  # passive RF emitter detection (SIGINT)
    SONAR = "sonar"
    SPACE_EO = "space_eo"
    SPACE_SAR = "space_sar"


class WeaponKind(str, Enum):
    """Abstract effector families. Effects are Pk-table driven; no munition physics."""

    DIRECT_FIRE = "direct_fire"  # guns, cannons, MGs - aimed fire
    ATGM = "atgm"  # anti-tank guided missile - aimed fire
    INDIRECT = "indirect"  # mortar / artillery / rockets - area fire
    LOITERING = "loitering"  # one-way attack loitering munition (consumable)
    SAM = "sam"  # surface-to-air missile
    AD_GUN = "ad_gun"  # air-defence gun
    C_UAS_KINETIC = "c_uas_kinetic"  # interceptor / gun vs small UAS
    C_UAS_EW = "c_uas_ew"  # RF defeat (soft kill) vs small UAS
    ANTI_SHIP = "anti_ship"  # anti-ship missile (abstract)
    NAVAL_GUN = "naval_gun"
    AIR_TO_GROUND = "air_to_ground"  # attack aviation / armed UAS munitions


class AutonomyLevel(str, Enum):
    """Human-machine command relationship for an uncrewed (or crewed) system.

    HUMAN_DIRECTED   - crewed, or teleoperated: a human performs/approves every action.
    HUMAN_IN_THE_LOOP  - system navigates/searches itself; a human must authorise EACH engagement.
    HUMAN_ON_THE_LOOP  - system may engage within ROE; a human supervises and can veto.
    AUTONOMOUS       - pre-delegated authority within geographic/time/target constraints;
                       keeps working (including engagement within ROE) without a link.
    """

    HUMAN_DIRECTED = "human_directed"
    HUMAN_IN_THE_LOOP = "human_in_the_loop"
    HUMAN_ON_THE_LOOP = "human_on_the_loop"
    AUTONOMOUS = "autonomous_within_constraints"

    @property
    def ordinal(self) -> int:
        return {
            AutonomyLevel.HUMAN_DIRECTED: 0,
            AutonomyLevel.HUMAN_IN_THE_LOOP: 1,
            AutonomyLevel.HUMAN_ON_THE_LOOP: 2,
            AutonomyLevel.AUTONOMOUS: 3,
        }[self]


class LostLinkBehavior(str, Enum):
    CONTINUE_LAST_ORDER = "continue_last_order"  # keep executing, no new engagements needing a human
    RETURN_TO_BASE = "return_to_base"
    HOLD = "hold"  # stop in place, sensors on, weapons tight
    AUTONOMOUS_ENGAGE = "autonomous_engage_within_roe"  # only legal for AUTONOMOUS level


class CommandRelationship(str, Enum):
    OPCON = "OPCON"
    TACON = "TACON"
    ADCON = "ADCON"
    DIRECT_SUPPORT = "DS"
    GENERAL_SUPPORT = "GS"
    SUPPORT = "SUPPORT"
    ORGANIC = "ORGANIC"


class EntityStatus(str, Enum):
    ACTIVE = "active"
    MOVING = "moving"
    DEFENDING = "defending"  # in prepared position
    ENGAGING = "engaging"
    HALTED = "halted"
    RESERVE = "reserve"  # uncommitted reserve
    CULMINATED = "culminated"  # combat-ineffective, no longer advancing
    WITHDRAWING = "withdrawing"
    RTB = "rtb"  # returning to base / recharging
    GROUNDED = "grounded"  # air asset unable to fly (weather, maintenance, battery)
    LOST_LINK = "lost_link"
    OUT_OF_SUPPLY = "out_of_supply"
    DESTROYED = "destroyed"


class MissionKind(str, Enum):
    DEFEND = "defend"  # hold a battle position
    SCREEN = "screen"  # observe a sector / area (ISR orbit or OP)
    STRIKE = "strike"  # engage detected targets in an area (fires, LM, armed UAS)
    RESERVE = "reserve"  # wait for commitment by a decision point
    COUNTERATTACK = "counterattack"
    PATROL = "patrol"  # maritime / ground patrol box
    AIR_DEFENSE = "air_defense"  # protect an asset / area against air threats
    EW_SUPPORT = "ew_support"  # jam / sense in an area
    C2 = "c2"  # command post / relay
    SUSTAIN = "sustain"  # logistics
    OBSTACLE = "obstacle"  # emplace obstacle / mine belt
    ATTACK = "attack"  # (mainly Red) advance on objective along route
    MOVE = "move"
    WITHDRAW = "withdraw"


class Phase(IntEnum):
    """System execution order within a tick (lower runs first)."""

    ENVIRONMENT = 10  # weather/daylight timeline, space passes, effect-zone lifecycle
    C2 = 20  # comms graph, order delivery, decision points, authority
    SENSING = 30  # detection rolls, track updates
    FUSION = 35  # track sharing with C2 latency
    DECISION = 40  # unit behaviour (Red COA execution, Blue missions), target selection
    MOVEMENT = 50
    ENGAGEMENT = 60
    DAMAGE = 70  # apply queued damage, suppression decay, destruction
    LOGISTICS = 80  # fuel / ammo / battery / resupply / maintenance failures
    OBJECTIVES = 90  # objective control, phase lines, culmination, metrics sampling
    CLEANUP = 100


class ModChannel(str, Enum):
    """Multiplicative modifier channels. Each registered fn returns a factor (1.0 = no effect).

    Scope = which entity the fn is evaluated for; results are cached per entity per tick by the
    engine, so modifier functions MUST be pure functions of (world state at tick start, entity).
    """

    DETECT_SENSOR = "detect_sensor"  # scope: observing entity (+ sensor spec)
    DETECT_TARGET = "detect_target"  # scope: observed entity (signature, concealment, posture)
    PK_SHOOTER = "pk_shooter"  # scope: shooting entity (+ weapon spec)
    PK_TARGET = "pk_target"  # scope: target entity (prepared positions, urban cover)
    SPEED = "speed"  # scope: moving entity
    COMMS = "comms"  # scope: entity; link-quality factor 0..1
    DECISION_LATENCY = "decision_latency"  # scope: entity; multiplies decision latency
    RELIABILITY = "reliability"  # scope: entity; multiplies failure-free probability per hour


class EffectKind(str, Enum):
    JAMMING_COMMS = "jamming_comms"  # degrades radio links / UAS control links
    JAMMING_GNSS = "jamming_gnss"  # GNSS denial: degrades GPS-dependent nav & guided effects
    PNT_DEGRADED = "pnt_degraded"  # space-segment PNT accuracy degradation (wide area)
    SATCOM_OUTAGE = "satcom_outage"  # SATCOM availability reduced
    SPACE_ISR_PASS = "space_isr_pass"  # satellite ISR access window over an area
    CYBER_C2 = "cyber_c2"  # cyber effect on a C2 node: data["mode"] in delay|degrade|deny
    OBSTACLE = "obstacle"  # land obstacle / minefield (delay + attrition)
    SEA_MINES = "sea_mines"  # maritime mine danger area
    SMOKE = "smoke"  # obscurant: reduces EO/visual detection
    DECOY = "decoy"  # false targets: dilutes enemy targeting


# --------------------------------------------------------------------------------------
# Static specs (runtime mirrors of YAML catalog entries; built by the loader in schemas.py)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SensorSpec:
    kind: SensorKind
    range_m: float  # nominal max detection range vs. a medium-signature target in clear conditions
    pd: float  # per-look detection probability at short range vs. medium signature (0..1)
    scan_interval_s: float = 30.0  # how often the sensor "looks"
    min_alt_target_m: float | None = None  # for air radars: ignore targets below this altitude
    detects: tuple[str, ...] = ()  # optional whitelist of domains detectable ("land","air","sea"...)


@dataclass(frozen=True, slots=True)
class WeaponSpec:
    id: str
    kind: WeaponKind
    range_m: float
    min_range_m: float = 0.0
    shots_per_hour: float = 60.0  # sustained engagement rate per platform
    ammo: float = 0.0  # rounds carried per platform (0 = unlimited for abstraction)
    pk: dict[str, float] = field(default_factory=dict)  # TargetClass.value -> single-shot Pk
    lethal_radius_m: float = 0.0  # INDIRECT only: abstract effects radius for area-fire attrition
    cost_per_shot_usd: float = 0.0
    requires_gnss: bool = False  # effectiveness degraded in JAMMING_GNSS / PNT_DEGRADED
    requires_link: bool = False  # needs a datalink to the operator (degraded by JAMMING_COMMS)


@dataclass(frozen=True, slots=True)
class PlatformRuntime:
    """Immutable per-platform data that systems may need (subset of schemas.PlatformSpec)."""

    id: str
    name: str
    domain: Domain
    category: Category
    target_class: TargetClass
    mobility_class: MobilityClass
    crewed: bool
    crew: int
    dismounts: int
    speed_road_mps: float
    speed_xc_mps: float
    cruise_alt_m: float
    endurance_h: float | None  # None = not endurance limited at sim timescale
    turnaround_h: float  # time to refuel/recharge/rearm between sorties
    signature: float  # detectability multiplier (1.0 = medium ground vehicle)
    combat_value: float  # relative combat power per platform (for objective control & breakpoints)
    unit_cost_usd: float
    sensors: tuple[SensorSpec, ...]
    weapons: tuple[WeaponSpec, ...]
    comms_range_m: float
    satcom: bool
    mesh_relay: bool  # can relay other nodes' traffic
    gnss_dependent: bool  # navigation degraded by GNSS denial
    autonomy_levels: tuple[AutonomyLevel, ...]
    reliability_mtbf_h: float | None  # mean time between mission-aborting failures
    weather_limits: dict[str, float] = field(default_factory=dict)  # e.g. {"wind_mps": 12, "ceiling_m": 150}
    tags: tuple[str, ...] = ()


# --------------------------------------------------------------------------------------
# Components (mutable per-entity state)
# --------------------------------------------------------------------------------------


@dataclass(slots=True)
class Position:
    x: float
    y: float
    z: float = 0.0  # altitude AGL (air) / negative depth (subsurface)
    heading: float = 0.0  # radians, 0 = east, CCW positive


@dataclass(slots=True)
class Mobility:
    mclass: MobilityClass
    speed_road_mps: float
    speed_xc_mps: float
    path: list[tuple[float, float]] = field(default_factory=list)  # waypoints (m)
    path_idx: int = 0
    dest: tuple[float, float] | None = None
    moving: bool = False
    distance_m: float = 0.0  # odometer (fuel use)


@dataclass(slots=True)
class SensorState:
    spec: SensorSpec
    active: bool = True
    next_scan_t: float = 0.0


@dataclass(slots=True)
class WeaponState:
    spec: WeaponSpec
    ammo: float  # remaining rounds per platform (math.inf if unlimited)
    next_ready_t: float = 0.0
    expended: float = 0.0  # total rounds fired by this entity (all platforms)


@dataclass(slots=True)
class Health:
    count: int  # platforms currently alive in this entity (>= 0, monotonic non-increasing)
    initial: int
    suppression: float = 0.0  # 0..1 temporary degradation from incoming fire
    personnel: int = 0  # crew + dismounts alive
    personnel_initial: int = 0

    @property
    def alive(self) -> bool:
        return self.count > 0

    @property
    def strength(self) -> float:
        return self.count / self.initial if self.initial else 0.0


@dataclass(slots=True)
class Logistics:
    fuel: float = 1.0  # fraction 0..1 (or battery state of charge for electric systems)
    fuel_use_per_km: float = 0.0  # fraction of tank per km moved
    fuel_use_per_h: float = 0.0  # fraction per hour (idle / loiter)
    sortie_t0: float | None = None  # air: start time of current sortie
    supply_node: str | None = None  # id of resupply point (Camp, Port, FARP)


@dataclass(slots=True)
class Comms:
    node_id: str
    range_m: float
    satcom: bool = False
    mesh_relay: bool = False
    connected: bool = True  # has a path to its C2 node this tick
    quality: float = 1.0  # 0..1 link quality to C2
    latency_s: float = 0.0  # current path latency to C2
    last_contact_t: float = 0.0


@dataclass(slots=True)
class Autonomy:
    level: AutonomyLevel
    lost_link: LostLinkBehavior
    can_engage: bool = True  # current engagement authority (ROE + autonomy + link)


@dataclass(slots=True)
class Mission:
    kind: MissionKind
    target_xy: tuple[float, float] | None = None
    area_id: str | None = None  # sector / named position / route id
    route_id: str | None = None
    radius_m: float = 0.0
    params: dict[str, Any] = field(default_factory=dict)
    issued_t: float = 0.0


@dataclass(slots=True)
class Entity:
    """ECS-lite entity: identity + optional components. Systems keep private scratch state in
    ``state[<system name>]`` (never in another system's namespace)."""

    id: str
    name: str
    side: Side
    platform: PlatformRuntime
    unit_id: str  # parent design element / OOB unit id (aggregation key for AAR & scoring)
    pos: Position
    health: Health
    mobility: Mobility | None = None
    sensors: list[SensorState] = field(default_factory=list)
    weapons: list[WeaponState] = field(default_factory=list)
    logistics: Logistics | None = None
    comms: Comms | None = None
    autonomy: Autonomy | None = None
    mission: Mission | None = None
    status: EntityStatus = EntityStatus.ACTIVE
    parent: str | None = None  # commanding unit / C2 node id
    relationship: CommandRelationship = CommandRelationship.ORGANIC
    posture_prepared: float = 0.0  # 0..1 how dug-in (grows while DEFENDING in place)
    tags: set[str] = field(default_factory=set)
    state: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def alive(self) -> bool:
        return self.health.count > 0 and self.status is not EntityStatus.DESTROYED

    @property
    def domain(self) -> Domain:
        return self.platform.domain

    @property
    def category(self) -> Category:
        return self.platform.category

    @property
    def crewed(self) -> bool:
        return self.platform.crewed

    @property
    def combat_power(self) -> float:
        return self.health.count * self.platform.combat_value * (1.0 - 0.5 * self.health.suppression)

    def scratch(self, system_name: str) -> dict[str, Any]:
        return self.state.setdefault(system_name, {})


# --------------------------------------------------------------------------------------
# Effects, tracks, orders
# --------------------------------------------------------------------------------------


@dataclass(slots=True)
class EffectZone:
    id: str
    kind: EffectKind
    owner: Side  # side that created the effect
    affects: Side  # side whose systems are degraded (or, for SPACE_ISR_PASS, side that benefits)
    intensity: float  # 0..1
    t_start: float = 0.0
    t_end: float = float("inf")
    center: tuple[float, float] | None = None  # None => theatre-wide
    radius_m: float = 0.0
    source_entity: str | None = None  # emitter; zone should be removed if it dies
    data: dict[str, Any] = field(default_factory=dict)

    def active(self, t: float) -> bool:
        return self.t_start <= t < self.t_end

    def covers(self, x: float, y: float) -> bool:
        if self.center is None:
            return True
        dx, dy = x - self.center[0], y - self.center[1]
        return dx * dx + dy * dy <= self.radius_m * self.radius_m


@dataclass(slots=True)
class Track:
    """What one side believes about an enemy entity."""

    target_id: str
    observer_side: Side
    x: float
    y: float
    t_first: float
    t_last: float
    quality: float  # 0..1 (location/classification confidence)
    sensor_entity: str  # who last detected it
    t_shared: float | None = None  # time the track became available on the C2 network (None = local only)
    engaged_by: set[str] = field(default_factory=set)  # shooters that have engaged it (latency metric)
    t_first_engaged: float | None = None


@dataclass(slots=True)
class Order:
    id: str
    issuer: str  # entity id / C2 node id / "policy"
    recipient: str  # entity id or unit_id (all entities of that unit)
    mission: Mission
    t_issued: float
    t_deliver: float | None = None  # filled by C2 when delivered (None = in transit / lost)
    reason: str = ""  # e.g. decision point id


# --------------------------------------------------------------------------------------
# Events
# --------------------------------------------------------------------------------------


class EventType(str, Enum):
    SCENARIO_START = "ScenarioStart"
    SCENARIO_END = "ScenarioEnd"
    DETECTED = "Detected"  # first detection (or re-detection after loss) of a target by a side
    TRACK_LOST = "TrackLost"
    TRACK_SHARED = "TrackShared"  # track reached the side's C2 network
    ENGAGED = "Engaged"
    DAMAGED = "Damaged"  # entity lost platforms (count decreased) but is still alive
    DESTROYED = "Destroyed"  # entity count reached 0
    SUPPRESSED = "Suppressed"
    ORDER_ISSUED = "OrderIssued"
    ORDER_RECEIVED = "OrderReceived"
    COMMS_LOST = "CommsLost"
    COMMS_RESTORED = "CommsRestored"
    OBJECTIVE_STATUS = "ObjectiveStatus"  # objective control changed
    PHASE_LINE_CROSSED = "PhaseLineCrossed"
    DECISION_POINT = "DecisionPoint"  # a decision point triggered and an option was chosen
    UNIT_CULMINATED = "UnitCulminated"
    ARRIVED = "Arrived"  # entity reached its destination / battle position
    LAUNCHED = "Launched"  # sortie start / loitering munition launch
    RECOVERED = "Recovered"  # sortie end (RTB complete)
    RESUPPLIED = "Resupplied"
    SUPPLY_EXHAUSTED = "SupplyExhausted"
    PLATFORM_FAILURE = "PlatformFailure"  # reliability failure (not combat)
    EFFECT_STARTED = "EffectStarted"  # EW / cyber / space / obstacle effect zone began
    EFFECT_ENDED = "EffectEnded"
    WEATHER = "Weather"  # weather/daylight state change
    NOTE = "Note"  # free-form annotation for AAR


#: Required ``data`` keys per event type (validated in tests; extra keys allowed).
EVENT_SCHEMA: dict[EventType, tuple[str, ...]] = {
    EventType.SCENARIO_START: ("scenario", "design", "coa", "variant", "seed", "fidelity"),
    EventType.SCENARIO_END: ("reason",),
    EventType.DETECTED: ("sensor", "x", "y", "quality"),
    EventType.TRACK_LOST: (),
    EventType.TRACK_SHARED: ("latency_s",),
    EventType.ENGAGED: ("weapon", "kind", "range_m", "shots", "pk"),
    EventType.DAMAGED: ("killed", "remaining", "personnel_lost", "cause"),
    EventType.DESTROYED: ("killed", "personnel_lost", "cause"),
    EventType.SUPPRESSED: ("level",),
    EventType.ORDER_ISSUED: ("mission", "order_id"),
    EventType.ORDER_RECEIVED: ("mission", "order_id", "latency_s"),
    EventType.COMMS_LOST: ("cause",),
    EventType.COMMS_RESTORED: (),
    EventType.OBJECTIVE_STATUS: ("objective", "controller"),
    EventType.PHASE_LINE_CROSSED: ("phase_line",),
    EventType.DECISION_POINT: ("decision_point", "option", "authority"),
    EventType.UNIT_CULMINATED: ("strength",),
    EventType.ARRIVED: ("x", "y"),
    EventType.LAUNCHED: (),
    EventType.RECOVERED: (),
    EventType.RESUPPLIED: ("what",),
    EventType.SUPPLY_EXHAUSTED: ("what",),
    EventType.PLATFORM_FAILURE: ("lost",),
    EventType.EFFECT_STARTED: ("effect", "kind"),
    EventType.EFFECT_ENDED: ("effect", "kind"),
    EventType.WEATHER: ("state",),
    EventType.NOTE: ("text",),
}


def _canon(v: Any) -> Any:
    """Canonicalise values for byte-stable JSON (round floats, sort sets, enums -> value)."""
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            return str(v)
        return round(v, 3)
    if isinstance(v, Enum):
        return v.value
    if isinstance(v, dict):
        return {str(k): _canon(x) for k, x in sorted(v.items(), key=lambda kv: str(kv[0]))}
    if isinstance(v, (list, tuple)):
        return [_canon(x) for x in v]
    if isinstance(v, (set, frozenset)):
        return sorted(_canon(x) for x in v)
    if hasattr(v, "item"):  # numpy scalar
        return _canon(v.item())
    return v


@dataclass(frozen=True, slots=True)
class Event:
    t: float
    type: EventType
    side: Side | None = None
    actor: str | None = None
    target: str | None = None
    data: dict[str, Any] = field(default_factory=dict)
    seq: int = 0  # assigned by the bus (monotonic)

    def to_record(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "t": round(float(self.t), 3),
            "type": self.type.value,
            "side": self.side.value if self.side else None,
            "actor": self.actor,
            "target": self.target,
            "data": _canon(self.data),
        }

    def to_json(self) -> str:
        return json.dumps(self.to_record(), sort_keys=True, separators=(",", ":"))


def event_log_hash(events: Iterable[Event]) -> str:
    h = hashlib.sha256()
    for e in events:
        h.update(e.to_json().encode())
        h.update(b"\n")
    return h.hexdigest()


class EventBusLike(Protocol):
    def emit(
        self,
        type: EventType,
        *,
        side: Side | None = None,
        actor: str | None = None,
        target: str | None = None,
        **data: Any,
    ) -> Event: ...

    def subscribe(self, type: EventType | None, fn: Callable[[Event], None]) -> None: ...

    @property
    def events(self) -> list[Event]: ...


# --------------------------------------------------------------------------------------
# Modifier + effect registries (implemented in sim/core; protocol here)
# --------------------------------------------------------------------------------------

ModifierFn = Callable[["WorldView", Entity, Any], float]
"""fn(world, entity, spec_or_None) -> multiplicative factor. ``spec`` is the SensorSpec for
DETECT_SENSOR, the WeaponSpec for PK_SHOOTER, otherwise None."""


class ModifierRegistryLike(Protocol):
    def register(self, channel: ModChannel, name: str, fn: ModifierFn) -> None: ...

    def factor(self, channel: ModChannel, entity: Entity, spec: Any = None) -> float: ...

    def breakdown(self, channel: ModChannel, entity: Entity, spec: Any = None) -> dict[str, float]: ...


class EffectRegistryLike(Protocol):
    def add(self, zone: EffectZone) -> None: ...

    def remove(self, zone_id: str) -> None: ...

    def zones(self, kind: EffectKind | None = None, t: float | None = None) -> list[EffectZone]: ...

    def intensity(self, kind: EffectKind, x: float, y: float, affected: Side, t: float) -> float:
        """Combined intensity in [0,1] of all active zones of ``kind`` covering (x,y) that affect
        ``affected``. Combination rule: 1 - prod(1 - i_k)."""
        ...


# --------------------------------------------------------------------------------------
# World view (what systems may rely on). Concrete class: sim/core/world.py
# --------------------------------------------------------------------------------------


class WorldView(Protocol):
    t: float
    dt: float
    fidelity: Fidelity
    entities: dict[str, Entity]
    tracks: dict[Side, dict[str, Track]]
    orders: list[Order]
    params: Any  # schemas.ModelParams (ensemble variant + overrides applied)
    scenario: Any  # sim.core.scenario.ScenarioRuntime (spec + terrain + weather timeline)
    design: Any  # schemas.ForceDesign
    coa: Any  # schemas.RedCOA
    rng: Any  # sim.core.rng.RngTree
    bus: EventBusLike
    effects: EffectRegistryLike
    modifiers: ModifierRegistryLike
    metrics: Any  # sim.core.metrics.MetricsCollector
    c2: Any  # sim.c2 runtime state (comms graph etc.), None until c2 package installs it
    blackboard: dict[str, Any]  # cross-system shared scratch, keys namespaced "<package>.<key>"
    terrain: Any  # sim.core.terrain.TerrainGrid: landcover_at(x,y)->str, elevation_at(x,y), is_water(x,y)
    pathing: Any  # sim.core.pathing.Pathfinder: route(start_xy, goal_xy, mclass) -> list[xy]
    spatial: Any  # sim.core.spatial index: near(x, y, r, side=None) -> list[Entity]
    env: Any  # current environment: is_night, visibility_km, wind_mps, ceiling_m, precip, sea_state

    def alive(self, side: Side | None = None) -> list[Entity]: ...

    def queue_damage(
        self, target_id: str, killed: int, *, actor: str | None, cause: str, personnel_lost: int | None = None
    ) -> None:
        """Queue platform losses; applied (and events emitted) in Phase.DAMAGE."""
        ...

    def los(self, a: Position, b: Position) -> bool: ...

    def add_entity(self, entity: Entity) -> None: ...

    def claim_weapon_kind(self, kind: WeaponKind, owner: str) -> None:
        """Remove a weapon family from the generic engagement system; ``owner`` resolves it."""
        ...

    def decision_latency(self, entity: Entity) -> float:
        """Seconds to authorise an engagement for this entity (autonomy level x modifiers)."""
        ...

    def emit(
        self,
        type: EventType,
        *,
        side: Side | None = None,
        actor: str | None = None,
        target: str | None = None,
        **data: Any,
    ) -> Event: ...


# --------------------------------------------------------------------------------------
# Systems
# --------------------------------------------------------------------------------------


@runtime_checkable
class System(Protocol):
    name: str
    phase: Phase

    def setup(self, world: WorldView) -> None: ...

    def step(self, world: WorldView, dt: float) -> None: ...


SystemProvider = Callable[[WorldView], list[System]]
"""Each domain package exposes ``provide_systems(world) -> list[System]`` in its __init__.py and
may register modifiers / effect zones during that call."""


# --------------------------------------------------------------------------------------
# Runs, metrics, scores
# --------------------------------------------------------------------------------------


def _default_scenario_id() -> str:
    from sim.core.scenario_select import default_scenario_id

    return default_scenario_id()


@dataclass(slots=True)
class RunSpec:
    design_id: str
    coa_id: str
    variant: str = "baseline"
    seed: int = 0
    fidelity: Fidelity = Fidelity.AGGREGATE
    scenario_id: str = field(default_factory=lambda: _default_scenario_id())
    duration_h: float | None = None  # None => scenario default
    dt_s: float | None = None  # None => fidelity default (aggregate 60 s, entity 10 s)
    param_overrides: dict[str, Any] = field(default_factory=dict)  # ModelParams field -> value
    coa_overrides: dict[str, Any] = field(default_factory=dict)  # RedCOA field -> value
    force_scale: float = 1.0  # Blue quantity multiplier (scalability: 0.75 / 1.0 / 1.25)
    record_frames: bool = False
    frame_interval_s: float = 60.0
    keep_events: bool = True  # MC runs may drop the full log and keep only metrics + hash
    tag: str = ""  # free label (e.g. "resilience:node_loss")

    def key(self) -> str:
        """Stable hash used for resumable Monte Carlo (skip completed runs)."""
        d = asdict(self)
        for k in ("record_frames", "frame_interval_s", "keep_events"):
            d.pop(k, None)
        d["fidelity"] = self.fidelity.value
        return hashlib.sha256(json.dumps(_canon(d), sort_keys=True).encode()).hexdigest()[:20]


@dataclass(slots=True)
class RunMetrics:
    """Outcome measures accumulated by the engine (sim/core/metrics.py) and domain systems.
    All fields must be populated (defaults are valid 'nothing happened' values)."""

    duration_s: float = 0.0
    # Mission accomplishment
    objective_control: dict[str, float] = field(default_factory=dict)  # obj id -> time-avg Blue-held frac
    objective_final: dict[str, str] = field(default_factory=dict)  # obj id -> Side.value controlling at end
    objective_lost_t: dict[str, float | None] = field(default_factory=dict)  # first time lost to Red
    red_max_penetration_m: float = 0.0  # furthest Red advance west of start line toward Camp Oland
    red_penetration_frac: float = 0.0  # 0 = no advance, 1 = reached Camp Oland
    phase_lines_crossed: dict[str, float | None] = field(default_factory=dict)  # PL id -> first Red crossing t
    red_culminated_t: float | None = None  # time Red main body culminated (None = never)
    loc_open_frac: float = 1.0  # fraction of time friendly lines of communication Camp<->Port open
    port_throughput_frac: float = 1.0  # time-avg port throughput relative to nominal
    # Human risk & survivability
    blue_personnel_cas: int = 0
    blue_personnel_exposed: int = 0  # personnel deployed forward of the port (exposure)
    blue_crewed_platforms_lost: int = 0
    blue_uncrewed_platforms_lost: int = 0
    blue_platforms_initial: int = 0
    blue_combat_power_final_frac: float = 1.0
    # Red outcome
    red_platforms_lost: int = 0
    red_personnel_cas: int = 0
    red_combat_power_final_frac: float = 1.0
    # Resources
    blue_force_cost_usd: float = 0.0
    blue_loss_cost_usd: float = 0.0
    blue_munitions_cost_usd: float = 0.0
    # Speed & responsiveness
    sensor_to_shooter_s: list[float] = field(default_factory=list)  # per engaged track: t_first_engaged - t_first
    time_to_defense_s: float | None = None  # time until >= 80% of Blue defend-mission power in position
    decision_latency_s: list[float] = field(default_factory=list)  # decision point trigger -> effect start
    # Resilience
    comms_uptime_frac: float = 1.0  # time-avg fraction of Blue entities connected to C2
    kill_chain_attempts: int = 0
    kill_chain_completions: int = 0
    blue_c2_nodes_lost: int = 0
    # Logs
    decision_points_fired: list[dict[str, Any]] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RunResult:
    spec: RunSpec
    metrics: RunMetrics
    event_hash: str
    events: list[Event] = field(default_factory=list)
    frames: list[dict[str, Any]] = field(default_factory=list)  # see FRAME_SCHEMA in sim/api/schema.py
    wall_time_s: float = 0.0
    n_ticks: int = 0
    code_version: str = CONTRACTS_VERSION


#: Cycle 2 published weights (Future Force Competitor Guide, Section 11). DO NOT CHANGE.
CYCLE2_WEIGHTS: dict[str, float] = {
    "mission_accomplishment": 0.50,
    "human_risk_survivability": 0.15,
    "resource_efficiency": 0.10,
    "speed_responsiveness": 0.10,
    "resilience": 0.10,
    "force_efficiency_scalability": 0.05,
}

CYCLE2_NAMES: dict[str, str] = {
    "mission_accomplishment": "Mission Accomplishment",
    "human_risk_survivability": "Human Risk & Force Survivability",
    "resource_efficiency": "Resource Efficiency",
    "speed_responsiveness": "Speed & Responsiveness",
    "resilience": "Resilience",
    "force_efficiency_scalability": "Force Efficiency & Scalability",
}


@dataclass(slots=True)
class CriterionScore:
    key: str
    name: str
    weight: float
    score: float  # 0..100
    submetrics: dict[str, float] = field(default_factory=dict)  # each normalised 0..1 unless noted
    notes: str = ""


@dataclass(slots=True)
class ScoreBreakdown:
    total: float  # 0..100 weighted
    criteria: dict[str, CriterionScore]
    win: bool  # Blue mission success (see scoring.py definition)

    def as_flat(self) -> dict[str, float]:
        out: dict[str, float] = {"total": self.total, "win": float(self.win)}
        for k, c in self.criteria.items():
            out[k] = c.score
        return out
