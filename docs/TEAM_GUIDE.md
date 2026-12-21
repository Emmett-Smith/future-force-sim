# Team guide: build and test your own force design

This guide is for teammates who are not coders. You will copy a template, edit it, check it in the
app, run a quick Monte Carlo, and read the results. Allow about 30 minutes the first time.

**One-time setup** (from the repository folder): `make setup`. After that, `make dev` starts the
app. Open http://127.0.0.1:5173 in your browser.

---

## 1. Pick the scenario

There are two versions of the Oland scenario. The app and every command-line tool use the one
named by `FF_SCENARIO`:

| Setting | Scenario | When to use it |
|---|---|---|
| `FF_SCENARIO=official` | `scenario/oland_official.yaml`, built from the Vanderbilt Scenario Package. Red attacks **south** from the FLET. | **Everything for the submission.** |
| `FF_SCENARIO=notional` (the default) | `scenario/oland_notional.yaml`, our earlier synthetic map. Red attacks west. | Comparing with older results only. |

```bash
FF_SCENARIO=official make dev
```

Designs run on both maps, because the official map reuses the notional position ids (`BP_C1`,
`OP_N`, `EA_EAST`, ...). On the official map, NORTH is the west bank (E6 to Oland Airport), CENTRAL is
the Gota valley and the city, and SOUTH is the eastern E20 avenue, which is Red's main effort. The
header of `data/designs/_TEMPLATE.yaml` lists what each position means on the official map. How the
official scenario was built: `docs/SCENARIO_INGEST_CHECKLIST.md`.

## 2. Make your design file

```bash
cp data/designs/_TEMPLATE.yaml data/designs/my_design.yaml
```

Open `my_design.yaml` in any text editor (VS Code, TextEdit in plain-text mode). Then:

1. **Set `id:` to the file name without `.yaml`** (here `my_design`). Use letters, digits, `_` and
   `-` only. Don't start the id with `_` or `user_`.
2. Change `name`, `author`, `description` and `concept`. The concept paragraph flows into the exports
   and the thesis evidence pack, so write it as you would brief it.
3. Edit the `elements` (units): platform, quantity, position, mission, autonomy, lost-link
   behaviour, parent command post. Every field is explained in the template comments.
4. Edit the `decision_points`: trigger, authority, options and default option.
5. Delete anything you don't need. Spelling matters: an unknown field name is an error.

There is no separate "phases" field yet. To model phases, add a decision point with a
`time_elapsed` trigger (for example, "at H+8 push ISR deep") or a `phase_line_crossed` trigger, and
describe the phases in `concept`.

![The design template open in an editor, with the id line highlighted](screenshots/guide_template_id.png)

### The five-year rule (hard constraint)

The Scenario Package (p. 3) requires systems that could reasonably be fielded within five years.
Every Blue platform has a status in `data/fielding.yaml`:

- `fielded` or `near_term`: allowed.
- `near_term` with `contested: true`: allowed, but you get a **warning**. The thesis must justify
  it. Today only `blue_uas_swarm` is contested.
- `beyond_5yr`: an **error**. A design that uses it is rejected. (No platform has this status today.
  If you add a new platform to the catalog, it needs an entry in `data/fielding.yaml`.)

Red platforms (`data/platforms/red*.yaml`) can't be used in a Blue design.

## 3. Check the design in the Force Builder

1. Reload the app page so it picks up your new file.
2. Open the **Force Builder** tab on the left and choose your design from the drop-down list.
3. Read the **live summary**: cost, personnel, percentage uncrewed, platform count, and in budget or
   over budget.
4. Fix everything in the **red box** (errors). Read the **yellow box** (warnings). The messages are
   plain English, for example `element LM_SMALL: lost-link autonomous engagement requires autonomy
   level autonomous_within_constraints` or `unknown named position 'BP_X'`.

You can also build or edit a design entirely in the Force Builder:

- **New** starts an empty design.
- **Import YAML** loads a file from your computer.
- **Export YAML** downloads the design.
- **Save** stores the design as `data/designs/<id>.yaml`, under exactly the ID you typed (no prefix
  is added). If a design with that ID already exists, the app asks before overwriting it.
- **Save As…** stores a copy under a new ID and leaves the original alone. IDs that start with `_`
  are reserved for templates, and the dialog tells you if the name is not allowed.

When the app overwrites an existing file it keeps the comments in it, so you can mix hand edits and
app edits. Tell the team before you overwrite a shared design such as `baseline_balanced`.

![Force Builder with the live summary and an error message; the map shows the planned units](screenshots/guide_builder_error.png)

