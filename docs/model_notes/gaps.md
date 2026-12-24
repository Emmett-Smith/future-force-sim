# Optional features from the team's gap list (24 December, D-055)

Everything here is **off by default**. With every switch off, the same seeds give the same event logs as before
(checked on 32 battles and pinned in `tests/gaps/test_gap_list.py`). Each switch is a parameter in `ModelParams`, so its
number is listed with a reason in `ASSUMPTIONS.md`. Named cases are in `sim/fidelity/variants.yaml`; design what-ifs are
written `layered_v1+tighten` (`sim/core/design_edits.py`) and never change the design file.

## 1. Two model errors found on the way
| Error | Effect | Correction (off by default) |
|---|---|---|
| Passive radio sensors saw units that were not transmitting. The rule in the cyber/EW note was never applied, because the engine did not tell it which sensor was looking. | Blue's 12 ESM sets and 12 EW aircraft saw silent tanks and men on foot at 25 to 40 km from the first minute. | `esm_silent_factor` = 0 (A-EW-20) |
| Red's HQ and support vehicles all joined the main effort's road from the first minute. | The HQ drove past Blue's obstacle sites and died about 45 minutes in, five hours before the attack. | `red_support_own_company` = 1 (A-RED-15) |

Both together are the variant `model_corrections`. The published studies used neither, so both settings are reported.

## 2. Fix first
- **Autonomous fire near towns** (`autonomy_town_buffer_m`, A-ROE-01). The five towns in EA EAST are cut out of it with a
  margin. A system in autonomous mode may not fire at a target there, and a munition whose target has driven into one
  aborts. Systems with a person in or on the loop are not affected.
- **Autonomy when jammed** (`+tighten`). Every element in autonomous mode holds fire when cut off, and the decision that
  would have released more autonomy takes it back instead.
- **Swarm packages** (`+swarm_fwd`, `+no_swarm`). `el.launched.*` counts what each element launched.

## 3. Close next
- **Port, fuel and power damage** (`owa_damage_per_hit`, `owa_port_dependence`). A site hit h times keeps `(1 - d)^h`.
  Port throughput = port × (1 - 0.3 × fuel lost) × (1 - 0.3 × power lost). `civil.infrastructure_damage_frac` is the
  weighted loss over the four sites; the score takes up to half of the infrastructure condition away for it.
- **Loss of a key capability** at H-hour: `excursion_*_loss*`. Main command post, all relays, satellite support, all
  missile and interceptor launchers, half the attack drones, half the sensors.
- **Special-forces raids** (`sof_teams`). Teams of eight wait about 3 km from the Port or the airport, walk in one hour
  before H-hour and, while alive, unpinned and within 300 m, finish one demolition task per 30 minutes, four at most. At
  the Port a task cuts throughput; at the airport it destroys parked drones and munitions. `+security` adds eight squads.
- **Red strength** (`red_strength_mult`). Every unit, rounded so that totals per role are right.
- **Civilians** (`civ_present`). Nobody is placed on the map. Each Blue shot at a ground target harms civilians with chance
  `civ_present × presence × [civ_id_error × 2(1 - track quality) + civ_area_harm for area fire in a town]`, presence 1 in
  a town, 0.3 within 500 m of a road, 0.05 elsewhere. Index = `1 - exp(-incidents / 10)`. It counts incidents, not people.
- **Support company** (`+support_co`). 190 people, 70 vehicles, $35 million. It is a target; it does not make drones fail less.
- **Key-task measures** (`task_measures`). `kt1.*` to `kt5.*`, see `sim/domains/gaps/measures.py`.

## 4. Added
- **Red HQ destroyed** (`red_hq_loss_delay_min`): companies halt, no reserve, no re-planning for that long.
- **Cyber with effect** (`cyber_order_delay_min`, `cyber_port_cut`), **air contested** (`blue_flight_denial`,
  `red_jet_denial`), **decoys and lasers** (`+decoys`, `+lasers`; lasers weaken with haze and rain).
- **Assumed threats:** armed underwater drones (`uuv_*`; package pp. 19 and 26 disagree) and long-range jamming
  (`lr_jam_*`; the package lists no jammer).
- **Enemy radio silence** (`red_radio_silence`). Until H-hour Red's emitters are off the air and its linked drones are down,
  and Red passes its own sightings on 30 minutes later.

## 5. Not modelled
A misidentified target still counts as fired at. Raiders do not hide again after a task. Cut-off munitions can still only
hit what their own unit sees, so more authority does not help them. Civilians do not move. Damage is not repaired.
