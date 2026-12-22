# Submission checklist: Future Force: The Autonomous Warfare Challenge

Status: compiled 20 Dec 2026, re-verified 21 Dec 2026 against the official PDFs in `scenario/official/`
(text extracted with page breaks; page numbers are the printed PDF page numbers). Machine-readable
version: `docs/submission_checklist.json` (read by `scripts/check_submission.py`). Owner: docs-evidence.
Written with AI assistance (see `docs/AI_USE_DISCLOSURE.md`); the team must re-check it against the
current documents on https://www.vanderbilt.edu/national-security/research-challenge/ before submitting.

Document codes: **CG** Competitor Guide & Challenge Rules (14 pp.) · **EF** Submission & Evaluation
Framework (5 pp.) · **ST** Official Written Submission Template (3 pp.) · **CS** CONOPS Submission Shell
(7 pp.) · **DSM** BLUFOR Decision Support Matrix Template (7 pp.) · **COC** Student Code of Conduct (3 pp.) ·
**SP** Scenario Package (27 pp.).

---

## 1. Deadlines (all Central Time)

| Date | Time | What | Source |
|---|---|---|---|
| 18 Nov 2026 | | Challenge launch: registration opens, materials released | CG p. 7 |
| 9 Dec 2026 | 10:00 | Competitor Webinar #1 (virtual) | CG p. 7 |
| 15 Dec 2026 | | Submission window opens (team portal link) | CG pp. 7-8 |
| 26 Jan 2027 | 14:00 | Competitor Webinar #2 (registered teams) | CG p. 7 |
| **1 Feb 2027** | **23:59** | **Registration deadline.** Form on the challenge page; the confirmation email gives the Team ID and the unique portal link (keep both) | CG pp. 4, 7, 8 |
| **17 Feb 2027** | **23:59** | **Submission deadline.** All four components via the portal link. Materials may be replaced until then; the most recent complete submission is final | CG pp. 4, 7, 8, 13 |
| 18-23 Feb 2027 | | Cycle 0: qualification review (pass/fail) | CG p. 7 |
| 24 Feb - 5 Mar 2027 | | Cycle 1: qualitative assessment, Top 10 advance | CG p. 7 |
| 6-25 Mar 2027 | | Cycle 2: simulation evaluation (ICONS, 3 runs averaged), Top 5 advance | CG pp. 7, 11; EF p. 3 |
| 31 Mar 2027 | | Finalists announced | CG p. 7 |
| 14 Apr 2027 | | Cycle 3: final expert panel, Asness Summit, Nashville (4-min presentation + 15 min Q&A; at least two students in person) | CG pp. 6, 7, 11; EF p. 5 |
| 16 Apr 2027 | | Awards announced | CG pp. 6, 7 |

The CG p. 7 table prints the dates after 17 Feb without a year; 2027 follows from CG p. 6.

## 2. What to submit

