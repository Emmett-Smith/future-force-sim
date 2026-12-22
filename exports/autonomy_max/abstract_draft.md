# ABSTRACT DRAFT: Autonomy-Max (uncrewed forward, crewed in depth)

> **DRAFT generated with AI assistance** by `scripts/draft_thesis.py` on 2026-12-21 from the simulator's data. The AI-use disclosure applies. Team: rewrite in your own words and verify every number. Limit: 500 words (Competitor Guide p. 8; Submission Template p. 2). Delete this header before submitting.

> **Word count (generator): 450 / 500.** Counted on the abstract text only, between the ABSTRACT START / END markers (whitespace-separated tokens containing a letter or digit).

<!-- ABSTRACT START -->
Torrike's 1133 Mechanized Infantry Battalion, backed by attack helicopters, glide-bomb strikes and long-range drones, is preparing to seize the Port of Oland. Joint Force Next must hold Camp Oland, the Port and Oland Airport so that reinforcements can still arrive. We propose Autonomy-Max: uncrewed systems take the first contact and a small crewed force waits in depth, built only from systems that are fielded today or could be within five years.

The force has 761 platforms and munitions, 93% of them uncrewed, and only 294 personnel. 32 armed ground robots, supervised by human operators, hold forward positions at the obstacle belts. 86 ISR aircraft, 30 ISR ground robots, space and passive RF sensors find Red early, and 420 loitering munitions, 6 swarm packages and rockets strike it in the rural engagement area before it reaches the city. A mechanized reserve (10 infantry fighting vehicles) and infantry in the city are the only crewed maneuver forces. Layered short- and medium-range air defense and counter-drone systems protect the Camp, the Port and the airport. Uncrewed surface vessels and harbor sensors guard the port. Three command posts, mesh relays, two aerostats and satellite links keep the force connected, and every uncrewed system has a lost-link rule.

The concept has three phases: screen and shape, main defense, and counterattack. Of its 8 decision points, 6 rest with a human commander, including committing the reserve and withdrawing. Lethal force requires positive identification, and only small loitering munitions and autonomous attack swarm packages may engage without a human link, inside the rural engagement area; other armed robots gain that authority there only if the network degrades. No indirect fire goes into the city.

We tested the design in our own Monte Carlo wargame model of the official scenario: 336 runs over eight Red courses of action and seven model variants that bracket how a different simulation might behave. It held the Camp and the Port and stopped Red in 90% of runs, and in at least 71% under every variant, including conservative and generic autonomy parameters, with 20 Blue casualties per run. After we recalibrated Red to stop earlier and advance more slowly, it ranked second of six designs; before, it won only 42% of runs, so its advantage depends on how Red behaves and on our autonomy assumptions. Only our Hybrid Resilient Defense design stayed robust under both calibrations. Most performance parameters are notional, so we treat these results as comparisons between designs, not predictions.

We expect it to succeed because machines, not people, absorb the drone and glide-bomb strikes that dominate this battlefield. The condition is that the uncrewed systems perform at least at our conservative level (P(win) 0.71) and that Red breaks early.
<!-- ABSTRACT END -->

Numbers: study `production_official_v4` (`results/summary/official_v4`), compared with `production_official_v3` for the calibration sentence; design summary from the catalog (notional costs).

> **Team: rewrite in your own words; verify every number.**
