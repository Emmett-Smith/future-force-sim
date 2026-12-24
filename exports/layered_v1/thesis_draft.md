# THESIS DRAFT: Layered Autonomous Defense

**24 December: several results below no longer hold.** We corrected two errors in our simulator after this was written. See "Start here" for what to change before using any number.

**Draft for the team, not submitted (23 Dec 2026).** First drafted with an AI tool from our simulator's results. The team must check every claim and rewrite it in its own voice. The rules allow 5 to 10 double-spaced pages; this is about 9. Notes in [[double brackets]] are for the team.

## Cover information (Submission Template p. 1)

- Force Design Title: Layered Autonomous Defense
- Team Name: [[Team name]]
- Research Challenge ID: [[Team ID from the registration email]]
- Faculty Adviser: [[Name]]
- Student Point of Contact: [[Name and email]]

<!-- THESIS BODY START -->

## 1. The mission and the problem

From 18 November 2026, Joint Force Next conducts an area defense centered on Camp Oland to deny the enemy's advance and keep friendly access to key terrain [1]. The Scenario Package names the Port of Oland and Oland Airport as key terrain, and its end state requires that Joint Force Next still controls the Camp and the Port with enough capability to keep fighting, that Torrike cannot break through and must retrograde, and that damage to civilians and infrastructure stays limited [1]. The Evaluation Framework scores four conditions: retain key terrain, defeat the Red offensive, preserve Blue combat power, and preserve mission-critical infrastructure, weighted at half the simulation score [2].

The threat is the 1133 Mechanized Infantry Battalion, about 20 miles north of Oland and reconstituting for an offensive to seize the port [1]. It brings T-90M tanks, infantry fighting vehicles and towed artillery, and can call on Zala reconnaissance drones, swarming FPV drones and fully autonomous Geran-2 one-way attack drones; Torrike's cyber force keeps trying to disrupt Arnland's ports [1]. The package lists no Red jammers, but we assume Red can bring some and test against three. Red has four land avenues and the sea (Figure 1). The package's main effort comes down the eastern E20 avenue through Lerum toward the city and Port, and supporting effort 1 attacks down the western E6 through Kungalv to seize the airport [1]; we add the Gota valley road to the city's river crossings and a south-bank variant of E20 to the harbor-mouth bridge as plausible alternatives, and the sea approach is open to maritime drones. The defender's dilemma is that the airport avenue and the main effort diverge: mass on E20 and the airport is exposed. Three features of the problem drive our design:

1. **Red wins by massing at one point.** The answer is to strip that mass away in depth, before contact, on whichever avenue it uses.
2. **The air threat is cheap and numerous.** Expensive interceptors against Geran-class drones lose on cost and run dry.
3. **Oland City lies between Red and the Port.** The rules of engagement allow lethal force only against positively identified Torrike forces, forbid pursuit beyond Arnland's borders, and require distinction under the Law of War [1]. Fires must stay out of the city.

The package sets no budget or personnel cap [1, 2]. To stay honest about affordability we set our own ceilings: $1.5 billion, and 754 people, the size of our earlier crew-heavy design. Costs are order-of-magnitude class estimates, not prices.

## 2. Force design and integration

Layered Autonomous Defense puts machines in the most dangerous places and keeps people where judgment matters. It fields about 910 platforms and munitions, about 830 uncrewed, at about $664 million in our catalog. Our model counts about 400 people: 64 command-post staff, 180 infantry and mechanized soldiers, 89 mortar, rocket and air-defense crews, 64 counter-drone and charging-station crews, and 4 obstacle crews. It does not count those who launch, recover and repair uncrewed systems, so we add a support company of about 190. Two Army and Air Force data points size it: a 22-soldier platoon runs one four-aircraft Shadow system around the clock [13, 14], and a ScanEagle-class system of four aircraft needs two operators and two maintainers per shift [15]. That gives about 66 people for our 12 Group 3 drones and 55 for our 20 Group 2 drones; about 70 more for ground robots, munition launchers and quadcopters are our assumption. The company adds about $35 million, mostly some 70 vehicles at recent Army contract prices [16], for a force of about 590 people and $700 million.

