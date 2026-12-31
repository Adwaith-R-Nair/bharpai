# Build log

Dates and times in IST. Short lines. Surprises are marked.

## 30 Dec 2026

- 12:11 Start. Devpost blocks plain fetches; pages read in the owner's signed-in browser.
- 12:20 Submission confirmed open. Deadline 31 Dec 8:45 PM IST, from the dates tab.
- 12:30 Rules, criteria, resources and four discussion threads read. Surprise: the prize is platform credits per team member, not cash; the organiser has not answered any thread.
- 12:33 Spike 1: 13 of 20 vendor status feeds return incidents to a plain request.
- 12:36 Spike 2: `gemini-3.5-flash-lite` extracted impact windows from a real GitHub incident with 3 of 3 exact quotes in 4.8 s. Its window differed from the feed's own timeline by 56 minutes. Surprise: `gemini-3.1-flash-lite` timed out at 60 s.
- 12:38 Spike 3: SLA pages for Cloudflare, Vercel, Twilio, Atlassian, DigitalOcean and Supabase fetch as text. Surprise: GitHub's SLA document URL has moved and the customer-terms URL answers with a server error code.
- 12:45 Four independent reviewers scored three ideas; all picked the SLA claim agent. Prior-art search found five small competitors, so the plan moved to competing on mechanism. See ATTACKS.md.
- 12:50 Gate 0 docs written.
- 13:06 Gate 1 reached, three hours early. First unattended run in GitHub Actions: 182 signed receipts, 24 cases, ledger verified in CI, dashboard data live on GitHub Pages.
- 13:11 Dashboard pushed: report sentence, case register, case file with the measure, in-browser Ed25519 ledger check, alter-one-receipt demo.
- 13:12 Surprise: GitHub's SLA document address still answers HTTP 500, for every document under customer-terms. GitHub stays quarantined (D-10).
- 13:15 Surprise: Supabase's status feed has no component data and its backfilled incidents carry a resolved time earlier than the created time. Parser now keeps them with a zero span instead of skipping them.
- 13:19 Held-out split fixed by incident id hash and pushed before any model call on those incidents: 41 of 175.
- 13:21 Reader r1 on 10 development incidents: 15 windows accepted, 5 vetoed. Four weaknesses found and fixed as r2 (D-11, D-12).
- 13:25 Reader r2 on 20 development incidents: 18 accepted, 1 vetoed, 0 failed calls. Prompt frozen.
- 13:26 Labelling spec, eval harness and the 41 held-out logs pushed. Codex labels and the single reader pass started.
- 13:34 First held-out score recorded before any change: 38 of 41 incidents exact, 28 of 28 accepted windows match a label, 28 of 32 labelled windows found. Four misses, all second windows.
- 13:37 Clean-clone dry run of the README steps passed. Gate 2 reached. Rubric moved from 1.35 to 5.95 by our own estimate.
- 13:42 Surprise: writing a sample buyer showed the gate read a gap in the buyer's log as uptime. Fixed as LOG_GAP before anyone else saw it.
- 13:44 Codex and Gemini given a clean clone and asked to break it. Surprise: Codex found two ways a model reading could still reach a claim, above the gate where the property test did not look.
- 13:58 Sixteen holes fixed, one test each, plus a random-reading test over whole cases. A copy with one old bug put back fails that test. 157 tests. Pushed at 14:02; `ci` and `watch` green.
- 14:03 Second buyer live, with script-written logs marked as sample data everywhere. One case ready to file, one refused because the buyer's own log shows no failures inside 3,735 flagged minutes.
- 14:04 Page now fails closed on a bad key, a cut ledger and a forged case list. Checked in a browser with each.
- 14:06 Surprise: re-scoring the held-out answers showed the new whole-word quote rule threw out one correct window. Fixed, test added, and the after-review numbers are labelled as not unseen.
- 14:09 Review written into ATTACKS.md, decisions D-14 to D-19, README claims corrected.
- 14:14 Dashboard shows measured run time, ledger size and model tokens, worked out from the ledger itself.
- 14:16 Scale measured on made-up incidents in the real feed shape: 17,500 incidents validated, decided, signed and verified in 25 s on this laptop, 22.5 s of it disk sync. In `eval/bench.json`.
- 14:39 Second outside review back. Surprise: Codex broke 11 of the 16 fixes. The worst was a third way for a reading to add flagged minutes, through the name "Unattributed".
- 14:39 Gemini's usual model was out of free quota for the day; the lighter model's review found nothing that held up.
- 14:39 Surprise: a new check against forecasts ("back by 15:00") threw out 3 correct held-out windows, because vendors backdate write-ups. Removed, and written down as a limit.
- 14:39 Surprise: the made-up Vercel log failed after the vendor had written that errors had recovered. The flag was still up, so the minutes count, and the checklist now says so.
- 14:39 Twenty-five holes fixed. 190 tests. 27 of the 28 new review tests fail on the code as it stood before; the other is a control. One test of mine sent a single request with a dummy key to the model host by mistake; rewritten so it cannot touch the network.
- 14:41 The run now signs a hash of the case file, and `verify` and the page check it. Checked in a browser: a changed case file is caught.
- 14:41 Log preview on the page: paste checks against a case and see what they count for. A test holds the page's rule equal to the agent's on 300 made-up logs.
- 14:47 Clean-clone dry run of every README step at the new commit passed, with no keys in the environment.
- 14:54 The page now shows the five proposals code refused in the held-out run, with the model's own quotes. Built by a script from the stored answers; a test fails if the page file drifts. 194 tests.
- 15:51 Surprise: GitHub's schedule had started no run in five slots. Each run now arms a timer that starts the next one (D-25).
- 18:58 The laptop was off for part of the afternoon. The agent was not: five timer-started runs from 16:27 to 18:31, all green and signed.
- 19:10 Backstop timer added. Its first draft would have piled up runs during a long outage; it now also checks whether any run has begun. 203 tests.
- 20:51 Model reading switched on in the public run. 18 write-ups read across both buyers, 9 windows accepted, 2 refused by code, 3 of 21 calls failed with HTTP 503. No outcome changed.
- 20:51 Surprise: one refused window came from "We're deploying a fix starting Friday 18 December 2026 at 06:00 UTC". The model took the time of the fix for the time of the outage. Code threw it out.
- 20:51 On the ready case the reading moved the upper bound from 190 to 309 minutes and the claim stayed at 25. The receipt list said "Ready to file became Ready to file"; it now says the details changed.
- 21:14 A friend of the owner looked at it and said it could be ten times better. Five critics with different jobs were asked why. The engineer's line stayed: "Excellent guardrails. Where is the agent?" Plan: an agent that picks its own steps, decisions anyone can replay, a way to add vendors, and a new page.
- 21:41 Replay built. Six more holes from the engineer's review were real and fixed on the way. On a copy of the live ledger every decision came out as signed.
- 21:55 Surprise: GitHub's SLA page was never down. It answers 500 to `curl` and 200 to our own client. Four GitHub cases went from refused to open (D-27).
- 22:01 Investigator test on 20 development incidents: 11 of 11 labelled windows against 8 of 11 for the reader on the 7 both answered, at about 3.5 times the tokens. Scope questions: no better than a fixed search. Cause questions: not measured, so switched off.
- 22:05 Scout test on ten SLA pages it had not seen: 70 of 77 terms right on the first run. Code missed two wrong ones, neither in a draft. Five vendors have rules our registry cannot express.
- 22:08 Investigator connected to the run and to replay.
- 22:14 Surprise: on a real case the investigator took "project lifecycle functions" for the product Functions. Fixed in code (D-30).
- 22:18 On a copy of the live data, 24 calls over two runs: three Cloudflare cases worked on, two finished, 4 steps refused by code, no outcome changed, 31 of 31 and 12 of 12 decisions replayed exactly.
- 22:22 Security review: one feed item with a broken name could stop the whole run. Fixed, with four holes in the workflow's handling of tokens and sample data.
- 22:28 New page merged: it opens on one real outage, and dragging your own down time writes the letter or says why not.
- 22:30 Codex and a hostile Claude agent reviewed the second version. Gemini could not: its free quota for the day was gone. Surprise: a gap of 300.8 seconds passed as 300, and an edit from a run that broke off could be replayed.
- 22:41 All of it fixed, each with a test. 443 tests. My own first fix dropped a sentence from the claim letter; the test that compares the page's letter with the agent's caught it.
- 22:47 Upgrade tried on a fresh copy of the public ledger, 17:08 UTC: five runs, four of them with the model. 31 of 31 and 12 of 12 decisions replay. Google answered 503 and 429 to some calls, and the agent held those cases and caught up on the next run.
- 22:53 Clean-clone run of the README passed, and the second version went live. First public run: 650 receipts verify, 31 of 31 and 12 of 12 decisions replay on GitHub's machine. A fresh clone from GitHub gives the same.
- 23:03 A fresh agent judged the live page. Its five real findings are fixed (ATTACKS, round 5). The main one: the reader used every model call, so the investigator never ran in public. 446 tests.

