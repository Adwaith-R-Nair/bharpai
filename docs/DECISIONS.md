# Decisions

Short on purpose. Newest last.

## D-01 Build the SLA claim agent (30 Dec)

Three ideas were scored by four independent reviewers against the event's weights; all four picked the SLA claim agent. Scores, attacks and the kill reasons for the other two are in ATTACKS.md. The idea is not new as a product (five small tools exist), so we compete on the mechanism.

## D-02 Never say "proves"; three outcomes

A status page is the vendor's admission and a lower bound, not the SLA measure. Each case ends as CLAIM_READY, EVIDENCE_REQUEST or REFUSED, decided by code from a closed list of reason codes. Filing is never automatic; a person approves.

## D-03 Bounds, not one number

Narrative and component timeline usually disagree (measured: 23 of 37 GitHub incidents differ by over 10 minutes). Code computes a lower and an upper downtime bound. Both over the threshold: candidate. Both under: refuse. Straddling: the case stays open for a person. An investigator may look into open cases with the calls the reader left. It can widen the upper bound or add a doubt, and cannot make a claim (D-09, D-28).

## D-04 Git is the database

Append-only, hash-chained, signed JSONL receipts plus content-addressed raw feed snapshots, committed by GitHub Actions and read by a static GitHub Pages dashboard. No server state, nothing that sleeps or expires during judging (1 to 8 Jan).

## D-05 Model and limits

Gemini `gemini-3.5-flash-lite` over plain HTTPS, free tier. Every call has a timeout, a retry with backoff, a per-run budget and a cached result keyed by content hash. The raw reply is kept. A second Lite model timed out at 60 s in the first spike, so a timeout is a normal state, not an error path.

## D-06 Unseen cases

The held-out set is chosen by a hash of the incident id before any prompt work. Labels come from a different model family reading only the labelling spec and the raw text. The first run is the headline number.

## D-07 Hosting

Core: GitHub Actions (the agent) plus GitHub Pages (the dashboard). No new accounts and no user action beyond one repository secret. A live Render service is optional depth and first on the cut list.

## D-08 Name

Bharpai, Hindi for making good a loss. One name everywhere: repository, site, video, form.

## D-09 A model window can never create a claim

Changed from D-03 on 30 Dec. D-03 let quote-checked narrative windows count toward entitlement. Writing the gate test showed that this lets a misread sentence create a claim. Now a claim rests only on the vendor's structured status flags and, where the SLA asks for them, the buyer's own logs inside those flagged windows. Windows read from prose widen the upper bound only. If a breach needs minutes that exist only in prose, the case ends as EVIDENCE_REQUEST with reason NARRATIVE_ONLY_WINDOW and a person reads the quoted sentences. `tests/test_gate.py` checks this over a grid of 311,040 combinations (622,080 since D-15 added a field).

## D-10 Vendors: Vercel, Cloudflare and Supabase pinned, GitHub quarantined

Replaced for GitHub by D-27: the page was never down.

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

Cloudflare gives until the end of the billing month after the one the incident fell in. The agent does not know a buyer's billing day. It takes the earliest date the wording allows, one month after the incident began (or was first flagged, if that is earlier), and gives each incident its own date. An incident past its date drops out of the case's totals and out of the draft. The five-business-day notice clause is quoted on the checklist beside the draft as NOTICE_REQUIRED for a person to confirm; the agent cannot know whether notice was given.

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

## D-26 Every decision can be worked out again

`verify` shows that no receipt was changed. It does not show that a decision follows from its inputs. So a run now gathers its inputs first and decides second, in one function with no file, clock, network or model (`derive.py`). Each decision receipt names its inputs by hash. `python -m bharpai replay` loads them from the ledger branch, runs the same function and compares the outcome, the reasons and every number. The workflow does this after every run, once the receipts are pushed, so a difference turns the run red and loses nothing. Two inputs are taken from signed receipts and not repeated: the SLA sentence check, because we do not store vendors' pages, and the investigator's notes on SLA sentences, which change no decision. `derive.RULES` goes up whenever code can change a decision for the same inputs. The last receipt of a run also signs the agent's saved state, so an edited state file stops the next run.

