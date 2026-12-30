# Bharpai

**The SLA claim agent that refuses what it cannot defend.**

Live dashboard: https://adwaith-r-nair.github.io/bharpai/

When a cloud or SaaS vendor misses its uptime promise, you are owed a service credit. You only get it if you ask, with evidence, before a deadline. A status page alone does not settle it: the SLAs read here measure the buyer's own service, ask for the buyer's logs and carve out causes. "The vendor was down, so you are owed money" skips the hard part.

Bharpai (Hindi: making good a loss) is an autonomous agent that does the careful version of that job. On every run, with nobody pressing anything, it:

1. reads each vendor's public status feed and keeps a copy of every incident,
2. fetches the vendor's SLA page again and checks that every sentence it relies on is still there, word for word,
3. computes how much downtime the vendor itself admits, as a lower and an upper bound,
4. has a model read the vendor's written updates for time windows the status flags missed, for a stated cause and for who was affected, and throws out every proposal whose quote is not in the text,
5. lets plain code decide the outcome, and
6. signs a receipt for every decision into an append-only ledger that anyone can verify, in the terminal or in the browser.

Every case, one per vendor, product and billing period, ends one of three ways:

| Outcome | Meaning |
|---|---|
| **Ready to file** | The vendor's own status flags, and your logs where the SLA asks for them, put uptime below the commitment. A draft waits for a person. Nothing is sent. |
| **Evidence needed** | A claim is possible but something is missing. The agent names exactly what: your logs for listed windows, your plan, a scope question for a person. |
| **Refused** | The published rules do not support a claim, or the agent could not confirm the rules today. The reason code and the SLA sentence are shown. |

Built for the Zyrelyx Global AI Hackathon, 30 to 31 December 2026.

## What makes it different

**What the model reads can only add doubt.** The model reads the vendor's write-up and proposes time windows, a stated cause and who was affected. Code checks each one: the quoted words must sit inside one update of the vendor's text as whole words, the clock time must be written in the quote with its am or pm, in UTC and on the day the quote names, and the window must sit near the incident. What survives can widen the upper bound, which can turn a refusal into a question for a person. It can also hold a claim back: an outside cause the SLA excludes, an incident the vendor limits to free plans, or a write-up the reader failed to read. It cannot move a deadline, change what is covered, add to the minutes a claim rests on, or turn anything into "ready to file". A name that only a reading supplied gets no status windows at all. Two tests check this. One runs the gate over 622,080 combinations of facts (`tests/test_gate.py`). The other throws random model readings at whole cases under three deadline rules, more than 9,000 case checks, and requires the deadline, the coverage and the defensible minutes to stay exactly as code alone set them (`tests/test_review.py`).

**Every number is tied to a sentence.** The registry (`src/bharpai/registry/vendors.toml`) holds each vendor's commitment, credit tiers and deadline next to the sentence it was copied from. The file will not load if a commitment, a credit percentage, a tier boundary or a deadline in days is not written in its own quote, in its place: the credit is the last percentage in its table row, and the deadline number must be a number of days. If the live SLA page stops containing a sentence, that vendor is quarantined and every case for it is refused.

**Missing data is never a yes.** SLA page unreadable, plan unknown, component not mapped, a gap in the buyer's log, a write-up the reader could not read or answered without a checked quote: each has its own reason code, and none of them ends as "ready to file". When a vendor's feed is down, the agent decides from the hashed copies it already holds. A claim those copies support stays, with a line on its checklist, and nothing new is claimed. An incident that drops out of sight while still open is frozen at the moment it was last seen.

**It reaches only what it must.** Plain fetches go through a default-deny policy: GET only, HTTPS only, only the hosts in the registry, every redirect checked again, proxy settings in the environment ignored. The model is reached at one fixed host, and its key is never sent along a redirect. A test fails if any other module opens a connection.

**The log is the product.** Each run appends signed, hash-chained receipts to the `ledger` branch. When a vendor edits an incident after the fact, both versions are kept and the case is decided again, with a receipt that points at the one it replaces. Each run's last receipt also carries a hash of the case file the page shows. The page checks every signature in your browser, then checks that the case file is the one that was signed, so a case taken off the page or a changed draft or deadline shows up.

