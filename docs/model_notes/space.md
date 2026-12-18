# Space domain (effect layers)

Owner: space-domain. Code: `sim/domains/space/`. Constants: `sim/domains/space/params.yaml` (all
notional, each with a one-line rationale). Catalog: `data/platforms/space.yaml`.

The space domain has no combat units. It adds three simple, periodic layers that other domains
use. Blue "buys" a space service by adding an element with that platform id to its force design
(quantity 1 = theatre service; more adds cost only). The builder places the service as a static,
non-targetable entity at CP_MAIN.

| Service (platform id) | Notional cost | Effect |
|---|---|---|
| `blue_space_isr_service` (commercial SAR/EO tasking) | $20M | adds a SAR pass stream (night, all weather), halves Blue revisit, faster reports |
| `blue_pleo_satcom` (proliferated-LEO terminals) | $8M | higher SATCOM availability, shorter outages, lower latency, harder to jam |
| `blue_alt_pnt` (assured / alternative PNT) | $12M | removes most of the GNSS-denial penalty for Blue (applied by cyber-ew) |

## 1. Satellite ISR passes (`space.isr`, SENSING phase)
* **Pass streams.** Each stream has a random start time, then one pass per revisit interval
  (plus or minus 10 %). Blue baseline (national/commercial, optical only): revisit
  T = `space_isr_revisit_h` (A-SP-01, 2 h). The purchased service adds a second stream of SAR
  passes at revisit T, so Blue's combined revisit is T/2. Red: alternating optical/radar passes
  every 2T.
* **Weather.** Optical (EO) imaging needs daylight, a cloud base of at least 1,000 m, and no fog or
  moderate/heavy precipitation. Radar (SAR) works at night and through cloud. In the notional
  November weather only about 3 of 18 baseline EO passes are usable in 36 h, so the SAR service
  is what gives deep-area cueing before Red reaches PL ALPHA.
* **What is seen.** Enemy land vehicle formations (units with 4 or more vehicles, or any moving
  vehicle) and boats on open water. Each pass rolls once per formation:
  `P = pd_mode x pd_mult x concealment(land cover) x (1 - 0.5 x prepared)`, where pd_mode is
  0.7 for EO and 0.6 for SAR.
* **Delay.** A detection becomes a report after downlink and processing: 15–30 min for purchased
  tasking, 30–60 min for baseline, 45–90 min for Red. Blue reports also wait while Blue SATCOM
  reach-back is down. When a report arrives, the side's track is created at the image position
  (about 250 m error), with quality 0.5–0.55. Its `t_first` is the image time (so
  sensor-to-shooter time includes the delay), and its `t_last` and `t_shared` are the arrival
  time. A new track emits `Detected` (sensor `space_sar` / `space_eo`, data `t_image`,
  `latency_s`) and `TrackShared`. A report older than the side's current track is ignored.
* **Replay.** Each pass is a theatre-wide `SPACE_ISR_PASS` zone (8 min) plus a `Note` event
  saying whether the pass was usable and how many vehicles it imaged.

## 2. SATCOM availability (`space.satcom`, ENVIRONMENT phase)
Blue SATCOM is either up or down. It switches like a two-state Markov chain whose long-run up
share equals the target availability A:
`A = A_base x (1 - s x J_cp)`. Here `A_base = satcom_availability` (A-SP-02). With PLEO,
`A_base` becomes `1 - 0.3 x (1 - satcom_availability)`. `J_cp` is the Red comms-jamming
intensity at Blue command posts, and s is 0.5 for legacy terminals or 0.15 for PLEO.
Each tick: `P(down→up) = b = 1 - exp(-dt / mean_outage)` (30 min legacy, 10 min PLEO) and
`P(up→down) = b(1 - A)/A`. Published on the blackboard every tick:
`space.satcom_available` (bool, used by c2-autonomy), `space.satcom_latency_s` (0.6 s legacy,
0.06 s PLEO), `space.satcom_availability`, and `space.pleo_satcom`. Each outage is a
theatre-wide `SATCOM_OUTAGE` zone.

## 3. PNT (`space.pnt`, ENVIRONMENT phase)
* `space.alt_pnt = True` when `blue_alt_pnt` is bought. `space.alt_pnt_residual = 1 -
  gnss_alt_pnt_mitigation` (A-EW-08) is the share of the GNSS penalty that remains (0.3).
* When Red's effective EW effort `coa.ew_intensity x ew_intensity_mult` is 0.7 or more, Red adds
  wide-area counter-PNT. This is one theatre-wide `PNT_DEGRADED` zone on Blue, from
  H-hour − prep_fires_h to H-hour + 6 h, with intensity `0.6 x (e − 0.7)/0.3`, capped at 0.6.
* **Split with cyber-ew (no double counting).** cyber-ew owns GNSS jamming zones and the only
  GNSS Pk and speed modifiers. Those modifiers combine jamming and space degradation as
  `g = 1 − (1 − I_jam)(1 − I_pnt)` and apply the alt-PNT mitigation. The space package
  registers no modifiers.

## Metrics (`RunMetrics.extra`)
`space.satcom_uptime_frac`, `space.satcom_outages`, `space.isr_<stream>` (passes / usable /
detections), `space.isr_new_tracks_<side>`, `space.pnt_degraded_h`.

## Limitations
Theatre-wide footprints (the AO is small compared with imaging swaths). Space reports carry the
image position but the report time as `t_last`, because core drops a track `track_timeout_s`
after `t_last`; staleness is shown only by the lower quality. Red SATCOM is not modelled.
