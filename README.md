# Bharpai

**The SLA claim agent that refuses what it cannot defend.**

Live: https://adwaith-r-nair.github.io/bharpai/

Video, 3 minutes 9 seconds: https://youtu.be/yKcZStfMAHA

When a cloud vendor misses its uptime promise, you are owed a service credit. You only get it if you ask, with evidence, before a deadline. "The vendor was down, so you are owed money" skips the hard part: the contract measures your own service, asks for your own logs and leaves causes out.

Bharpai (Hindi: making good a loss) does the careful version of that job. Every half hour, with nobody pressing anything, it reads four vendors' public outage reports, checks them against the vendors' own SLA pages, looks into what is still open, and ends every case one of three ways:

| Outcome | Meaning |
|---|---|
| **Ready to file** | The vendor's own status flags, and your logs where the SLA asks for them, put uptime below the promise. A draft waits for a person. Nothing is sent. |
| **Evidence needed** | A claim is possible and something is missing. The agent says exactly what: your logs for listed windows, your plan, or the sentence of the contract a person should read. |
| **Refused** | The published rules do not support a claim, or the agent could not read them today. The reason and the SLA sentence are shown. |

Built for the Zyrelyx Global AI Hackathon, 30 to 31 December 2026.

## The agents, and who checks them

```mermaid
flowchart TD
    P([A person names a vendor]) --> SC[Scout<br/>model: drafts the terms, with a quote for each]
    SC --> SK{Code: is each quote<br/>on the page?}
    SK -- refused, with the reason --> SC
    SK --> AP([A person approves])
    AP --> REG[(Registry<br/>terms tied to sentences)]

    F[Fetcher<br/>code: allow-listed hosts only] --> CL{Code: are the SLA<br/>sentences still there?}
    REG --> CL
    F --> R[Reader<br/>model: finds time windows in the write-up]
    R --> V{Code: words, clock time,<br/>day and zone in the text?}
    V --> D
    CL --> D[Gate<br/>plain code decides]
    D -- open question + a grant --> I[Investigator<br/>model: picks its own steps]
    I --> T{Code: inside the grant?<br/>quote in the source?}
    T -- result or refusal --> I
    T -- can add doubt, never a claim --> D
    D --> L[(Signed ledger<br/>one receipt per decision)]
    L --> RP[Replay<br/>code: decide it all again and compare]
    L --> S[Static page<br/>checks every signature in your browser]
```

Three jobs are done by a model, because they are about reading prose: the **reader**, the **investigator** and the **scout**. Each one proposes, and code checks what it says against the source before anything uses it. Deciding, counting, dates and signing are plain code, because a wrong answer there costs a buyer a claim or sends a vendor a false one.

**The investigator.** Code asks the gate which unknown fact could change a case, and turns each into a question with a grant: these tools, these incidents, this many steps. The model picks its own steps, sees each result and goes on until it stops or a limit stops it. An action outside the grant is refused, and the refusal is shown. What it finds is kept as exact quotes, so a buyer gets "read this sentence of the contract", not an opinion.

**The scout.** What happens with vendor 50? A person gives one SLA address. The scout fills in the terms with a quote for each, takes code's refusals back and repairs them, then argues against its own draft. A rule our registry has no word for ends as "cannot express yet", not as a near fit. The live agent refuses a draft until a person has approved it.

## What makes it different

**What a model says can only add doubt.** It can widen the upper bound of the downtime, which can turn a refusal into a question. It can hold a claim back. It cannot create a claim, move a deadline or change what is covered. Tests check this over 622,080 combinations of facts at the gate (`tests/test_gate.py`), over random readings on whole cases (`tests/test_review.py`), and over random and hostile investigator findings (`tests/test_casework.py`).

**Every decision can be worked out again.** `replay` takes the stored inputs of every decision in force, with no network and no model, decides again, and compares the outcome, the reasons and every number with the signed receipt. It runs after every live run.

