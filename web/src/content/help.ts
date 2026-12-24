/**
 * Plain-English help dictionary. ONE source of truth reused by every tooltip (<HelpTip k="..."/>),
 * the Glossary drawer and the in-app Help page. Keep entries short: `what` = what it is,
 * `why` = why it matters for the Cycle 2 score (Vanderbilt Evaluation Framework).
 *
 * `glossary: true` entries appear in the Glossary (sorted by term).
 */
export interface HelpEntry {
  term: string;
  what: string;
  why?: string;
  glossary?: boolean;
  /** grouping in the glossary */
  group?: "Concepts" | "Analysis" | "Cycle 2 criteria" | "Mission conditions" | "Workstation";
}

export const HELP: Record<string, HelpEntry> = {
  // ------------------------------------------------------------------ doctrine / concepts
  coa: {
    term: "COA (Course of Action)",
    what: "One complete plan for how a force will fight. Here it usually means a Red (enemy) plan: which axis it attacks on, when, and with what support.",
    why: "The judges' simulation will throw Red plans at your design. A design that only beats one Red COA is fragile.",
    glossary: true,
    group: "Concepts",
  },
  oob: {
    term: "OOB (Order of Battle)",
    what: "The list of units in a force, how many of each, and who commands whom.",
    why: "Your OOB is your force design: it drives cost, crew at risk and every Cycle 2 criterion.",
    glossary: true,
    group: "Concepts",
  },
  flet: {
    term: "FLET (Forward Line of Enemy Troops)",
    what: "The line marking the furthest forward position of enemy forces at the start. Red attacks from beyond it.",
    glossary: true,
    group: "Concepts",
  },
  pl: {
    term: "PL (Phase Line)",
    what: "A named line on the map (PL ALPHA, BRAVO, ...) used to coordinate actions and measure how far Red has advanced.",
    why: "How deep Red gets past the phase lines feeds the Mission Accomplishment score (Red penetration).",
    glossary: true,
    group: "Concepts",
  },
  ew: {
    term: "EW (Electronic Warfare)",
    what: "Using the radio spectrum to attack or protect: jamming radios, drone control links and GPS, or detecting enemy emitters.",
    why: "Red jamming cuts your kill chain and C2. Resilience (10%) measures how well you hold up under it.",
    glossary: true,
    group: "Concepts",
  },
  isr: {
    term: "ISR (Intelligence, Surveillance, Reconnaissance)",
    what: "Sensors that find and track the enemy: drones, radars, satellites, scouts.",
    why: "You cannot shoot what you have not found; ISR drives Speed & Responsiveness and Mission Accomplishment.",
    glossary: true,
    group: "Concepts",
  },
  lm: {
    term: "LM (Loitering Munition)",
    what: "An uncrewed aircraft that flies to an area, waits (loiters), and strikes a target it finds. Modelled only as an abstract effect (probability of kill).",
    glossary: true,
    group: "Concepts",
  },
  ugv: {
    term: "UGV (Uncrewed Ground Vehicle)",
    what: "A robotic ground vehicle, remotely operated or autonomous, used for scouting, carrying or fighting without a crew aboard.",
    why: "Swapping crewed for uncrewed systems lowers crew at risk (Human Risk & Survivability, 15%).",
    glossary: true,
    group: "Concepts",
  },
  cuas: {
    term: "C-UAS (Counter-Unmanned Aircraft Systems)",
    what: "Systems that detect and defeat enemy drones, by jamming (RF) or by shooting them down (kinetic).",
    why: "Red drone swarms are a key threat; without C-UAS your positions get found and hit.",
    glossary: true,
    group: "Concepts",
  },
  kill_chain: {
    term: "Kill chain",
    what: "The sequence find -> fix -> track -> target -> engage -> assess. A sensor must pass a track to a shooter over a working link before the shooter can fire.",
    why: "Faster, more reliable kill chains improve Speed & Responsiveness and Resilience.",
    glossary: true,
    group: "Concepts",
  },
  hitl: {
    term: "HITL / HOTL (Human in / on the loop)",
    what: "HITL: a human must approve each engagement. HOTL: the system acts on its own and a human supervises and can veto. 'Autonomous' means no human approval within the rules of engagement.",
    why: "More autonomy is faster (Speed) but needs good comms and ROE; less autonomy adds decision delay.",
    glossary: true,
    group: "Concepts",
  },
  roe: {
    term: "ROE (Rules of Engagement)",
    what: "Rules for when and against what forces may use weapons, including protected civilian sites.",
    glossary: true,
    group: "Concepts",
  },
  c2: {
    term: "C2 (Command and Control)",
    what: "Command posts, relays and links that pass orders and tracks. If C2 nodes are destroyed or jammed, units act on stale information.",
    glossary: true,
    group: "Concepts",
  },
  autonomy: {
    term: "Autonomy level",
    what: "How much a system decides on its own: teleoperated, human-in-the-loop, human-on-the-loop or autonomous.",
    why: "Trades decision speed against dependence on comms and ROE risk.",
  },
  notional: {
    term: "Notional",
    what: "A made-up but reasonable value used where no public source exists. Every notional value carries a one-line rationale and is listed in ASSUMPTIONS.md.",
    glossary: true,
    group: "Concepts",
  },
  provenance: {
    term: "Provenance",
    what: "Where a number came from: a cited public source (source id + page), a team assumption (inferred, with rationale), or notional.",
    why: "The Evidence, Assumptions & Analysis rubric (Cycle 1, 20 pts) rewards traceable values.",
    glossary: true,
    group: "Concepts",
  },

  // ------------------------------------------------------------------ analysis
  mc: {
    term: "MC (Monte Carlo)",
    what: "Run the same battle many times with different random draws (detections, hits, breakdowns) and look at the spread of outcomes, not just one result.",
    why: "The judges score the average of only 3 runs, so you need to know how much luck moves your score.",
    glossary: true,
    group: "Analysis",
  },
  pwin: {
    term: "P(win)",
    what: "Share of simulated battles where Blue met the win condition (held the key terrain and Red did not break through).",
    why: "Tells you how often the design accomplishes the mission, the 50% criterion.",
    glossary: true,
    group: "Analysis",
  },
  ci: {
    term: "CI (Confidence Interval)",
    what: "A range that likely contains the true average. '95% CI 68-72' means more runs would very likely land the mean in that range.",
    why: "If two designs' CIs overlap a lot, the difference between them may just be luck.",
    glossary: true,
    group: "Analysis",
  },
  mean_score: {
    term: "Mean score",
    what: "Average Cycle 2 total score (0-100) across all simulated runs: the six criteria combined with the published weights.",
    why: "This is the number the judges compute (from 3 runs).",
  },
  three_run_avg: {
    term: "3-run average",
    what: "The judges simulate each design 3 times and average. We resample our runs in groups of 3 to show the spread you should expect. P10 = an unlucky draw (only 10% of 3-run averages are worse).",
    why: "A design with a high mean but a low P10 can lose on a bad day.",
    glossary: true,
    group: "Analysis",
  },
  worst_variant: {
    term: "Worst variant",
    what: "The model-uncertainty variant (e.g. EW-contested, attrition-heavy) where this design scored lowest.",
    why: "Robust designs keep winning when our modelling assumptions are wrong.",
  },
  variant: {
    term: "Variant (model ensemble)",
    what: "An alternative set of model assumptions (heavier attrition, stronger EW, better sensors...). Running all variants hedges against our own modelling errors.",
    glossary: true,
    group: "Analysis",
  },
  robust: {
    term: "Robust",
    what: "Still wins (P(win) >= 50%) in its worst model variant.",
  },
  sobol: {
    term: "Sobol indices",
    what: "A variance-based sensitivity measure: S1 = share of the score's variation caused by one parameter alone; ST = including its interactions with others.",
    why: "Shows which assumptions your result really depends on, the ones judges will probe.",
    glossary: true,
    group: "Analysis",
  },
  oat: {
    term: "OAT (One-At-a-Time) sensitivity",
    what: "Move one parameter to its low and high bound while holding the rest fixed, and see how much the score swings. Shown as a tornado chart.",
    glossary: true,
    group: "Analysis",
  },
  tornado: {
    term: "Tornado chart",
    what: "Horizontal bars, one per assumption, showing the score at its low and high value. Widest bars on top = the assumptions that matter most.",
  },
  pareto: {
    term: "Pareto front",
    what: "The set of designs where you cannot improve one goal (e.g. score) without giving up another (e.g. cost). Designs off the front are beaten on both.",
    why: "Helps pick an affordable design that still scores well (Resource Efficiency, Force Efficiency).",
    glossary: true,
    group: "Analysis",
  },
  sensitivity: {
    term: "Sensitivity analysis",
    what: "Tests how much the result changes when uncertain assumptions change (OAT tornado and Sobol indices).",
    why: "Evidence for the 'treatment of uncertainty' part of the rubric, and for Cycle 3 Q&A.",
  },
  worst_case_red: {
    term: "Worst-case Red",
    what: "An automated search over Red plans (axis, timing, EW, drones) for the one that hurts this design most.",
    why: "Shows your design's real weak spot before the judges do.",
    glossary: true,
    group: "Analysis",
  },
  translation_loss: {
    term: "Translation loss",
    what: "Re-runs a design with its special capabilities downgraded to generic equivalents, as the judges may do when they translate your design into their simulator.",
    why: "Designs that only win thanks to capabilities the judges might not model are risky.",
    glossary: true,
    group: "Analysis",
  },
  fidelity: {
    term: "Fidelity",
    what: "Aggregate = fast unit-level model (for many runs). Entity = slower, every platform simulated (for watching a replay).",
  },
  seeds: {
    term: "Seeds per cell",
    what: "How many random repetitions for each (design x Red COA x variant) combination. More seeds = tighter confidence intervals, longer runtime.",
  },
  resilience_runs: {
    term: "Resilience & scalability runs",
    what: "Extra excursions: lose the main command post, lose ISR, heavier jamming, and 75% / 125% force size. Needed to score criteria 5 and 6 precisely.",
  },
  cost: {
    term: "Force cost",
    what: "Total acquisition cost of the design (unit cost x quantity), against the scenario budget cap.",
    why: "Feeds Resource Efficiency (10%) and Force Efficiency & Scalability (5%).",
  },
  crew_at_risk: {
    term: "Crew at risk",
    what: "Number of people aboard crewed platforms that can be hit.",
    why: "Feeds Human Risk & Force Survivability (15%).",
  },
  decision_matrix: {
    term: "Decision Support Matrix",
    what: "Table of decision points: what triggers each decision, who decides, the options and the default. Required in the submission.",
    glossary: true,
    group: "Concepts",
  },
  aar: {
    term: "AAR (After-Action Review)",
    what: "A plain-language summary of one simulated battle: key moments, losses, when Red culminated.",
    glossary: true,
    group: "Analysis",
  },
  event_log: {
    term: "Event log",
    what: "Every detection, engagement, loss and decision in the replay, in time order. Click a row to jump the replay there.",
  },
  culmination: {
    term: "Culmination",
    what: "The point where the attacker can no longer continue the offensive (losses, suppression, logistics).",
    glossary: true,
    group: "Concepts",
  },

  // ------------------------------------------------------------------ Cycle 2 criteria (Evaluation Framework §4)
  mission_accomplishment: {
    term: "Mission Accomplishment (50%)",
    what: "Degree to which the four victory conditions are achieved: retain key terrain, defeat the Red offensive, preserve Blue combat power, preserve mission-critical infrastructure.",
    why: "Half of the Cycle 2 score.",
    glossary: true,
    group: "Cycle 2 criteria",
  },
  human_risk_survivability: {
    term: "Human Risk & Force Survivability (15%)",
    what: "Personnel casualties and exposure, crewed platform losses, and how much combat capability is preserved.",
    glossary: true,
    group: "Cycle 2 criteria",
  },
  resource_efficiency: {
    term: "Resource Efficiency (10%)",
    what: "Resources committed, consumed or lost relative to the operational effect achieved.",
    glossary: true,
    group: "Cycle 2 criteria",
  },
  speed_responsiveness: {
    term: "Speed & Responsiveness (10%)",
    what: "Detection-to-response timelines and timely defeat of significant threats (sensor-to-shooter time, time to establish the defense, decision latency).",
    glossary: true,
    group: "Cycle 2 criteria",
  },
  resilience: {
    term: "Resilience (10%)",
    what: "Performance after attrition, jamming, C2 degradation or loss of key capabilities.",
    glossary: true,
    group: "Cycle 2 criteria",
  },
  force_efficiency_scalability: {
    term: "Force Efficiency & Scalability (5%)",
    what: "Operational effect relative to force size and resources; how performance changes if the force is smaller or larger.",
    glossary: true,
    group: "Cycle 2 criteria",
  },

  // ------------------------------------------------------------------ Mission Accomplishment conditions
  cond_terrain: {
    term: "Condition 1: Retain Key Terrain",
    what: "Joint Force Next retains effective control of Camp Oland and the Port of Oland.",
    glossary: true,
    group: "Mission conditions",
  },
  cond_defeat: {
    term: "Condition 2: Defeat the Red Offensive",
    what: "Torrike fails to achieve a sustainable breakthrough or seize its objectives and cannot continue the offensive effectively.",
    glossary: true,
    group: "Mission conditions",
  },
  cond_power: {
    term: "Condition 3: Preserve Blue Combat Power",
    what: "Joint Force Next keeps enough combat capability to continue defending Camp Oland and the Port and support follow-on operations.",
    glossary: true,
    group: "Mission conditions",
  },
  cond_infra: {
    term: "Condition 4: Preserve Mission-Critical Infrastructure",
    what: "Camp Oland, the Port of Oland and other designated critical infrastructure remain functional enough to support continued operations.",
    glossary: true,
    group: "Mission conditions",
  },

  // ------------------------------------------------------------------ workstation controls
  step_scenario: {
    term: "1. Scenario",
    what: "Pick the battlefield: the notional practice scenario or the official Vanderbilt Scenario Package version.",
    why: "The official scenario is what the judges will simulate.",
    group: "Workstation",
  },
  step_builder: {
    term: "2. Force Builder",
    what: "Choose or build the Blue force: units, quantities, autonomy, command relationships and starting positions.",
    group: "Workstation",
  },
  step_map: {
    term: "3. Plan on Map",
    what: "See your positions, phase lines, Red approach routes and sensor/air-defense coverage on the map.",
    group: "Workstation",
  },
  step_run: {
    term: "4. Run",
    what: "Simulate. 'Run analysis' tests the current design against every Red plan (a short Monte Carlo). 'Watch one battle' streams a single replay onto the map.",
    group: "Workstation",
  },
  step_results: {
    term: "5. Results",
    what: "Plain-English verdict first, then the score distribution and per-criterion breakdown.",
    group: "Workstation",
  },
  step_compare: {
    term: "6. Compare",
    what: "Put 2-4 designs side by side: scores, criteria, losses, cost and what is different in their composition.",
    group: "Workstation",
  },
  design_tips: {
    term: "Design tips",
    what: "Suggestions generated from the weakest parts of this design's Monte Carlo results: the hardest Red plan, the model variant that hurts most, low-scoring criteria, and how much the judges' 3-run average could swing.",
    why: "Rules of thumb, not proof: change the design, then run the analysis again to see if it helped.",
    group: "Analysis",
  },
  what_if: {
    term: "What-if sliders",
    what: "Move an assumption (drone effectiveness, when Red gives up, obstacle strength, ...) and see the score estimate change instantly. The estimate comes from the sensitivity study: each assumption was run at its low and high value, and the slider interpolates between them, adding the effects together.",
    why: "Quick intuition for which assumptions the result depends on. Combined effects are approximate: confirm with a full run.",
    group: "Analysis",
  },
  story: {
    term: "What happened",
    what: "A short plain-English story of the loaded battle, in chapters: who destroyed what, when Red culminated, which decisions fired. Click a line to jump the map there, or Watch to play a chapter.",
    group: "Workstation",
  },
  step_products: {
    term: "8. Final products",
    what: "Our final design (Layered Autonomous Defense) with its results and the team to-do list, plus the drafts for each design: thesis and abstract drafts, CONOPS slides, the Decision Support Matrix workbook and anticipated judge questions. Read them here or download them.",
    group: "Workstation",
  },
  step_export: {
    term: "7. Export for CONOPS",
    what: "Download figures, the decision matrix and the evidence pack to paste into the Vanderbilt CONOPS shell.",
    group: "Workstation",
  },
  map: {
    term: "Map",
    what: "2D operational map with MIL-STD-2525 symbols, phase lines, objectives and overlays. Toggle layers in the top-right card.",
  },
  globe: {
    term: "3D Globe",
    what: "Theater-scale 3D view: satellites and their sensor footprints, air tracks with altitude, EW/jamming volumes and SATCOM links, synced to the replay clock.",
  },
  space_ew: {
    term: "Space & EW",
    what: "Timelines of satellite access windows, GPS (PNT) accuracy, SATCOM availability and jamming over the battle.",
    why: "Explains why sensors or links dropped out at certain times (Resilience).",
  },
  side_profile: {
    term: "Side profile",
    what: "Altitude vs. range along a line you pick: terrain, radar horizon, drone altitudes and where line of sight is blocked.",
  },
  georef: {
    term: "Georeference",
    what: "Upload a scenario map image and click matching control points to overlay it on the sim map.",
  },
  expert_mode: {
    term: "Expert mode",
    what: "Shows every model parameter with its assumption ID, bounds and source/notional flag, the scenario provenance tags, and lets you override parameters for a replay run.",
    group: "Workstation",
  },
  presets: {
    term: "Layout presets",
    what: "Planner = map + builder. Analyst = results and charts. Space/EW = globe and timelines. Briefing = clean full-screen map for slides.",
    group: "Workstation",
  },
  export_png: {
    term: "Export PNG",
    what: "Saves this view as a high-resolution PNG (2x or 3x) for slides and the CONOPS.",
  },
  run_analysis: {
    term: "Run analysis",
    what: "Runs the current design against every Red COA in the scenario, several random seeds each, then shows Results. Takes about a minute.",
    why: "One click gives you the evidence the Results page summarises.",
  },
  run_picker: {
    term: "Result picker",
    what: "Every Monte Carlo anyone on the team runs is kept on the server. Pick the newest (default), any earlier run (who ran it, when, on which scenario) or a production study.",
    why: "Makes sure you are reading, comparing and exporting the result you think you are, not a teammate's later run.",
    glossary: true,
    group: "Workstation",
  },
  design_save: {
    term: "Save design",
    what: "Stores the design on the server under its ID so it can be run, compared and exported. If that ID already exists you are asked before it is overwritten; comments in the file are kept.",
    why: "Only saved designs can be analysed by the Monte Carlo and shared with the team.",
  },
  design_save_as: {
    term: "Save As",
    what: "Saves a copy under a new ID (letters, digits, _ or -). The original design file is left untouched.",
    why: "Use it to try a variation without losing the design you started from.",
  },
  watch_replay: {
    term: "Watch one battle",
    what: "Streams a single detailed simulation onto the map so you can see what happens (entity fidelity).",
  },
  scenario_switch: {
    term: "Use this scenario",
    what: "Makes this scenario active for the whole workstation: map, runs and Monte Carlo all use it.",
  },
};

export function help(k: string): HelpEntry | undefined {
  return HELP[k];
}

/** Map an MC sub-metric key (criterion__sub) to plain English. */
export const SUBMETRIC_LABEL: Record<string, string> = {
  objective_control: "Key terrain held",
  red_penetration: "Red stopped short of the objectives",
  end_state: "End state achieved",
  friendly_access: "Friendly access kept open",
  red_culmination: "Red offensive culminated",
  personnel_casualties: "Few personnel casualties",
  crewed_platform_losses: "Few crewed platforms lost",
  uncrewed_loss_share: "Losses borne by uncrewed systems",
  combat_power_retained: "Combat power retained",
  force_cost: "Affordable force",
  loss_and_expenditure: "Low losses and expenditure",
  sensor_to_shooter: "Fast sensor-to-shooter",
  time_to_defense: "Defense set in time",
  decision_latency: "Fast decisions",
  comms_uptime: "Comms stayed up",
  kill_chain_completion: "Kill chains completed",
  c2_node_survival: "Command posts survived",
  mission_per_cost: "Mission effect per dollar",
  red_destroyed_per_cost: "Red losses per dollar",
};