## 31 Dec 2026

- 02:57 The investigator made its first public calls: 12 in three runs, on a Cloudflare Workers case. All eight watch runs since the last change passed. The daily model quota (500) held back the rest; it resets about 13:30. README now shows how to replay the sample buyer.
- 14:00 The investigator finished its first public questions after the quota came back: 5 on 3 Cloudflare cases, 53 steps, 3 refused by code, no outcome changed. All 22 watch runs since 03:00 passed, 1,119 and 483 receipts verify, every current decision replays. Every click of the video script was tried on the live page. Two lines of the script were wrong for the case it opens and were rewritten.
- 17:20 By 11:20 UTC the investigator had worked on 11 questions in 4 cases: 104 steps, 10 refused, 10 questions finished, 1 stuck. Surprise: it got stuck because our capital letter rule (D-30) refused "the auth service" as naming Supabase Auth. The rule fails safe and is left alone this close to the deadline; the miss is now in the README limits. The page opened on that question because it had the most refusals; it now opens on one the agent finished. Page version 2.2.
- 17:35 The owner found the page irritating to look at and asked for something immersive. New opening on a branch: three.js and GSAP, one light for each minute of the month, and the ledger as a strand. Surprise: twice the graphics driver of the build laptop dropped the scene. The second time the kernel log showed a page fault in the driver. The scene now uses one context and writes to no buffer after it is built.
- 17:41 Three full scrolls with six receipt changes on that laptop: median frame 16.7 ms, no dropped scene. Phone width and reduced motion checked too.
- 17:51 The laptop went off in the middle of the work. Nothing was lost, and the public agent kept running.
- 19:12 Walkthrough video finished, 3 minutes 9 seconds. The picture is the live page and the public repository, filmed by a script in a separate browser. The voice is the owner's. Two lines had come out blank and two were unclear, so four were recorded again.
- 19:31 Judge dry run from a fresh public clone: 1,251 receipts verify, every decision replays, a new run and its page build. The site, the repository and the video open without signing in.
- 19:41 Submitted on Devpost by the owner. The page shows the entry as submitted, with the video, both links, five pictures and a zip of the architecture summary and the tagged source.
