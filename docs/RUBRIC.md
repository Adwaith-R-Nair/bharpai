# Rubric

Updated at every phase gate. A row with no evidence says none. Scores are our own estimate out of 10, not a judge's.

**Last updated: after the first five self-started runs, 30 Dec 2026, 19:10 IST.**

## Human rubric (published criteria)

| Criterion | Weight | What it asks for | Evidence in the submission now | Score |
|---|---|---|---|---|
| Technical Architecture & Engineering Depth | 35% | System design, multi-agent orchestration, tool-use reliability, state and memory, latency, code quality. Production-grade, not a thin wrapper | Built and run: default-deny fetch, validated feeds, exact-fraction SLA maths, quote-pinned registry re-checked against the live SLA page each run, model reader with five code checks, gate with closed reason codes, Ed25519 hash-chained ledger verified in CI and in the browser. 203 tests, including a 622,080-case property test at the gate and a random-reading test over whole cases (more than 9,000 checks) that a model reading cannot create a claim, move a deadline or change coverage. Attacked twice by two other model families: 16 holes fixed in the first round and 25 in the second, each with a test, and 27 of the 28 second-round tests fail on the old code (`docs/ATTACKS.md`). One fix was measured on the held-out set, found to cost correct answers and removed. The page's case file is hashed and the hash signed. State is git: ledger branch plus content-addressed snapshots. Scale measured: 17,500 incidents through the code path in 25 s (`eval/bench.json`). Weak spots: one model step, no multi-agent orchestration; the second round found as many holes as the first, so a third would likely find more | 8 |
| Innovation & Originality | 25% | New approach, new agentic pattern, difference from market tools | Refusal as a first-class outcome; "model proposes, code decides" enforced by a property test and an import test; every SLA number tied to a sentence that is re-checked live; a vendor editing an incident reopens the case with both versions kept; public ledger anyone can verify in the page, and the page checks the case file it shows against a signed hash. A doubt the model raises and cannot quote still holds the claim. The page shows its own baseline: on status flags alone all 27 example cases pass the allowance, and the agent calls none ready. Category itself is not new (five small tools exist) | 6.5 |
| Real-World Utility & Scalability | 25% | Business or developer impact, commercial viability, guardrails, scale | Live on three real vendors (Vercel, Cloudflare, Supabase) with 27 cases from real incidents; GitHub correctly quarantined when its SLA page could not be read. A second buyer with script-written logs, marked as sample data, shows the whole path live: one case ready to file with a draft and a checklist, one where the buyer's log shows no failures. A visitor can paste their own checks against any case on the page. Cost and scale are measured (`eval/bench.json`, and the page works out run time and ledger size from the ledger). Weak spots: no real buyer has used it; both buyers are made up | 6.5 |
| Execution & Demo Clarity | 15% | Complete prototype, UX, docs, live deployment, walkthrough video | Live dashboard on GitHub Pages, fed by the unattended run. README setup steps run from a clean clone (tests, public ledger check, own run, own site). Held-out result written up with failures, and the page shows the five proposals code refused in that run with the model's own quotes. Model readings are live in the public run since 15:19 UTC on 30 Dec: 18 write-ups read, 9 windows accepted, 2 refused, no outcome changed. On the ready case the reading moved the upper bound from 190 to 309 minutes and the claim stayed at 25. Video script and form text drafted, not recorded. The agent starts itself every half hour: five timer-started runs in a row on 30 Dec, signed as such, with nobody at the keyboard | 6.5 |

Weighted now: 0.35 x 8 + 0.25 x 6.5 + 0.25 x 6.5 + 0.15 x 6.5 = **7.0 / 10** (after the first review: 6.5, Gate 2: 5.95, Gate 0: 1.35).

Next action by rubric order: Execution and Demo Clarity still has the weakest evidence: there is no video. It waits on the owner's recording. Next work inside the code: a clean-clone dry run of the README at the new commit, then the judge's view of the live page in a private window.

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
| Tests present and passing | 203, standard library `unittest` | yes |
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
| Re-score of the same answers after the second review added four more checks. Not an unseen number | 30 Dec 2026 | 41 | 38 of 41 (92.7%) | 0 of 28 accepted | Same as the first run, row for row. A fifth check was tried first and cost 3 correct windows (25 of 32 found); it was removed. Source: `eval/report_after_round3.json` |
