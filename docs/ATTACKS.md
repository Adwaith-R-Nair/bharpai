# Attacks

Every gate, the plan goes to reviewers who did not write it: fresh Claude agents, Codex CLI (GPT) and Gemini CLI. They get the brief, not our opinion. This file keeps what they said and what we did about it.

## Round 1, Gate 0: which idea (30 Dec 2026)

Three candidates went in: A, an SLA credit claim agent; B, a link-rot repair agent; C, a model-retirement sentinel.

### Scores (weighted by the event's 35/25/25/15)

| Reviewer | A | B | C | Pick |
|---|---|---|---|---|
| Gemini CLI | 8.60 | 5.90 | 6.65 | A |
| Codex CLI | 7.85 | 6.80 | 7.10 | A |
| Claude, tired judge and rival | 7.0 | 5.5 | 5.6 | A |
| Claude, build engineer | first on visible depth, second on buildability | | | A |

All four picked A. The spread on A (7.0 to 8.6) is wider than the gaps we would act on, so the scores only tell us the order, not the margin.

### Strongest attacks on A, and our answer

| # | Attack | From | Answer |
|---|---|---|---|
| 1 | A public status page cannot prove a contractual entitlement. The SLA measures the customer's own error rate, per service and region. One question from a judge who knows contracts ends the pitch | Codex, engineer, research | Accepted. We never say "proves". The status page is the vendor's own admission, a lower bound. An eligibility gate lists every condition the clause sets; each needs evidence. Missing customer evidence produces an exact evidence request, not a claim |
| 2 | It is a cron job with one extraction call. The model decides nothing | Claude judge, engineer | Accepted. Code computes lower and upper downtime bounds for every incident. The model runs a budgeted tool loop only when the bounds straddle the SLA threshold, and code accepts or rejects each window it proposes. The trace shows code vetoing the model |
| 3 | The two audit inputs are the same vendor-written record, so the audit catches extraction errors, not vendor understatement | Claude judge | Accepted and stated in the README limits. The third input is the customer's own probe or request log, which the gate asks for |
| 4 | "Disagreements go to a person" means most incidents: measured on 37 GitHub incidents, 23 differ by over 10 minutes between narrative and feed | engineer (measured) | Accepted. Disagreement is the normal case, so it becomes the bounds, not an escalation |
| 5 | The idea is not new. Complaya, Fintropy, SLA Witness, SLA Credit Watch and Uptime Audit are in the space | research (pages read) | Accepted. We name them in the README. We compete on the mechanism: refusal as a first-class outcome, quoted clauses re-checked on the live page, signed receipts a judge can verify in the browser |
| 6 | A rival supports one vendor, uses real customer availability data, and shows one defensible claim beside one correctly refused claim. That beats a 15 vendor dashboard of guesses | Codex | Accepted as our own demo. Depth on 2 vendors first; a refused claim is a centrepiece of the walkthrough |
| 7 | The open claim window may hold zero breaches on demo day | Claude judge | Checked: a rough replay of GitHub's feed for this quarter gives Actions 216 major-outage minutes against a 132 minute quarterly allowance (engineer, measured, to be re-measured by our own code). Also ship a clearly labelled view of expired windows |
| 8 | "Nightly" gives one unattended run before the deadline | Claude judge | Accepted. Hourly schedule from Gate 1, so the public run log shows 25 or more unattended runs |
| 9 | Any assumed-spend headline risks the fabricated-results rule | Claude judge | Accepted. Credits are shown as a tier percentage. Money appears only from a number the visitor types in |

### Why B and C were killed

- **B, link-rot repair.** Most original of the three, but we found no real complaint about repairing links by hand, a research system found live successors for only about 8% of dead links, the proof step depends on the Wayback Machine (one probe was rate limited), and there is no search backend inside our constraints.
- **C, model-retirement sentinel.** Real pain, but it already ships: one product does detection plus a fix PR, providers email affected customers, and two expose retirement dates by API. The only open part, proving behaviour holds on the successor model, cannot be done with one free key.

### What changed in the plan because of this round

1. Bounds instead of a single downtime number.
2. Model loop only on straddling cases, with a call budget.
3. Three outcomes, with refusal and evidence request shown as loudly as a claim.
4. Hourly unattended runs from the first day.
5. Tier percentages, not dollar headlines.
6. Static dashboard over committed artefacts, so the judge path makes no model call and cannot fail on a rate limit.

## Round 2, Gate 2: break the built system (30 Dec 2026)

Codex CLI (GPT) and Gemini CLI each got a clean clone at commit `30e2479`, with no keys in reach, and one brief: find a way to make this agent produce a claim it cannot defend, and find anything the README says that the code does not do. Neither saw our notes. A Claude pass over the buyer-log path had found one hole just before (a gap in the log read as uptime), fixed as LOG_GAP.

