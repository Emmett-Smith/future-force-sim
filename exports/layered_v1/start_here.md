# Layered Autonomous Defense: our pick

**Drafts for the team. Nothing here has been submitted.** Deadline: 17 February 2027, 11:59 p.m. Central. Registration closes 1 February.

**The idea:** machines take the first contact, and people hold the ground that matters. Drones and sensors find Red early, loitering munitions break up the attack in the countryside, 30 armed robots hold the three obstacle sites, infantry hold the city and the airport, and one mechanized company waits in reserve. About 590 people and about $700 million in notional costs. The simulator shows 401 people and $664 million because it leaves out the support company that launches and repairs the drones.

## Read this before quoting any number (24 December)

While building Avani's gap list we found **two errors in our own simulator, and both made us look better.** Our passive radio sensors could see Red vehicles that weren't transmitting, and Red's headquarters drove into our lines before the attack. With both corrected, the design still has the best average of our designs, but **it no longer wins every battle.** The thesis, abstract, slides and script were written before this and haven't been changed.

The corrected model may be a little harsh, because real vehicles do use their radios. With some radio traffic added back, we won 23 of 24 of the hard test battles, against 16 of 24 without it. Treat the two columns as a range.

| Test of our pick | As in the drafts | Corrected |
|---|---|---|
| Final test: 200 new random Red plans, 600 battles | 93.1, none lost | 89.4, **29 lost** |
| Night attack with swarms and jammers, 50 battles | 92.6, none lost | 87.5, **14 lost** |
| Official-style plans, 168 battles | 91.5, 1 lost | 85.2, **37 lost** |
| Average casualties, final test | 7 | 12 |

"Lost" nearly always means Red crossed our limit line before its attack stalled. We held the Camp and the Port in 598 of the 600 final-test battles.

Two of our other designs lose far fewer battles once corrected: hybrid_resilient none of 600 and autonomy_max two. They cost about twice as much and score 3 to 10 points lower on average.

**Statements in the drafts that need changing**

| The drafts say | What we now find |
|---|---|
| We won every battle on random plans and always held the Camp, Port and airport | Only in the uncorrected model. Corrected: 571 of 600 won, and the Camp, the Port and the airport were each lost twice |
| At night our score never fell below 90.5, and we took 5 casualties against 15 | Corrected: as low as 77.6, and 13 casualties against 16. We lost 14 of 50 and the earlier design lost 15 |
| The big gain over our earlier design is in the worst case | Not supported. The clear gain is the **airport**: we lost it in 2 of 600 battles, the earlier design in 68 |
| An early attack hurts more than darkness | No clear difference once corrected |
| Passive sensors help find Red early in the fight | They find headquarters, radars and drones. Before the attack, they don't find silent tanks |
| 399 small loitering munitions and nine swarm packages wear Red down | They barely fire: from the Camp almost nothing is in range. The 186 large ones do the work |
| If jamming cuts the network, the commander can still veto autonomous fire | Not for a system that is cut off. Under strong jamming we counted 9 to 26 shots per battle that nobody could have stopped |
| We assume the rural area is largely evacuated | Not needed. Keeping autonomous fire 500 m away from the five towns costs nothing |
| The worst plan we could find still scores about 91, and no avenue is a soft spot | That came from 25 tries. With 300, the worst plan scores 86.6. Corrected, it's an **early attack down the Gota valley: 57.7**, and we won only 1 of 12 battles against it |
| Special-forces raids are not modeled | Now modeled. Four teams cost about 45 casualties; a 72-person security unit prevents most of that |
| Lost-link rules and relays make us resilient to jamming | Strong jamming beats us: 1 of 24 won. The Scenario Package lists no such jammer |

**Claims that hold up**

- **Armed robots save lives, more than we said.** Replacing them with infantry raised casualties from 14 to 191 per battle in the corrected model.
- **The cheap-interceptor saving is real:** $56 million down to $19 million per 100 drones, but only with the cheap launchers and the hold-fire rule together.
- **Swarms add nothing we can measure.**
- **At 75% size we still hold the Camp and the Port,** though we win only 11 of 24 hard battles once corrected.

**Decisions for the team**

1. Which model do we quote? We suggest the corrected one, with the older numbers shown as the easier case.
2. How do we stop an early attack down the Gota valley? This is the biggest hole we found.
3. Do we move the small munitions forward, or cut them? Moving them hasn't clearly helped yet.
4. Do we add the security unit? It costs about $5 million.
5. When jammed, do cut-off systems keep firing or hold? Holding removes every shot without a veto, but it cost 15 points in the strong-jamming test.

If the design changes, the final test has to be run again on new plans. All cases are in [section 6.4 of the validation notes](https://github.com/Emmett-Smith/future-force-sim/blob/master/docs/VALIDATION.md).

## Team to-do

1. **Rewrite the thesis, abstract and script in your own voice.** They were first drafted with AI. Check every claim you keep.
2. **Write the AI-use disclosure.** The rules require it: name the tools and say how they helped.
3. **Decide on the drone swarms.** Cutting them barely changed our results and removes the hardest system to defend to judges. Keeping them shows more ambition.
4. **Fill in the blanks:** team name, team ID (sent after registration), university, faculty adviser, members and roles.
5. **Check the slides in PowerPoint,** then export them as a PDF.
6. **Record the video,** 3 minutes at most.
7. **Check the flagged notes** in [[double brackets]] and the references.

## Key results (uncorrected model, 23 December)

These are **our own simulator's scores, not official ones.** The official simulation will translate our force its own way. All of these battles used Red plans and random seeds we never tuned on.

| Test | Battles per design | Our pick | Our best earlier design |
|---|---|---|---|
| 100 random Red plans, average score | 200 | 92.6 | 91.8 |
| Same plans, battles won | 200 | 200 | 199 |
| Official-style Red plans under 7 sets of assumptions, average score | 168 | 91.5 | 91.3 |
| Night attack with drone swarms and jammers, lowest score | 50 | 90.5 | 57.1 |
| Same night attack, average casualties | 50 | 5 | 15 |

**What this supports**

- **On ordinary plans the gain is small,** under one point. Don't claim more.
- **The real gain is in the hardest attack.** At night, with swarms and jamming, the earlier design broke down in 4 of 50 battles and lost one. Ours never scored below 90.5.
- **Machines up front save lives.** Swapping the 30 armed robots for eight infantry squads raised average casualties from 4 to 33 per battle (40 random plans).

**Where it is weak**

- **An early attack hurts most.** Two hours into the operation, before positions are ready, we average 14 casualties instead of 6.
- **Harsher assumptions hurt too.** If positions take 16 hours to prepare and Red has jammers, we average 29 casualties and the score can fall to 74.
- **It is not perfect.** We lost 1 of 168 battles on the official-style plans, and lost the river crossings in 1 of 200 on the random plans. The Camp, the Port and the airport held in all 200.
- **The armed robots don't exist yet.** The Army stopped its own program in 2025. Without them we still won all 55 test battles, but casualties on the random plans rose from 4 to 10.
- **Jamming is our assumption.** The Scenario Package lists no Red jammers, and our model probably understates them.
- **We don't estimate civilian casualties.** We only measured where our fire lands.

The random-plan and night results for our pick include one standing order: missiles hold fire until attack drones are within 5 km of their target. The replay on this site does not include it.

The Results and Compare tabs show our earlier designs only; our pick was tested separately. Every battle behind these numbers is in `results/summary/final_layered_v1/battles.csv` in the [project repository](https://github.com/Emmett-Smith/future-force-sim/blob/master/results/summary/final_layered_v1/battles.csv).