For a quick check without the app (this checks the file's shape only, not the scenario references):

```bash
.venv/bin/python -c "from sim.core.schemas import load_design; load_design('my_design')"
```

## 4. Run a quick Monte Carlo

**From the UI:** click **4 Run** in the step bar, then **Run analysis**. This runs the design in the
builder against every Red plan, 5 seeds each (about a minute); a progress banner shows at the top
and you land on **Results** when it finishes. For more control, switch to the **Analyst** layout,
open **Monte Carlo detail** on the right, then **Launch Monte Carlo**: tick your design (add
`baseline_balanced` as a yardstick), set Red COAs to `standard`, set Seeds / cell to 6, and launch.
Untick "Include resilience & scalability runs" for a faster first look.

**From a terminal:**

```bash
FF_SCENARIO=official .venv/bin/python -m sim.analytics.montecarlo --designs my_design --coas standard --runs 6 --study my_test
```

This runs your design against the official standard Red plan, under all 5 model variants, with 6
seeds each, plus resilience/scalability excursions. It takes a few minutes. Options:

- `--designs my_design,baseline_balanced` compares two designs.
- `--coas all` tests every Red course of action.
- `--no-resilience` makes the run faster.
- `--variants baseline` runs one model variant only.

Use a new `--study` name for each experiment. A study with an existing name resumes: runs that are
already done are skipped.

## 5. Read the results

- The terminal prints a summary table per design: number of runs, mean score with its 95%
  confidence interval, P(win), the worst model variant, whether the design is "robust", cost, and
  the mean of each scoring criterion (0 to 100). The full results go to
  `results/mc/my_test/summary.json`. The run also updates `results/mc/latest.json`, which the app
  shows.
- In the app, step **5 Results** starts with a plain-English verdict, then P(win), the four Mission
  Accomplishment conditions, the score by Red plan, the per-criterion breakdown and the score
  distribution. **Show technical detail** opens the statistics. Every chart has a **PNG** button
  (2x or 3x).
- Every Monte Carlo result is kept. The **Result** picker at the top of Results and Compare lists
  each saved run with who ran it, when, and on which scenario (the newest is shown by default). If
  a teammate has run something since, pick your own run there. Terminal runs appear too.
- Step **6 Compare** puts 2 to 4 designs side by side (scores, criteria, cost, composition).
- The **Monte Carlo detail** tab (Analyst layout) has breakdowns **By variant** and **By Red COA**.
- The **Decisions** tab shows the decision-support matrix for the CONOPS. The **Export** tab
  produces figures, tables and the evidence pack.

How to read the scores:

- **Compare designs, not absolute numbers.** The model is a representative abstraction. Scores mean
  something relative to other designs under the same assumptions.
- **Look at the worst cases, not only the mean.** Check the worst variant (often `ew_contested`)
  and the worst Red COA.
- **Six seeds is a screening run.** Confirm any conclusion you plan to put in the thesis with more
  runs (20 or more).

![Results: plain-English verdict, P(win) and the Mission Accomplishment conditions](screenshots/05_results_summary.png)

![Compare: up to four designs side by side, best value in each row highlighted](screenshots/06_compare.png)

![The Result picker: every saved run with who ran it, when and on which scenario](screenshots/18_result_picker.png)

## 6. Georeference a map image (optional)

Use this to lay a scenario map, or your own sketch, over the sim map, for example to check positions.

1. Turn on **Expert** (top right), open the **Georeference** tab (left), then **Upload map image
   (PNG/JPG)**. Package map pages are in `scenario/official/maps/`.
2. Click **Add control point**. Click a point on the image, then click the same place on the sim
   map (or type its x/y in metres). Repeat for **at least 3 points** (Affine), or 4 or more for
   Projective. Spread the points out: use corners and far-apart, identifiable features such as
   bridges, the river mouth or the airport.
3. Check the **Resid** column (error per point in metres). Turn on **Preview on map** and adjust the
   opacity.
4. Click **Save overlay**. Saved overlays can be shown, hidden or deleted from the list in the same
   tab.

![Georeference tab with 3 control points and the preview on the map](screenshots/guide_georef.png)

## 7. Write your own Red course of action

Red COAs for the official scenario are in `scenario/red_coas_official.yaml`. To test "what if Red
does X", copy an existing entry, paste it at the end of the file, and change it. Keep the
indentation. The main fields:

| Field | Meaning |
|---|---|
| `id`, `name`, `description` | Unique id (prefix yours with `team_`), short title, one-sentence plan |
| `main_axis` | Route id of the main effort. Official routes: `AA_SOUTH` (eastern E20, the package's main effort), `AA_NORTH` (western E6 to the airport), `AA_CENTRAL` (Gota valley), `AA_SOUTHBANK` (E20 then the harbor-mouth bridge), `AA_LITTORAL` (sea) |
| `force_split` | Route id to fraction of maneuver companies. Must sum to between 0.5 and 1.0; the rest is reserve |
| `reserve_fraction` | Share held in reserve (0 to 0.6) |
| `assignments` | Optional: whole OOB units to a route or `reserve` (unit ids in `scenario/red_oob_official.yaml`, e.g. `R_ME_IFV`, `R_SE1_TK`, `R_SE2_IFV`) |
| `commit_reserve_on` | `main_axis_success`, `follow_and_assume`, `pl:<phase line id>`, or `time:<hours>` |
| `h_hour_h` | Hours after scenario start that Red crosses its line of departure |
| `attack_type`, `prep_fires_h` | `hasty` or `deliberate`; hours of preparatory fires |
| `ew_intensity`, `uas_intensity`, `cyber_intensity`, `maritime_intensity` | 0 to 1 |
| `objective_priority` | e.g. `[OBJ_PORT, OBJ_CAMP, OBJ_AIRPORT, OBJ_CROSSINGS]` |
| `speed_mult`, `feint`, `tags` | Optional |

Only the `official_standard` task organisation comes from the package. Every other COA, including
yours, is a team assumption, so say so in the comment block at the bottom of the file. Check your
edit (fast, runs no simulation):

```bash
.venv/bin/python scripts/ingest_scenario.py check oland_official
```

Then select your COA in the **Red COA & Run** tab, or run `--coas team_my_coa` from the command line.
This file is shared: tell the team before you change existing COAs, because `--coas all` and the
production studies use every COA in it.

## Checklist before you cite a result

- [ ] Ran with `FF_SCENARIO=official`.
- [ ] No errors in the Force Builder; every warning is understood (contested fieldability is
      justified in the thesis).
- [ ] Compared against at least one sample design under the same study settings.
- [ ] Looked at the worst variant and the worst Red COA, not just the mean.
- [ ] Can explain why the design scores the way it does (the judges will ask).
