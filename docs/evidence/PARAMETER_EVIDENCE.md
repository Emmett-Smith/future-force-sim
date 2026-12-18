# Parameter Evidence Digest

This digest lists every model parameter value that is backed by a public source, says what each
source actually supports, and shows how much of the model is still notional. It is written to be
quoted in the thesis and checked by the competition judges.

- Source registry: [`data/sources.yaml`](../../data/sources.yaml). Each entry records the title,
  author or publisher, URL, `verified`, the `accessed` date, and a note on how it was retrieved
  and what it contains.
- Full assumption register (IDs, ranges, rationale, sensitivity): [`ASSUMPTIONS.md`](../../ASSUMPTIONS.md).
- How a value is marked in the data files: each platform in `data/platforms/*.yaml` has a
  `provenance` block. Its `default` entry is usually `{notional: true, rationale: ...}`. A
  `fields` entry such as `endurance_h: {source: <registry id>, note: ...}` overrides the default
  for that one field. That override is what makes a value **cited**; anything without one is
  **notional**.

**Citation policy (no fabricated citations).** A source is cited for a value only if a team
member retrieved it and checked it. The URL was fetched, or the local copy was read, and the
retrieval is recorded in the registry with `verified: true` and an `accessed` date. Anything we
could not retrieve, and any number we could not find in a retrieved source, is used as a
**notional** value with a one-line rationale. It is never presented as fact. Some registry
entries were checked only against bibliographic metadata (Crossref), not their full text. Those
are cited for *method* only, never for numbers (see section 2.3). The test
`tests/docs/test_sources.py::test_evidence_digest_cites_only_verified_sources` enforces two rules
on this file. Every registry id quoted here must exist. Every id quoted above the `NOT VERIFIED`
heading must be `verified: true`.

All registry entries listed below were accessed on 2026-12-18.

## 1. Cited parameter values (field-level `source:` tags in the data files)

Column guide:
- "Registry note" paraphrases what `data/sources.yaml` says the source contains.
- "Catalog note" is the domain agent's quote of the source, from the platform's provenance entry.
- "Model vs source" says whether the model uses the source number as is, converts its units, or
  takes the lower bound of a "+" figure.

### 1.1 Land (`data/platforms/land.yaml`)

| Parameter (platform . field) | Model value | Source | Short title | Registry note (what the source covers) | Catalog note | Model vs source |
|---|---|---|---|---|---|---|
| `blue_spg_155` . `weapons.howitzer_155.range_m` | 30,000 m | `SRC_CRS_R46721` | CRS R46721, Army Long-Range Precision Fires (2021) | Cannon, rocket and missile ranges (30 km cannon, ~40 km Excalibur, 70+ km GMLRS, ~300 km ATACMS) | "Cannon artillery range of about 30 km" | Equal (30 km) |
| `blue_rocket_launcher` . `weapons.guided_rocket.range_m` | 70,000 m | `SRC_CRS_R46721` | CRS R46721 | As above (70+ km GMLRS) | "GMLRS range of 70+ km" | Lower bound of "70+ km" |
| `blue_rocket_launcher` . `weapons.guided_rocket.ammo` | 6 rockets | `SRC_LM_HIMARS` | Lockheed Martin HIMARS product page | Munition load-out and FMTV chassis | "one pod of six GMLRS rockets (or one ATACMS)" | Equal (6) |


### 1.2 Air (`data/platforms/air.yaml`)