**Table 1. Force by layer (quantities as on CONOPS Slide 1).**

| Layer | Main elements | Control |
|---|---|---|
| Sense | 15 ISR ground robots; 114 quadcopters; 20 Group 2 ISR drones; 12 passive RF sensors; commercial satellite tasking; 12 Group 3 EW drones (each its own airframe with a jamming and direction-finding pod) | Human on the loop; static sensors automatic |
| Strike in depth | 399 small and 186 large loitering munitions; 9 swarm packages; 3 rocket launchers; 12 x 120 mm mortars | Small munitions human in the loop; large on the loop; swarms autonomous in EA EAST only |
| Hold | 30 armed medium ground robots at three obstacle sites; remote obstacle systems; infantry platoon in Oland City; infantry platoon (-) at Oland Airport | Robots mostly on the loop; infantry crewed |
| Reserve | A Company (Mech), 12 infantry fighting vehicles | Crewed; committed by the commander |
| Protect | 3 medium-range air-defense launchers; 22 RF counter-drone teams; 5 low-cost interceptor-drone launchers; 6 patrol USVs; 2 harbor sensors; assured PNT | Air defense automatic within ROE against air threats |
| Sustain, command | 24 resupply robots; 10 charging stations; main, tactical and alternate command posts | Human |

Sensors find Red forward of Phase Line ALPHA and cue the strike layer, which attrits Red in Engagement Area EAST, rural ground away from civilians. Survivors meet obstacles covered by armed robots, which take the first direct-fire contact instead of soldiers. This is the core of the design, and we tested it: replacing the 30 robots with eight infantry squads at the same sites raised average casualties from 4 to 33 per battle. Infantry hold the city, where telling civilians from fighters needs human judgment, and the airport, key terrain that our earlier designs left ungarrisoned.

**Why these systems.** Loitering munitions are the backbone: cheap relative to the vehicles they kill, and able to wait for a target. Switchblade-class systems show both small and anti-armor classes exist today [11, 12]. In Ukraine, tactical drones account for 60-70 percent of damaged and destroyed Russian systems even though most FPV drones fail to reach their targets [8, p. 10], and mechanized attacks into a defense in depth have advanced slowly at very high cost [6]. Counter-drone defense is layered by cost per kill, with medium-range launchers of the class the Army is fielding [9] kept for threats only they can stop.

**Operator workload.** Our simulator assumes one operator can directly supervise four systems, with on-the-loop systems counting half and autonomous ones nothing; beyond that, decisions slow in proportion. At first contact our operators reached about 2.3 times that capacity. Two extra 12-person operations cells halved the average time from detection to strike, but on fresh scenarios did not raise the score or reliably lower casualties, so we kept the leaner force and hold the cells as an option. Air defense and pre-approved strike packages do not wait for an operator.

## 3. Concept of operations

![Figure 1. The concept on the official terrain (CONOPS Slide 2 map): positions, avenues, phase lines and decision points.](submission/slide2_map.png)

*Figure 1. The concept on the official terrain (CONOPS Slide 2 map).*

The concept runs in three phases tied to the Decision Support Matrix (CONOPS Slide 3 and workbook).

**Phase 1, screen and shape (from H-hour).** The sensing belt watches forward of Phase Line ALPHA. Strike systems wait at the Camp and the airfield, mortars and rockets at firing points behind the river. Obstacles are ready but not emplaced, keeping roads open for civilians; patrol boats and harbor sensors watch for maritime drones.

**Phase 2, main defense (Red crosses Phase Line ALPHA).** The commander begins the main defense (DP 1) and the task-force commander activates the obstacle belt on the main axis (DP 7). Loitering munitions and fires attrit Red in Engagement Area EAST; armed robots fight from the obstacle sites. If Red pushes past Phase Line CHARLIE with real strength, the commander commits A Company to block the threatened avenue (DP 2). If the robot belt falls below 40 percent strength, the task-force commander pulls it back to the river (DP 3).

