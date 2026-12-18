"""EW zones and modifiers."""

from __future__ import annotations

import pytest

from sim.core.contracts import (
    AutonomyLevel,
    Category,
    EffectKind,
    EffectZone,
    EventType,
    MobilityClass,
    ModChannel,
    SensorKind,
    SensorSpec,
    Side,
    WeaponKind,
    WeaponSpec,
)
from sim.domains.cyber_ew import EWSystem, provide_systems
from sim.domains.cyber_ew import modifiers as M
from sim.domains.cyber_ew.common import DEFAULT_JAM_RADIUS_GROUND_M, GNSS_RADIUS_FACTOR, red_activity


def _zones(w, kind):
    return {z.id: z for z in w.effects.zones(kind)}


def test_red_jammer_projects_comms_and_gnss_zones(h):
    w = h.World(coa=h.coa())
    w.add(h.red_jammer(x=100, y=200))
    w.run([EWSystem()])
    c, g = _zones(w, EffectKind.JAMMING_COMMS)["ew:rew:comms"], _zones(w, EffectKind.JAMMING_GNSS)["ew:rew:gnss"]
    assert c.source_entity == "rew" and c.affects is Side.BLUE and c.center == (100, 200)
    assert c.radius_m == DEFAULT_JAM_RADIUS_GROUND_M and g.radius_m == GNSS_RADIUS_FACTOR * c.radius_m
    assert c.intensity == pytest.approx(0.5)


def test_intensity_scales_with_ew_intensity_mult(h):
    vals = []
    for mult in (0.5, 1.0, 1.5, 2.0, 3.0):
        w = h.World(coa=h.coa(), ew_intensity_mult=mult)
        w.add(h.red_jammer(ew=0.4))
        w.run([EWSystem()])
        vals.append(_zones(w, EffectKind.JAMMING_COMMS)["ew:rew:comms"].intensity)
    assert vals == pytest.approx([0.2, 0.4, 0.6, 0.8, 1.0])


def test_count_combination_and_losses(h):
    w = h.World(coa=h.coa())
    e = w.add(h.red_jammer(count=3))
    sys = EWSystem()
    w.run([sys])
    assert _zones(w, EffectKind.JAMMING_COMMS)["ew:rew:comms"].intensity == pytest.approx(1 - 0.5**3)
    e.health.count = 1
    w.run([sys])
    assert _zones(w, EffectKind.JAMMING_COMMS)["ew:rew:comms"].intensity == pytest.approx(0.5)


def test_zone_moves_and_dies_with_emitter_single_events(h):
    w = h.World(coa=h.coa())
    e = w.add(h.red_jammer())
    sys = EWSystem()
    w.run([sys], n=3)
    e.pos.x = 5000
    w.run([sys])
    assert _zones(w, EffectKind.JAMMING_COMMS)["ew:rew:comms"].center[0] == 5000
    e.health.count = 0
    w.run([sys], n=2)
    assert not w.effects.zones(EffectKind.JAMMING_COMMS) and not w.effects.zones(EffectKind.JAMMING_GNSS)
    started = [ev for ev in w.bus.events if ev.type is EventType.EFFECT_STARTED]
    ended = [ev for ev in w.bus.events if ev.type is EventType.EFFECT_ENDED]
    assert len(started) == 2 and len(ended) == 2  # exactly one start/end per zone


def test_emcon_and_blue_defaults(h):
    w = h.World(coa=h.coa())
    r = w.add(h.red_jammer())
    blue = h.entity("bew", Side.BLUE, h.platform("blue_ew_team", Category.EW, tags=("jammer", "jam_radius_m:8000")),
                    mission=h.red_jammer().mission.__class__(kind=h.red_jammer().mission.kind))
    w.add(blue)
    r.tags.add("emcon")
    w.run([EWSystem()])
    z = _zones(w, EffectKind.JAMMING_COMMS)
    assert "ew:rew:comms" not in z and z["ew:bew:comms"].affects is Side.RED and z["ew:bew:comms"].radius_m == 8000
    assert not w.effects.zones(EffectKind.JAMMING_GNSS)  # Blue does not jam GNSS by default


def test_red_activity_profile(h):
    w = h.World(coa=h.coa(h_hour_h=6, prep_fires_h=1))
    assert red_activity(w, 0) == pytest.approx(0.25)
    assert red_activity(w, 5.5 * 3600) == pytest.approx(0.625)
    assert red_activity(w, 6 * 3600) == 1.0
    w.coa = h.coa(h_hour_h=6, prep_fires_h=2, ew_intensity=1.0, tags=["ew"])
    assert red_activity(w, 4.1 * 3600) == 1.0 and red_activity(w, 3.9 * 3600) == pytest.approx(0.25)