**Every number is tied to a sentence.** The registry holds each promise, credit tier and deadline next to the sentence it came from, and will not load if the number is not in the sentence. Each run looks for every sentence on the live SLA page. If one is gone, every case for that vendor is refused.

**Missing data is never a yes.** A page that does not load, an unknown plan, a gap in your log or a write-up the model could not read each has its own reason code, and none of them ends as ready to file.

**It reaches only what it must.** GET only, HTTPS only, only the hosts in the registry, every redirect checked again. The model sits at one fixed host. A test fails if any other module opens a connection.

**It was attacked before it was submitted.** Five rounds: one on the idea, three on the code and one on the live page, with models from three families. Each was asked to find what is wrong. The holes they found, the fixes and what was left alone are in [`docs/ATTACKS.md`](docs/ATTACKS.md).

## The code

Git is the database, GitHub Actions runs the agent, and each run arms a half-hour timer that starts the next one. GitHub Pages is the host. There is no server to keep alive, and the page makes no model call.

| File | Job |
|---|---|
| `netpolicy.py`, `feeds.py` | Default-deny fetch. Parse, validate and hash each incident |
| `registry/`, `clauses.py` | Vendor terms pinned to quotes, checked against the live SLA page |
| `bounds.py`, `sla.py` | Lower and upper downtime, allowances, tiers and deadlines in exact fractions |
| `llm.py`, `reader.py`, `writeups.py` | The model call, the reader and the code checks on its answers |
| `planner.py`, `tools.py`, `investigator.py`, `casework.py` | Questions, grants, the investigator's loop, and which case goes first |
| `findings.py` | What the investigator found, signed and checked again on every use |
| `evidence.py`, `evidence_help.py`, `actions_check.py` | Your own log, and how to get it |
| `cases.py`, `gate.py`, `derive.py` | Build cases and decide them. Inputs in, decisions out, nothing else |
| `ledger.py`, `store.py`, `replay.py` | Signed, hash-chained receipts, saved state, and deciding it all again |
| `scout.py`, `scout_checks.py` | Draft a new vendor, and check the draft |
| `clerk.py` | Evidence request and claim draft, from templates |
| `run.py`, `cli.py` | One unattended run, and the command line |
| `web/` | The page. No build step, no request to any other site |

All under `src/bharpai/` except `web/`. Why each choice was made is in [`docs/DECISIONS.md`](docs/DECISIONS.md).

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

#    Then work out every decision in force again, with no network and no model.
python3 -m bharpai replay --data ../bharpai-ledger/data --keys keys/ledger.pub.json
#    The sample buyer shares the first buyer's stored readings, so say where they are.
python3 -m bharpai replay --data ../bharpai-ledger/sample --readings-from ../bharpai-ledger/data --keys keys/ledger.pub.json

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

To watch your own vendors, copy `tenants/example.toml`, list what you use, and point `evidence` at a log of `time,target,ok|fail` lines if you have one. Say which of the things you use that log measures with `evidence_for`. A log counts only for those, and only for the time between two failed checks in a row, at most five minutes apart. One log watches one target. The page lets you drag, type or paste when you were down against any case and see what it would count for, in your browser.

To draft a new vendor (needs the Gemini key):

```sh
python3 -m bharpai scout --id acme --name Acme --sla-url https://acme.example/sla --status-host status.acme.example --out drafts
```

## Status

This table is the only place that says what works. A row says "run" only after the command beside it was run.