A refusal that rests on a total stays open while an unread write-up could add minutes. Refusals on scope, wording, plan or date stand.

## D-27 GitHub's SLA page was never down

We believed an HTTP 500 for nine hours. GitHub's page answers 500 to a request that accepts anything (`Accept: */*`, which is what `curl` sends) and 200 to one that asks for `text/html`, which our client already did. Nobody had tried it through our client, because the entry was marked unpinned. Twelve sentences are pinned now. The lesson is kept here because the mistake was ours: we tested the vendor with a different tool from the one the agent uses.

An entry may also name an archived copy of its SLA page, one exact dated address. It is used only if the live page fails, and a case that rests on it can never be ready to file (SLA_ARCHIVED).

GitHub's SLA counts Actions by runs that gave no output within five minutes, not by minutes. So for Actions, flagged minutes can neither make nor refuse a claim. They show where to look, and the case tells the buyer which command lists their own late runs.

## D-28 An investigator that works inside a grant

Code plans the questions, by asking the gate which unknown fact could change the outcome. For each one it issues a grant: which tools, which incidents, how many steps. The model picks its own steps, sees each result and goes on until it stops or a limit stops it. Code checks every action against the grant and every quote against the source. Findings can add a doubt or widen the upper bound, never make a case ready to file. The reader goes first, but a third of the run's 12 calls is kept for the investigator. In the first public run the reader used all 12 on a queue of write-ups and the investigator got none. A finding stays until the vendor edits that text, so a run without calls cannot drop a doubt.

Looking for reasons against a ready claim is built but switched off, because it was not measured. On 20 development incidents the investigator found more windows than the one-shot reader and did no better than a fixed word search on scope questions (`eval/investigate/RESULTS.md`).

## D-29 A scout drafts vendors, a person approves them

A registry of four vendors typed in by hand does not grow by itself. The scout reads one SLA page a person names, fills in the terms with a quote for each, gets code's refusals back and repairs them for at most two rounds, then argues against its own draft. A term our registry has no word for ends as "cannot express yet" with the reason, not as a near fit. A draft carries a mark that the live registry refuses, so nothing it writes is used until a person maps the components and takes the mark out.

## D-30 A plain word is not a product

"Issues with Actions" does not name GitHub Issues, and "project lifecycle functions" does not name Functions. A one-word product name counts only when the vendor wrote it with a capital letter. This misses some real mentions, and those go to a person.

## D-31 What is signed besides the decisions

A decision is only as good as what it was checked against. A run now also signs which write-ups were still open when it decided (`UNREAD`), the model's raw replies by hash, which version of an incident a finding belongs to, and a hash of the page's summary. Replies with no receipt are not used again. A finding that was signed and is gone holds its case, because a lost doubt must not look like no doubt. `replay` ends with status 1 for a difference and 2 when a decision could not be worked out again, so neither looks like a pass.

## D-32 Time nobody watched is not evidence either way

If the buyer's log was not running during a window the vendor flagged or wrote about, and that window could carry the case over the allowance, the case asks for logs that cover it. It is not refused. The same holds for an incident on the feed that the agent could not read: until it comes back readable, the history is not complete.

## D-33 The page opens on a film, and works without it

The owner asked for an immersive page. The opening is a 3D scene in three.js, moved by scroll with GSAP. It is made from the data and not from decoration: each light is one minute of the month in the case, the dark ones are the minutes the vendor flagged, and the strand is the real ledger, one rung for each receipt. The libraries sit in `web/vendor`, so the page still asks no other site for anything. If the browser has no WebGL, asks for less motion, or a file does not load, the story is hidden and the tools work as before. The film decides nothing and writes nothing.