**It was attacked before it was submitted, twice.** Two other model families were given a clean copy and asked to break it. They found 16 real holes, including two ways a model reading could still reach a claim. Then they were given the fixes and asked to break those, and found 25 more, including one more way a reading could add flagged minutes. Each one is fixed and kept as a test. The second round's tests were run against the old code to see them fail. One fix was tried, measured and taken out again. The list, with what was checked and left alone, is in [`docs/ATTACKS.md`](docs/ATTACKS.md).

## How it works

```
 vendor status feed ──┐                              ┌─ SLA page (live)
                      ▼                              ▼
              feeds.py (validate)            clauses.py (quote check)
                      │                              │
                      ▼                              │
        bounds.py: strict and broad downtime         │
                      │                              │
   reader.py: model proposes windows from prose      │
              code vetoes or accepts each            │
                      │                              │
                      ▼                              ▼
        cases.py: one case per vendor, product and period
                      │
                      ▼
        gate.py: CLAIM_READY | EVIDENCE_REQUEST | REFUSED     (plain code, closed reason codes)
                      │
                      ▼
        ledger.py: one Ed25519-signed receipt per decision, hash-chained
                      │
                      ▼
        ledger branch (git)  ──►  static dashboard on GitHub Pages
```

Git is the database. GitHub Actions runs the agent, and each run arms a half-hour timer that starts the next one. GitHub Pages is the host. There is no server to keep alive, and the page a judge opens makes no model call.

| File | Job |
|---|---|
| `src/bharpai/netpolicy.py` | Default-deny fetch: GET, HTTPS, allow-listed hosts, size and time limits |
| `src/bharpai/feeds.py` | Parse and validate Statuspage incidents, hash each one |
| `src/bharpai/registry/` | Vendor SLA terms pinned to quotes |
| `src/bharpai/clauses.py` | Check the pinned quotes against the live SLA page |
| `src/bharpai/bounds.py` | Strict and broad downtime per component, interval maths |
| `src/bharpai/sla.py` | Periods, allowances, tiers and deadlines in exact fractions |
| `src/bharpai/llm.py`, `reader.py` | The model call and the code checks on its answer |
| `src/bharpai/evidence.py` | The buyer's own probe or request log |
| `src/bharpai/cases.py`, `gate.py` | Build cases and decide them |
| `src/bharpai/clerk.py` | Template text: evidence request and claim draft |
| `src/bharpai/ledger.py` | Signed, hash-chained receipts and the verifier |
| `src/bharpai/run.py`, `cli.py` | One unattended run, and the command line |
| `web/` | The static dashboard, no build step, no external requests |

## Why one model step, and code for the rest

A run has five roles, each with one contract. A fetcher may read only allow-listed hosts. A reader proposes time windows, a cause and an audience from the vendor's prose. An auditor checks every proposal against the vendor's own words. A gate decides. A clerk writes the evidence request or the draft from templates.

Only the reader is a model. The other four are code on purpose. Their inputs are structured, their rules fit in a table, and a wrong answer either costs a buyer a claim or sends a vendor a false one. A second model in any of those seats would be a second thing to audit, and nothing measured here says it would decide better than a table that can be tested over every combination.

Where a second model pass would earn its place is measured, not guessed. The four windows the reader missed on the held-out test are all second windows inside an incident where the first was found. A second read of such incidents, behind the same checks, is the next step. It is not built.

## Run it yourself

You need Python 3.12 or newer. There is one dependency, `cryptography`, for the signatures.

```sh
git clone https://github.com/Adwaith-R-Nair/bharpai
cd bharpai
python3 -m pip install -r requirements.txt
export PYTHONPATH=src

# 1. The tests. No network, no model.
python3 -m unittest discover -s tests -t .

# 2. Check the public ledger against the public key in this repository.
git fetch origin ledger
git worktree add ../bharpai-ledger origin/ledger
python3 -m bharpai verify --data ../bharpai-ledger/data --keys keys/ledger.pub.json

# 3. Your own run against the live vendors. This makes your own signing key first.
python3 -m bharpai keygen --env .env --pub my-keys.json
python3 -m bharpai run --data data --tenant tenants/example.toml --no-model
python3 -m bharpai verify --data data --keys my-keys.json

# 4. The same for a made-up buyer whose logs were written by a script. One case ends ready to file.
python3 -m bharpai run --data data-sample --tenant tenants/sample.toml --no-model
python3 -m bharpai verify --data data-sample --keys my-keys.json

# 5. The dashboard for both runs.
python3 -m bharpai site --data data --keys my-keys.json --out _site --extra sample=data-sample
python3 -m http.server -d _site 8000
```