| Part | State |
|---|---|
| Tests | run: `python3 -m unittest discover -s tests -t .` |
| Unattended run, signing, ledger commit | run: GitHub Actions workflow `watch`, since 30 Dec 2026 07:36 UTC. Each run arms a 30 minute timer that starts the next. GitHub's own schedule is also set and is slow to start: its first run came at 15:33 UTC (D-25) |
| Backstop for a lost timer | both timer scripts run against a stand-in for the GitHub CLI in 8 situations. The 90 minute backstop has not yet had to start a real run |
| Ledger check in CI and in the browser | run: every `watch` run, and on every page load |
| Replay | run: after every `watch` run since 30 Dec 2026 17:23 UTC. In that first one, 31 of 31 and 12 of 12 decisions came out as signed. It ends with an error if one differs or could not be checked |
| Vendors pinned to live SLA sentences | run: Vercel (9 sentences), Cloudflare (6), Supabase (10), GitHub (12) |
| Reader | run and scored on incidents it had not seen, see below. On in the public run since 30 Dec 2026 15:19 UTC, at most 12 model calls per run and buyer |
| Investigator | run and measured on 20 development incidents, see below. In the public run since 30 Dec 2026 19:09 UTC. By 31 Dec 11:20 UTC it had worked on 11 questions in 4 real cases: 104 steps, 10 of them refused by code, 10 questions finished and 1 stuck, no outcome changed. Its search for reasons against a ready claim is built but off, because it was not measured |
| Scout | run on ten vendors it had not seen, see below. Its three first-run drafts and one later one are not in use. Its GitHub workflow has not been run |
| Your log, to ready to file | run: a second, made-up buyer (`tenants/sample.toml`) has logs written by `tenants/make_sample_logs.py`. Its one ready case is marked as sample data on the page, in the receipt and in the draft. No real buyer's log has been through it |
| `actions-check` for GitHub Actions | run on this repository's own runs. It is a screen for a person and never feeds a decision |
| Trying a log on the page | run: checked in a browser. `tests/test_logcheck.py` runs the page's rule and the agent's rule on 300 made-up logs and requires the same seconds (needs Node.js, skipped without it) |
| Filing a claim | not built, on purpose |

## Measured

Three model jobs, three tests. All are small, and all are written up with their failures.

### Reader: time windows in a write-up

Tested once on 41 incidents the prompt had never seen, against labels made by a different model family from a written spec. Split, labels and raw answers were each committed before scoring.

| First run on held-out incidents, 30 Dec 2026 | |
|---|---|
| Incidents with an answer from the model | 41 of 41 |
| Windows the agent accepted that match a label | 28 of 28 |
| Windows accepted with no support in the labels | 0 |
| Labelled windows the agent found | 28 of 32 |
| Incidents where agent and labeller agree exactly | 38 of 41 |
| The model's raw proposals that match a label, before the code checks | 28 of 32 |

The code checks removed all 4 raw proposals that matched no label and removed nothing that was labelled. The 4 misses are all second windows inside incidents where the main window was found.

After each outside review the quote checks were made stricter. Re-scoring the same stored answers gives the same table, row for row, all three times (`eval/report_after_review.json`, `eval/report_after_round3.json`, `eval/report_after_round4.json`). Those are not unseen numbers. The first two re-scores each caught one mistake in a new check: a rule that threw out a correct window was fixed, and one that threw out three was taken out.

The page shows the five proposals the code refused in that run, each with the model's own quotes and the reason.

This is a small test: one run, 32 labelled windows, a model as labeller. The method, every failure and the limits are in [`eval/RESULTS.md`](eval/RESULTS.md). To re-score it yourself with no key and no network:

```sh
PYTHONPATH=src python3 eval/run_eval.py score eval mine.json
```

### Investigator: does choosing its own steps help?

| 20 development incidents, 30 Dec 2026 | Investigator | Compared with |
|---|---|---|
| Labelled windows found, on the 7 incidents both answered | 11 of 11 | the reader: 8 of 11 |
| Tokens for those 7 | 27,514 | the reader: 7,905 |
| Accepted windows with no label | 0 | the reader: 0 |
| Questions about what the SLA covers, answered | 2 of 6 | a fixed word search: 6 of 6, with 42 of its 60 sentences wrong |

