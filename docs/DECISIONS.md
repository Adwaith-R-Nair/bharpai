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

Changed from D-03 on 30 Dec. D-03 let quote-checked narrative windows count toward entitlement. Writing the gate test showed that this lets a misread sentence create a claim. Now a claim rests only on the vendor's structured status flags and, where the SLA asks for them, the buyer's own logs inside those flagged windows. Windows read from prose widen the upper bound only. If a breach needs minutes that exist only in prose, the case ends as EVIDENCE_REQUEST with reason NARRATIVE_ONLY_WINDOW and a person reads the quoted sentences. `tests/test_gate.py` checks this over a grid of 311,040 combinations (622,080 since D-15 added a field).

## D-10 Vendors: Vercel, Cloudflare and Supabase pinned, GitHub quarantined

GitHub's SLA document address answered HTTP 500 on every try on 30 Dec, from the laptop and it would from the scheduled run too, so no sentence could be read. GitHub stays in the registry with `unpinned = true` and every GitHub case is refused with CLAUSE_UNVERIFIED. That is the behaviour we want to show, not a gap to hide. Supabase replaced it as the third pinned vendor: its SLA is plain HTML and all ten pinned sentences match the live page.

## D-11 Unattributed incidents are kept, not dropped

Supabase's feed has no component data at all, and about a third of GitHub and Cloudflare incidents list none. Code files the feed's time span for such an incident under "Unattributed" with coverage unknown. The model may name a service only if the feed lists it for that incident or the vendor's text names it (registry aliases); otherwise its window is filed as Unattributed too. Nothing is silently lost and nothing is silently assigned.

## D-12 No timestamp fallback for the model

Reader prompt r1 let the model use an update's timestamp when the text gave no clock time. On the development set it then quoted our own header lines. In r2 the model may use only clock times written in the vendor's sentences, and code requires the time to appear inside the quote. Structured timestamps are handled by code.

## D-13 Deadline counted from the earliest possible eligibility

Vercel's SLA counts thirty days "from the time you become eligible". Code finds the moment cumulative admitted downtime first passes the allowance and counts from there. That is the earliest reading, so the agent errs toward telling the buyer to move sooner.

## D-14 A model reading can only add doubt, and that is tested above the gate

D-09 was tested only at the gate. The outside review on 30 Dec showed two ways around it one layer up: a window read from prose moved a deadline, and it could land in a bucket that inherited "covered". Now the deadline, the moment of eligibility, the coverage flag and the defensible seconds are computed from status flags and buyer logs only. An unmapped component never shares a case with a mapped scope, even when it is spelled the same. `tests/test_review.py` throws random readings at whole cases and requires those four facts to stay exactly as code alone set them.

## D-15 Reader off is stated on the draft; reader on and failing holds the claim

The reader adds two doubts the flags cannot: an outside cause the SLA excludes (EXCLUSION_RISK) and an incident limited to free plans (AUDIENCE_RISK). If the reader is on and a write-up a claim rests on could not be read, the claim is held with WRITEUP_UNREAD, because a silent pass would hide a failure. If the operator runs with no model at all, the code-only outcome stands and the draft's checklist says the write-ups were not read. A failed call spends budget, and three failures in a row stop the reader for that run.

## D-16 A buyer's log speaks only for what it measures, and only between two checks

A log used to count for every scope the buyer listed, and one failed line counted as five minutes. Now the tenant file must name the scopes a log measures (`evidence_for`), and failing or watched time runs only from one check to the next check within the gap limit. A flagged window the log does not cover is never read as uptime (LOG_GAP).

## D-17 Billing-month deadlines: the earliest reading, per incident

Cloudflare gives until the end of the billing month after the one the incident fell in. The agent does not know a buyer's billing day. It takes the earliest date the wording allows, one month after the incident began, and gives each incident its own date. An incident past its date drops out of the case's totals and out of the draft. The five-business-day notice clause is quoted on the checklist beside the draft as NOTICE_REQUIRED for a person to confirm; the agent cannot know whether notice was given.

## D-18 An incident out of sight is frozen at the moment it was last seen

Each run records when it last saw every incident in a feed. An incident that drops off the feed, or whose feed is down, is counted only up to that moment. An open incident no longer grows while nobody is looking. No window runs past the incident's resolution or past now, and times are kept to the whole second so a live run and a replay from snapshots give the same totals.

## D-19 What verification covers

Appending refuses a ledger that holds a receipt from a key it was not told to trust. An empty ledger fails verification. The run summary records the ledger's length and last hash, and `verify` and the page compare against it, which catches receipts cut off the end. The page fails closed on a public key it cannot load, and after checking the chain it checks that every outcome it shows is the one in the latest signed decision for that case.

## D-20 A name from a reading gets no status windows

D-14 kept a reading's windows out of the deadline and the totals. The second review found the name itself was a way in: a reading filed under "Unattributed" made the code compute status windows under that name, and for an incident with no listed components that was the whole span. Now status windows are computed only for names the feed itself gives. A name a reading adds carries the reading's own windows, which count toward the upper bound and nothing else.

## D-21 Downtime is the time between two failed checks, and a log has one target

The first rule counted from a failed check to the next check. A check that failed and then passed five minutes later earned five minutes, though the service may have come back at once. Now only the time between two failed checks in a row counts. This is the lower bound, which is the number a buyer can defend. A log that mixes targets is rejected whole. The page repeats the rule so a visitor can try a log, and a test runs both copies on the same made-up logs.

## D-22 An answer that cannot clear a doubt holds the claim

An empty answer, or an answer with no cause or audience field, says nothing, so it is treated as a failed call and asked again next run. If the model says an incident was limited to free plans, or was caused by a third party the SLA excludes, and its quote fails the check, the claim is held for a person. The model saw something and could not show where. The reader sends one request per unit of budget, and only a real call that worked clears the count of failures.

## D-23 The page's case file is signed

Each run hashes the case file it writes and puts the hash in the run's last receipt. `verify` and the page compare the file with it. A case removed from the page, or a changed draft, deadline or number, no longer matches. The decision receipt also records the hash of the buyer's log and the windows it confirmed, so a changed log is a new decision. Keys served beside a static page are still only as trustworthy as the page; the key id is committed in the repository for that reason.

## D-24 A posting-time check was tried and removed

A reading may not be later than the update it was quoted from: that rule stops a forecast being read as a fact. On the held-out answers it removed 3 correct windows of 28, because vendors backdate write-ups. It was taken out, and the limit is stated instead. A check that costs correct windows is not worth a hole that can only widen an upper bound.

## D-25 The run arms its own timer

GitHub's schedule did not start one run in this repository's first three hours. Five slots went by while GitHub reported Actions as healthy, and other new repositories report the same on GitHub's community forum. An agent that runs only when someone pushes is not unattended. So the last step of every `watch` run starts the `tick` workflow. Its `next` job sits behind a 30 minute wait timer on a deployment environment, which holds no runner, and then starts the next run. A newer timer replaces an older one. A guard stops the two workflows chasing each other if the wait timer is ever missing. A second job, `backstop`, waits 90 minutes and starts a run only if none has succeeded in the last 45 and none has begun in the last 25, so one lost timer cannot stop the agent for good and a long outage cannot pile up runs. The two environments and their wait times are repository settings, not files, so a fork has to create them. The schedule stays as one more starter. Each run's signed first receipt names what started it: `timer`, `schedule`, `push` or `workflow_dispatch`.

