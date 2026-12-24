# Cyber and electronic warfare (`sim/domains/cyber_ew/`)

Cyber and EW are modelled as simple, explainable probabilistic modifiers. There is no RF
propagation and no exploit modelling. Both sides use the same mechanics.

## 1. Jamming zones (`EWSystem`, Phase ENVIRONMENT)
- **Who jams.** A jammer is any live platform in the EW category, or tagged `jammer`, that is on an `EW_SUPPORT` mission. Red EW with no mission yet also counts. A jammer is silent under EMCON (runtime tag `emcon`) or while in reserve, returning to base (RTB) or grounded.
- **Zones.** Each jammer projects a **JAMMING_COMMS** zone that degrades the enemy's radios and UAS control links. Red jammers also project a **JAMMING_GNSS** zone. Blue jammers do so only if tagged `jam_gnss`. Zones are centred on the emitter and move with it. They carry `source_entity`, so they disappear when the emitter dies.
- **Radius.** Taken from the platform tag `jam_radius_m:<m>`. Defaults are 10 km on the ground and 20 km in the air (CE-01/02). The GNSS radius is 1.5 × the comms radius (CE-03), or the `gnss_jam_radius_m` tag.
- **Per-platform intensity:** `i = mission intensity × activity(t) × ew_intensity_mult`, clamped to 0..1.
  - Red's mission intensity defaults to the COA's `ew_intensity`.
  - Blue's comes from the mission param, otherwise the `jam_intensity` tag, otherwise 0.6 (CE-04).
- **Red activity(t).** Before preparatory fires it is `ew_pre_h_level` (0.25). During preparatory fires it ramps linearly to 1. From H-hour it is 1. An EW-heavy COA (tag `ew` or ew_intensity ≥ 0.9) is at full effort for the whole preparatory window.
- **Several platforms in one entity:** `I = 1 − (1 − i)^n`. This is the same rule the registry uses for overlapping zones, so aggregate and entity modes agree, and losses reduce the jamming.

## 2. Modifiers
| Channel | Name | Factor |
|---|---|---|
| COMMS | `cyber_ew.jamming` | `q = 1 − jam_comms_effect × I_comms` at the entity, for its side |
| PK_SHOOTER | `cyber_ew.gnss` | weapons with `requires_gnss`: `1 − (1 − gnss_denial_pk_mult) × g` |
| PK_SHOOTER | `cyber_ew.link` | weapons with `requires_link`: `q`; AUTONOMOUS shooters: `1 − 0.5(1 − q)` (CE-05) |
| SPEED | `cyber_ew.gnss_nav` | `gnss_dependent` platforms: `1 − (1 − gnss_denial_speed_mult) × g` |
| DETECT_SENSOR | `cyber_ew.radar_jam` | radar sensors: `1 − radar_jam_effect × I_comms` at the observer |
| DETECT_TARGET | `cyber_ew.emitting` | active jammer: × `emitter_detect_mult` (1.75); ESM sensor vs non-emitting target: 0 |
| PK_TARGET | `cyber_ew.decoy` | inside own-side DECOY zone: `1 − (1 − decoy_pk_mult) × I_decoy` |

- **GNSS denial g.** `g = 1 − (1 − I_jam_gnss)(1 − I_pnt_degraded)`. This includes the space domain's PNT_DEGRADED layer, so GNSS denial is counted in one place only. For Blue with assured alternative PNT (`blackboard["space.alt_pnt"]`) or a platform tagged `alt_pnt`, `g` is multiplied by `1 − gnss_alt_pnt_mitigation` (0.7).
- **Where GNSS and link effects are evaluated.** They are evaluated at the shooter's position. This is a proxy, because the shooter-scope channel does not know the target.
- **Lost link.** `link_loss(world, e)` is true when `q < jam_link_loss_threshold`. It is published at `blackboard["cyber_ew.link_loss"]`.
- **ESM rule.** A passive ESM sensor only detects targets that are radiating. Radiating targets are:
  - active jammers;
  - platforms tagged `emitter` or `rf_emitter`;
  - command posts;
  - platforms with an active radar;
  - uncrewed aircraft (datalinks).

  Anything under EMCON, or tagged `passive`, is silent. **Correction, 24 December (D-055):** the engine never passed the observing sensor to this rule, so in every study up to 23 December ESM sensors also saw silent units. The rule now works through `esm_silent_factor` (A-EW-20): 1 = as in those studies (default), 0 = as written here. It is also exposed as `blackboard["cyber_ew.esm_can_detect"]`.

## 3. Cyber attacks on C2 nodes (`CyberSystem`, Phase C2)
- **Attack tempo:** `T = Σ intensity × platforms` over the attacker's live offensive cyber teams.
  - Red teams are CYBER-category platforms. Their intensity comes from the COA or mission `cyber_intensity`, times activity(t).
  - Blue teams are platforms tagged `offensive_cyber`. Their intensity comes from the `cyber_intensity` tag, default 0.5.
- **Attempts:** each enemy C2 node (C2-category entities grouped by unit) is attempted as a Poisson process with rate `λ = cyber_attempt_rate_per_h × T`.
- **Success probability:** `p = cyber_success_prob × (1 − D)`, where `D = min(cyber_defense_cap, 1 − (1 − cyber_defense_per_team)^n)` for n defensive teams (tag `cyber_defense`).
- **Effect of a success.** The node gets a CYBER_C2 zone. `data.mode` is delay (50%), degrade (35%) or deny (15%) (CE-08). The effect lasts U(30, 120) minutes (CE-09).
  - The zone's `data` also carries `node` (unit id), `entities`, `attacker` and `duration_s`.
  - The c2 domain applies the mode.
  - A NOTE event records the mode.
  - A node that is already affected cannot receive a second effect.
- **Red C2 degradation.** `blackboard["cyber_ew.red_c2_degraded"]` is the worst active mode on any Red C2 node: delay 0.8, degrade 0.6, deny 0.3, and 1.0 when there is no effect (CE-10).
- **Randomness.** One stream per (side, node). Exactly four uniforms are drawn per node per tick, so runs are deterministic.

## 4. Parameters
- **ModelParams (assumption IDs):**
  - A-EW-01..05 and A-CY-01/02 (existing);
  - A-CY-03 `cyber_defense_per_team` 0.3;
  - A-CY-04 `cyber_defense_cap` 0.8;
  - A-EW-06 `emitter_detect_mult` 1.75;
  - A-EW-07 `radar_jam_effect` 0.3;
  - A-EW-08 `gnss_alt_pnt_mitigation` 0.7;
  - A-EW-09 `ew_pre_h_level` 0.25;
  - A-EW-10 `decoy_pk_mult` 0.8.
- **Module constants (notional):** CE-01..CE-11, listed in the `common.py` and `cyber.py` docstrings.
- **Catalog.** All values in `data/platforms/cyber_ew.yaml` are notional, and each carries a rationale.