**Phase 3, consolidate (Red stalls).** When Red's attack culminates, the force consolidates and keeps striking Red by fire as it withdraws, stopping at Arnland's border as the ROE require. The reserve counterattacks only to retake a position Red has seized (DP 8). We simulated the alternative: counterattacking automatically once Red fell to 50, 30 or 20 percent strength tied on the official-style plans but, across 40 fresh random plans, raised our casualties from 5 to between 9 and 18 per battle.

**Adapting to what goes wrong.** Some responses are delegated in advance so they happen at machine speed. The nine swarm packages and the six robots on the E20 may engage on their own from the start, but only inside Engagement Area EAST; outside it they need a human on the loop. If jamming leaves fewer than 75 percent of our nodes connected for three minutes, a pre-delegated rule extends that authority to the other armed robots and the large munitions, in the same area, while the commander can veto (DP 4, human on the loop). If ISR coverage of the engagement area drops, drones retask themselves (DP 5). If the main command post is destroyed or cyber-denied, the deputy commander takes over from the alternate post on the southern island (DP 6). Against Geran swarms, missiles hold fire until a drone group is within 5 km of its target, so low-cost interceptor drones engage first (DP 10). In our tests the rule cut interceptor spending per 100-drone attack from about $56 million to $19 million, and no drone reached its target.

**Civilian harm.** We limit it by where we fight. All autonomous engagement is confined to the rural north and east, which we assume is largely evacuated; if it is not, the commander withholds that authority. We also measured where our fire lands: across the eight official-style Red plans, 4.2 percent of our engagements on ground and sea targets fell inside a built-up area, all in one plan and almost all from mortars firing at Red vehicles on city streets. We therefore made Oland City and the surrounding towns a restrictive fire area: no mortar, rocket or loitering-munition fire there without the commander's clearance after positive identification and a collateral-damage estimate (DP 9). Enforced in our simulator, this removed all our indirect fire into the city, with no measurable change in score. This counts where shots land, not civilian casualties, which our model does not estimate.

**Table 2. The Scenario Package's key tasks [1] and how the force meets them.**

| Key task | How | Where shown |
|---|---|---|
| Reconnoiter Red C2, A2AD, fires and maneuver | Forward sensing belt, passive RF sensors that locate emitters, Group 3 EW drones, satellite tasking | Table 1; DP 5 |
| Accelerate targeting; empower strike initiative | Loitering munitions cued by the sensing belt; pre-delegated authority; counter-battery priority for detected Red fires | Sections 2-3; DP 4 |
| Synchronize human, crewed, uncrewed and autonomous systems | One kill chain (sense, strike, hold, reserve) with a stated decision authority for every decision | Section 3; DSM DP 1-10 |
| Protect military and civilian infrastructure | Layered air defense over Camp, Port, fuel and power; missile hold-fire rule | DP 10; Section 3 |
| Prevent damage to civilians | Fires confined to rural ground; restrictive fire area over built-up areas | DP 9; Section 3 |

**A gap we did not model.** The package warns that Torrike special forces may already be scouting critical infrastructure [1]. We did not simulate raids behind our lines; about 160 people of headroom under our ceiling leaves room for a security company at the Camp and Port.

## 4. Evidence, assumptions and analysis

**Method.** We built an open, documented simulator of the official scenario (terrain, Red order of battle, threat matrix), scored against the published Cycle 2 criteria and weights [2] with standard combat-modeling methods [4, 5, 7]; every assumption carries a source or a "notional" label and a tested range (listed in the project repository). ICONS will translate our force its own way, so we treat results as evidence of robustness, not predictions of the official score.

**Guarding against fooling ourselves.** We tuned on one set of random Red plans and seeds and report only sets never used in tuning: fresh random Red plans (axis, timing, routes, swarm size and jamming varied), eight official-style Red courses of action under seven model assumptions (heavier attrition, cautious autonomy, contested EW, stronger sensors, translation loss and others), and a drone-swarm stress set. We compare against our best earlier design on identical plans and seeds.