So it earns its place on windows, where it finds the second outage inside a long write-up, and it is sent only where the reader failed or left a clock time unused. On scope questions it did not beat plain code, and code now adds the defining sentence itself. The labels were made before any model output, by the same model family that wrote the investigator. Method, failures and later changes: [`eval/investigate/RESULTS.md`](eval/investigate/RESULTS.md).

### Scout: terms of a vendor it has never seen

| First run on ten unseen SLA pages, 30 Dec 2026 | Terms |
|---|---|
| Right | 70 of 77 |
| Wrong, stopped by code | 3 |
| Right, refused by code | 2 |
| Wrong, not stopped by code | 2, neither in a draft |

Three vendors got a full draft (Atlassian, GitHub, Twilio), five have a rule our registry cannot express yet, and two ended with a term code still refused. GitHub's terms had also been pinned separately, and the two agree on the promise, the period, the tiers and the deadline, and differ on the plan's name. The labels were made by a model and not checked by a person. Every field: `eval/scout/report.json`, and on the page. A review then made four of the checks stricter. Over 66 stored answers that changes two: one wrong answer is now stopped, and one right answer is asked for again with a better quote (`eval/scout/recheck.json`).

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

- It does not settle a claim. A status page is the vendor's own admission. It is a floor, not a measurement of your service.
- It does not file anything. A person reads the draft and sends it.
- It does not know your contract. It reads the vendor's public SLA. A negotiated agreement overrides it.
- It does not know your bill. The page does arithmetic on a number you type, in your browser, and that is all.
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
- Each feed returns only its latest page of incidents. A period that starts before the oldest incident held is marked incomplete, and the agent will not say that it fits the allowance.
- GitHub counts Actions by runs that gave no output within five minutes, not by outage minutes. For Actions, the vendor's flags only show where to look in your own runs.
- Replay takes two things from signed receipts and does not repeat them: the check of the SLA sentences, because vendors' pages are not stored, and the investigator's notes on SLA sentences, which change no decision.
- A one-word product name counts only with a capital letter (D-30), and this misses real mentions. In the public run code refused "the auth service is not starting correctly" as naming Supabase Auth, and the investigator got stuck there. The case still asks a person.
- The scout cannot check that something is absent, such as "no logs needed". Those terms are marked for a person.

## Other tools in this space

Complaya, Fintropy, SLA Witness, SLA Credit Watch, Uptime Audit and StackShare Stack Monitor work on SLA credits. I did not copy any of them and have not used them. I have not measured them, so I make no claim about how they decide. What Bharpai sets out to do is this: refusal as an outcome with a reason code, an evidence gate, tests that a model reading cannot create a claim, and a public decision log anyone can verify.

## Credits and disclosure

- Apart from the third-party files named here, all code, prompts and assets in this repository were written inside the event window. Nothing was copied from another repository.
- The agent uses one third-party library: [cryptography](https://cryptography.io) (Apache 2.0 or BSD), for Ed25519. The unattended run uses the official GitHub Actions `checkout`, `setup-python`, `upload-pages-artifact` and `deploy-pages`.
- Model: Google Gemini (`gemini-3.5-flash-lite`) through its public API.
- Built with AI coding assistants. Claude Code wrote code under the owner's direction, with several agents working on separate branches. Codex CLI and Gemini CLI were used as independent reviewers. Codex produced the labels for the reader's test. Claude produced the labels for the investigator's and the scout's. Every result in this repository comes from a command that was run.
- The page's opening film uses [three.js](https://threejs.org) 0.180.0 (MIT) and [GSAP](https://gsap.com) 3.15.1 with ScrollTrigger (GreenSock's [standard no charge licence](https://gsap.com/standard-license)). Both are unchanged copies in `web/vendor`, and a test checks their hashes. The scenes are drawn from the agent's own case and ledger.
- Typeface: Anek Latin by Ek Type, SIL Open Font License 1.1, file in `web/fonts`.
- Data: public vendor status feeds and public SLA pages, fetched live and cited by address. The example buyer is made up and is labelled as such.

## Licence

MIT. See `LICENSE`.
