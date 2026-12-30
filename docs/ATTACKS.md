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
| 2 | It is a cron job with one extraction call. The model decides nothing | Claude judge, engineer | Accepted. Code computes lower and upper downtime bounds for every incident. The model reads each write-up once. With the calls left in the same budget, an investigator works on open cases: code picks the questions whose answer could change the case, the model picks its steps, and code checks each step and quote. What it finds can widen the upper bound or add a doubt, never make a claim. Refused steps are shown. (Until 30 Dec 22:00 IST this row described such a loop as if it was built. It was not. It is now: D-28) |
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
2. Model loop only on open cases, for questions whose answer could change the case, within the run's call budget.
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
| 6 | Cloudflare's deadline was read as calendar months, and its five-business-day notice clause was ignored | Codex | Earliest reading per incident; notice quoted on the checklist beside the draft (D-17) |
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

## Round 3, Gate 3: break the fixes (30 Dec 2026)

Codex CLI got a clean clone at commit `a680aaa`, with no keys in reach, the list of sixteen fixes above, and one brief: show that a fix does not hold, find new holes, and find anything the documents still overclaim. Gemini CLI got the same brief. Its usual model had run out of free daily quota, so it ran on the lighter `gemini-3.5-flash-lite`.

Codex ran the 158 tests, reproduced both evaluation reports, and then broke 11 of the 16 fixes. The worst was again above the gate: a model reading filed under "Unattributed" could add ten flagged minutes to an incident whose feed listed no components.

### Holes found and fixed

Every one has a test in `tests/test_review3.py`, `tests/test_evidence.py` or `tests/test_logcheck.py`. Run against the code as it stood before the fixes, 27 of the 28 tests in `test_review3.py` fail. The other one is a control that must pass on both.

| # | Hole | Fix |
|---|---|---|
| 1 | A reading filed under "Unattributed" made the code ask for status windows under that name, which returned the incident's whole span as flagged time. That could bring a passed deadline back | A name only a reading supplied gets no status windows at all (D-20) |
| 2 | Two names that differ only in punctuation gave two cases one id, and the later decision replaced the earlier one | Ids are checked for clashes; a clashing unmapped name gets its own |
| 3 | A log that mixed two targets read a failure on one and a pass on the other as downtime | One log watches one target; a mixed log is rejected whole (D-21) |
| 4 | A check that failed one second before a flagged window and passed five minutes later earned 299 seconds inside it | Downtime is only the time between two failed checks in a row (D-21) |
| 5 | An empty answer from the model cleared every doubt, where a failed call would have held the claim | An answer with a missing field is unusable and counts as a failed call (D-22) |
| 6 | A "free plan only" answer whose quote failed the check was dropped, and the claim went through | A doubt the model raised and could not quote still holds the claim (D-22) |
| 7 | An incident older than 75 days was never read, and the checklist still said the write-ups had been read | An incident a live case rests on is read however old it is |
| 8 | A stored record with no last-seen time and no updates shrank to zero length | It is known up to its resolution |
| 9 | An incident running over midnight at month end got a second, later deadline for the part in the new month | The deadline is dated from the incident's first flag, before any cut at a month boundary (from its start since round 4) |
| 10 | Two updates inside one second tied after times were cut to whole seconds and were read in the wrong order, turning 0.8 seconds of outage into ten minutes | Updates are ordered by the time as the vendor wrote it |
| 11 | The page's check passed when every case was removed, or a draft or a deadline was changed | Each run's last receipt signs a hash of the case file; `verify` and the page both check it (D-23) |
| 12 | `verify` accepted a longer ledger that did not contain the recorded head | The recorded head must sit in the chain at the recorded place |
| 13 | Verifying an empty list of receipts passed | It fails |
| 14 | A quote could stop at "4:05" and leave out the "PM" that followed | A quote that ends at a clock time is not whole when the text goes on with am, pm or a zone |
| 15 | A quote naming 10 December anchored a window on 9 December | A quote that names a day holds the window to that day |
| 16 | A time written in PST was used as UTC | A time written in a zone other than UTC is not used |
| 17 | A proposed time of 15:40:00.999 passed the seconds check after rounding | A fraction of a second is a veto too |
| 18 | In the registry, "0%" passed as a credit because it sits inside "10%", and a credit could pass as a tier bound | The credit must be the last percentage in its row and each bound one of those before it |
| 19 | "30 days, 90 minutes" let a 90 day deadline load | The number must be a number of days |
| 20 | A stored answer cleared the count of failed calls, so a fourth call went out after three failures | Only a real call that worked clears it |
| 21 | One unit of reader budget could send three requests | The reader sends one request per unit and leaves the retry to the next run |
| 22 | An unread incident already past its own deadline held back a live incident in the same case | Only incidents still in the totals can cast doubt |
| 23 | The page said an expired incident was left out of the totals when every incident had expired and all were shown | The note is shown only while another incident is still live |
| 24 | A log with the same total at other times changed the draft with no new receipt. The log itself was not tied to the decision | The decision records the log's hash and the confirmed windows |
| 25 | The scoring script left an unread incident out of its minute totals, and its `checks` command stopped on a missing answer | Both fixed. All 41 incidents have an answer, so no reported number moved |

