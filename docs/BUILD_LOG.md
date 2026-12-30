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