# ------------------------------------------------------------------ modifiers


def _jam(w, kind, i, affects=Side.BLUE):
    w.effects.add(EffectZone(id=f"z{kind.value}{i}", kind=kind, owner=affects.enemy, affects=affects,
                             intensity=i, center=(0, 0), radius_m=1e4))


def test_comms_factor_monotone_and_side_specific(h):
    prev = 1.01
    for i in [0.0, 0.1, 0.3, 0.5, 0.8, 1.0]:
        w = h.World()
        b = w.add(h.entity("b", Side.BLUE, h.platform()))
        r = w.add(h.entity("r", Side.RED, h.platform()))
        _jam(w, EffectKind.JAMMING_COMMS, i)
        f = M.comms_factor(w, b)
        assert f < prev or i == 0.0
        assert f == pytest.approx(1 - 0.6 * i) and M.comms_factor(w, r) == 1.0
        prev = f


def test_gnss_pk_only_requires_gnss_and_alt_pnt(h):
    gw = WeaponSpec(id="g", kind=WeaponKind.INDIRECT, range_m=1e4, requires_gnss=True)
    dw = WeaponSpec(id="d", kind=WeaponKind.DIRECT_FIRE, range_m=2e3)
    w = h.World()
    b = w.add(h.entity("b", Side.BLUE, h.platform()))
    _jam(w, EffectKind.JAMMING_GNSS, 1.0)
    assert M.gnss_pk_factor(w, b, dw) == 1.0
    assert M.gnss_pk_factor(w, b, gw) == pytest.approx(0.5)
    w.blackboard["space.alt_pnt"] = True
    assert M.gnss_pk_factor(w, b, gw) == pytest.approx(1 - 0.5 * 0.3)


def test_link_speed_radar_factors(h):
    lw = WeaponSpec(id="lm", kind=WeaponKind.LOITERING, range_m=2e4, requires_link=True)
    w = h.World()
    b = w.add(h.entity("b", Side.BLUE, h.platform(gnss_dependent=True)))
    a = w.add(h.entity("a", Side.BLUE, h.platform(), autonomy=AutonomyLevel.AUTONOMOUS))
    _jam(w, EffectKind.JAMMING_COMMS, 1.0)
    _jam(w, EffectKind.JAMMING_GNSS, 1.0)
    assert M.link_pk_factor(w, b, lw) == pytest.approx(0.4)
    assert M.link_pk_factor(w, a, lw) == pytest.approx(0.7)
    assert M.gnss_speed_factor(w, b) == pytest.approx(0.85) and M.gnss_speed_factor(w, a) == 1.0
    radar = SensorSpec(kind=SensorKind.AIR_RADAR, range_m=1e4, pd=0.9)
    eo = SensorSpec(kind=SensorKind.EO_IR, range_m=1e4, pd=0.9)
    assert M.radar_jam_factor(w, b, radar) == pytest.approx(0.7) and M.radar_jam_factor(w, b, eo) == 1.0
    assert w.blackboard.get("cyber_ew.link_loss") is None
    provide_systems(w)
    assert w.blackboard["cyber_ew.link_loss"](w, b) is (0.4 < 0.35)
    w.params = w.params.model_copy(update={"jam_comms_effect": 0.9})
    assert w.blackboard["cyber_ew.link_loss"](w, b) is True


def test_emitting_and_esm(h):
    w = h.World(coa=h.coa())
    r = w.add(h.red_jammer())
    quiet = w.add(h.entity("q", Side.RED, h.platform()))
    uas = w.add(h.entity("u", Side.RED, h.platform(mobility=MobilityClass.UAS, crewed=False)))
    esm = SensorSpec(kind=SensorKind.ESM, range_m=3e4, pd=0.6)
    assert M.emitting_factor(w, r) == pytest.approx(1.75) and M.emitting_factor(w, quiet) == 1.0
    assert M.emitting_factor(w, quiet, esm) == 0.0 and M.emitting_factor(w, uas, esm) == 1.0
    r.tags.add("emcon")
    assert M.emitting_factor(w, r, esm) == 0.0


def test_decoy_and_registration(h):
    w = h.World()
    systems = provide_systems(w)
    provide_systems(w)  # idempotent
    assert {s.name for s in systems} == {"cyber_ew.ew", "cyber_ew.cyber"}
    assert "cyber_ew.jamming" in w.modifiers.names(ModChannel.COMMS)
    b = w.add(h.entity("b", Side.BLUE, h.platform()))
    w.add(h.entity("dec", Side.BLUE, h.platform("decoy", tags=("decoy",)), x=100, count=4))
    w.run(systems)
    assert w.modifiers.factor(ModChannel.PK_TARGET, b) == pytest.approx(1 - 0.2 * (1 - 0.5**4))
