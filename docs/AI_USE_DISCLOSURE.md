# AI-use disclosure (DRAFT for the team to edit and own)

Status: draft, written 20 Dec 2026 by the AI tool it describes. The team must review, correct and
approve the final wording. Items in `[[double brackets]]` are placeholders for the team to fill in.

## 1. What the competition requires

- **Competitor Guide**, section 9 "Sources, AI Use, and Intellectual Property", "Use of Artificial
  Intelligence" (pp. 9-10). Teams may use generative AI "to support research, coding, data analysis,
  writing, visualization, and presentation development". Under the heading **Transparency** (p. 10):
  "teams must disclose substantive uses of generative AI, including the tools used and how they
  contributed." The same section requires **Student Ownership** ("submissions must reflect the team's
  intellectual contributions and design decisions"), **Verification** ("teams must verify
  AI-generated factual claims, citations, technical information, and analytical outputs") and
  **Defense of Work** ("teams must understand and be prepared to explain and defend all aspects of
  their submission").
- **Competitor Guide**, FAQ "How should we disclose AI use?" (p. 13): "Identify any generative AI
  tools used substantively and briefly describe how they contributed. Complete prompt histories are
  not required, nor is disclosure of routine spelling or grammar assistance."
- **Submission Template**, section "AI Use Disclosure" (p. 3): "Identify any generative AI tools used
  substantively in developing the submission and briefly describe how they contributed. Complete
  prompt histories are not required."
- **Student Code of Conduct**, section 3 "Responsible and Transparent Use of Artificial Intelligence"
  (pp. 1-2): "Teams must disclose substantive uses, identify the tools used, and explain how those
  tools contributed to their work. Participants must critically evaluate AI outputs and verify factual
  claims, citations, and technical information against credible sources. AI-generated content does
  not substitute for supporting evidence or student understanding. Teams remain accountable for the
  accuracy, integrity, and defensibility of all submitted content."

Page numbers are the printed page numbers of the PDFs in `scenario/official/`.

## 2. Draft disclosure paragraph (for the Submission Template)

> **AI Use Disclosure.** Our team ([[team member names]]) used Claude Code, Anthropic's agentic
> coding tool running Anthropic Claude large language models, to build the analysis software behind
> this submission. Over several working sessions (18-20 December 2026) and under our direction, the
> tool wrote the Future Force Simulator largely autonomously. The simulator is a Monte Carlo wargame
> model of the Oland defense. Its parts include:
> - the simulation engine and the land, air, maritime, space, cyber/EW and command-and-control models
> - the Red force behaviour and the scoring against the Evaluation Framework
> - the statistics, sensitivity analysis and force-design optimizer
> - the web interface and the test suite
>
> The tool also transcribed the official Scenario Package into machine-readable scenario files. This
> covered digitising unit positions and terrain from the package maps, the Red order of battle and
> courses of action, and Red platform characteristics from the threat matrix. It also searched for
> and retrieved public sources for parameter values, recorded them in a source registry, and drafted
> the software documentation (model reference, assumptions register, this disclosure draft). Every
> numeric parameter is either tied to a public source the tool retrieved or marked as a notional
> assumption with a rationale. We reviewed [[which parts: e.g. the scenario transcription, the key
> parameters, the cited sources]] against the original documents. Our team made the design
> decisions: the force designs we evaluated and propose, the concept of operations, the decision
> points, the scoring choices and the interpretation of results. We can explain and defend the
> model's logic and limitations. [[Describe any AI use in writing the paper, CONOPS slides and video
> itself, e.g. "We used [[tool]] to [[edit / summarise / draft sections X]]; all content was
> reviewed and revised by the team." Or state "No generative AI was used to write the submission
> text."]]

Shorter variant if space is tight:

> We used Claude Code (Anthropic Claude models) to write our simulation software, transcribe the
> Scenario Package into scenario data, gather public parameter sources and draft software
> documentation, under our direction (18-20 Dec 2026). Force designs, CONOPS, decision points and
> conclusions are the team's. We verified the scenario data, key parameters and sources against the
> originals. [[AI use in the written submission itself.]]

## 3. What the team must verify personally before submission

The AI did this work. Under the Verification and Defense of Work rules, the team is accountable for
it. Each item below needs a named teammate to check it and sign it off.

| # | Item | Where | What to check | Checked by / date |
|---|---|---|---|---|
| 1 | **Digitised map positions** (coastline, rivers, towns, roads, bridges, FLET, Red assembly areas, Blue battle positions) | `scenario/oland_official.yaml`, map renders in `scenario/official/maps/` | Overlay the package map with the app's **Georeference** tab and confirm that each feature and unit start point is where the package shows it. The digitising is stated to be good to about 1 km. | [[ ]] |
| 2 | **The 86 m/px map scale** | header of `scenario/oland_official.yaml`; DECISIONS.md D-029; ASSUMPTIONS.md section 10 | The package maps have no scale bar. The scale (86 m per 150-dpi pixel) was inferred by georeferencing the imagery, which shows the Gothenburg coastline under fictional names, from two identifiable features. Re-measure one or two known distances. Every distance, speed-to-objective and sensor coverage result depends on this. | [[ ]] |
| 3 | **Red platform values** | `data/platforms/red_official.yaml`, `scenario/red_oob_official.yaml` | Values the package states (speeds, ranges, crews, quantities, task organisation, pp. 9-27) match the package. Values marked notional (Pk, signatures, costs) are labelled as assumptions in the thesis, not presented as facts. The unit totals add up. | [[ ]] |
| 4 | **Red courses of action** | `scenario/red_coas_official.yaml` | Only `official_standard`'s task organisation is from the package. H-hour, intensities and all other COAs are team assumptions. Are they reasonable and labelled as such? | [[ ]] |
| 5 | **Scoring profile choices** | `sim/analytics/scoring.yaml` (`eval_framework_2026`); DECISIONS.md D-033 | The framework does not rank the four mission conditions. The equal 0.25 weights, the 10% personnel-exposure term in Human Risk, and the normalisation references are our choices. Can we defend them? Do the conclusions survive a different weighting (`sim/analytics/rescore.py`)? | [[ ]] |
| 6 | **Five-year fieldability classifications** | `data/fielding.yaml`; DECISIONS.md D-034 | Each Blue platform's `fielded` / `near_term` status and rationale, especially the `contested` swarm and every `assumption: true` entry. These are team judgements that judges may challenge. | [[ ]] |
| 7 | **Cited sources** | `data/sources.yaml`, `docs/evidence/PARAMETER_EVIDENCE.md` | Spot-check that each source used in the thesis exists, that the URL works, and that the quoted number appears where the registry says. Cite only `verified: true` entries. | [[ ]] |
| 8 | **Model limits** | `docs/MODEL_REFERENCE.md`, `ASSUMPTIONS.md` | Every teammate can explain in plain language how detection, attrition, C2 and scoring work, and what the model leaves out. | [[ ]] |

## 4. Notes for the team

- The simulator includes an **optional** Red planner that can call a Claude model
  (`sim/red/llm_planner.py`). It is off by default and was not used in the deterministic production
  studies. If you turn it on for any result you report, disclose that too.
- Full prompt histories are not required (Competitor Guide p. 13). The development record is in
  `PROGRESS.md`, `DECISIONS.md` and the git history if a judge asks how the tool was built.
- Keep this file updated if AI is used for further work (e.g. drafting the paper or slides). The
  final disclosure must cover the submission as delivered.