| Parameter (platform . field) | Model value | Source | Short title | Registry note (what the source covers) | Catalog note | Model vs source |
|---|---|---|---|---|---|---|
| `blue_uas_g1_quad` . `speed_road_kph`, `speed_xc_kph` | 72 km/h | `SRC_SKYDIO_X10D` | Skydio X10D product page | Max speed, wind, ceiling; endurance **not** stated | "max flight speed 45 mph (= 72 km/h)" | Unit conversion, rounded (45 mph = 72.4 km/h) |
| `blue_uas_g1_quad` . `weather_limits.wind_mps` | 12.8 m/s | `SRC_SKYDIO_X10D` | Skydio X10D product page | As above | "max gust handling 28.6 mph / 46 km/h (= 12.8 m/s)" | Unit conversion, rounded |
| `blue_uas_g1_quad` . `endurance_h` | 0.5 h (30 min) | `SRC_CRS_IF12668` | CRS IF12668, Army Small UAS Programs (2026) | SRR (small quadcopter for platoons) requirement: "weighs less than 5 pounds and is able to fly for 30 minutes"; current SRR selections include the Skydio X10D | "SRR (platoon quadcopter) requirement ... able to fly for 30 minutes (= 0.5 h); a requirement figure, not a measured spec" | Equal (Army requirement value, not a measured spec) |
| `blue_uas_g2_isr` . `endurance_h` | 18 h | `SRC_INSITU_SCANEAGLE` | Insitu ScanEagle product page | MTOW, payload, endurance, ceiling, speed | "endurance 18 hours" | Equal |
| `blue_uas_g3_isr` . `endurance_h` | 14 h (was 12 h notional) | `SRC_TEXTRON_AEROSONDE_FTUAS` | Textron Aerosonde 4.8 HQ FTUAS datasheet | Group 3 FTUAS; runway-independent VTOL; "ENDURANCE 14-hrs", "TAKEOFF WEIGHT 205 lbs", "CEILING >15,000 msl.", "PAYLOAD 30-lb available" | "ENDURANCE 14-hrs" | Equal (value changed to match the source) |
| `blue_uas_g4_male` . `endurance_h` | 25 h | `SRC_GAASI_GRAY_EAGLE` | GA-ASI Gray Eagle product page | Characteristics/performance table (MQ-1C class) | "endurance 25 hr" | Equal |
| `blue_lm_small` . `speed_road_kph`, `speed_xc_kph` | 97 km/h | `SRC_AV_SWITCHBLADE_300_B20` | AeroVironment Switchblade 300 Block 20 page | Range, endurance, speed, weights | "cruise 60+ mph (= 97 km/h)" | Lower bound, unit conversion |
| `blue_lm_small` . `endurance_h` | 0.33 h (20 min) | `SRC_AV_SWITCHBLADE_300_B20` | As above | As above | "endurance 20+ mins (key-features text says ~10-15 min loiter)" | Lower bound of the spec-table figure (the page also gives a shorter loiter figure) |
| `blue_lm_small` . `weapons.lm_small.range_m` | 10,000 m | `SRC_AV_SWITCHBLADE_300_B20` | As above | As above | "range 10+ km (standard antenna; 30 km with extended-range antenna)" | Lower bound, standard antenna |
| `blue_lm_large` . `speed_road_kph`, `speed_xc_kph` | 104 km/h | `SRC_AV_SWITCHBLADE_600` | AeroVironment Switchblade 600 page | Range, endurance, speed, weights, operating altitude | "cruise speed 65+ mph / 104+ km/h" | Lower bound |
| `blue_lm_large` . `endurance_h` | 0.67 h (40 min) | `SRC_AV_SWITCHBLADE_600` | As above | As above | "endurance 40+ mins" | Lower bound |
| `blue_attack_helo` . `crew` | 2 | `SRC_BOEING_AH64E` | Boeing AH-64 Apache page (AH-64E specifications) | Specifications block (crew, speed, ceiling) and fleet counts | "standard crew 2" | Equal |

Air values that mention a source in their notional rationale but are **not** cited:
- `blue_lm_large` weapon range is kept below the forward-pass range figure of
  `SRC_AV_SWITCHBLADE_600`, because no relay is modelled.
- `blue_attack_helo` transit speed is set below the AH-64E maximum level speed from
  `SRC_BOEING_AH64E`.

Both are notional model choices.

### 1.3 Maritime, space, cyber/EW, C2, logistics, Red

None of these has a field-level citation. Every numeric value in `maritime.yaml`, `space.yaml`,
`cyber_ew.yaml`, `c2.yaml`, `logistics.yaml` and `red.yaml` is notional and has a rationale. So
are `sim/domains/maritime/params.yaml` and `sim/domains/space/params.yaml`. The registry holds no
verified source on Red (adversary) equipment. Red values are representative class values for a
notional mechanised battalion and will stay notional unless such sources are added.

### 1.4 Scenario and scoring