| Component | Requirement | Source |
|---|---|---|
| Abstract | **Max 500 words.** Standalone summary: force design, principal capabilities, basic concept of employment, central rationale for success | CG p. 8; EF p. 2; ST pp. 1-2 |
| Thesis | **5-10 pages, double-spaced; references excluded.** Force-design logic, evidence and assumptions, risks and vulnerabilities, feasibility, tradeoffs, why it accomplishes the mission | CG p. 8; EF p. 2; ST pp. 1-2 |
| Abstract + Thesis format | English; 8.5 x 11 in; **12-point font**; 1-inch margins; thesis double-spaced; figures/tables/charts may use 8-10 pt | CG p. 9 |
| Written template | Strongly encouraged. Cover: Force Design Title, Team Name, Research Challenge ID, Faculty Adviser, Student Point of Contact; sections AI Use Disclosure and References. The six thesis areas are guidance, not mandatory headings | ST pp. 1-3 |
| CONOPS | **Required shell: cover sheet + at least 3 content slides** (Slide 1 force design, Slide 2 concept on the scenario terrain, Slide 3 decision index); more slides allowed | CS pp. 2, 7; CG pp. 8-9; EF p. 2; ST p. 1 |
| CONOPS format | **16:9**, **exported as PDF** (keep the native .pptx too: the shell's "[and native file]" is set by the competition); essential content on the slides; no reliance on animations or embedded media | CS p. 7; CG p. 9 |
| Decision Support | Part of the CONOPS submission (matrix or tree). Our choice: the **BLUFOR DSM workbook `[TeamName]_DSM_[date].xlsx`** with the required sheet "BLUFOR DSM" and the "Slide 3 Index" sheet feeding Slide 3 | ST p. 3; CS pp. 6-7; DSM p. 1 |
| File names | `[TeamName]_CONOPS_[date]` and `[TeamName]_DSM_[date].xlsx` | CS p. 7 |
| Video briefing | **Max 3 minutes**; **MP4, landscape 16:9, at least 1280 x 720**, clearly audible English narration; production quality not scored | CG p. 9; EF p. 2; ST pp. 1, 3 |
| Video directions | Follow the "official Video Submission Directions". **We do not have this document**: ask nationalsecurityinnovation@vanderbilt.edu | ST p. 3 |
| Team ID | **On all submitted materials** | CG p. 8 |
| AI-use disclosure | Disclose substantive generative-AI use: tools and how they contributed (no prompt histories; routine spelling/grammar help exempt). Verify all AI-generated claims, citations and outputs; be able to defend everything | CG pp. 9-10, 13; ST p. 3; COC pp. 1-2 |

### Component detail

- **CONOPS cover** (CS p. 3): concept title and one-line summary; team name and university; faculty
  advisor and point of contact; team members and roles; submission date and scenario version. The shell
  notes "[Competition to confirm: whether team identity appears on the cover]".
- **Slide 1** (CS p. 4): line-and-block diagram; command and support relationships; every element named
  with its role; crewed / uncrewed / autonomous marked; quantities; enablers (network, data, sustainment);
  a legend for every symbol and colour.
- **Slide 2** (CS p. 5): scenario terrain as the base; positions and movements in Slide 1 names and
  colours; objectives, key terrain, lines of operation; sequence or timing; where humans decide and where
  autonomy acts; short callouts.
- **Slide 3** (CS p. 6): one line per decision (DP #, name, who decides); required decisions (Commence
  Phase [#], Commit the reserve, Withdraw) outlined; DP # matches the Slide 2 marker; up to 14 lines.
- **DSM workbook** (DSM pp. 1, 3-6): one row per decision; rows 1-3 are the required decisions; aim for
  8-14 decisions; If (first observable condition) / And (second condition or N/A) / Then (action by
  element); Who decides = Human, Human on the loop or Autonomy; Fallback; Delays / Rules; the element list
  on the "Lists" sheet matches Slide 1. No simulation numbers are needed.
- **CONOPS self-check** (CS p. 7): every Slide 1 element on Slide 2; names and colours match; Slide 2
  shows human decisions and autonomy; Slide 3 covers every required DP; every Slide 3 decision ties to a
  place or event on Slide 2; DP numbers match the workbook; pictures readable without text.
- **Notional capabilities** are allowed if significant performance assumptions are identified, supported
  by a reasonable technical or analytical basis, and documented in the thesis (CG p. 13). Unspecified
  scenario information: make reasonable assumptions and identify significant ones (CG pp. 5, 13).
  Five-year fieldability: SP p. 3.

## 3. Rules, conduct and rights

| Item | Requirement | Source |
|---|---|---|
| Eligibility | Undergraduates at accredited US universities or service academies; no non-US institutions | CG p. 5 |
| Team | **3-8 undergraduates over 18, same institution**; no cross-university teams | CG pp. 5, 13 |
| Adviser | **One faculty adviser from the same institution** (one per team); advises only, may not produce submission materials | CG pp. 5, 6, 13 |
| Outside help | Outside experts and other faculty only on a limited advisory basis; all substantive work is the students' | CG p. 13; COC p. 1 |
| Team changes | Free before 1 Feb; afterwards need VINS approval; no deadline extension | CG p. 6 |
| Fall 2026 graduates | Eligible if enrolled at the institution that term | CG p. 6 |
| Sources | Cite all external research, data and images in one consistent style; traceable; **fabricated citations, misrepresented evidence, plagiarism and misrepresented authorship are prohibited** | CG p. 9; COC p. 1 |
| Confidentiality | No confidential, restricted, classified or trade-secret information; no expectation of privacy | CG p. 9 |
| Licence grant | Teams keep their IP but grant Vanderbilt a **perpetual, irrevocable, worldwide, transferable, royalty-free, non-exclusive licence** to use, reproduce, adapt, publish, distribute, perform, create derivatives of and display all submission materials, with attribution and without compensation, plus use of names, images and likeness for promotion; a condition of participation | CG p. 10 |
| Code of Conduct | Intellectual honesty (distinguish facts from assumptions and estimates; acknowledge uncertainty); student authorship; transparent AI use; respect and non-discrimination (Vanderbilt code of conduct applies); fair competition (no interference, no non-public materials, no unauthorised access, no influencing judges); judging decisions final, no contacting judges; seek clarification, report errors in your own work | COC pp. 1-3; CG p. 12 |
| CoC acknowledgment | Each student signs (name, institution, team, signature, date). **The documents do not say when or how it is collected**: ask the organizers | COC p. 3 |
| Finalists | At least two students at the Asness Summit in person; up to $2,500 travel support per team; no redesign after Cycle 2 | CG pp. 6, 11, 14 |
| Prizes | $20,000 total; IRS Form W-9 may be required; winners pay their own taxes | CG pp. 6-7 |

### Brief vs documents (21 Dec re-check)

Everything in the task brief matched the documents: registration 1 Feb 2027 and submission 17 Feb 2027
(both 23:59 CT), the cycle dates, abstract 500 words, thesis 5-10 pp double-spaced 12 pt, CONOPS cover +
at least 3 content slides at 16:9, `[TeamName]_DSM_[date].xlsx`, video up to 3 min MP4 at 720p or better,
AI-use disclosure, 3-8 undergraduates from one school with a faculty adviser, the conduct items and the
licence grant. Additions the brief did not mention, all now in the checklist:
- members must be **over 18** and the school a **US accredited** university or service academy (CG p. 5);
- the video must be **landscape 16:9 with clearly audible English narration** (CG p. 9);
- the CONOPS must be **exported as PDF** (CS p. 7). Our exports have no PDF yet;
- the **Team ID must be on every submitted file** (CG p. 8);
- the Decision Support matrix counts as part of the CONOPS (ST p. 3);
- two things are referenced but missing from our copies: the Video Submission Directions (ST p. 3) and
  how the CoC acknowledgment is collected (COC p. 3).

---

## 4. Cycle 0: eligibility and completeness

Cycle 0 is pass/fail and not scored. It checks team and adviser eligibility, that every required
component is there, formats and page/time limits, compliance with the rules and constraints, and the
deadline. Only complete, eligible submissions go on to Cycle 1 (CG pp. 8, 10-11; EF p. 2).

| # | Check | Status for `exports/hybrid_resilient` (21 Dec) |
|---|---|---|
| C0-01 | 3-8 undergraduates over 18, same accredited US school | Team to confirm |
| C0-02 | One faculty adviser from that school, advisory role only | Team to confirm |
| C0-03 | Registered by 1 Feb 2027; Team ID and portal link kept | Team to confirm |
| C0-04 | Team ID on every file | **Fail**: placeholders only |
| C0-05 | All four components: abstract, thesis, CONOPS (shell + DSM workbook), video | **Fail**: no video; CONOPS has no PDF export |
| C0-06 | Abstract max 500 words; thesis 5-10 pages | Abstract 487 words (pass). Thesis estimate 9.7-11.2 pages (borderline: cut, then export a PDF to measure) |
| C0-07 | 12 pt, 1-inch margins, US Letter; CONOPS 16:9 PDF; video MP4 16:9, 720p or better, max 3 min, English narration | Slides 16:9 (pass); fonts and margins only checkable in the final PDF; no video |
| C0-08 | AI Use Disclosure in the written submission; traceable citations; nothing confidential | **Fail**: the disclosure is a placeholder (draft text in `docs/AI_USE_DISCLOSURE.md` §2); citations are verified registry entries only |
| C0-09 | Submitted through the portal by 17 Feb 2027 23:59 CT | Pending |

Run `scripts/check_submission.py` for the automatic part (section 6).

---

## 5. Self-score against the Cycle 1 rubric (EF p. 3; CG p. 11)

This is an honest self-assessment of the **current drafts** (hybrid_resilient, generated 21 Dec), not a
prediction. Ranges are given because the team's rewrite decides most of the score. "Evidence" points to
files in this repository.

| Criterion (points) | Self-score now | Evidence in the repo | Honest gaps |
|---|---|---|---|
| **Understanding of the Mission & Problem (15)** | 10-12 | Thesis §1 (`exports/<design>/thesis_draft.md`), cited to SP pp. 3-7, 9-27 and EF pp. 3-4; scenario transcription `scenario/oland_official.yaml`, `scenario/red_oob_official.yaml`; `docs/COMPETITION_SUMMARY.md`; enabler and jamming assumptions A-SCN-33/34 in `ASSUMPTIONS.md` | The central claim is still a placeholder. No discussion of civilians, the information environment or Torrike's intelligence use beyond one line. The map scale is our inference (D-029) |
| **Force Design & Integration (25)** | 15-19 | Design `data/designs/oland_official/hybrid_resilient.yaml`; Table 1 and CONOPS Slide 1 (`exports/hybrid_resilient/submission/*slide1*`); C2 nodes, DS/GS relationships, lost-link rules; authority levels per element; DoD Directive 3000.09 cited | The "how integration creates advantage" paragraph is a placeholder. The contested swarm package needs a justification or a swap. Costs are notional class costs, not prices. 754 personnel and human-risk score 33 invite the question "why so many people forward?" |
| **Concept of Operations (25)** | 15-19 | Three phases; 8 decision points with If/And/Then, who decides, fallback and delays in `TeamName_DSM_20261220.xlsx`; Slides 2-3; DSM branches for a western shift; alternate-CP transfer | No DSM row covers the hardest Red COA (hasty attack at H+3 h). DPs 1 and 8 are team proposals the simulator does not model. Team identity, cover details and a PDF export are missing. Slide 2 readability not yet reviewed by a person |
| **Evidence, Assumptions & Analysis (20)** | 14-16 | Monte Carlo studies `results/summary/official_v4` and `official_v3` (336 runs per design, 7 variants x 8 COAs x 6 seeds); thesis Table 4 (ranking under two calibrations); adaptive worst-case Red; `docs/VALIDATION.md` benchmarks (CSIS, ATP 5-0.2-1, RAND R-772, RUSI); 132 assumptions in `ASSUMPTIONS.md`; 43 verified sources in `data/sources.yaml` | The sensitivity analysis is from the notional scenario (18 Dec) and must be re-run on the official one. The validation benchmarks were checked on v2, not repeated on v4. Most performance parameters are notional. The ranking itself changed with the calibration, which judges may read as model fragility unless framed as a sensitivity finding |
| **Feasibility, Risk & Tradeoffs (15)** | 10-12 | Fieldability register `data/fielding.yaml` (36 of 41 classes in service, 5 near-term, sources for MRAD, RCV and loitering munitions); risk table (thesis Table 3); tradeoff and alternatives paragraphs; resource and casualty figures | Sustainment is minimal in the model (D-024). Several near-term entries rest on team judgement, not a source. Human-risk weakness (156 casualties per run) needs a mitigation argument, not only a table row |
| **Total (100)** | **64-78** | | The biggest lifts per hour of team work: write the central claim and integration paragraphs; add an early-attack DSM row; re-run sensitivity on the official scenario; export PDFs and fill in team identity |

Choosing `autonomy_max` or the optimizer design instead changes the Evidence and Feasibility arguments
(compare `exports/autonomy_max/thesis_draft.md`): their scores are higher in v4 but they were not robust
in v3, and their worst-case Red search predates v4 (`results/adaptive_official/autonomy_max.json`).

---

## 6. Automatic check

```
.venv/bin/python scripts/check_submission.py exports/hybrid_resilient   # pass/fail table, exit 1 on FAIL
.venv/bin/python scripts/check_submission.py exports/hybrid_resilient --json /tmp/check.json
```

It finds the parts recursively (`exports/<design>/` and `submission/`) and checks: abstract word count
(abstract text only), thesis pages (exact from a PDF, estimated from Markdown), CONOPS slide count, 16:9,
embedded media and PDF export (python-pptx), file names, DSM sheets and rows (openpyxl), video duration,
resolution, aspect and audio (ffprobe), Team ID, AI Use Disclosure and leftover placeholders. Everything
else is listed as MANUAL with its document and page.

Result on 21 Dec 2026 for `exports/hybrid_resilient`: **FAIL 5, WARN 3, PASS 15, MANUAL 11.**
Fails: no CONOPS PDF, AI Use Disclosure placeholder, no Team ID, draft markers / `TeamName` left, no video.
Warnings: `TeamName` in both file names; thesis length is an estimate (9.7-11.2 pages).

## 7. To do before 17 Feb 2027

1. Register by 1 Feb; put the Team ID on every file; rename `TeamName_*` files.
2. Ask the organizers for the Video Submission Directions and how the CoC acknowledgments are collected.
3. Decide the design (hybrid_resilient vs autonomy-heavy; see thesis §4-5 and `docs/MORNING_REPORT.md` W4.0).
4. Rewrite the thesis and abstract in the team's words; verify every number against `results/summary/official_v4`.
5. Re-run the official-scenario sensitivity analysis (and the worst-case Red for any design you pick that lacks a v4 run).
6. Add a DSM row for an early (hasty) attack; review Slides 1-3 against the CS p. 7 self-check.
7. Export the CONOPS as a 16:9 PDF; export the thesis to PDF and confirm 5-10 pages without references.
8. Record the video (NEXT_STEPS B4): MP4, 16:9, 1280 x 720 or better, max 3 min, English narration.
9. Finalise the AI Use Disclosure from `docs/AI_USE_DISCLOSURE.md` §2, including that the drafts were AI-generated and then rewritten.
10. Run `scripts/check_submission.py` on the final folder; it must show no FAIL.
