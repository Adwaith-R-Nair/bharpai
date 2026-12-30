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