| Parameter | Model value | Source | Short title | Registry note | Catalog note | Model vs source |
|---|---|---|---|---|---|---|
| `scenario/oland_notional.yaml` provenance . `start_time` | 2026-11-18 00:00 local | `SRC_FF_COMPETITOR_GUIDE` | Future Force Competitor Guide (local PDF) | p. 5: "Starting on November 18, 2026, Joint Force Next conducts an area defense centered on Camp Oland" | "Date from Guide p. 5; the 00:00 local start hour is a model assumption" | Date equal; start hour notional |

All other scenario items remain NOTIONAL (ASSUMPTIONS.md section 5). The Cycle 2 weights are
supported by the guide but live in code (section 2.1).

## 2. Values supported by verified sources but not tagged with a `source:` field

These values live in code constants or carry a notional tag in YAML. A verified source supports
them, so they can be cited in the thesis. Each is a candidate for a formal tag.

### 2.1 Scenario framing and scoring (competition guide)

The registry says this source is "authoritative for scenario framing, deliverables and Cycle 2
scoring weights only". The checks below were made against the local copy,
`docs/Future_Force_Competitor_Guide.pdf`.

| Item | Model value (location) | Source | What the guide states | Model vs source |
|---|---|---|---|---|
| Cycle 2 top-level weights | 0.50 / 0.15 / 0.10 / 0.10 / 0.10 / 0.05 (`sim/core/contracts.py::CYCLE2_WEIGHTS`; source comment in `sim/analytics/scoring.yaml`) | `SRC_FF_COMPETITOR_GUIDE` | "Cycle 2 - Simulation Evaluation" table: Mission Accomplishment 50%, Human Risk & Force Survivability 15%, Resource Efficiency 10%, Speed & Responsiveness 10%, Resilience 10%, Force Efficiency & Scalability 5% (PDF pp. 11-12) | Equal |

The scenario start date is now tagged with this source (section 1.4).

Sub-metric weights and normalisation anchors (`sim/analytics/scoring.yaml`) are the team's own
notional model.

### 2.2 Structural constants (terrain / environment)

| Constant | Model value (location) | Source | Registry note | Model vs source |
|---|---|---|---|---|
| Effective earth-radius factor for line of sight | k = 4/3 (`sim/core/los.py::K_FACTOR`) | `SRC_NAWCWD_EW_RADAR_HANDBOOK_2013` | Section 2-9 Radar Horizon / Line of Sight: 4/3 earth-radius convention (Distribution A) | Equal |
| Earth radius | 6,371 km (`sim/core/los.py::EARTH_RADIUS_M`) | none | Registry notes do not state the value; treated as representative | Notional constant |
| Sun elevation (day/night) | NOAA solar-position approximation (`sim/core/environment.py`) | `SRC_NOAA_SOLAR_CALC` | Calculators use equations from Meeus, *Astronomical Algorithms*; 0.833 deg sunrise/sunset refraction | Method matches the source. The night threshold of -6 deg (civil twilight) is a model convention that the registry note does not state. |

### 2.3 Method references (no numeric parameter taken)

| Source | Used for | Registry note (scope limits) |
|---|---|---|
| `SRC_LANCHESTER_1916` | Aggregate-fidelity attrition shows Lanchester square-law-like behaviour (`sim/fidelity/aggregate.py`) | Full text retrieved; N-square law stated in section 27, printed p. 48 |
| `SRC_WASHBURN_KRESS_2009` | Combat-modelling method (Lanchester, salvo, search/detection) | Crossref metadata only; full text not read. Cite for method, not numeric values |
| `SRC_HUGHES_1995_SALVO` | Salvo-model method (maritime engagements) | Crossref metadata only; full text not read. Cite for method, not values |
| `SRC_MEARSHEIMER_1989` | Context for the 3:1 attacker:defender rule of thumb | Crossref metadata only; do not quote numbers without reading it |
| `SRC_RAND_RR1253` | Context: public Baltic wargame | Full PDF retrieved. The registry records "time-to-capital and force-size findings" but not the figures, so this digest quotes none |
| `SRC_SALTELLI_2010` | Sobol total-index estimator (via SALib) | Crossref metadata only; full text not read |
| `SRC_SALIB_JOSS_2017` | Sensitivity-analysis software | JOSS page retrieved; citation confirmed |
| `SRC_OPTUNA_2019` | Force-design optimizer software | Crossref record and arXiv abstract retrieved |
| `SRC_DODD_3000_09_2023` | Policy context for human-in/on-the-loop authority levels and ROE gating | Official PDF via Internet Archive capture of the official URL; definitions (Glossary G.2) and policy 1.2. No numeric value |
| `SRC_CRS_IF11150` | Plain-language summary of DoDD 3000.09 | Retrieved directly |

