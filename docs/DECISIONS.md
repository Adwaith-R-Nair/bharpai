# Decisions

Short on purpose. Newest last.

## D-01 Build the SLA claim agent (30 Dec)

Three ideas were scored by four independent reviewers against the event's weights; all four picked the SLA claim agent. Scores, attacks and the kill reasons for the other two are in ATTACKS.md. The idea is not new as a product (five small tools exist), so we compete on the mechanism.

## D-02 Never say "proves"; three outcomes

A status page is the vendor's admission and a lower bound, not the SLA measure. Each case ends as CLAIM_READY, EVIDENCE_REQUEST or REFUSED, decided by code from a closed list of reason codes. Filing is never automatic; a person approves.

## D-03 Bounds, not one number

Narrative and component timeline usually disagree (measured: 23 of 37 GitHub incidents differ by over 10 minutes). Code computes a lower and an upper downtime bound. Both over the threshold: candidate. Both under: refuse. Straddling: the model investigates under a call budget.

## D-04 Git is the database

Append-only, hash-chained, signed JSONL receipts plus content-addressed raw feed snapshots, committed by GitHub Actions and read by a static GitHub Pages dashboard. No server state, nothing that sleeps or expires during judging (1 to 8 Jan).

## D-05 Model and limits

Gemini `gemini-3.5-flash-lite` over plain HTTPS, free tier. Every call has a timeout, a retry with backoff, a per-run budget and a cached result keyed by content hash. The raw reply is kept. A second Lite model timed out at 60 s in the first spike, so a timeout is a normal state, not an error path.

## D-06 Unseen cases

The held-out set is chosen by a hash of the incident id before any prompt work. Labels come from a different model family reading only the labelling spec and the raw text, with an owner spot check. The first run is the headline number.

## D-07 Hosting

Core: GitHub Actions (the agent) plus GitHub Pages (the dashboard). No new accounts and no user action beyond one repository secret. A live Render service is optional depth and first on the cut list.

## D-08 Name

Bharpai, Hindi for making good a loss. One name everywhere: repository, site, video, form.

## D-09 A model window can never create a claim

Changed from D-03 on 30 Dec. D-03 let quote-checked narrative windows count toward entitlement. Writing the gate test showed that this lets a misread sentence create a claim. Now a claim rests only on the vendor's structured status flags and, where the SLA asks for them, the buyer's own logs inside those flagged windows. Windows read from prose widen the upper bound only. If a breach needs minutes that exist only in prose, the case ends as EVIDENCE_REQUEST with reason NARRATIVE_ONLY_WINDOW and a person reads the quoted sentences. `tests/test_gate.py` checks this over a grid of several hundred thousand combinations.

## D-10 Vendors: Vercel, Cloudflare and Supabase pinned, GitHub quarantined

GitHub's SLA document address answered HTTP 500 on every try on 30 Dec, from the laptop and it would from the scheduled run too, so no sentence could be read. GitHub stays in the registry with `unpinned = true` and every GitHub case is refused with CLAUSE_UNVERIFIED. That is the behaviour we want to show, not a gap to hide. Supabase replaced it as the third pinned vendor: its SLA is plain HTML and all ten pinned sentences match the live page.

## D-11 Unattributed incidents are kept, not dropped

Supabase's feed has no component data at all, and about a third of GitHub and Cloudflare incidents list none. Code files the feed's time span for such an incident under "Unattributed" with coverage unknown. The model may name a service only if the feed lists it for that incident or the vendor's text names it (registry aliases); otherwise its window is filed as Unattributed too. Nothing is silently lost and nothing is silently assigned.

## D-12 No timestamp fallback for the model

Reader prompt r1 let the model use an update's timestamp when the text gave no clock time. On the development set it then quoted our own header lines. In r2 the model may use only clock times written in the vendor's sentences, and code requires the time to appear inside the quote. Structured timestamps are handled by code.

## D-13 Deadline counted from the earliest possible eligibility

Vercel's SLA counts thirty days "from the time you become eligible". Code finds the moment cumulative admitted downtime first passes the allowance and counts from there. That is the earliest reading, so the agent errs toward telling the buyer to move sooner.