### One fix tried, measured and taken out

To stop "we expect to be back by 15:00" being read as an end time, a check refused any time later than the posting time of the update it was quoted from. Re-scoring the stored held-out answers showed it threw out 3 correct windows of 28, because vendors backdate a write-up to the start of the incident it describes. It was removed. The limit is stated in the README: such a sentence can only widen an upper bound.

### Reviewer claims that were checked and left alone

| Claim | From | What we found |
|---|---|---|
| An incident with impact "none" and a listed component still gives flagged minutes | Codex | Kept. 3 of the 41 held-out incidents have impact "none", and their titles describe errors, such as "Elevated Vercel KMS and Connect Errors". The flag only opens the door to the buyer's own log |
| Five failed minutes are enough for a claim even with five minutes unwatched and an incomplete history | Codex | By design. Five failed minutes against a 4.4 minute allowance is a breach whatever the rest shows; more data can only add downtime. The checklist now says when the history is incomplete |
| A stored Supabase window ends at 14:40 though the incident resolved at 04:30 | Codex | The incident is backfilled: the feed gives it a zero span and the write-up says "From 04:30 to 14:40 UTC". The window matches the label |
| A claim stays ready while the feed is down | Codex | By design: it rests on hashed copies already held. The README's sentence was wrong and is corrected, and the checklist says when the feed could not be read |
| The page trusts keys served beside it | Codex | True of any static page. The key id is committed in `keys/ledger.pub.json`, and `verify` in a terminal uses that file |
| An incident that falls off the feed's latest page is scored as zero | Gemini | Not so. It is read back from the stored snapshot and frozen at the moment last seen (round 2, fix 5) |
| The fetcher does not retry on HTTP 429 or 503 | Gemini | Not so. It retries on 429, 500, 502, 503 and 504 |
| A log named for two scopes counts in both | Gemini | That is what the buyer declared. Each scope is its own claim |

### What the sample data showed

Codex pointed out that the made-up Vercel log failed between 20:25 and 20:50 on 20 December, while the vendor's write-up at 20:19 said error rates had recovered and it was monitoring. The vendor's flag stayed up until 23:29, so the minutes count, but a person filing should know. The checklist now says when minutes a claim rests on fall after a posted fix. The sample log was regenerated under the stricter log rule and still shows 25 minutes.

### Overclaims removed

- "It cannot move a deadline" was false until fixes 1 and 9.
- "Missing data is never a yes" listed "feed down" among the things that never end ready. A claim that held copies support does stay. The README now says so.
- "Each has a test" in round 2 was not true of the reader's stopping rule. It has one now.
- "Notice quoted on the draft": the notice clause is on the checklist beside the draft.
- "Minutes the status flags alone do not show" in the results was too narrow a name for the baseline. It is renamed.

### Done because the reviewer asked

- Codex pointed out that the public run has no model key, so a visitor never sees a veto. The page now shows the five proposals code refused on the held-out answers, each with the model's own quotes and the reason. A script builds the panel from the stored answers and a test keeps the two in step. The public run itself still reads no write-ups until the repository has a `GEMINI_API_KEY` secret.

### Not done

- A check that a claim's minutes do not come after a recovery the vendor stated in words. The checklist covers the "monitoring" status only.

## Round 4, the second version (30 Dec 2026)

The second version added the investigator, the scout, replay and a new page. Before it went live it was reviewed three times: by a Claude agent looking for security holes, by a second Claude agent told to be hostile, and by Codex, asked only whether the arithmetic and the rules are right. Each had a clean copy with no keys and no Git history.

Two things did not work. Gemini gave no review of this version, because its free quota for the day was used up. Codex's first attempt was stopped by its own safety filter, so it was asked again with a narrower question, and its review covers correctness and not security.

Every hole below was reproduced first. The tests are `tests/test_review4.py`, `tests/test_review5.py`, `tests/test_feeds_bounds.py` and `tests/test_archive.py`. All 14 tests in `test_review5.py` fail on the code as it stood before.

### Security

| # | Hole | Fix |
|---|---|---|
| 1 | One feed item with a broken name or a year 1 date stopped the whole run | The item is skipped and counted, and the run goes on |
| 2 | The workflow's write token was left in the checkout, where every later step could use it | The token is given to the one step that pushes. It is never in an address |
| 3 | Actions were named by tag, which can be moved | Named by commit |
| 4 | A sample ledger that failed its check was still committed | It is left out, and so is anything that run stored in the shared folder |
| 5 | If a vendor's live page redirected to the archived copy, the receipt said "live" | The address the text really came from is signed, and an archived copy can never make a case ready |

