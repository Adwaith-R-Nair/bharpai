# Rubric

Updated at every phase gate. A row with no evidence says none. Scores are our own estimate out of 10, not a judge's.

**Last updated: second version live, 30 Dec 2026, 22:56 IST.**

## Human rubric (published criteria)

| Criterion | Weight | What it asks for | Evidence in the submission now | Score |
|---|---|---|---|---|
| Technical Architecture & Engineering Depth | 35% | System design, multi-agent orchestration, tool-use reliability, state and memory, latency, code quality. Production-grade, not a thin wrapper | Three model roles, each checked by code: a reader, an investigator that picks its own steps inside a grant, and a scout that repairs its draft from code's refusals. Every decision in force can be worked out again with no network and no model, and is after each run. 446 tests, including 622,080 combinations at the gate. Three code reviews by other models, with every hole fixed under a test or written down as a limit (`docs/ATTACKS.md`). The first version ran unattended all day, and the investigator has finished 10 of 11 questions on 4 real cases in the public run. Weak spots: the investigator is measured on 20 development incidents only, and not on unseen ones; its search for reasons against a ready claim is off | 8.5 |
| Innovation & Originality | 25% | New approach, new agentic pattern, difference from market tools | Refusal as an outcome with a reason. Code asks the gate which unknown fact could change a case, turns it into a question, and gives the model a grant for that question alone. What a model finds can only add doubt. A decision log anyone can verify in the page and replay in a terminal. The category is not new: at least six small tools exist | 7.5 |
| Real-World Utility & Scalability | 25% | Business or developer impact, commercial viability, guardrails, scale | Four real vendors. The scout drafts a new one from its SLA page: 70 of 77 terms right on ten unseen pages, and five of the ten have rules the registry cannot express yet. Each case tells the buyer the next step and the last day to ask. Cost and scale measured (`eval/bench.json`). Weak spots: no real buyer has used it; both buyers are made up | 7 |
| Execution & Demo Clarity | 15% | Complete prototype, UX, docs, live deployment, walkthrough video | A new page that opens on one real outage: drag when you were down and the claim letter writes itself, or says why not. The letter is tested word for word against the agent's. README steps run from a clean clone. Weak spots: the page has not been tried on a real phone | 6.5 |

Weighted now: 0.35 x 8.5 + 0.25 x 7.5 + 0.25 x 7 + 0.15 x 6.5 = **7.6 / 10** (first version: 7.0, after the first review: 6.5, Gate 2: 5.95, Gate 0: 1.35).

Next action by rubric order: Execution and Demo Clarity still has the weakest evidence. Look at the page as a judge would, fix what that shows. The video is recorded; what is left is the Devpost form.

## Machine rubric (inferred)

No automated round is announced. Confidence that one exists: low. Cost of satisfying it: small, so we do. A script can only see the repository and the form.

| Check a script could run | Evidence now | Pass |
|---|---|---|
| Repository is public | https://github.com/Adwaith-R-Nair/bharpai | yes |
| README has real setup steps that work from a clean clone | run from a fresh clone on 30 Dec, second version: tests, `verify` on the public ledger, `keygen`, `run`, `verify`, `site`. The `pip install` line runs in CI on Python 3.12 and 3.14 | yes |
| Licence file present | `LICENSE` (MIT) | yes |
| Agent technology visible in the dependency file and code | model call in `src/bharpai/llm.py`; agents in `reader.py`, `investigator.py` and `scout.py`. The dependency file lists only `cryptography` because the model is called over plain HTTPS; a script that looks for an agent framework by name would find none | partly |
| Live URL answers 200 without login | https://adwaith-r-nair.github.io/bharpai/ | yes |
| CI present and green | `ci` and `watch` workflows, green on every push so far | yes |
| Tests present and passing | 447, standard library `unittest` | yes |
| Video link public or unlisted, 2 to 4 minutes | https://youtu.be/yKcZStfMAHA, unlisted, 3:09 | yes |
| Every Devpost field filled | none; custom fields unknown until a draft exists | no |
| Third-party components credited in repo and form | README credits section; form not written | partly |
| Project name identical in repo, site, video and form | repo, site and video say Bharpai; form not made | partly |
| Submitted commit tagged | none | no |

## The number we chase

First-run agreement on unseen incidents, with zero unsupported windows. Target 90%. The first measured value is below and is never overwritten; later values are listed under it.

What is measured: the model reader's time windows after the code checks, against labels made by a different model family from a written spec. "Agreement" is the share of held-out incidents where the two sets of windows are identical. "Unsupported" is an accepted window with no matching label. The gate is plain code and is tested separately. Full method and failures: `eval/RESULTS.md`.

| Run | Date | Incidents | Exact agreement | Unsupported windows | Note |
|---|---|---|---|---|---|
| First, unseen, before any tuning | 30 Dec 2026 | 41 | 38 of 41 (92.7%) | 0 of 28 accepted | 28 of 32 labelled windows found. 4 misses, all second windows inside an incident. All 41 have an answer. Prompt r2, `gemini-3.5-flash-lite`. Source: `eval/report.json` |
| Re-score of the same answers after the review made the checks stricter. Not an unseen number | 30 Dec 2026 | 41 | 38 of 41 (92.7%) | 0 of 28 accepted | Same as the first run, row for row. One mistake in the stricter rule was found by this re-score and fixed first. Source: `eval/report_after_review.json` |
| Re-score of the same answers after the second review added four more checks. Not an unseen number | 30 Dec 2026 | 41 | 38 of 41 (92.7%) | 0 of 28 accepted | Same as the first run, row for row. A fifth check was tried first and cost 3 correct windows (25 of 32 found); it was removed. Source: `eval/report_after_round3.json` |
| Re-score of the same answers after round 4. Not an unseen number | 30 Dec 2026 | 41 | 38 of 41 (92.7%) | 0 of 28 accepted | Same as the first run, row for row. Source: `eval/report_after_round4.json` |
