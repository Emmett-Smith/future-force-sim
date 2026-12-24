# Layered Autonomous Defense: our pick

**Drafts for the team. Nothing here has been submitted.** Deadline: 17 February 2027, 11:59 p.m. Central. Registration closes 1 February.

**The idea:** machines take the first contact, and people hold the ground that matters. Drones and sensors find Red early, loitering munitions break up the attack in the countryside, 30 armed robots hold the three obstacle sites, infantry hold the city and the airport, and one mechanized company waits in reserve. About 590 people and about $700 million in notional costs. The simulator shows 401 people and $664 million because it leaves out the support company that launches and repairs the drones.

## Team to-do

1. **Rewrite the thesis, abstract and script in your own voice.** They were first drafted with AI. Check every claim you keep.
2. **Write the AI-use disclosure.** The rules require it: name the tools and say how they helped.
3. **Decide on the drone swarms.** Cutting them barely changed our results and removes the hardest system to defend to judges. Keeping them shows more ambition.
4. **Fill in the blanks:** team name, team ID (sent after registration), university, faculty adviser, members and roles.
5. **Check the slides in PowerPoint,** then export them as a PDF.
6. **Record the video,** 3 minutes at most.
7. **Check the flagged notes** in [[double brackets]] and the references.

## Key results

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