No path was found from vendor text to a shell, a file name or a commit.

### Correctness, from Codex

| # | Hole | Fix |
|---|---|---|
| 1 | Two long addresses that differ only after character 300 passed as one target | Whole addresses are compared |
| 2 | Replay used an edit seen by a run that broke off | Replay reads only what finished runs wrote |
| 3 | A gap of 300.8 seconds between two checks passed as 300 | Gaps are judged on the exact time |
| 4 | "99.9" was accepted as a promise because the sentence said "99.99%" | Whole percentages are compared |
| 5 | An incident the agent could not read was forgotten once it left the page, and the history then looked whole | It counts as a hole until it comes back readable |
| 6 | A claim against a vendor stayed in force after the buyer took that vendor off the list | The case is closed, with a receipt |
| 7 | A deadline was counted from the first flag, though D-17 says from the start | Counted from the start, or the first flag if that is earlier |
| 8 | One unrelated line in a log turned "bring your logs" into a refusal | Time the log did not watch is counted for the write-up's windows too (LOG_GAP) |
| 9 | A case refused for too few minutes never reached the investigator, even when a clock time in the write-up was unused | It is looked into, after the open cases |
| 10 | A question the model kept failing on starved the others in the same case | It goes to the back until it works |
| 11 | GitHub Actions cases showed an allowance in minutes, though that SLA counts runs | No minutes are shown as allowed |
| 12 | `replay` ended well when a decision could not be checked | It ends with status 2 |

Codex also checked what holds: period boundaries from 2000 to 2100, leap years, every tier edge, and the interval arithmetic.

### Told or stored wrongly, from the hostile Claude agent

| # | Hole | Fix |
|---|---|---|
| 1 | A sentence inside an HTML comment counted as being on the SLA page | Comments are dropped first |
| 2 | The scout took a vendor's own time to pay for the buyer's time to ask, and a clock that starts at the outage for one that starts at eligibility | The number, what starts the clock and who must act have to belong together |
| 3 | A draft said "our records show" when the buyer had given no records | It says the vendor's status page reports it |
| 4 | "14:05 UTC+2" was read as 14:05 UTC | A time with an offset is not used |
| 5 | The checklist said no outside cause was found when the reader had found one | It prints the vendor's sentence |
| 6 | An exclusion drafted by the scout had a key no other code reads | The draft tells the person which key to use |
| 7 | Vendor text could rebuild the marker that fences it off in the prompt | Removed until none is left |
| 8 | "A monthly fee" passed as a monthly measurement, and "5%" as an uptime promise | Whole words, and a promise must be 90 to 100% |
| 9 | An edited transcript was replayed as the model's work, and a deleted finding took its doubt with it | A transcript is used only if a receipt names its hash. A missing finding holds the case |
| 10 | Replay skipped a changed log, and took the list of unread write-ups from the decision it was checking | A changed log is a difference. Unread write-ups have their own receipt |
| 11 | Anyone could edit the page's summary file unseen | Its hash is signed and `verify` checks it |
| 12 | A doubt the model raised but could not quote asked the buyer for something the buyer cannot give | It asks a person to read the write-up |

### What the stricter checks cost

Re-scoring the reader's stored held-out answers gives the same table, row for row (`eval/report_after_round4.json`). Of 66 stored scout answers, 2 change: one wrong plan name is now refused, and one right period is refused because its sentence was about a monthly fee (`eval/scout/recheck.json`). The first scores are untouched.

### Not done

- Old terms that a page keeps in a visible history section still count as being on the page.
- A very long write-up could fail every model call. It then holds its case for a person.

## Round 5: the live page, 30 Dec 2026

A fresh Claude agent was given the live page, the repository and the judging criteria, and asked to be a tired judge. It checked the numbers in the README and found none false.

| # | What it saw | Fix |
|---|---|---|
| 1 | The investigator had not made one call in public. The reader used every call first | A third of the calls is kept for the investigator |
| 2 | "What to bring" listed a window the vendor only wrote about, and said failures there would make a claim stand | Flagged windows carry the claim. The others are listed apart, with what they are worth |
| 3 | The export command for a ten day old outage came before the note that Vercel has likely deleted those logs | The warning comes first, and says when a window is too old |
| 4 | "26 of these 31 look claimable. None is, yet", though 19 were refused | The line gives all three counts |
| 5 | A scout draft said "8 of 8 terms kept" while its own objections named gaps | It says the terms passed the checks. The objections stay below |

Half the model calls in that run failed with HTTP 429. That is the free tier's limit of 500 calls a day, used up by our own testing. The agent held those cases and asks again later.
