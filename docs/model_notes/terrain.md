# Terrain, line of sight, route planning and daylight (sim-core)

Code: `sim/core/terrain.py`, `los.py`, `pathing.py`, `environment.py`, `spatial.py`.
Preview: `docs/evidence/terrain_preview.png`.

## Terrain generator
The Oland area of operations (48 x 36 km) is a grid of 200 m cells. Row 0 is the south edge. The
official Scenario Package map was not available, so the terrain is a **synthetic Baltic-littoral
analogue**. It is generated deterministically from the features and seed in
`scenario/oland_notional.yaml`, so the same scenario always gives the same map.

1. **Sea** lies west of the coast line. Small smooth noise roughens the shore. The harbour inlet at
   the Port of Oland comes from the coast polyline.
2. **Elevation** rises from sea level at the shore to about 60 % of `max_elevation_m` (84 m) at the
   eastern edge. Gentle multi-scale noise (±12 m) is added. Hills (Hogberg, Camp Heights) are
   Gaussian bumps, and the eastern ridge is a Gaussian ridge along a line. River valleys and lake
   basins are carved so that water lies in low ground. The sea is at 0 m. Rivers and lakes sit
   1 m below the land around them. Summits above `max_elevation_m` are softly compressed.
3. **Land cover**: the base is open farmland. About 75 % of each forest polygon is filled with
   natural-looking patches. About 8 % of the remaining open land gets small scattered woods,
   clustered by region. Wetlands, towns, lakes, the sea and the river are painted on top. The river
   is drawn **4-connected**, so it has no diagonal gaps and ground units cannot slip through it.
4. **Roads** come from the scenario road list and get the `road` land-cover class. Where a road
   crosses the river the cell stays road. These cells are the **bridges** (North, Highway, South).
   A bridge can be destroyed later (`destroy_bridge`), which turns its cells back into river.

Every cell's concealment, LOS blocking height, Pk cover factor and speed factor per mobility class
come from the scenario's land-cover table. Speed convention: the factor multiplies the platform's
road speed on road cells and its cross-country speed everywhere else. A factor of 0 means
impassable. The raster is cached in memory and in `results/cache/terrain_*.npz`.

Resulting land cover: about 66 % open, 16 % forest, 2.5 % urban, 11 % sea and lakes, 2 % road.
Highest point: about 155 m (Hogberg).

## Line of sight
We walk along the straight line between observer and target in steps of at most 100 m. At each
step we compare the height of the sight line with the height of the obstacle there:

* obstacle height = ground elevation + land-cover blocking height (forest 18 m, town 12 m) + Earth bulge
* Earth bulge = s·(D−s) / (2·k·R), with the standard 4/3 effective Earth radius (k = 4/3, R = 6371 km)

Ground units are treated as 2 m above ground. The observer's and target's own cells count as bare
ground, so a unit at the edge of a wood can see out. Concealment is a separate factor in the
detection probability. Results are cached by (cell, height band). Because each result is computed
from the quantised values, the cache can never change an outcome.

Typical results on this map: a ground observer sees about 46 % of ground points 1 km away and about
21 % at 2 km. A UAS at 300 m sees about 84 % at 4 km.

## Route planning
Ground and water units use A* on an 8-connected grid. The cost of a cell is the time to cross it,
relative to road speed: 1 / (land-cover speed factor × off-road ratio). The off-road ratio is
1 on roads; elsewhere it is 0.5 for wheeled, 0.7 for tracked and 0.9 for foot (notional planning
proxy). Diagonal moves may not cut the corner of an impassable cell. The heuristic is an
admissible octile distance, so A* returns a least-cost path. Paths are simplified by dropping
collinear cells and are cached by (start cell, goal cell, class).

Aircraft fly straight lines. Boats use water cells only. A start or goal on an impassable cell is
moved to the nearest reachable cell. `follow_route` turns a scenario avenue of approach into a
passable path, with A* between consecutive waypoints. A 31 km tracked route across the map takes
about 1–10 ms to plan.

## Weather and daylight
Weather is a step timeline: the latest scenario weather point applies. The sun's elevation comes
from the NOAA solar-position approximation, evaluated at the AO centre (≈57.06° N, 20.4° E) from
the scenario start time. It counts as **night** when the sun is more than 6° below the horizon
(end of civil twilight). On 18 Nov 2026 the sun rises at about 07:35 and sets at about 15:15 local
time (UTC+1), so a 36 h scenario contains two long nights. A `Weather` event is logged at the start
and whenever precipitation, night/day or the visibility band changes.