The README's headline at that commit was "the model cannot create a claim". Codex showed two ways it still could. Those went first.

### Holes found and fixed

Each has a test in `tests/test_review.py` unless another file is named.

| # | Hole | From | Fix |
|---|---|---|---|
| 1 | A window read from prose could move a case's deadline, turning DEADLINE_PASSED back into a live claim | Codex | Deadline and eligibility come from status flags only (D-14) |
| 2 | A feed component the registry does not map, spelled like a mapped scope, shared its case and inherited "covered" | Codex | Mapped and unmapped never share a case (D-14) |
| 3 | One failed line in a buyer's log counted as five minutes, and a log counted for every scope the buyer listed | Codex | Time counts only between two checks; a log names the scopes it measures (D-16) |
| 4 | "Free plan only" in a vendor write-up never reached the gate, and an outside cause vanished when the model call failed | Codex | AUDIENCE_RISK and WRITEUP_UNREAD hold the claim (D-15) |
| 5 | An open incident kept growing while its feed was down or it had dropped off the feed | Codex | Frozen at the moment last seen (D-18) |
| 6 | Cloudflare's deadline was read as calendar months, and its five-business-day notice clause was ignored | Codex | Earliest reading per incident; notice quoted on the draft (D-17) |
| 7 | A window could run past the incident's resolution or into the future; a live run and a replay could differ by a second | Codex | Clipped at resolution and at now; whole seconds (D-18) |
| 8 | At the exact deadline instant a claim was still ready | Codex | The deadline instant is too late (`gate.py`) |
| 9 | The claim draft called a gap in the credit table a "formula" | Codex | Draft and headline say what the table lacks |
| 10 | Appending skipped signature checks for unknown keys; an empty ledger verified; the page skipped signatures on a malformed key; the case list was not tied to the receipts | Codex, Gemini | D-19, and checked in a browser against a forged key, a cut ledger and a forged case |
| 11 | `urllib` would use an HTTPS proxy from the environment, and the model client would follow a redirect with the key attached | Codex | Proxies off, redirects off, host checked before sending |
| 12 | "5:10" cut out of "15:10" passed as a quote; seconds were not checked | Codex | Whole-word match; a proposed time with seconds is vetoed |
| 13 | "4:05 AM" in a quote anchored a 16:05 window | Gemini | A twelve-hour time needs am or pm and must match it |
| 14 | A quote could be stitched from the title and an update | Gemini | A quote must sit inside one part of the vendor's text |
| 15 | The registry did not check deadline days or tier bounds against their quotes, though the README said every number was checked | Codex | Both are checked on load |
| 16 | A failed model call did not spend budget | Codex | It does, and three in a row stop the reader for the run |

### Reviewer claims that were checked and were not bugs

| Claim | From | What we found |
|---|---|---|
| The fetcher loses the redirect target, so every redirect fails | Gemini | Ran two real redirects through the policy (Cloudflare's SLA address without its slash, a GitHub path): both were followed and re-checked. Not a bug |
| An incident ending exactly at a month's end gets a deadline one month late | Gemini | True of the old rule. Gone with fix 6, which dates from the incident's start |

### Accepted as limits, stated in the README or in `eval/RESULTS.md`

- A sentence planted in a vendor's own write-up would pass the quote checks. A reading can only widen an upper bound or hold a claim back, so this cannot create a claim.
- The agent does not know a buyer's billing dates or contract.
- The signature chain alone cannot show that receipts were cut off the end. The recorded head and the branch history can.
- The labels are from a model, the split is not balanced by vendor, and which service a window belongs to was not scored.
- The scheduled run reads fewer write-ups than the evaluation did.

### Overclaims removed

- "The model cannot create a claim" was true at the gate and false one layer up. The README now says what a reading can and cannot change, and points at both tests.
- "Most teams never ask" and "wrong most of the time" had nothing measured behind them. Gone. The page now shows a count from its own data: how many cases pass the allowance on status flags alone, beside how many the agent calls ready.
- "Twice an hour" stays out of the README's opening until a schedule-started run has been seen. The status table says what has fired.
- "0 failed calls" on the held-out run rested on a log that was not committed. The results file now says so.
- "Exactly as fetched" for the evaluation snapshots: they are the validated records.

### What the fixes changed on real data

Run before and after on the same 27 live cases for the example buyer: the same 27 cases, the same outcome and first reason for every one. Four Cloudflare deadlines moved earlier, from 1 Feb 2027 to dates between 5 and 16 Jan 2027. Totals moved by 7 seconds at most, from whole-second times. On the held-out reader test the stricter checks gave the same result row for row, after one mistake in them was caught and fixed (`eval/RESULTS.md`).
