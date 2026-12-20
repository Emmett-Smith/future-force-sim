"""One-flag scenario switch (Wave 3 P0).

Set ``FF_SCENARIO=official`` (or ``notional``, the default, or any scenario id / YAML path) in the
environment and every entry point that does not name a scenario explicitly (CLI tools, MC runner,
sensitivity, optimizer, adaptive Red, API) uses it. ``make ... SCENARIO=official`` sets it too.
Explicit ``scenario_id`` arguments always win.
"""

from __future__ import annotations

import os

ALIASES = {"notional": "oland_notional", "official": "oland_official"}
ENV = "FF_SCENARIO"


def default_scenario_id() -> str:
    v = (os.environ.get(ENV) or "notional").strip()
    return ALIASES.get(v, v)