To include the model step, put a Gemini API key in `.env` as `GEMINI_API_KEY` and drop `--no-model`. Without a key the agent still runs; it just reads no prose.

To watch your own vendors, copy `tenants/example.toml`, list what you use, and point `evidence` at a log of `time,target,ok|fail` lines if you have one. Say which of the things you use that log measures with `evidence_for`. A log counts only for those, and only for the time between two failed checks in a row. One log watches one target. The dashboard lets you paste a few lines against any case and see what they would count for, in your browser.

## Status

This table is the only place that says what works. A row says "run" only after the command beside it was run.

| Part | State |
|---|---|
| Tests | run: `python3 -m unittest discover -s tests -t .` |
| Unattended run, signing, ledger commit | run: GitHub Actions workflow `watch`, first run 30 Dec 2026 07:36 UTC. Runs start themselves: each one arms a 30 minute timer (`tick`) that starts the next. The first five runs started that way were at 10:57, 11:28, 11:59, 12:31 and 13:01 UTC on 30 Dec, all green, and their signed receipts say `timer`. GitHub's own schedule is also set and had started no run by then, which is why the timer exists (D-25) |
| Backstop for a lost timer | both timer scripts run against a stand-in for the GitHub CLI in 8 situations. The 90 minute backstop has not yet had to start a real run |
| Ledger verification in CI and in the browser | run: every `watch` run, and on every page load |
| Dashboard | run: live at the address above |
| Vendors pinned to live SLA sentences | run: Vercel (9 sentences), Cloudflare (6), Supabase (10) |
| GitHub | quarantined: its SLA document address returned HTTP 500 on every try, so nothing is pinned and every GitHub case is refused |
| Model reading of write-ups | run and scored on held-out incidents, see below. On in the public run since 30 Dec 2026 15:19 UTC, at most 12 calls per run and buyer. That run read 18 write-ups across both buyers, accepted 9 windows and refused 2. Three of its 21 calls failed with HTTP 503. No outcome changed. The dashboard also shows what code refused in the scored run, from the stored answers |
| Buyer log path (ready to file) | run: the unattended run also decides for a second, made-up buyer (`tenants/sample.toml`) whose logs were written by `tenants/make_sample_logs.py`. Its one ready-to-file case is marked as sample data on the page, in the receipt and in the draft. No real buyer log has been through it |
| Outside review | run twice: Codex CLI and Gemini CLI on a clean copy, 30 Dec 2026. Findings and fixes in `docs/ATTACKS.md`, tests in `tests/test_review.py` and `tests/test_review3.py` |
| Log preview on the page | run: checked in a browser. `tests/test_logcheck.py` runs the page's rule and the agent's rule on 300 made-up logs and requires the same seconds (it needs Node.js and is skipped without it) |
| Filing a claim | not built, on purpose |

## Measured

The model is used in one place: reading a vendor's write-up for time windows. That step was tested once on 41 incidents the prompt had never seen, against labels made by a different model family from a written spec. Split, labels and raw answers were each committed before scoring.

| First run on held-out incidents, 30 Dec 2026 | |
|---|---|
| Incidents with an answer from the model | 41 of 41 |
| Windows the agent accepted that match a label | 28 of 28 |
| Windows accepted with no support in the labels | 0 |
| Labelled windows the agent found | 28 of 32 |
| Incidents where agent and labeller agree exactly | 38 of 41 |
| The model's raw proposals that match a label, before the code checks | 28 of 32 |

The code checks removed all 4 raw proposals that matched no label and removed nothing that was labelled. The 4 misses are all second windows inside incidents where the main window was found.

After each outside review the quote checks were made stricter. Re-scoring the same stored answers gives the same table, row for row, both times (`eval/report_after_review.json`, `eval/report_after_round3.json`). Those are not unseen numbers. Each re-score caught one mistake in a new check: a rule that threw out a correct window was fixed the first time, and one that threw out three was taken out the second time.

The dashboard shows the five proposals the code refused in that run, each with the model's own quotes and the reason. A script builds that panel from the stored answers (`eval/run_eval.py refused`), and `tests/test_heldout_view.py` fails if the two drift apart.

This is a small test: one run, 32 labelled windows, a model as labeller. The method, every failure and the limits are in [`eval/RESULTS.md`](eval/RESULTS.md). To re-score it yourself with no key and no network:

```sh
PYTHONPATH=src python3 eval/run_eval.py score eval mine.json
```

