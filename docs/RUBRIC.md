# Rubric

Updated at every phase gate. A row with no evidence says none. Scores are our own estimate out of 10, not a judge's.

**Last updated: after the Gate 2 outside review, 30 Dec 2026, 14:10 IST.**

## Human rubric (published criteria)

| Criterion | Weight | What it asks for | Evidence in the submission now | Score |
|---|---|---|---|---|
| Technical Architecture & Engineering Depth | 35% | System design, multi-agent orchestration, tool-use reliability, state and memory, latency, code quality. Production-grade, not a thin wrapper | Built and run: default-deny fetch, validated feeds, exact-fraction SLA maths, quote-pinned registry re-checked against the live SLA page each run, model reader with five code checks, gate with closed reason codes, Ed25519 hash-chained ledger verified in CI and in the browser. 158 tests, including a 622,080-case property test at the gate and a random-reading test over whole cases (more than 9,000 checks) that a model reading cannot create a claim, move a deadline or change coverage. Attacked by two other model families; 16 holes fixed, one test each (`docs/ATTACKS.md`). State is git: ledger branch plus content-addressed snapshots. Weak spots: one model step, no multi-agent orchestration; cost and latency per run not yet written up | 7.5 |
| Innovation & Originality | 25% | New approach, new agentic pattern, difference from market tools | Refusal as a first-class outcome; "model proposes, code decides" enforced by a property test and an import test; every SLA number tied to a sentence that is re-checked live; a vendor editing an incident reopens the case with both versions kept; public ledger anyone can verify in the page, and the page checks each outcome it shows against the signed receipt. The page shows its own baseline: on status flags alone all 27 example cases pass the allowance, and the agent calls none ready. Category itself is not new (five small tools exist) | 6.5 |
| Real-World Utility & Scalability | 25% | Business or developer impact, commercial viability, guardrails, scale | Live on three real vendors (Vercel, Cloudflare, Supabase) with 27 cases from real incidents; GitHub correctly quarantined when its SLA page could not be read. A second buyer with script-written logs, marked as sample data, shows the whole path live: one case ready to file with a draft and a checklist, one refused because the buyer's log shows no failures. Weak spots: no real buyer has used it; both buyers are made up; scale and cost are argued, not measured | 6 |
| Execution & Demo Clarity | 15% | Complete prototype, UX, docs, live deployment, walkthrough video | Live dashboard on GitHub Pages, fed by the unattended run. README setup steps run from a clean clone (tests, public ledger check, own run, own site). Held-out result written up with failures. No video yet. Model readings not yet on the live site (needs one repository secret). No schedule-started run seen yet | 5 |

Weighted now: 0.35 x 7.5 + 0.25 x 6.5 + 0.25 x 6 + 0.15 x 5 = **6.5 / 10** (Gate 2: 5.95, Gate 0: 1.35).

Next action by rubric order: Execution and Demo Clarity now has the weakest evidence: no video, no model readings live, no schedule-started run seen. Next work: get the model step live (one repository secret, the owner's action), watch for the first scheduled run, write the video script. Then measure cost and time per run for the 25% utility row.

## Machine rubric (inferred)

No automated round is announced. Confidence that one exists: low. Cost of satisfying it: small, so we do. A script can only see the repository and the form.

| Check a script could run | Evidence now | Pass |
|---|---|---|
| Repository is public | https://github.com/Adwaith-R-Nair/bharpai | yes |
| README has real setup steps that work from a clean clone | run from a fresh clone on 30 Dec: tests, `verify` on the public ledger, `keygen`, `run`, `verify`, `site`. The `pip install` line runs in CI on Python 3.12 and 3.14 | yes |
| Licence file present | `LICENSE` (MIT) | yes |
| Agent technology visible in the dependency file and code | model call in `src/bharpai/llm.py`, checks in `reader.py`. The dependency file lists only `cryptography` because the model is called over plain HTTPS; a script that looks for an agent framework by name would find none | partly |
| Live URL answers 200 without login | https://adwaith-r-nair.github.io/bharpai/ | yes |
| CI present and green | `ci` and `watch` workflows, green on every push so far | yes |
| Tests present and passing | 158, standard library `unittest` | yes |
| Video link public or unlisted, 2 to 4 minutes | none | no |
| Every Devpost field filled | none; custom fields unknown until a draft exists | no |
| Third-party components credited in repo and form | README credits section; form not written | partly |
| Project name identical in repo, site, video and form | repo and site say Bharpai; video and form not made | partly |
| Submitted commit tagged | none | no |

## The number we chase

First-run agreement on unseen incidents, with zero unsupported windows. Target 90%. The first measured value is below and is never overwritten; later values are listed under it.

What is measured: the model reader's time windows after the code checks, against labels made by a different model family from a written spec. "Agreement" is the share of held-out incidents where the two sets of windows are identical. "Unsupported" is an accepted window with no matching label. The gate is plain code and is tested separately. Full method and failures: `eval/RESULTS.md`.

| Run | Date | Incidents | Exact agreement | Unsupported windows | Note |
|---|---|---|---|---|---|
| First, unseen, before any tuning | 30 Dec 2026 | 41 | 38 of 41 (92.7%) | 0 of 28 accepted | 28 of 32 labelled windows found. 4 misses, all second windows inside an incident. All 41 have an answer. Prompt r2, `gemini-3.5-flash-lite`. Source: `eval/report.json` |
| Re-score of the same answers after the review made the checks stricter. Not an unseen number | 30 Dec 2026 | 41 | 38 of 41 (92.7%) | 0 of 28 accepted | Same as the first run, row for row. One mistake in the stricter rule was found by this re-score and fixed first. Source: `eval/report_after_review.json` |
