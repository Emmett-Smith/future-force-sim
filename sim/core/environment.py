"""Weather and daylight timeline (Phase.ENVIRONMENT, system name ``core.environment``).

Plain-language summary
----------------------
* **Weather** is a step function: the scenario lists weather points at hours ``t_h``; the most
  recent point at or before the current time applies (visibility, cloud ceiling, wind,
  precipitation, temperature, sea state).
* **Daylight**: the sun's elevation angle is computed with the NOAA solar-position approximation
  (fractional-year Fourier series for the equation of time and solar declination) from the
  scenario start time + elapsed time, at the AO centre latitude/longitude (scenario georef).
  ``is_night`` is true when the sun is more than 6 degrees below the horizon (end of civil
  twilight) -- the usual threshold for unaided vision.
* A ``Weather`` event (data ``state``) is emitted at the start and whenever precipitation, night
  or the visibility bucket (<1, 1-3, 3-5, 5-10, >=10 km) changes. ``world.env`` always holds the
  current :class:`EnvState`.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sim.core.contracts import EventType, Phase

NIGHT_SUN_ELEV_DEG = -6.0
VIS_BUCKETS_KM = (1.0, 3.0, 5.0, 10.0)


@dataclass(slots=True)
class EnvState:
    t: float = 0.0
    is_night: bool = False
    sun_elev_deg: float = 0.0
    visibility_km: float = 10.0
    ceiling_m: float = 1000.0
    wind_mps: float = 5.0
    precip: str = "none"
    sea_state: int = 3
    temp_c: float = 3.0

    @property
    def visibility_bucket(self) -> int:
        return sum(self.visibility_km >= b for b in VIS_BUCKETS_KM)

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["visibility_bucket"] = self.visibility_bucket
        return d


def solar_elevation_deg(when: datetime, lat_deg: float, lon_deg: float) -> float:
    """Sun elevation (deg) via the NOAA general solar-position approximation (~0.5 deg accuracy)."""
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    u = when.astimezone(UTC)
    doy = u.timetuple().tm_yday
    hours = u.hour + u.minute / 60.0 + u.second / 3600.0
    days_in_year = 366 if (u.year % 4 == 0 and (u.year % 100 != 0 or u.year % 400 == 0)) else 365
    g = 2.0 * math.pi / days_in_year * (doy - 1 + (hours - 12.0) / 24.0)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                       - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    true_solar_min = hours * 60.0 + eqtime + 4.0 * lon_deg
    ha = math.radians(true_solar_min / 4.0 - 180.0)
    lat = math.radians(lat_deg)
    cos_zen = math.sin(lat) * math.sin(decl) + math.cos(lat) * math.cos(decl) * math.cos(ha)
    cos_zen = max(-1.0, min(1.0, cos_zen))
    return 90.0 - math.degrees(math.acos(cos_zen))


def ao_center_lonlat(spec: Any) -> tuple[float, float]:
    """AO centre using the API coordinate formula (sim/api/schema.py)."""
    lat0 = spec.georef.sw_lat + spec.extent.height_m / 2 / 110540
    lon = spec.georef.sw_lon + spec.extent.width_m / 2 / (111320 * math.cos(math.radians(lat0)))
    return lon, lat0


def env_at(spec: Any, t: float) -> EnvState:
    """Pure function: environment state at ``t`` seconds after scenario start."""
    pts = sorted(spec.weather, key=lambda w: w.t_h)
    cur = None
    for w in pts:
        if w.t_h * 3600.0 <= t + 1e-9:
            cur = w
        else:
            break
    if cur is None and pts:
        cur = pts[0]
    lon, lat = ao_center_lonlat(spec)
    elev = solar_elevation_deg(spec.start_time + timedelta(seconds=float(t)), lat, lon)
    st = EnvState(t=float(t), is_night=elev < NIGHT_SUN_ELEV_DEG, sun_elev_deg=round(elev, 3))
    if cur is not None:
        st.visibility_km = float(cur.visibility_km)
        st.ceiling_m = float(cur.ceiling_m)
        st.wind_mps = float(cur.wind_mps)
        st.precip = str(cur.precip)
        st.sea_state = int(cur.sea_state)
        st.temp_c = float(cur.temp_c)
    return st


class EnvironmentSystem:
    """Sets ``world.env`` each tick and emits ``Weather`` events on meaningful changes."""

    name = "core.environment"
    phase = Phase.ENVIRONMENT

    def __init__(self) -> None:
        self._spec: Any = None
        self._last_sig: tuple | None = None

    def setup(self, world: Any) -> None:
        self._spec = getattr(world.scenario, "spec", world.scenario)
        self._last_sig = None
        world.env = env_at(self._spec, float(getattr(world, "t", 0.0)))

    def step(self, world: Any, dt: float) -> None:
        if self._spec is None:
            self.setup(world)
        st = env_at(self._spec, float(world.t))
        world.env = st
        sig = (st.precip, st.is_night, st.visibility_bucket)
        if sig != self._last_sig:
            reason = "initial" if self._last_sig is None else "change"
            self._last_sig = sig
            world.emit(EventType.WEATHER, state=st.as_dict(), reason=reason)
