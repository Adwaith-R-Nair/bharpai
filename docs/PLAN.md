# Plan

One page. Rubric detail is in RUBRIC.md, attacks in ATTACKS.md, event facts in EVENT.md.

## Rubric in one table

| Criterion | Weight | What we will show |
|---|---|---|
| Technical Architecture & Engineering Depth | 35% | Bounds in code, budgeted model loop, second-input audit, default-deny tool policy, signed hash-chained receipts, tests and CI |
| Innovation & Originality | 25% | Refusal and evidence request as first-class outcomes; quoted clauses re-checked on the live page; receipts verified in the browser |
| Real-World Utility & Scalability | 25% | Real vendors, real open claim windows, deadline clock, human approval before filing, honest limits |
| Execution & Demo Clarity | 15% | Live dashboard with no login, public run log, clean README, 2 to 4 minute video |

## The idea

Bharpai watches vendors' public status feeds, reads each outage, and decides whether a service-credit claim under the vendor's published SLA can be defended. Each case ends as a claim packet ready for approval, an exact evidence request, or a refusal with the reason.

One line: Bharpai prepares defensible SLA credit claims for teams that buy cloud and SaaS, because credits are never automatic and status-page bots cry wolf.

## Kill list

- Link-rot repair agent: no paying user found, about 8% repair ceiling, depends on the Wayback Machine.
- Model-retirement sentinel: already a product, and migrations cannot be tested with one free key.

## Phase gates (IST)

| Gate | When | Evidence required |
|---|---|---|
| 0 | 30 Dec 13:15 | Rules, rubric, attacks, plan committed; public repository |
| 1 | 30 Dec 16:00 | Skeleton live on GitHub Pages; hourly unattended run committing receipts; CI green |
| 2 | 30 Dec 23:00 | Full slice for Vercel and GitHub: feed, bounds, investigator, auditor, gate, receipt, dashboard. First unseen-case score recorded |
| 3 | 31 Dec 08:00 | Customer-evidence path, reopen on vendor edit, tool allow-list, 2 more vendors, tests |
| 4 | 31 Dec 13:00 | Outside review (Codex, Gemini, fresh agents), fixes, feature freeze |
| 5 | 31 Dec 18:00 | Clean-clone dry run, video, Devpost form, submitted with over 2 hours spare |

Every gate ends with: the evidence, the new rubric score, the next action. Each gate gets a round in ATTACKS.md.

## Second version (from 30 Dec 21:14)

The first version met Gate 3 but was called "excellent guardrails, where is the agent?" So: an investigator that picks its own steps, a scout that drafts new vendors, replay of every decision, and a new page. Gate 4 now means: this version reviewed, fixed, run from a clean clone and live.

## The number

First-run decision accuracy on unseen incidents, with zero unsupported claims. Target 90%.

## Cut order

1. Live Render service
2. Vendors 3 and 4
3. In-browser evidence test
4. Probe collector

Never cut: the gate, receipts, the unseen-case score, the README, the video.