### 2.4 Platform class references (qualitative; no numeric value taken)

These sources appear in platform descriptions or notional rationales to anchor the *class* of a
system. No numeric field cites them.

| Source | Platform(s) | Registry note |
|---|---|---|
| `SRC_LM_JAVELIN` | `blue_atgm_team` | Qualitative (man-portable, fire-and-forget, top attack). No range figure on the page |
| `SRC_CRS_IF11876` | `blue_ugv_armed_medium` | RCV Light/Medium/Heavy weight, size and transportability requirements; reported per-copy cost |
| `SRC_CRS_IF12397` | `blue_shorad` | M-SHORAD Increment 1 armament, battalion size, fielding |
| `SRC_CRS_IF12421` | `blue_mrad` | IFPC Inc 2 interceptors, launcher capacity, FY2026/27 budget |
| `SRC_RTX_COYOTE` | `blue_cuas_kinetic` | Qualitative only; no range/speed/cost figures |
| `SRC_CRS_IF11426` | `blue_cuas_kinetic`, `blue_cuas_rf` | C-UAS programmes, directed-energy power levels, FY2023 spending |

## 3. Notional fraction summary

The counts come from the same rule `sim/analytics/export.py` uses for ASSUMPTIONS.md section 7.
Every numeric leaf of every platform is counted, and a leaf counts as cited only if its
provenance lookup resolves to a `source:`. ASSUMPTIONS.md section 7 lists the share for each
platform.

| Catalog | Platforms | Numeric fields | Cited (resolved) | Notional | Notional share |
|---|---|---|---|---|---|
| air.yaml | 12 | 322 | 15 | 307 | 95.3% |
| land.yaml | 12 | 297 | 3 | 294 | 99.0% |
| maritime.yaml | 6 | 128 | 0 | 128 | 100% |
| red.yaml | 19 | 521 | 0 | 521 | 100% |
| cyber_ew.yaml | 5 | 65 | 0 | 65 | 100% |
| c2.yaml | 4 | 48 | 0 | 48 | 100% |
| logistics.yaml | 3 | 31 | 0 | 31 | 100% |
| space.yaml | 3 | 30 | 0 | 30 | 100% |
| **Total** | **64** | **1,442** | **18** | **1,424** | **98.8%** |

Beyond the catalogs, as of this writing:
- All 55 global `ModelParams` assumptions (ASSUMPTIONS.md section 1) are NOTIONAL.
- So are all 34 domain model constants (section 9), the Red order of battle (section 6) and all
  scenario items (section 5) except the start date.
- The exceptions are the scenario start date and the Cycle 2 top-level weights, both from the
  competition guide (sections 1.4 and 2.1).

**How to read this.** The model is a representative abstraction. Cited values fix the physical
envelope of a few Blue platform classes: speed, endurance, range, crew, load-out. Engagement
probabilities, detection probabilities, attrition coefficients, costs and C2 timings are all
notional. Results should be read as relative design comparisons, not predictions.

## 4. Known inconsistencies (for the owning agents)

1. **Registry notes point to quotes that were never written here.** The entries for
   `SRC_RAND_RR1253`, `SRC_NOAA_SOLAR_CALC` and `SRC_DODD_3000_09_2023` say certain figures or
   passages are "quoted in PARAMETER_EVIDENCE.md". This digest gives only what the registry notes
   themselves record. Before quoting those figures in the thesis, re-read the source and add the
   quote with its location.
