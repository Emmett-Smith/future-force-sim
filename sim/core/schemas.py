"""YAML schemas (Pydantic v2) for scenario, platform catalog, force designs, Red OOB/COAs,
model-ensemble variants, sources, and global model parameters.

ORCHESTRATOR-OWNED shared interface (see contracts.py header for change rules).

Provenance rule (PROMPT §1.1): every numeric parameter in data files is either cited
(``source: <id in data/sources.yaml>``) or explicitly ``notional: true`` with a one-line
``rationale``. Platforms carry a block-level ``provenance.default`` plus per-field overrides
(dotted paths, prefix match), see :func:`numeric_leaves` and tests/test_provenance.py.

Every global model parameter in :class:`ModelParams` carries an assumption ID, plain-language
description, sensitivity bounds, and rationale/source. ``ASSUMPTIONS.md`` is generated from it.
"""

from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from sim.core.contracts import (
    AutonomyLevel,
    Category,
    CommandRelationship,
    Domain,
    LostLinkBehavior,
    MissionKind,
    MobilityClass,
    PlatformRuntime,
    SensorKind,
    SensorSpec,
    TargetClass,
    WeaponKind,
    WeaponSpec,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
SCENARIO_DIR = REPO_ROOT / "scenario"
PLATFORM_DIR = DATA_DIR / "platforms"
DESIGN_DIR = DATA_DIR / "designs"
SOURCES_FILE = DATA_DIR / "sources.yaml"
VARIANTS_FILE = REPO_ROOT / "sim" / "fidelity" / "variants.yaml"

XY = tuple[float, float]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


# --------------------------------------------------------------------------------------
# Sources & provenance
# --------------------------------------------------------------------------------------


class Source(Strict):
    id: str
    title: str
    author: str | None = None
    publisher: str | None = None
    year: int | None = None
    url: str | None = None
    kind: Literal["book", "report", "article", "doctrine", "web", "dataset", "software", "other"] = "other"
    verified: bool = False  # True only if a team member/agent actually retrieved it
    accessed: str | None = None  # ISO date of verification
    notes: str = ""


class SourcesFile(Strict):
    sources: list[Source]


class Provenance(Strict):
    source: str | None = None  # Source.id
    notional: bool = False
    # assumption: True = value INFERRED by the team from a source (e.g. digitised from a scenario
    # map, or filling a gap the source leaves open). Needs a rationale and is listed in
    # ASSUMPTIONS.md; ``source`` may still name what it was inferred from.
    assumption: bool = False
    rationale: str | None = None
    note: str | None = None  # e.g. page / table reference

    @model_validator(mode="after")
    def _check(self) -> Provenance:
        if not self.source and not self.notional and not self.assumption:
            raise ValueError("provenance must have a source id, notional: true or assumption: true")
        if (self.notional or self.assumption) and not self.rationale:
            raise ValueError("notional/assumption provenance requires a one-line rationale")
        return self


class ProvenanceBlock(Strict):
    default: Provenance | None = None
    fields: dict[str, Provenance] = Field(default_factory=dict)

    def lookup(self, path: str) -> Provenance | None:
        """Exact or longest-prefix match on dotted path, else default."""
        best: tuple[int, Provenance] | None = None
        for k, p in self.fields.items():
            if path == k or path.startswith(k + "."):
                if best is None or len(k) > best[0]:
                    best = (len(k), p)
        if best:
            return best[1]
        return self.default


def numeric_leaves(obj: Any, prefix: str = "") -> list[tuple[str, float]]:
    """Return (dotted_path, value) for every numeric leaf. Lists of models are keyed by their
    ``id`` (weapons.atgm.pk.heavy_armor) or kind (sensors.eo_ir.range_m) or index."""
    out: list[tuple[str, float]] = []
    if isinstance(obj, BaseModel):
        obj = obj.model_dump(exclude={"provenance"})
    if isinstance(obj, bool) or obj is None:
        return out
    if isinstance(obj, (int, float)):
        return [(prefix, float(obj))]
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("provenance",):
                continue
            k = k.value if hasattr(k, "value") else k  # enum keys (e.g. pk by TargetClass) -> plain value
            out.extend(numeric_leaves(v, f"{prefix}.{k}" if prefix else str(k)))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            key = str(i)
            if isinstance(v, dict):
                raw = v.get("id") or v.get("kind") or i
                key = str(raw.value if hasattr(raw, "value") else raw)  # enum kinds -> plain value
            out.extend(numeric_leaves(v, f"{prefix}.{key}" if prefix else key))
    return out


# --------------------------------------------------------------------------------------
# Platform catalog
# --------------------------------------------------------------------------------------


class SensorCfg(Strict):
    kind: SensorKind
    range_m: float = Field(gt=0)
    pd: float = Field(ge=0, le=1)
    scan_interval_s: float = Field(default=30.0, gt=0)
    min_alt_target_m: float | None = None
    detects: list[Literal["land", "air", "sea", "subsurface"]] = Field(default_factory=list)

    def to_spec(self) -> SensorSpec:
        return SensorSpec(
            kind=self.kind,
            range_m=self.range_m,
            pd=self.pd,
            scan_interval_s=self.scan_interval_s,
            min_alt_target_m=self.min_alt_target_m,
            detects=tuple(self.detects),
        )


class WeaponCfg(Strict):
    id: str
    kind: WeaponKind
    range_m: float = Field(gt=0)
    min_range_m: float = 0.0
    shots_per_hour: float = Field(default=60.0, ge=0)
    ammo: float = Field(default=0.0, ge=0)  # 0 = unlimited
    pk: dict[TargetClass, float] = Field(default_factory=dict)
    lethal_radius_m: float = 0.0
    cost_per_shot_usd: float = 0.0
    requires_gnss: bool = False
    requires_link: bool = False

    @field_validator("pk")
    @classmethod
    def _pk_range(cls, v: dict[TargetClass, float]) -> dict[TargetClass, float]:
        for k, p in v.items():
            if not 0.0 <= p <= 1.0:
                raise ValueError(f"pk[{k}]={p} outside [0,1]")
        return v

    def to_spec(self) -> WeaponSpec:
        return WeaponSpec(
            id=self.id,
            kind=self.kind,
            range_m=self.range_m,
            min_range_m=self.min_range_m,
            shots_per_hour=self.shots_per_hour,
            ammo=self.ammo,
            pk={k.value: float(p) for k, p in self.pk.items()},
            lethal_radius_m=self.lethal_radius_m,
            cost_per_shot_usd=self.cost_per_shot_usd,
            requires_gnss=self.requires_gnss,
            requires_link=self.requires_link,
        )


class PlatformSpec(Strict):
    id: str
    name: str
    side: Literal["blue", "red", "any"] = "any"
    description: str = ""
    domain: Domain
    category: Category
    target_class: TargetClass
    mobility_class: MobilityClass
    crewed: bool
    crew: int = Field(default=0, ge=0)
    dismounts: int = Field(default=0, ge=0)
    speed_road_kph: float = Field(default=0.0, ge=0)
    speed_xc_kph: float = Field(default=0.0, ge=0)
    cruise_alt_m: float = 0.0
    endurance_h: float | None = None
    turnaround_h: float = 0.0
    signature: float = Field(default=1.0, gt=0)
    combat_value: float = Field(default=1.0, ge=0)
    unit_cost_usd: float = Field(ge=0)
    sensors: list[SensorCfg] = Field(default_factory=list)
    weapons: list[WeaponCfg] = Field(default_factory=list)
    comms_range_m: float = 10_000.0
    satcom: bool = False
    mesh_relay: bool = False
    gnss_dependent: bool = False
    autonomy_levels: list[AutonomyLevel] = Field(default_factory=lambda: [AutonomyLevel.HUMAN_DIRECTED])
    default_autonomy: AutonomyLevel = AutonomyLevel.HUMAN_DIRECTED
    reliability_mtbf_h: float | None = None
    weather_limits: dict[str, float] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    provenance: ProvenanceBlock

    @model_validator(mode="after")
    def _check(self) -> PlatformSpec:
        if self.crewed and self.crew <= 0:
            raise ValueError(f"{self.id}: crewed platform must have crew > 0")
        if self.default_autonomy not in self.autonomy_levels:
            raise ValueError(f"{self.id}: default_autonomy not in autonomy_levels")
        if self.crewed and any(a is not AutonomyLevel.HUMAN_DIRECTED for a in self.autonomy_levels):
            # crewed platforms may still carry autonomous sub-systems; allowed but flagged via tag
            if "optionally_crewed" not in self.tags and "autonomous_subsystems" not in self.tags:
                raise ValueError(f"{self.id}: crewed platform with non-human-directed autonomy needs tag")
        return self

    def to_runtime(self) -> PlatformRuntime:
        return PlatformRuntime(
            id=self.id,
            name=self.name,
            domain=self.domain,
            category=self.category,
            target_class=self.target_class,
            mobility_class=self.mobility_class,
            crewed=self.crewed,
            crew=self.crew,
            dismounts=self.dismounts,
            speed_road_mps=self.speed_road_kph / 3.6,
            speed_xc_mps=self.speed_xc_kph / 3.6,
            cruise_alt_m=self.cruise_alt_m,
            endurance_h=self.endurance_h,
            turnaround_h=self.turnaround_h,
            signature=self.signature,
            combat_value=self.combat_value,
            unit_cost_usd=self.unit_cost_usd,
            sensors=tuple(s.to_spec() for s in self.sensors),
            weapons=tuple(w.to_spec() for w in self.weapons),
            comms_range_m=self.comms_range_m,
            satcom=self.satcom,
            mesh_relay=self.mesh_relay,
            gnss_dependent=self.gnss_dependent,
            autonomy_levels=tuple(self.autonomy_levels),
            reliability_mtbf_h=self.reliability_mtbf_h,
            weather_limits=dict(self.weather_limits),
            tags=tuple(self.tags),
        )


class CatalogFile(Strict):
    catalog: dict[str, Any] = Field(default_factory=dict)  # free metadata (owner, notes)
    platforms: list[PlatformSpec]


# --------------------------------------------------------------------------------------
# Scenario
# --------------------------------------------------------------------------------------


class GeoRef(Strict):
    sw_lon: float
    sw_lat: float
    notional: bool = True
    note: str = ""


class Extent(Strict):
    width_m: float
    height_m: float


class LandCoverClass(Strict):
    id: str  # open | forest | urban | wetland | water | road
    code: int
    color: str
    concealment: float = Field(ge=0, le=1)  # multiplier on enemy detection of a target here (1 = none)
    los_block_height_m: float = 0.0  # obstruction height added to DEM for LOS
    cover_pk_mult: float = Field(default=1.0, ge=0, le=1)  # multiplier on Pk vs. targets here
    speed_mult: dict[MobilityClass, float] = Field(default_factory=dict)  # missing => 1.0 (0 = impassable)


class TerrainFeature(Strict):
    """Procedural terrain feature. kind-specific fields live in ``params``."""

    id: str
    kind: Literal["coast", "river", "lake", "forest", "wetland", "urban", "hill", "ridge"]
    points: list[XY] = Field(default_factory=list)  # polyline / polygon / centre
    params: dict[str, Any] = Field(default_factory=dict)


class TerrainCfg(Strict):
    cell_m: float = 200.0
    generator: Literal["procedural_coastal", "raster"] = "procedural_coastal"
    seed: int = 1118
    base_elevation_m: float = 5.0
    max_elevation_m: float = 140.0
    noise_amplitude_m: float = 15.0
    dem_path: str | None = None  # for generator=raster (GeoTIFF/NPY), relative to scenario dir
    landcover_path: str | None = None
    features: list[TerrainFeature] = Field(default_factory=list)


class Objective(Strict):
    id: str
    name: str
    kind: Literal["camp", "port", "infrastructure", "city", "crossing"]
    pos: XY
    radius_m: float = 1000.0
    weight: float = 1.0  # relative weight inside Mission Accomplishment
    description: str = ""


class PhaseLine(Strict):
    id: str
    name: str
    order: int  # 1 = furthest from Camp Oland (first crossed by Red)
    points: list[XY]


class NamedPosition(Strict):
    id: str
    name: str
    kind: Literal[
        "battle_position", "observation_post", "firing_point", "launch_site", "berth", "patrol_box",
        "command_post", "relay", "obstacle_site", "assembly_area", "supply_point", "air_defense_site",
    ]
    pos: XY
    sector: str | None = None
    radius_m: float = 500.0
    description: str = ""


class Route(Strict):
    id: str
    name: str
    kind: Literal["road", "cross_country", "sea", "air"] = "road"
    # Avenue label. "littoral" is special (sea approach); the others are descriptive. The notional
    # scenario uses north/central/south; the official one adds east/west/northeast.
    axis: Literal["north", "central", "south", "littoral", "east", "west", "northeast", "northwest"]
    points: list[XY]
    description: str = ""


class Road(Strict):
    id: str
    name: str
    road_class: Literal["highway", "secondary", "track"] = "secondary"
    points: list[XY]


class Bridge(Strict):
    id: str
    name: str
    pos: XY
    road: str | None = None
    can_be_destroyed: bool = True


class Sector(Strict):
    id: str
    name: str
    polygon: list[XY]


class WeatherPoint(Strict):
    t_h: float
    visibility_km: float
    ceiling_m: float
    wind_mps: float
    precip: Literal["none", "light", "moderate", "heavy", "fog"] = "none"
    temp_c: float = 3.0
    sea_state: int = 3


class BlueROE(Strict):
    lethal_autonomy_max: AutonomyLevel = AutonomyLevel.AUTONOMOUS  # highest level allowed to engage lethally
    autonomous_engagement_zones: list[str] = Field(default_factory=list)  # sector ids where AUTONOMOUS may engage
    no_strike_objectives: list[str] = Field(default_factory=list)  # no indirect fire inside these (civilian)
    urban_indirect_fire_allowed: bool = False
    require_pid_for_lethal: bool = True
    notes: str = ""


class ScenarioSpec(Strict):
    id: str
    name: str
    notional: bool = True
    description: str = ""
    start_time: datetime
    duration_h: float = 36.0
    georef: GeoRef
    extent: Extent
    terrain: TerrainCfg
    landcover_classes: list[LandCoverClass]
    objectives: list[Objective]
    camp_objective: str  # id of Camp Oland objective (penetration reference)
    red_start_line_x: float  # Red line of departure (x, m); penetration measured from here toward camp
    # Direction Red advances (compass bearing, degrees; 270 = westward, the notional default; 180 =
    # southward as in the official package). Penetration, phase-line crossing and "forward"
    # exposure are measured along this axis (see :meth:`advance_of`).
    red_advance_bearing_deg: float = 270.0
    # Red start line as a coordinate along the advance axis (m). None = derived from
    # red_start_line_x (only meaningful for bearing 270).
    red_start_line: float | None = None
    # Blue personnel whose position is further forward (toward Red, along -advance) than this
    # coordinate count as "forward" (human-risk exposure). None = scenario default (notional:
    # x > 8 000 m, i.e. east of the Port).
    forward_line: float | None = None
    # Red roles whose advance counts for penetration and phase-line crossings. The official
    # package pre-positions Red recon sections south of the FLET (p.15), so it counts maneuver
    # and armor only; None = maneuver, armor and recon (notional default).
    penetration_roles: list[str] | None = None
    # Objective ids from another scenario that designs may reference -> id in this scenario
    # (lets notional designs run unchanged on the official scenario).
    objective_aliases: dict[str, str] = Field(default_factory=dict)
    phase_lines: list[PhaseLine]
    named_positions: list[NamedPosition]
    routes: list[Route]
    roads: list[Road] = Field(default_factory=list)
    bridges: list[Bridge] = Field(default_factory=list)
    sectors: list[Sector]
    weather: list[WeatherPoint]
    roe: BlueROE = Field(default_factory=BlueROE)
    red_oob: str  # path relative to scenario dir
    red_coas: str  # path relative to scenario dir
    standard_coa: str  # COA id the judges' "standardized Red force" is assumed closest to
    blue_constraints: dict[str, float] = Field(default_factory=dict)  # budget_cap_usd, personnel_cap
    scoring_refs: dict[str, float] = Field(default_factory=dict)  # normalisation references
    # Scoring profile (sim/analytics/scoring.yaml): None = the original Competitor-Guide-based
    # profile; "eval_framework_2026" = the four Mission Accomplishment conditions of the official
    # Submission & Evaluation Framework.
    scoring_profile: str | None = None
    provenance: dict[str, Provenance] = Field(default_factory=dict)  # dotted path -> provenance

    # ---- attack-axis geometry (generalised from the notional east -> west frame) -------------
    def advance_dir(self) -> tuple[float, float]:
        """Unit vector Red advances along (exact for multiples of 90 degrees)."""
        b = float(self.red_advance_bearing_deg) % 360.0
        exact = {0.0: (0.0, 1.0), 90.0: (1.0, 0.0), 180.0: (0.0, -1.0), 270.0: (-1.0, 0.0)}
        if b in exact:
            return exact[b]
        r = math.radians(b)
        return (math.sin(r), math.cos(r))

    def advance_of(self, x: float, y: float) -> float:
        """Coordinate along Red's advance axis (grows as Red advances)."""
        dx, dy = self.advance_dir()
        if dy == 0.0:
            return dx * x
        if dx == 0.0:
            return dy * y
        return dx * x + dy * y

    def lateral_of(self, x: float, y: float) -> float:
        """Coordinate across the advance axis (for bearing 270 this is y, the northing)."""
        dx, dy = self.advance_dir()
        return dy * x - dx * y

    def start_line_adv(self) -> float:
        if self.red_start_line is not None:
            return float(self.red_start_line)
        return self.advance_of(float(self.red_start_line_x), 0.0)

    def penetration_of(self, x: float, y: float) -> float:
        """Red advance past its start line (m, may be negative). = start_x - x for bearing 270."""
        if float(self.red_advance_bearing_deg) % 360.0 == 270.0 and self.red_start_line is None:
            return float(self.red_start_line_x) - x
        return self.advance_of(x, y) - self.start_line_adv()

    def forward_of(self, x: float, y: float) -> float:
        """Coordinate toward Red (= -advance; = x for bearing 270)."""
        return -self.advance_of(x, y)

    def crossed_phase_line(self, pts: list[XY] | list[list[float]], x: float, y: float) -> bool:
        """True if (x, y) is past the phase line in Red's advance direction."""
        lat = self.lateral_of(x, y)
        q = sorted(((self.lateral_of(a, b), self.advance_of(a, b)) for a, b in pts), key=lambda r: r[0])
        if lat <= q[0][0]:
            line = q[0][1]
        elif lat >= q[-1][0]:
            line = q[-1][1]
        else:
            line = q[-1][1]
            for (l0, a0), (l1, a1) in zip(q, q[1:]):
                if l0 <= lat <= l1:
                    line = max(a0, a1) if l1 == l0 else a0 + (lat - l0) / (l1 - l0) * (a1 - a0)
                    break
        return self.advance_of(x, y) > line

    def objective(self, oid: str) -> Objective:
        oid = self.objective_aliases.get(oid, oid)
        for o in self.objectives:
            if o.id == oid:
                return o
        raise KeyError(oid)

    def position(self, pid: str) -> NamedPosition:
        for p in self.named_positions:
            if p.id == pid:
                return p
        raise KeyError(pid)

    def route(self, rid: str) -> Route:
        for r in self.routes:
            if r.id == rid:
                return r
        raise KeyError(rid)


# --------------------------------------------------------------------------------------
# Force design (Blue) incl. decision points
# --------------------------------------------------------------------------------------


class PositionRef(Strict):
    """Exactly one of named / xy / sector. ``sector`` => auto-placement inside the sector."""

    named: str | None = None
    xy: XY | None = None
    sector: str | None = None
    spread_m: float = 400.0  # entity-mode dispersion radius around the point

    @model_validator(mode="after")
    def _one(self) -> PositionRef:
        n = sum(v is not None for v in (self.named, self.xy, self.sector))
        if n != 1:
            raise ValueError("PositionRef needs exactly one of named / xy / sector")
        return self


class DesignElement(Strict):
    id: str
    name: str | None = None
    platform: str  # PlatformSpec.id
    quantity: int = Field(ge=0)
    autonomy: AutonomyLevel | None = None  # None => platform default
    lost_link: LostLinkBehavior | None = None  # None => default for autonomy level
    mission: MissionKind
    position: PositionRef  # where it operates / defends
    start: PositionRef | None = None  # where it starts (None => Camp Oland, or Port for maritime)
    area: str | None = None  # sector / named position for screen, strike, patrol
    parent: str | None = None  # C2 node id
    relationship: CommandRelationship = CommandRelationship.OPCON
    reserve: bool = False  # held until committed by a decision point
    notes: str = ""


class C2Node(Strict):
    id: str
    name: str
    kind: Literal["main_cp", "tac_cp", "relay", "fires_cell", "ship", "aerostat"]
    position: PositionRef
    platform: str | None = None  # optional platform (cost, crew, survivability)
    parent: str | None = None
    redundancy: int = Field(default=1, ge=1)  # number of hot-standby alternates (resilience)


class Trigger(Strict):
    kind: Literal[
        "phase_line_crossed",  # params: phase_line, side(red), min_strength_frac
        "enemy_in_sector",  # params: sector, min_combat_power
        "objective_threatened",  # params: objective, radius_m
        "objective_lost",  # params: objective
        "isr_coverage_below",  # params: sector|None, threshold (0..1)
        "blue_strength_below",  # params: unit|None, threshold
        "red_strength_below",  # params: threshold
        "comms_degraded",  # params: threshold (fraction connected)
        "c2_node_lost",  # params: node
        "time_elapsed",  # params: t_h
    ]
    params: dict[str, Any] = Field(default_factory=dict)


class Action(Strict):
    kind: Literal[
        "commit_reserve",  # params: elements[], to (PositionRef dict | named | sector), mission
        "retask_isr",  # params: elements[], area
        "set_autonomy",  # params: elements[], level
        "shift_fires",  # params: elements[], area
        "reposition",  # params: elements[], to
        "withdraw",  # params: elements[], to
        "activate_obstacle",  # params: site
        "relocate_c2",  # params: node, to
        "emcon",  # params: elements[], on (reduce own signature, comms)
        "none",
    ]
    params: dict[str, Any] = Field(default_factory=dict)


class DecisionOption(Strict):
    id: str
    name: str
    description: str = ""
    actions: list[Action] = Field(default_factory=list)
    when: dict[str, Any] = Field(default_factory=dict)  # simple rule condition evaluated by Blue policy


class DecisionPoint(Strict):
    id: str
    name: str
    description: str = ""
    trigger: Trigger
    authority: str  # role, e.g. "JFN Commander", "TF Fires Officer", "Autonomous (pre-delegated)"
    decision_time_s: float = 300.0  # staff/commander decision time (scaled by autonomy of authority)
    options: list[DecisionOption]
    default_option: str
    contingency: str = ""  # what happens if the decision cannot be made (e.g. comms lost)
    once: bool = True

    @model_validator(mode="after")
    def _default_exists(self) -> DecisionPoint:
        if self.default_option not in {o.id for o in self.options}:
            raise ValueError(f"{self.id}: default_option {self.default_option} not in options")
        return self


class ForceDesign(Strict):
    id: str
    name: str
    description: str = ""
    author: str = "team"
    version: str = "0.1"
    concept: str = ""  # one-paragraph concept of employment
    c2_nodes: list[C2Node] = Field(default_factory=list)
    elements: list[DesignElement]
    decision_points: list[DecisionPoint] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique(self) -> ForceDesign:
        ids = [e.id for e in self.elements] + [n.id for n in self.c2_nodes]
        if len(ids) != len(set(ids)):
            raise ValueError(f"design {self.id}: duplicate element/c2 ids")
        return self


# --------------------------------------------------------------------------------------
# Red force
# --------------------------------------------------------------------------------------


class RedUnit(Strict):
    id: str
    name: str
    platform: str
    quantity: int = Field(ge=0)
    role: Literal[
        "hq", "recon", "maneuver", "armor", "fires", "air_defense", "ew", "uas", "strike_uas",
        "engineer", "logistics", "aviation", "maritime", "cyber", "reserve", "sof",
    ]
    echelon: Literal["team", "squad", "platoon", "company", "battery", "battalion", "detachment", "group"] = "company"
    parent: str | None = None
    start: PositionRef
    enabler: bool = False  # True = brigade/army enabler attached to the battalion (not organic)
    notes: str = ""


class RedOOB(Strict):
    id: str
    name: str
    description: str = ""
    notional: bool = True
    units: list[RedUnit]
    provenance: dict[str, Provenance] = Field(default_factory=dict)


class Feint(Strict):
    route: str
    fraction: float = Field(ge=0, le=1)  # fraction of maneuver force
    t_offset_h: float = 0.0  # relative to H-hour


class RedCOA(Strict):
    id: str
    name: str
    description: str = ""
    main_axis: str  # route id
    force_split: dict[str, float]  # route id -> fraction of maneuver companies (sums to ~1 incl. reserve)
    reserve_fraction: float = Field(default=0.1, ge=0, le=0.6)
    h_hour_h: float = Field(default=6.0, ge=0)  # hours after scenario start that Red crosses its LD
    attack_type: Literal["hasty", "deliberate"] = "deliberate"
    prep_fires_h: float = Field(default=0.5, ge=0)
    ew_intensity: float = Field(default=0.5, ge=0, le=1)
    uas_intensity: float = Field(default=0.5, ge=0, le=1)
    cyber_intensity: float = Field(default=0.3, ge=0, le=1)
    maritime_intensity: float = Field(default=0.3, ge=0, le=1)
    feint: Feint | None = None
    objective_priority: list[str] = Field(default_factory=list)
    speed_mult: float = Field(default=1.0, gt=0)
    breakpoint: float | None = None  # override ModelParams.red_force_breakpoint
    commit_reserve_on: str = "main_axis_success"  # or "pl:<id>", "time:<h>", "follow_and_assume"
    # Explicit task organisation: OOB maneuver unit id -> group (a route id in force_split, or
    # "reserve"). When given, whole units are assigned as listed (the official package states
    # which company is the main effort, supporting attack and reserve) instead of the
    # fraction-based fill; unlisted maneuver units go to the reserve.
    assignments: dict[str, str] = Field(default_factory=dict)
    # In-run adaptation (sim/red/behavior.py): when the main effort stalls or the battalion nears
    # its break-point, Red re-plans ONCE (shift main effort, commit reserve, raise EW/UAS).
    # Thresholds are ModelParams A-RED-08..10. Default on: a commander who never re-plans
    # flatters the defender; set False to reproduce the scripted COA.
    adapt_on_stall: bool = True
    # ---- optional plan settings (D-053); the defaults reproduce the plans as they were ----
    # Route the reserve takes when it is committed (None = decided by commit_reserve_on).
    reserve_route: str | None = None
    # Attack helicopters: hours after H-hour before they are committed (None = doctrine RD-33), and
    # the route whose lead they support (None = main effort).
    helo_delay_h: float | None = Field(default=None, ge=0)
    helo_axis: str | None = None
    # Enabler approval (package p.5: requested from higher, may be refused, short windows). OOB unit id
    # (or "all" for every enabler) -> hours after scenario start when it becomes available; None = refused.
    # Units not listed are available from the start.
    enabler_arrivals_h: dict[str, float | None] = Field(default_factory=dict)
    # True = extra plan, run only when named; left out of "all" so study averages stay comparable.
    excursion: bool = False
    tags: list[str] = Field(default_factory=list)

    @field_validator("force_split")
    @classmethod
    def _split(cls, v: dict[str, float]) -> dict[str, float]:
        s = sum(v.values())
        if not 0.5 <= s <= 1.0001:
            raise ValueError(f"force_split sums to {s}; expected (0.5..1.0], remainder is reserve")
        return v


class RedCOAFile(Strict):
    coas: list[RedCOA]


# --------------------------------------------------------------------------------------
# Model parameters + ensemble variants
# --------------------------------------------------------------------------------------


def P(
    default: float,
    aid: str,
    desc: str,
    lo: float,
    hi: float,
    rationale: str = "",
    source: str | None = None,
    group: str = "general",
) -> Any:
    """Declare a global model parameter with assumption metadata."""
    return Field(
        default=default,
        description=desc,
        json_schema_extra={
            "assumption": aid,
            "bounds": [lo, hi],
            "rationale": rationale,
            "source": source,
            "notional": source is None,
            "group": group,
        },
    )


class ModelParams(Strict):
    """Global knobs. Ensemble variants and sensitivity analysis act ONLY through these fields
    (plus RedCOA fields for Red adaptation). Systems must read params from world.params."""

    # ---- Detection ------------------------------------------------------------------
    pd_mult: float = P(1.0, "A-DET-01", "Global multiplier on per-look detection probability", 0.6, 1.4,
                       "Representative sensor performance is uncertain; bracket +/-40%", group="detection")
    night_visual_mult: float = P(0.15, "A-DET-02", "Visual (unaided) sensor effectiveness at night", 0.05, 0.4,
                                 "Unaided vision is strongly limited at night", group="detection")
    night_eoir_mult: float = P(0.85, "A-DET-03", "EO/IR (thermal) effectiveness at night vs day", 0.6, 1.0,
                               "Thermal imagers work at night with modest loss", group="detection")
    visibility_ref_km: float = P(10.0, "A-DET-04", "Visibility at which EO/visual sensors are unaffected", 5, 20,
                                 "Below this, EO range scales with visibility", group="detection")
    concealment_mult: float = P(1.0, "A-DET-05", "Scales how strongly land cover conceals targets", 0.5, 1.5,
                                "Forest/urban concealment effect magnitude uncertain", group="detection")
    moving_detect_mult: float = P(1.5, "A-DET-06", "Detection multiplier for moving vs. stationary targets", 1.0, 2.5,
                                  "Movement increases signature (GMTI, visual cueing)", group="detection")
    track_timeout_s: float = P(900.0, "A-DET-07", "Track dropped if not re-detected within this time", 300, 1800,
                               "Typical track-staleness horizon for mobile ground targets", group="detection")
    track_current_s: float = P(120.0, "A-DET-08", "A track last detected longer ago than this is stale: fire on it uses unobserved_fire_mult", 60, 300,
                               "Roughly two to four sensor scan intervals; older locations are unreliable for aimed fire", group="detection")
    track_quality_window_s: float = P(60.0, "A-DET-09", "Window for track quality: quality = P(detected within the window) = 1-(1-Pd_tick)^(window/dt), floored at 0.3; makes track quality (and positive ID, quality >= 0.5) independent of the tick length", 30, 180,
                                      "Resolution-independence fix (wave 2 QA): entity mode's 10 s ticks gave per-tick quality 0.3-0.4 and failed positive ID; 60 s = the aggregate tick, so aggregate results are unchanged", group="detection")
    # ---- Attrition ------------------------------------------------------------------
    pk_mult: float = P(1.0, "A-ATT-01", "Global multiplier on single-shot Pk", 0.6, 1.5,
                       "Representative lethality uncertain; bracket", group="attrition")
    area_fire_mult: float = P(1.0, "A-ATT-02", "Effectiveness multiplier for indirect (area) fire", 0.5, 1.5,
                              "Area-fire attrition highly scenario dependent", group="attrition")
    prepared_defense_mult: float = P(0.5, "A-ATT-03", "Pk multiplier vs. fully prepared (dug-in) defenders", 0.3, 0.8,
                                     "Prepared positions reduce exposure; classic defender advantage", group="attrition")
    prepare_time_h: float = P(4.0, "A-ATT-04", "Hours in position to reach full preparation", 2, 24,
                              "Time to dig in / camouflage a company position; ATP 5-0.2-1 p.219 calls a defence prepared after >=24 h (bracket widened 22 Dec; excursion prepared_doctrine uses 16 h)", group="attrition")
    urban_defender_mult: float = P(0.6, "A-ATT-05", "Pk multiplier vs. defenders in urban terrain", 0.4, 0.9,
                                   "Urban cover favours the defender", group="attrition")
    unobserved_fire_mult: float = P(0.35, "A-ATT-06", "Pk multiplier when firing on stale (not current) tracks", 0.1, 0.6,
                                    "Fire on old locations is much less effective", group="attrition")
    suppression_per_loss: float = P(0.25, "A-ATT-07", "Suppression added per fraction of unit lost in one tick", 0.1, 0.5,
                                    "Losses suppress survivors temporarily", group="attrition")
    suppression_recovery_per_h: float = P(0.6, "A-ATT-08", "Suppression recovered per hour (linear floor; acts together with the A-ATT-10 half-life decay, whichever removes more)", 0.3, 1.2,
                                          "Units recover from suppression in tens of minutes", group="attrition")
    suppression_per_fire: float = P(3.0, "A-ATT-09", "Suppression from incoming fire: each tick suppression rises as s <- 1-(1-s)exp(-k x F), F = expected fraction of the unit the incoming fire would kill (misses suppress too; realised losses add A-ATT-07 on top)", 1.0, 6.0,
                                    "Suppressive effect of fire is several times its lethal effect (fire that would kill ~10% of a unit pins roughly a quarter of it); notional magnitude", group="attrition")
    suppression_half_life_min: float = P(10.0, "A-ATT-10", "Half-life of suppression once incoming fire stops (minutes)", 5.0, 30.0,
                                         "Pinned troops resume fire and movement within minutes of the fire lifting; notional", group="attrition")
    # ---- Breakpoints / culmination ----------------------------------------------------
    red_unit_breakpoint: float = P(0.7, "A-RED-01", "Red company halts/goes to ground below this strength fraction", 0.5, 0.85,
                                   "Recalibrated D-044: ~30% losses. Direction from SRC_RAND_R772_HELMBOLD_1971 (median battle: larger side lost <12.5%) and SRC_RUSI_TACTICAL_2025 (assault units rotated at ~30%); exact value notional", group="red")
    red_force_breakpoint: float = P(0.7, "A-RED-02", "Red battalion culminates when maneuver combat power falls below this fraction", 0.5, 0.85,
                                    "Recalibrated D-044: battalion culminates at ~30% loss of maneuver combat power (was 45%; VALIDATION.md showed Red fighting to ~57% losses). Direction from SRC_RAND_R772_HELMBOLD_1971 / SRC_RUSI_TACTICAL_2025; value notional", group="red")
    red_breakpoint_sd: float = P(0.0, "A-RED-11", "Std. dev. of the per-run Red battalion break-point and per-company break-points (drawn once per run around A-RED-01/02, clipped to 0.5-0.9; 0 = deterministic)", 0.0, 0.1,
                                 "SRC_RAND_R772_HELMBOLD_1971 calls fixed break-points suspect; a spread of +-7 points (~25-35% losses) represents unit-to-unit variation. Off by default so v4 results stay comparable; excursion stochastic_breakpoints", group="red")
    night_opposed_speed_mult: float = P(1.0, "A-RED-12", "Multiplier on Red deployed (approach) and assault speed at night (1 = no night effect)", 0.5, 1.0,
                                        "SRC_ATP_5_0_2_1_2020 Table D-5 notes: opposed rates are reduced by half at night. Off by default so v4 results stay comparable; excursion night_halving uses 0.5", group="red")
    red_culm_suppression_weight: float = P(0.3, "A-RED-07", "Weight of suppression in Red break-points: effective strength = surviving strength x (1 - w x mean suppression) for company and battalion culmination (0 = losses only)", 0.0, 0.6,
                                           "Attacks culminate from shock and suppression as well as losses; kept below the 0.5 Pk/speed effect so losses still dominate", group="red")
    red_adapt_stall_min: float = P(60.0, "A-RED-08", "Red re-plans once (COA adapt_on_stall) when its main-effort lead has advanced less than 500 m for this many minutes after H-hour (not counting consolidation on an objective)", 30.0, 180.0,
                                   "A battalion commander re-plans after roughly an hour without progress; notional", group="red")
    red_adapt_strength_margin: float = P(0.1, "A-RED-09", "... or when battalion effective strength falls within this margin above the force break-point (0 disables the strength trigger)", 0.0, 0.2,
                                         "Re-plan before the attack culminates rather than after; notional", group="red")
    red_adapt_intensity_boost: float = P(0.25, "A-RED-10", "EW and UAS intensity added (capped at 1) when Red re-plans", 0.0, 0.5,
                                         "Escalating EW and drone use is the cheapest way to restart a stalled attack; notional", group="red")
    blue_unit_breakpoint: float = P(0.35, "A-BLU-01", "Blue defending unit withdraws below this strength fraction", 0.2, 0.5,
                                    "Defenders hold longer than attackers but not indefinitely", group="blue")
    # ---- Objectives ------------------------------------------------------------------
    seize_ratio: float = P(1.5, "A-OBJ-01", "Red:Blue combat power ratio within an objective radius needed to seize it", 1.0, 3.0,
                           "Attacker must dominate the objective area", group="objectives")
    seize_time_s: float = P(1800.0, "A-OBJ-02", "Seconds of continuous dominance needed to seize an objective", 600, 3600,
                            "Clearing an objective takes time", group="objectives")
    # ---- C2 / autonomy ---------------------------------------------------------------
    latency_human_directed_s: float = P(180.0, "A-C2-01", "Decision latency to authorise an engagement, human-directed", 60, 600,
                                        "Voice/digital call-for-fire + approval chain", group="c2")
    latency_hitl_s: float = P(90.0, "A-C2-02", "Decision latency, human-in-the-loop", 30, 300,
                              "Operator must review and approve each engagement", group="c2")
    latency_hotl_s: float = P(20.0, "A-C2-03", "Decision latency, human-on-the-loop (veto window)", 5, 60,
                              "Machine proposes; human may veto within a short window", group="c2")
    latency_autonomous_s: float = P(5.0, "A-C2-04", "Decision latency, autonomous within constraints", 1, 30,
                                    "Machine-speed engagement within pre-set constraints", group="c2")
    comms_hop_latency_s: float = P(2.0, "A-C2-05", "Per-hop network latency for track/order relay", 0.5, 10,
                                   "Tactical radio/mesh relay latency", group="c2")
    c2_processing_s: float = P(60.0, "A-C2-06", "Staff processing time at a CP for shared tracks", 15, 300,
                               "Fusion/targeting cell processing time", group="c2")
    ds_latency_mult: float = P(0.5, "A-C2-08", "Direct-support fires: decision latency multiplier on targets reported by the supported unit's own sensors (dedicated, pre-planned calls for fire)", 0.25, 1.0,
                               "DS units answer their supported unit first and fastest (doctrinal DS); bracket from no benefit to 4x faster", group="c2")
    gs_coord_latency_s: float = P(60.0, "A-C2-09", "General-support fires (and DS fires on targets outside the supported unit's reports): extra coordination time added to the decision latency of shared tracks (fires are cleared through the force fires cell)", 0.0, 300.0,
                                  "GS fires serve the whole force via the higher HQ's fires cell; one coordination step of order a minute", group="c2")
    ds_close_support_m: float = P(5000.0, "A-C2-34", "Direct-support fires: targets within this distance of the supported unit get the priority multiplier (close support)", 2000.0, 10000.0,
                                  "Roughly the direct-fire and approach depth in front of a company battle position", group="c2")
    uxs_per_operator: float = P(4.0, "A-C2-31", "Operator span of control: uncrewed systems one operator can supervise at human-in-the-loop or human-directed control (HOTL systems count A-C2-32 each, autonomous ones 0); beyond the operator pool's capacity, decision latency of HITL/HOTL uncrewed systems grows x demand/capacity", 2.0, 12.0,
                                "Supervisory-control workload limits fan-out to a handful of vehicles per operator unless autonomy carries the load; notional mid value", group="c2")
    hotl_supervision_weight: float = P(0.5, "A-C2-32", "Supervision workload of one human-on-the-loop uncrewed system relative to one HITL system", 0.25, 1.0,
                                       "On-the-loop operators only monitor and veto, so each takes less attention than approving every action; notional", group="c2")
    operator_crew_frac: float = P(0.25, "A-C2-33", "Fraction of a command post's surviving crew (catalog crew) available as uncrewed-system operators", 0.1, 0.5,
                                  "CP crews also run fires, intelligence, sustainment and the commander's battle rhythm; notional", group="c2")
    comms_base_reliability: float = P(0.98, "A-C2-07", "Per-refresh link availability absent EW: each in-range link is up with this probability at each comms-graph refresh (every 120 s, or sooner on a topology event); the draw holds until the next refresh", 0.9, 1.0,
                                      "Tactical networks are not perfectly reliable", group="c2")
    # ---- Autonomy effectiveness ------------------------------------------------------
    autonomy_pd_mult: float = P(1.0, "A-AUT-01", "Detection multiplier for Blue uncrewed systems' onboard autonomy (Red: A-AUT-04)", 0.5, 1.2,
                                "Claimed autonomy performance may not be realised", group="autonomy")
    autonomy_pk_mult: float = P(1.0, "A-AUT-02", "Pk multiplier for Blue uncrewed systems engaging at HOTL/AUTONOMOUS (Red: A-AUT-05)", 0.5, 1.2,
                                "Autonomous target recognition errors reduce effectiveness", group="autonomy")
    uxs_reliability_mult: float = P(1.0, "A-AUT-03", "Multiplier on Blue uncrewed systems' MTBF (Red uncrewed systems use catalog MTBF x 1.0)", 0.4, 1.5,
                                    "Field reliability of new uncrewed systems uncertain", group="autonomy")
    red_autonomy_pd_mult: float = P(1.0, "A-AUT-04", "Detection multiplier for Red uncrewed systems' onboard autonomy", 0.5, 1.2,
                                    "Adversary autonomy performance is as uncertain as Blue's; separate so Blue claims do not move Red", group="autonomy")
    red_autonomy_pk_mult: float = P(1.0, "A-AUT-05", "Pk multiplier for Red uncrewed systems engaging at HOTL/AUTONOMOUS", 0.5, 1.2,
                                    "Adversary autonomous target recognition quality unknown; separate from Blue", group="autonomy")
    uxs_default_mtbf_h: float = P(100.0, "A-AUT-06", "MTBF (operating hours) for an uncrewed platform whose catalog entry gives none", 30, 300,
                                  "Mid-range of the catalog's notional uncrewed MTBF entries (40-200 h); fallback only", group="autonomy")
    # ---- EW / cyber / space ----------------------------------------------------------
    red_ew_jammers: float = P(0.0, "A-EW-11", "Red EW excursion: number of red_ew_vehicle jammers added to an OOB that has no EW element (they follow the main axis like the notional EW platoon)", 0.0, 6.0,
                              "The official package lists no Red jammers (no_red_ew); VALIDATION.md §6.3 asks for one excursion where Red has EW so ew_contested bites. Assumption, not package content; excursion red_ew uses 3", group="cyber_ew")
    owa_swarm_size: float = P(0.0, "A-OWA-01", "Geran-2 drones per wave (0 = waves off: the stock leaves one at a time against tracked units, as before)", 0.0, 30.0,
                              "Scenario Package p.26: swarms of 20-30; excursion geran_swarm uses 25", group="air")
    owa_first_lead_h: float = P(3.0, "A-OWA-02", "First Geran-2 wave leaves this long before H-hour (h)", 0.0, 6.0,
                                "Night strike ahead of the ground attack; the package says nightly swarms, not when", group="air")
    owa_interval_h: float = P(2.0, "A-OWA-03", "Time between Geran-2 waves (h)", 0.5, 12.0,
                              "Four waves of 25 use the 100-drone stock in one night; notional", group="air")
    owa_altitude_m: float = P(100.0, "A-OWA-04", "Geran-2 cruise height above ground in a wave (m)", 60.0, 1000.0,
                              "Low cruise inside the package's 60 m to 5,000 m band (p.26)", group="air")
    owa_terrain_mask: float = P(0.5, "A-OWA-05", "Share of the flat-earth radar horizon left after hills, forest and buildings", 0.25, 1.0,
                                "Low flyers are masked by terrain; notional", group="air")
    owa_engage_cycle_s: float = P(60.0, "A-OWA-06", "Seconds for one air-defence channel to detect, fire at and assess one drone (guns and RF jammers four times faster)", 20.0, 180.0,
                                  "Burst rate during a raid; the hourly catalog rates are sustained averages; notional", group="air")
    owa_hit_prob: float = P(0.65, "A-OWA-07", "Chance that a drone that gets past air defence hits its target", 0.3, 0.9,
                            "CSIS (Feb 2025): Shaheds hit their target less than 10% of the time overall; with roughly 85% shot down that is at most about two thirds of the leakers", group="air")
    owa_unit_cost_usd: float = P(35000.0, "A-OWA-08", "Cost of one Geran-2 for the cost exchange (USD)", 20000.0, 50000.0,
                                 "CSIS (Feb 2025) estimates $35,000 per Shahed; published estimates run $20,000 to $50,000", group="air")
    owa_costly_hold_km: float = P(0.0, "A-OWA-09", "Cheap shots first: interceptors that cost more than the drone hold fire until a Geran-2 group is this close to its target (km); 0 = everything fires as soon as it can", 0.0, 15.0,
                                  "A firing rule Blue could choose; 5 km leaves missiles about 100 s to catch what the cheap layer missed. Notional", group="air")
    red_ew_hold: float = P(0.0, "A-EW-15", "Red EW emission control: 1 = Red jammers wait silent in the main effort's assembly area until the preparatory fires, then follow the lead company and jam once it is within jamming radius; 0 = they start with the battalion HQ and move and jam from the start", 0.0, 1.0,
                           "Jammers that radiate early are located and hit long before the attack (VALIDATION.md §6.1); a planned attack protects them until needed. Used by the Red EW excursions; notional", group="ew")
    ew_intensity_mult: float = P(1.0, "A-EW-01", "Scales the intensity of all jamming zones", 0.5, 2.0,
                                 "Adversary EW capability is uncertain and contested", group="ew")
    jam_comms_effect: float = P(0.6, "A-EW-02", "Link-quality reduction at jamming intensity 1.0", 0.3, 0.9,
                                "Jamming degrades but rarely fully denies links", group="ew")
    jam_link_loss_threshold: float = P(0.35, "A-EW-03", "Link quality below which a remote system is 'lost link'", 0.2, 0.5,
                                       "Control links fail below a quality threshold", group="ew")
    jam_burnthrough: float = P(0.0, "A-EW-12", "Link-budget burn-through: share of the jamming effect on a radio link that scales with (link length / link range)^2, so short links burn through and long links fail first (0 = uniform jamming, the v4 model; 1 = full link budget)", 0.0, 1.0,
                               "Jam-to-signal ratio grows with the square of the transmitter distance (free-space link budget); excursion ew_link_budget. Notional magnitude", group="ew")
    ad_saturation_k: float = P(0.0, "A-EW-13", "Air-defence saturation: an AD/C-UAS shooter's Pk is divided by 1 + k x (excess air threats in range / its tracking channels) (0 = off, the v4 model)", 0.0, 1.0,
                               "Layered air defence loses effectiveness when more threats arrive than it can track (NEXT_STEPS realism item 7); excursion ad_saturation. Notional", group="ew")
    ad_track_channels: float = P(4.0, "A-EW-14", "Simultaneous air tracks one AD/C-UAS platform can handle before saturation (used with A-EW-13)", 1.0, 8.0,
                                 "Short-range systems engage one target at a time but track a few; notional", group="ew")
    gnss_denial_pk_mult: float = P(0.5, "A-EW-04", "Pk multiplier for GNSS-dependent weapons under full GNSS denial", 0.2, 0.9,
                                   "GNSS denial degrades guided effects without alt-PNT", group="ew")
    gnss_denial_speed_mult: float = P(0.85, "A-EW-05", "Speed multiplier for GNSS-dependent navigation under denial", 0.6, 1.0,
                                      "Navigation slows without GNSS", group="ew")
    cyber_attempt_rate_per_h: float = P(0.2, "A-CY-01", "Red cyber attempts per hour per Blue C2 node at intensity 1", 0.05, 0.5,
                                        "Notional cyber tempo", group="cyber")
    cyber_success_prob: float = P(0.25, "A-CY-02", "Probability a cyber attempt succeeds absent cyber defense", 0.1, 0.5,
                                  "Notional", group="cyber")
    cyber_defense_per_team: float = P(0.3, "A-CY-03", "Fractional reduction of enemy cyber success probability per defensive cyber team (multiplicative)", 0.1, 0.5,
                                      "Defensive cyber teams harden and monitor networks; effect size notional", group="cyber")
    cyber_defense_cap: float = P(0.8, "A-CY-04", "Maximum total reduction of enemy cyber success probability from defensive teams", 0.5, 0.95,
                                 "No defense is perfect against a capable cyber adversary", group="cyber")
    emitter_detect_mult: float = P(1.75, "A-EW-06", "Detection multiplier on an actively jamming emitter (RF direction-finding cue)", 1.2, 2.5,
                                   "Jammers are strong RF emitters that ESM/direction finding can locate", group="ew")
    radar_jam_effect: float = P(0.3, "A-EW-07", "Radar detection reduction at jamming intensity 1.0", 0.1, 0.5,
                                "Electronic attack degrades radar detection modestly (abstracted)", group="ew")
    gnss_alt_pnt_mitigation: float = P(0.7, "A-EW-08", "Fraction of the GNSS-denial effect removed for forces with assured alternative PNT", 0.4, 0.9,
                                       "Alternative PNT (inertial, multi-source) reduces but does not remove denial effects", group="ew")
    ew_pre_h_level: float = P(0.25, "A-EW-09", "Red jamming/cyber activity before preparatory fires, as a fraction of full intensity", 0.0, 0.5,
                              "Adversary probes and jams intermittently before the attack; full effort with preparatory fires", group="ew")
    decoy_pk_mult: float = P(0.8, "A-EW-10", "Enemy Pk multiplier against friendly entities inside a dense decoy field", 0.6, 0.95,
                             "Decoys dilute enemy targeting; effect size notional", group="ew")
    space_isr_revisit_h: float = P(2.0, "A-SP-01", "Mean revisit interval of commercial/national space ISR over the AO", 0.5, 6,
                                   "LEO constellations give revisit of ~hours", group="space")
    satcom_availability: float = P(0.95, "A-SP-02", "Baseline SATCOM availability absent jamming", 0.7, 1.0,
                                   "SATCOM is generally available but contested", group="space")
    # ---- Red capability scalers (for ensemble / adaptive Red) --------------------------
    red_uas_mult: float = P(1.0, "A-RED-03", "Scales Red UAS numbers/effectiveness", 0.5, 2.0,
                            "Adversary drone use is a major uncertainty", group="red")
    red_ad_mult: float = P(1.0, "A-RED-04", "Scales Red air-defense/C-UAS effectiveness", 0.5, 1.5,
                           "Adversary AD effectiveness uncertain", group="red")
    red_fires_mult: float = P(1.0, "A-RED-05", "Scales Red indirect fire effectiveness", 0.5, 1.5,
                              "Adversary artillery volume uncertain", group="red")
    red_speed_mult: float = P(1.0, "A-RED-06", "Scales Red movement speed", 0.7, 1.3,
                              "March discipline / road conditions uncertain", group="red")
    # ---- Engineering / obstacles -------------------------------------------------------
    obstacle_delay_s: float = P(1800.0, "A-ENG-01", "Delay imposed by an emplaced obstacle belt on a crossing unit", 600, 3600,
                                "Obstacle breaching takes tens of minutes", group="engineer")
    obstacle_attrition: float = P(0.04, "A-ENG-02", "Fraction of crossing unit lost to an obstacle belt", 0.0, 0.1,
                                  "Abstract obstacle lethality", group="engineer")
    # ---- Logistics ---------------------------------------------------------------------
    resupply_rate_mult: float = P(1.0, "A-LOG-01", "Scales resupply throughput (resupply vehicles and Camp/Port supply points)", 0.5, 1.5,
                                  "Sustainment throughput uncertain", group="logistics")
    battery_turnaround_mult: float = P(1.0, "A-LOG-02", "Scales recharge/turnaround time of uncrewed systems", 0.5, 2.0,
                                       "Charging infrastructure and spares uncertain", group="logistics")
    # ---- Team gap list, 24 Dec (D-055): every default is "off" and leaves the event log unchanged ----
    autonomy_town_buffer_m: float = P(-1.0, "A-ROE-01", "Towns inside the autonomous engagement area are cut out of it, with this margin around each (m): a system in autonomous mode may not fire on a target there, and a munition whose target has moved into one aborts (-1 = off: the whole area counts, as before)", -1.0, 2000.0,
                                      "The area contains five towns; the margin covers the ~1 km accuracy of the digitised map only partly. Excursion town_cutout uses 500 m; notional", group="roe")
    owa_damage_per_hit: float = P(0.0, "A-OWA-10", "Share of a site's remaining capacity (port, fuel, power, comms) destroyed by each Geran-2 hit (0 = hits are counted but do nothing, as before)", 0.0, 0.5,
                                  "A ~50 kg warhead damages part of a port or plant, not all of it; excursion infrastructure_damage uses 0.10. Notional", group="air")
    owa_port_dependence: float = P(0.3, "A-OWA-11", "Share of port throughput that depends on the fuel site, and again on the power site (used only when A-OWA-10 > 0)", 0.0, 0.5,
                                   "Cranes and pumps need power and fuel but have some backup; notional", group="air")
    sof_teams: float = P(0.0, "A-SOF-01", "Red special-forces teams already hiding near the Port and the airport, split evenly (0 = none)", 0.0, 8.0,
                         "The package (p.5) says special forces may already be scouting critical infrastructure; it gives no number. Excursion sof_raids uses 4; team assumption", group="red")
    sof_raid_lead_h: float = P(1.0, "A-SOF-02", "Raids start this long before H-hour (h)", 0.0, 6.0,
                               "Timed with the preparatory fires; notional", group="red")
    sof_sabotage_damage: float = P(0.15, "A-SOF-03", "Share of the site lost per team per 30 min of undisturbed work: port throughput at the Port, parked aircraft and munitions at the airport", 0.0, 0.5,
                                   "A small team with demolition charges; notional", group="red")
    red_strength_mult: float = P(1.0, "A-RED-13", "Multiplies the number of vehicles, guns, aircraft and drones in every Red unit (rounded so that totals per role are right)", 1.0, 3.0,
                                 "Breaking-point test: the package fixes Red's strength, so this is not a forecast", group="red")
    red_hq_loss_delay_min: float = P(0.0, "A-RED-14", "When Red's battalion HQ is destroyed, companies halt, the reserve cannot be committed and Red cannot re-plan for this many minutes (0 = off: only Red decision times double, A-C2-20)", 0.0, 180.0,
                                     "Time for a deputy to take over by radio; excursion red_hq_loss uses 60. Notional", group="red")
    red_support_own_company: float = P(0.0, "A-RED-15", "1 = Red's HQ stays at its assembly area and each company's engineers, observers and guns wait with that company and follow it on its own route; 0 = as in every study up to 23 Dec: from the first minute they all drive to the main effort's route, some of them past Blue's obstacle sites", 0.0, 1.0,
                                       "Found on 24 Dec: Red's HQ drove into Blue's lines and died about 45 min into the battle, 5 h before the attack. The package places each element with its company (pp.11-16). Off so published numbers stay reproducible", group="red")
    red_radio_silence: float = P(0.0, "A-EW-16", "Enemy radio silence: 1 = until H-hour Red command posts, signal vehicles and other emitters stay off the air, Red drones that need a control link stay down, and Red shares its sightings only after the delay A-EW-17 (0 = off)", 0.0, 1.0,
                                 "Emission control before an attack is ordinary practice; asked for by the team", group="ew")
    red_silence_share_delay_s: float = P(1800.0, "A-EW-17", "Extra time for Red to pass on a sighting while it keeps radio silence (runner or cable), in seconds", 300.0, 7200.0,
                                         "The price of silence; notional", group="ew")
    esm_silent_factor: float = P(1.0, "A-EW-20", "Passive radio sensors (ESM) against units that are not transmitting: detection chance x this. 1 = no difference, which is what every study up to 23 Dec used and is a model error (docs/model_notes/cyber_ew.md always said 0); 0 = they see only transmitters", 0.0, 1.0,
                                 "Found on 24 Dec: the engine never told the rule which sensor was looking, so passive sensors saw silent tanks and men on foot at 25-40 km. Kept at 1 so published numbers stay reproducible; excursion esm_emitters_only uses 0, and 0.1 stands for ordinary radio traffic", group="ew")
    lr_jam_intensity: float = P(0.0, "A-EW-18", "Long-range Red jamming of radio and drone links over the area within A-EW-19 of the front-line centre, from the preparatory fires on; the emitter is out of reach (0 = none)", 0.0, 1.0,
                                "The package lists no Red jammer; an uncertain threat, labelled as an assumption. Excursion long_range_jamming uses 0.8", group="ew")
    lr_jam_radius_m: float = P(40000.0, "A-EW-19", "Radius of the long-range jamming (m)", 10000.0, 80000.0,
                               "Covers the front line and the city but not every satellite link; notional", group="ew")
    cyber_order_delay_min: float = P(0.0, "A-CY-05", "While any Blue command post is under a cyber effect, every Blue order, staff decision and human engagement approval takes this many minutes longer (0 = off: only that post's own traffic suffers)", 0.0, 60.0,
                                     "Staff fall back to voice and paper; excursion cyber_real uses 15. Notional", group="cyber")
    cyber_port_cut: float = P(0.0, "A-CY-06", "Port throughput lost while a cyber attack on the port's systems lasts (2 to 12 h); attacks arrive at the rate A-CY-01 and succeed with A-CY-02 (0 = off)", 0.0, 0.8,
                              "The package (p.5) says Torrike's cyber force attacks Arnland's ports; excursion cyber_real uses 0.5. Notional", group="cyber")
    blue_flight_denial: float = P(0.0, "A-AIR-10", "Share of Blue flights that Red aircraft and air defence deny: loitering-munition launches that do not get through and drone sensor time lost (0 = off)", 0.0, 0.9,
                                  "The model otherwise gives Blue drones free use of the air; notional", group="air")
    red_jet_denial: float = P(0.0, "A-AIR-11", "Share of Red glide-bomb and missile strikes by jets that allied fighters stop (0 = off: jets cannot be stopped, as before)", 0.0, 0.9,
                              "Allied fighters are outside the package; notional", group="air")
    uuv_port_damage: float = P(0.0, "A-UUV-01", "Port throughput lost for good when one armed Red underwater drone reaches the berths (0 = unarmed, as the package describes them)", 0.0, 0.5,
                               "Package p.26 says the Haishen is not known to carry weapons, p.19 gives it an attack task; optional worst case, excursion underwater_attack uses 0.25", group="maritime")
    uuv_mine_intensity: float = P(0.0, "A-UUV-02", "Mine danger in the harbour laid by a Red underwater drone that reaches it (0 = none)", 0.0, 1.0,
                                  "Optional worst case, same reason; excursion underwater_attack uses 0.5", group="maritime")
    civ_present: float = P(0.0, "A-CIV-01", "Share of civilians who have not left the combat area (0 = civilians not modelled)", 0.0, 1.0,
                           "Neither the package nor any source says how many leave; excursion civilians uses 0.3", group="civil")
    civ_id_error: float = P(0.05, "A-CIV-02", "Chance that one Blue engagement of a barely identified ground target (track quality 0.5) in a fully populated town hits civilians instead or as well; falls to 0 as quality rises to 1", 0.0, 0.2,
                            "Misidentification is documented but not at a rate that can be used here; notional", group="civil")
    civ_area_harm: float = P(0.1, "A-CIV-05", "Chance that one mortar, artillery or rocket mission on a target in a fully populated town harms civilians, whatever the identification", 0.0, 0.5,
                             "Area weapons cannot be aimed at one vehicle; notional", group="civil")
    civ_pid_quality: float = P(0.0, "A-CIV-03", "Stricter identification: Blue may fire at a ground target only if the track quality is at least this, its own sightings included (0 = the standing rule: 0.5 for shared tracks)", 0.0, 0.95,
                               "A firing rule Blue could choose; it costs shots", group="civil")
    civ_harm_ref: float = P(10.0, "A-CIV-04", "Civilian-harm incidents at which the harm index reaches 63% (index = 1 - exp(-incidents / this))", 2.0, 50.0,
                            "Scale only; the framework gives none", group="civil")
    # ---- Fidelity switches (not sensitivity parameters) ---------------------------------
    aggregate_dt_s: float = Field(default=60.0, description="Aggregate-mode tick (s)")
    entity_dt_s: float = Field(default=10.0, description="Entity-mode tick (s)")
    require_track_to_engage: bool = Field(default=True, description="Shooters need a track (own or shared)")
    # ---- Excursions (resilience runs; not sensitivity parameters) ------------------------
    excursion_blue_cp_loss_h: float = Field(
        default=-1.0, description="If >= 0, the Blue main CP is destroyed at this hour (node-loss resilience excursion)")
    excursion_isr_loss_frac: float = Field(
        default=0.0, description="Fraction of Blue ISR platforms lost at Red H-hour (sensor-attrition excursion)")
    # Loss of one key capability at H-hour (D-055); fractions of what is there, 0 = no loss
    excursion_relay_loss_frac: float = Field(default=0.0, description="Fraction of Blue relays (ground and aerostat) lost at Red H-hour")
    excursion_space_loss: bool = Field(default=False, description="Blue satellite support (imagery and SATCOM) lost from Red H-hour")
    excursion_interceptor_loss_frac: float = Field(default=0.0, description="Fraction of Blue missile and interceptor launchers lost at Red H-hour")
    excursion_strike_loss_frac: float = Field(default=0.0, description="Fraction of Blue attack drones and loitering munitions lost at Red H-hour")
    excursion_red_hq_loss_h: float = Field(default=-1.0, description="If >= 0, Red's battalion HQ stays hidden until this hour and is destroyed then (a number past the end = it survives)")
    task_measures: bool = Field(default=False, description="Record one measure set per key task (kt.*) and the engagement audit (roe.*); observes only")

    @classmethod
    def assumption_table(cls) -> list[dict[str, Any]]:
        rows = []
        for name, f in cls.model_fields.items():
            extra = f.json_schema_extra or {}
            if not isinstance(extra, dict) or "assumption" not in extra:
                continue
            rows.append({"param": name, "default": f.default, "description": f.description, **extra})
        return rows

    @classmethod
    def sensitivity_space(cls) -> dict[str, tuple[float, float]]:
        return {r["param"]: tuple(r["bounds"]) for r in cls.assumption_table()}  # type: ignore[misc]


class Variant(Strict):
    id: str
    name: str
    description: str
    rationale: str
    #: calibration excursion: run only when named, never part of "all" (the robustness ensemble)
    excursion: bool = False
    overrides: dict[str, float | bool] = Field(default_factory=dict)

    @field_validator("overrides")
    @classmethod
    def _known(cls, v: dict[str, Any]) -> dict[str, Any]:
        unknown = set(v) - set(ModelParams.model_fields)
        if unknown:
            raise ValueError(f"unknown ModelParams fields in variant: {sorted(unknown)}")
        return v


class VariantsFile(Strict):
    variants: list[Variant]


# --------------------------------------------------------------------------------------
# Loaders
# --------------------------------------------------------------------------------------


def _read_yaml(path: Path) -> Any:
    with open(path) as f:
        return yaml.safe_load(f)


def load_scenario(path: str | Path | None = None) -> ScenarioSpec:
    if not path:
        from sim.core.scenario_select import default_scenario_id

        sid = default_scenario_id()
        path = sid if sid.endswith((".yaml", ".yml")) else SCENARIO_DIR / f"{sid}.yaml"
    p = Path(path)
    raw = _read_yaml(p)
    return ScenarioSpec.model_validate(raw["scenario"] if "scenario" in raw else raw)


def load_catalog(directory: str | Path | None = None) -> dict[str, PlatformSpec]:
    d = Path(directory) if directory else PLATFORM_DIR
    out: dict[str, PlatformSpec] = {}
    for f in sorted(d.glob("*.yaml")):
        cat = CatalogFile.model_validate(_read_yaml(f))
        for p in cat.platforms:
            if p.id in out:
                raise ValueError(f"duplicate platform id {p.id} in {f.name}")
            out[p.id] = p
    return out


def load_design(path: str | Path) -> ForceDesign:
    p = Path(path)
    if not p.exists():
        from sim.core.scenario_select import default_scenario_id

        lay = DESIGN_DIR / Path(default_scenario_id()).stem / f"{path}.yaml"
        p = lay if lay.exists() else DESIGN_DIR / f"{path}.yaml"
    raw = _read_yaml(p)
    return ForceDesign.model_validate(raw["design"] if "design" in raw else raw)


def list_designs() -> list[str]:
    return sorted(f.stem for f in DESIGN_DIR.glob("*.yaml") if not f.stem.startswith("_"))  # _TEMPLATE etc.


def load_red_oob(scenario: ScenarioSpec) -> RedOOB:
    raw = _read_yaml(SCENARIO_DIR / scenario.red_oob)
    return RedOOB.model_validate(raw["oob"] if "oob" in raw else raw)


def load_coas(scenario: ScenarioSpec) -> dict[str, RedCOA]:
    raw = _read_yaml(SCENARIO_DIR / scenario.red_coas)
    return {c.id: c for c in RedCOAFile.model_validate(raw).coas}


def load_variants(path: str | Path | None = None) -> dict[str, Variant]:
    raw = _read_yaml(Path(path) if path else VARIANTS_FILE)
    return {v.id: v for v in VariantsFile.model_validate(raw).variants}


def load_sources(path: str | Path | None = None) -> dict[str, Source]:
    raw = _read_yaml(Path(path) if path else SOURCES_FILE)
    return {s.id: s for s in SourcesFile.model_validate(raw).sources}


def make_params(variant: Variant | None = None, overrides: dict[str, Any] | None = None) -> ModelParams:
    data: dict[str, Any] = {}
    if variant:
        data.update(variant.overrides)
    if overrides:
        data.update(overrides)
    return ModelParams(**data)
