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
