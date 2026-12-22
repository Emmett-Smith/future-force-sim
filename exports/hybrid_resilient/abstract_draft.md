# ABSTRACT DRAFT: Hybrid Resilient Defense (crewed core + uncrewed depth)

> **DRAFT generated with AI assistance** by `scripts/draft_thesis.py` on 2026-12-21 from the simulator's data. The AI-use disclosure applies. Team: rewrite in your own words and verify every number. Limit: 500 words (Competitor Guide p. 8; Submission Template p. 2). Delete this header before submitting.

> **Word count (generator): 487 / 500.** Counted on the abstract text only, between the ABSTRACT START / END markers (whitespace-separated tokens containing a letter or digit).

<!-- ABSTRACT START -->
Torrike's 1133 Mechanized Infantry Battalion, backed by attack helicopters, glide-bomb strikes and long-range drones, is preparing to seize the Port of Oland. Joint Force Next must hold Camp Oland, the Port and Oland Airport so that reinforcements can still arrive. We propose Hybrid Resilient Defense: a crewed combined-arms core wrapped in uncrewed layers of sensing and strike, built only from systems that are fielded today or could be within five years.

The force has 576 platforms and munitions, 76% of them uncrewed, and 754 personnel. Three mechanized infantry companies (32 infantry fighting vehicles) hold battle positions on the avenues of approach. The strongest of them sits on the eastern E20 avenue, where the Scenario Package places Red's main effort. A tank company (14 tanks) and attack helicopters form the reserve. Artillery, rockets and mortars provide fires, and engineers build obstacle belts. In front of and above this core, 59 ISR aircraft and 40 ground robots, some of them armed, watch and hold the approaches. 272 loitering munitions and 3 swarm packages strike Red in the rural engagement area before it reaches crewed positions. Layered short- and medium-range air defense and counter-drone systems protect the Camp, the Port and the airport. Uncrewed surface vessels, coastal missiles and harbor sensors guard the port. Three command posts, mesh relays, one aerostat and satellite links keep the force connected, and every uncrewed system has a lost-link rule.

The concept has three phases: screen and shape, main defense, and counterattack. Of its 8 decision points, 7 rest with a human commander, including committing the reserve and withdrawing. Lethal force requires positive identification, and only small loitering munitions and autonomous attack swarm packages may engage without a human link, inside the rural engagement area; other armed robots gain that authority there only if the network degrades. No indirect fire goes into the city.

We tested the design in our own Monte Carlo wargame model of the official scenario: 336 runs over eight Red courses of action and seven model variants that bracket how a different simulation might behave. It held the Camp and the Port and stopped Red in 98% of runs, and in at least 94% under every variant, including conservative and generic autonomy parameters, with 156 Blue casualties per run. Of the six designs we compared, it was the only one that stayed robust (won at least half its runs in every model variant) both before and after we recalibrated Red to stop earlier and advance more slowly. Uncrewed-heavy designs scored higher after recalibration, but they had failed before it, mainly with degraded autonomy, so their lead depends on how Red behaves. Most performance parameters are notional, so we treat these results as comparisons between designs, not predictions.

We expect it to succeed because it puts people where judgment matters and machines where exposure is highest, and because it still holds if its autonomy performs worse than we assume (P(win) 0.94).
<!-- ABSTRACT END -->

Numbers: study `production_official_v4` (`results/summary/official_v4`), compared with `production_official_v3` for the calibration sentence; design summary from the catalog (notional costs).

> **Team: rewrite in your own words; verify every number.**