2. **Verified entries that are deliberately not cited.** These are verified, but they do not map
   one-to-one onto a catalog field:
   - `SRC_AV_PUMA_3_AE`: a hand-launched fixed-wing small UAS. It is neither the Group 1
     quadcopter class (`blue_uas_g1_quad`) nor the ScanEagle-class Group 2 platform
     (`blue_uas_g2_isr`), and the registry records no figures for it.
   - `SRC_CRS_IF12797`: the per-Group weight, altitude and speed figures are class *bounds*, not
     platform values. They can serve as a consistency check, not a citation.
   - `SRC_CRS_IF12668` MRR/LRR requirements: no catalog platform is MRR- or LRR-class.
   - `SRC_TEXTRON_AEROSONDE_FTUAS` ceiling, takeoff weight and payload: the catalog has no
     service-ceiling, weight or payload field. (`weather_limits.ceiling_m` is a cloud-ceiling
     limit, and `cruise_alt_m` is an operating choice.)
   - `SRC_CRS_IF12094`, `SRC_CRS_R46463`: background only.
   - Candidates that need a re-read first, because the registry lists the topic but not the
     number: ScanEagle speed and ceiling (`SRC_INSITU_SCANEAGLE`), IFPC launcher capacity
     (`SRC_CRS_IF12421`), M-SHORAD Increment 1 armament (`SRC_CRS_IF12397`).

## 5. Highest-priority values to cite next

These are the assumptions with the largest sensitivity swings, from ASSUMPTIONS.md section 1 and
docs/MORNING_REPORT.md section 5. The swing is the one-at-a-time change in overall score (points)
from the low to the high end of the range, for `baseline_balanced` on the standard COA. ST is the
Sobol total index. All eight are notional today. The right-hand column describes the *kind* of
public source to look for. It names no specific document.

| Rank | ID | Parameter | Swing / Sobol ST | Kind of public source to look for |
|---|---|---|---|---|
| 1 | A-AUT-01 | `autonomy_pd_mult` (onboard-autonomy detection multiplier) | -5.4 pts / 0.63 | Public test-and-evaluation summaries (e.g. annual DoD operational test reports) and peer-reviewed or open government studies of automated target detection/recognition performance on uncrewed ISR systems |
| 2 | A-RED-04 | `red_ad_mult` (Red air-defence / C-UAS effectiveness) | -4.6 pts / 0.26 | Public think-tank wargame reports and open analyses of small-UAS losses to air defence and EW in recent conflicts; CRS reports on C-UAS and SHORAD programmes |
| 3 | A-C2-06 | `c2_processing_s` (CP track-processing time) | -3.7 pts / 0.30 | Publicly released Army/joint doctrine on targeting and fire support (call-for-fire and targeting-cycle timelines); public exercise or experiment reports on sensor-to-shooter latency |
| 4 | A-AUT-02 | `autonomy_pk_mult` (autonomous-engagement Pk multiplier) | +3.4 pts / 0.45 | Public T&E reports and open research on autonomous target recognition error rates; policy literature on autonomy in weapon systems for the authority levels (`SRC_DODD_3000_09_2023` gives the definitions, not effect sizes) |
| 5 | A-ATT-03 | `prepared_defense_mult` (Pk vs. dug-in defenders) | -3.0 pts / 0.19 | Open combat-modelling textbooks and historical-analysis literature on defender advantage and posture effects; publicly released doctrine on survivability positions |
| 6 | A-ATT-06 | `unobserved_fire_mult` (fire on stale tracks) | +2.5 pts / 0.00 | Public operations-research literature on target location error and fire effectiveness; open fire-support doctrine on observed vs. unobserved fires |
| 7 | A-DET-01 | `pd_mult` (global detection multiplier) | +2.3 pts | Open search-and-detection theory texts and public sensor-performance summaries (manufacturer data sheets, program fact sheets) |
| 8 | A-EW-06 | `emitter_detect_mult` (jammer detectability) | -2.3 pts | Public EW engineering handbooks and open doctrine on electromagnetic spectrum operations and emitter direction finding (`SRC_NAWCWD_EW_RADAR_HANDBOOK_2013` is verified and may help for propagation basics) |

Highest-yield low-effort step: re-read the registry entries listed at the end of section 4,
item 2, and quote their figures. None of the eight assumptions above has a verified source yet.

## NOT VERIFIED

There are none: all 33 entries in `data/sources.yaml` are `verified: true` (accessed
2026-12-18). Four of them were checked against bibliographic metadata only (Crossref), and their
full text was not read. They are restricted to method citations, as shown in section 2.3.
Anything that could not be retrieved was left out of the registry, and the value it would have
supported stays notional.