## Cost and scale

Measured on one laptop with `PYTHONPATH=src python3 eval/bench.py`, which feeds made-up incidents in the real feed shape through the same code a run uses after the fetch. No network and no model are involved. Results are in `eval/bench.json`.

| Incidents | Receipts signed | Validate and decide | Sign and write, one fsync each | Verify the ledger | Peak memory |
|---|---|---|---|---|---|
| 175 (what the four live feeds returned on 30 Dec) | 188 | 0.01 s | 0.24 s | 0.02 s | 30 MiB |
| 1,750 | 1,763 | 0.09 s | 2.27 s | 0.18 s | 39 MiB |
| 17,500 | 17,513 | 0.95 s | 22.5 s | 1.77 s | 125 MiB |

Almost all of the time at the largest size is the disk sync after every receipt, which is the price of never losing a signed decision. That cost is paid once per incident: a later run signs only what changed.

For the real unattended run, the live page works out the median run time and the size of the ledger from the ledger itself, so those figures are always current. Hosting is GitHub Actions and GitHub Pages on a public repository. The model is called once per new or edited write-up, at most 12 times a run, and each call's token count is in its signed receipt.

## What this does not do

- It does not prove a breach. A status page is the vendor's own admission. It is a floor, not a measurement of your service.
- It does not file anything. A person reads the draft and sends it.
- It does not know your contract. It reads the vendor's public SLA. A negotiated agreement overrides it.
- It does not turn credit percentages into money. It never sees your bill.
- It does not judge whether an incident "really" affected you. Where the SLA asks for your logs, it asks you for them.
- Both buyers in the public run are made up. The first has no logs, so it cannot reach "ready to file" for a vendor whose SLA requires logs. That is what should happen. The second has logs written by a script, so its one ready case shows the path and nothing more.
- It does not know your billing dates. Months are calendar months in UTC. Where an SLA counts in billing months (Cloudflare), the deadline shown is the earliest date that wording allows, one month after each incident began.
- It does not check every condition an SLA sets. A notice clause such as Cloudflare's five business days is quoted on the checklist beside the draft for a person to confirm.
- It counts a vendor's status flag for as long as the flag is up, including time after the vendor posted that a fix was in and it was monitoring. When a claim rests on such minutes the checklist says so.
- A time the vendor wrote in a zone other than UTC is not used. A time with no zone is taken as UTC.
- A statement about the future, such as "we expect to be back by 15:00", can pass the quote checks as an end time. It can only widen the upper bound.
- The reader trusts the vendor's own text. A sentence planted in a vendor write-up would pass the quote checks. The harm is bounded, because a reading can only widen an upper bound or hold a claim back.
- Times are kept to the whole second, so a window can be off by under a second at each end.
- The signature chain shows that no receipt was changed or taken out of the middle. Receipts cut off the end are caught by the head the run summary records and by the history of the `ledger` branch, not by the chain alone.
- Which status page components fall under an SLA's scope is the operator's reading, written down in the registry. Components the operator has not mapped end as "coverage unknown" for a person.
- Each feed returns only its latest page of incidents. A period that starts before the oldest incident held is marked incomplete, and the agent will not say "no breach" for it.

## Other tools in this space

Complaya, Fintropy, SLA Witness, SLA Credit Watch, Uptime Audit and StackShare Stack Monitor work on SLA credits. I did not copy any of them and have not used them. I have not measured them, so I make no claim about how they decide. What Bharpai sets out to do is this: refusal as an outcome with a reason code, an evidence gate, tests that a model reading cannot create a claim, and a public decision log anyone can verify.

## Credits and disclosure

- All code, prompts and assets in this repository were written inside the event window. Nothing was copied from another repository.
- One third-party library: [cryptography](https://cryptography.io) (Apache 2.0 or BSD), for Ed25519. The unattended run uses the official GitHub Actions `checkout`, `setup-python`, `upload-pages-artifact` and `deploy-pages`.
- Model: Google Gemini (`gemini-3.5-flash-lite`) through its public API.
- Built with AI coding assistants. Claude Code wrote code under the owner's direction. Codex CLI and Gemini CLI were used as independent reviewers, and Codex produced the labels for the held-out evaluation. Every result in this repository comes from a command that was run.
- Data: public vendor status feeds and public SLA pages, fetched live and cited by address. The example buyer is made up and is labelled as such.

## Licence

MIT. See `LICENSE`.