**Table 3. Results on plans and seeds never used for tuning (our model's score, out of 100).**

| Test | Battles per design | Layered Autonomous Defense | Best earlier design |
|---|---|---|---|
| 100 random Red plans: mean / worst 10% of battles | 200 | 92.6 / 90.5 | 91.8 / 89.0 |
| Same: battles won; airport held | 200 | 200; 200 | 199; 199 |
| 8 Red courses of action x 7 model variants: mean / worst 10% | 168 | 91.5 / 87.8 | 91.3 / 87.4 |
| Night attack with drone swarms and jammers: mean / lowest | 50 | 92.6 / 90.5 | 90.0 / 57.1 |
| Same: our casualties, mean / worst battle | 50 | 5 / 22 | 15 / 275 |
| Harsher assumptions (16 h to prepare positions, Red jammers): mean / lowest | 25 | 88.6 / 74.1 | 88.0 / 73.6 |

*Our design's random-plan, night and harsher-assumption rows include the missile hold-fire rule (DP 10). Giving the earlier design the same rule did not remove its night-attack failures.*

**What the results show.** On ordinary plans the gain is small, under one point. The real gain is in the hardest combined attack: at night, with swarms and jamming, the earlier design broke down in 4 of 50 battles and lost one, while ours never scored below 90.5. The Camp, Port and airport were held in all 200 random-plan battles, though the city's river crossings were lost in one. We also lost one battle of 168 on the official-style plans, a hasty Red attack met with overly cautious autonomy; the earlier design lost the same one. Our design led in six of the seven model variants and trailed by 0.05 points under heavy attrition.

**By avenue.** Average held-out scores by Red's main axis ranged only from 92.1 (E20) to 92.7 (valley), so no avenue is a soft spot. A search for the plan that hurts us most (25 plans) found the package's own main effort launched early; it cut our score to about 91.0, the same as the earlier design.

**Timing and jamming.** Speed hurts us more than darkness. A Red attack two hours into the operation scored 91.0 and cost 14 casualties; the same 02:00 attack a day later scored 93.6 and cost 6, most likely because the defense was set. Early warning and rapid occupation of positions therefore matter most. One honest limit: maximum jamming and cyber barely changed our results, and the network stayed about 97 percent connected, which probably understates them. That is why the concept relies on delegated authority and an alternate command post, not on the network surviving.

**Where it is weaker.** Speed and responsiveness scores two to three points below the earlier design. We traced this to the 60 large loitering munitions we added: longer shots, supervised by a human, take longer from detection to strike. They raised the overall score anyway. Under the harsher assumptions, where positions take 16 hours to prepare instead of four, we average 29 casualties: preparation time is our main vulnerability. Resource efficiency, about 77 of 100, is the weakest criterion for both, and even with the hold-fire rule a swarm costs us about five times what it costs Red.

**Key assumptions.** Detection and kill probabilities, autonomy under jamming and operator span of control are notional and varied across ranges; a simulator built on different assumptions could rank designs differently.

## 5. Feasibility, risks and tradeoffs

**Feasibility.** Loitering munitions, small drones, mortars and rockets are in service. Two classes are not, and we say so. Armed ground robots are the larger risk: the Army stopped development of its Robotic Combat Vehicle in 2025, saying it still needs such robots but objecting to almost $3 million apiece [10]; we budget $4 million. Autonomous swarms are demonstrated, not fielded. So we tested the force without them, on 40 fresh random plans and 15 night attacks. Without swarms the results barely moved, so they are the first thing we would cut. Without the armed robots we still won every battle, but average casualties on the random plans rose from 4 to 10. Autonomous engagement follows DoD Directive 3000.09, with senior review and commanders able to switch it off [3].

**Scalability.** Striking power grows by adding munitions and a few launch crews, not whole companies, and the same layers could defend a second port.

**Risks and how we manage them.**
- *Munitions in a long fight:* a battle used about 170 of our 585 loitering munitions in our tests (at most 198), and no unit ran out of ammunition on the official-style plans. That is roughly three battles of stock; if Red reconstitutes and attacks again, resupply through the port becomes the limit, which is why holding the port matters.
- *Jamming and cyber:* lost-link rules, passive sensors, assured PNT and an alternate command post. A stronger EW threat than we modeled remains a risk.
- *Escalation and ROE:* autonomous strike is fenced to one area and stops at the border.
- *Model risk:* our simulator is not ICONS, so we favored a good worst case over an excellent best case.

**Tradeoffs.** We gave up crewed armor and attack aviation in the main defense. That buys lower casualties and cost, but makes the force depend on munitions and networks and leaves one mechanized company as its only crewed maneuver unit. We moved half the city infantry to the airport, accepting a thinner city garrison to hold named key terrain. We left about $800 million of our ceiling unspent because more of the same did not raise the score; with more we would first buy munitions depth and security forces.

## 6. Conclusion

Layered Autonomous Defense strips Red's mass away in depth with cheap, numerous uncrewed systems, holds key terrain with robots and a few soldiers, keeps fires out of the city, and leaves every decision that commits people to humans. Against 100 enemy plans it was never tuned on, it won every battle and held the Camp, the Port and the airport, and it stood up to the night combined attack that broke our earlier design. Its weaknesses, an early attack, immature ground robots and munitions depth in a long fight, are measured and stated.

<!-- THESIS BODY END -->

## AI Use Disclosure (Submission Template p. 3)

[[Team: state that the team built its simulator with AI coding tools (Claude), that this thesis and abstract were first drafted by an AI tool from the simulator's results and then rewritten and verified by the team, and which tools were used. Edit to match what actually happened.]]

## References (excluded from the page limit)

[[Team: put these in one citation style and check each page reference.]]

1. Vanderbilt Institute of National Security (2026). *Future Force: The Autonomous Warfare Challenge, Scenario Package.* https://www.vanderbilt.edu/national-security/research-challenge/
2. Vanderbilt Institute of National Security (2026). *Future Force: Submission & Evaluation Framework.* Same URL.
3. Office of the Under Secretary of Defense for Policy (2023). *DoD Directive 3000.09, Autonomy in Weapon Systems.* https://www.esd.whs.mil/portals/54/documents/dd/issuances/dodd/300009p.pdf
4. Lanchester, F. W. (1916). *Aircraft in Warfare: The Dawn of the Fourth Arm.* Constable, London.
5. Washburn, A., and Kress, M. (2009). *Combat Modeling.* Springer. https://doi.org/10.1007/978-1-4419-0790-5 (cited for method only)
6. Jones, S. G., and McCabe, R. (2025). *Russia's Battlefield Woes in Ukraine.* CSIS. https://www.csis.org/analysis/russias-battlefield-woes-ukraine
7. Helmbold, R. L. (1971). *Decision in Battle: Breakpoint Hypotheses and Engagement Termination Data (R-772-PR).* RAND.
8. Watling, J., and Reynolds, N. (2025). *Tactical Developments During the Third Year of the Russo-Ukrainian War.* RUSI.
9. Feickert, A. (2026). *The U.S. Army's Indirect Fire Protection Capability System (IF12421).* CRS.
10. Feickert, A. (2025). *The Army's Robotic Combat Vehicle (RCV) Program (IF11876).* CRS.
11. AeroVironment. *Switchblade 300 Block 20.* https://www.avinc.com/solution/switchblade-300-block-20/
12. AeroVironment. *Switchblade 600.* https://www.avinc.com/solution/switchblade-600/
13. Burger, S. (2016). "UAVs Add Safety in Iraq." DVIDS, 1 Nov 2016. https://www.dvidshub.net/news/216336/uavs-add-safety-iraq
14. U.S. Army (2017). *Exhibit R-2, RDT&E Budget Item Justification FY 2018, PE 0305233A RQ-7 UAV* ("The full Shadow system consists of four air vehicles"). https://globalsecurity.org/military/library/budget/fy2018/army-peds/U_0305233A_7_PB_2018.pdf
15. U.S. Air Force. *Scan Eagle* fact sheet. https://www.af.mil/About-Us/Fact-Sheets/Display/article/104532/scan-eagle/
16. Tricomo, S. (2023). "Army announces Joint Light Tactical Vehicle follow-on production award." U.S. Army, 9 Feb 2023 ($8.66 billion for up to 20,682 vehicles and 9,883 trailers, about $0.42 million per vehicle). https://www.army.mil/article/263884
