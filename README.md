# Bharpai

**The SLA claim agent that refuses what it cannot defend.**

Live dashboard: https://adwaith-r-nair.github.io/bharpai/

When a cloud or SaaS vendor misses its uptime promise, you are owed a service credit. You only get it if you ask, with evidence, before a deadline. Most teams never ask, and the tools that do the asking for them turn a status page straight into "you are owed money", which is wrong most of the time.

Bharpai (Hindi: making good a loss) is an autonomous agent that does the careful version of that job. Twice an hour, with nobody pressing anything, it:

1. reads each vendor's public status feed and keeps a copy of every incident,
2. fetches the vendor's SLA page again and checks that every sentence it relies on is still there, word for word,
3. computes how much downtime the vendor itself admits, as a lower and an upper bound,
4. has a model read the vendor's written updates for time windows the status flags missed, and throws out every proposal whose quote is not in the text,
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

**The model cannot create a claim.** The model reads prose and proposes time windows. Code checks each one: the quoted words must be in the vendor's text, the clock time must be inside the quote, the window must sit near the incident. What survives can only widen the upper bound, which can turn a refusal into a question for a person. It can never turn anything into "ready to file". A test checks this over more than 300,000 combinations of inputs (`tests/test_gate.py`).

**Every number is tied to a sentence.** The registry (`src/bharpai/registry/vendors.toml`) holds each vendor's commitment, credit tiers and deadline next to the sentence it was copied from. The file will not load if a number is not inside its own quote. If the live SLA page stops containing a sentence, that vendor is quarantined and every case for it is refused.

**Missing data is never a yes.** Feed down, SLA page unreadable, plan unknown, component not mapped, history incomplete: each has its own reason code, and none of them ends as "ready to file".

**It reaches only what it must.** Plain fetches go through a default-deny policy: GET only, HTTPS only, only the hosts in the registry, every redirect checked again. The model is reached at one fixed host. A test fails if any other module opens a connection.

**The log is the product.** Each run appends signed, hash-chained receipts to the `ledger` branch. When a vendor edits an incident after the fact, both versions are kept and the case is decided again, with a receipt that points at the one it replaces.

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

Git is the database. GitHub Actions is the scheduler. GitHub Pages is the host. There is no server to keep alive, and the page a judge opens makes no model call.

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

# 4. The dashboard for your run.
python3 -m bharpai site --data data --keys my-keys.json --out _site
python3 -m http.server -d _site 8000
```

To include the model step, put a Gemini API key in `.env` as `GEMINI_API_KEY` and drop `--no-model`. Without a key the agent still runs; it just reads no prose.

To watch your own vendors, copy `tenants/example.toml`, list what you use, and point `evidence` at a log of `time,target,ok|fail` lines if you have one.

## Status

This table is the only place that says what works. A row says "run" only after the command beside it was run.

| Part | State |
|---|---|
| Tests | run: `python3 -m unittest discover -s tests -t .` |
| Unattended run, signing, ledger commit | run: GitHub Actions workflow `watch`, first run 30 Dec 2026 07:36 UTC. The schedule is minutes 7 and 37 of every hour. Every run so far was started by a push; the first run started by the schedule has not been seen yet |
| Ledger verification in CI and in the browser | run: every `watch` run, and on every page load |
| Dashboard | run: live at the address above |
| Vendors pinned to live SLA sentences | run: Vercel (9 sentences), Cloudflare (6), Supabase (10) |
| GitHub | quarantined: its SLA document address returned HTTP 500 on every try, so nothing is pinned and every GitHub case is refused |
| Model reading of write-ups | run locally and scored, see below. In the scheduled run it is on only once the repository has a `GEMINI_API_KEY` secret; the dashboard says which |
| Buyer log path (ready to file) | run in tests with made-up logs only. No real buyer log has been through it |
| Filing a claim | not built, on purpose |

## Measured

The model is used in one place: reading a vendor's write-up for time windows. That step was tested once on 41 incidents the prompt had never seen, against labels made by a different model family from a written spec. Split, labels and raw answers were each committed before scoring.

| First run on held-out incidents, 30 Dec 2026 | |
|---|---|
| Incidents read | 41 of 41, no failed calls |
| Windows the agent accepted that match a label | 28 of 28 |
| Windows accepted with no support in the labels | 0 |
| Labelled windows the agent found | 28 of 32 |
| Incidents where agent and labeller agree exactly | 38 of 41 |
| The model's raw proposals that match a label, before the code checks | 28 of 32 |

The code checks removed all 4 raw proposals that matched no label and removed nothing that was labelled. The 4 misses are all second windows inside incidents where the main window was found.

This is a small test: one run, 32 labelled windows, a model as labeller. The method, every failure and the limits are in [`eval/RESULTS.md`](eval/RESULTS.md). To re-score it yourself with no key and no network:

```sh
PYTHONPATH=src python3 eval/run_eval.py score eval mine.json
```

## What this does not do

- It does not prove a breach. A status page is the vendor's own admission. It is a floor, not a measurement of your service.
- It does not file anything. A person reads the draft and sends it.
- It does not know your contract. It reads the vendor's public SLA. A negotiated agreement overrides it.
- It does not turn credit percentages into money. It never sees your bill.
- It does not judge whether an incident "really" affected you. Where the SLA asks for your logs, it asks you for them.
- The buyer in the public run is an example profile with no logs, so the public run cannot show a "ready to file" case for a vendor whose SLA requires logs. That is what should happen.
- Which status page components fall under an SLA's scope is the operator's reading, written down in the registry. Components the operator has not mapped end as "coverage unknown" for a person.
- Each feed returns only its latest page of incidents. A period that starts before the oldest incident held is marked incomplete, and the agent will not say "no breach" for it.

## Other tools in this space

Complaya, Fintropy, SLA Witness, SLA Credit Watch, Uptime Audit and StackShare Stack Monitor work on SLA credits. I did not copy any of them and have not used them. Where Bharpai differs is the refusal outcome, the evidence gate, the proof that the model cannot create a claim, and the public, verifiable decision log.

## Credits and disclosure

- All code, prompts and assets in this repository were written inside the event window. Nothing was copied from another repository.
- One third-party library: [cryptography](https://cryptography.io) (Apache 2.0 or BSD), for Ed25519. The scheduled run uses the official GitHub Actions `checkout`, `setup-python`, `upload-pages-artifact` and `deploy-pages`.
- Model: Google Gemini (`gemini-3.5-flash-lite`) through its public API.
- Built with AI coding assistants. Claude Code wrote code under the owner's direction. Codex CLI and Gemini CLI were used as independent reviewers, and Codex produced the labels for the held-out evaluation. Every result in this repository comes from a command that was run.
- Data: public vendor status feeds and public SLA pages, fetched live and cited by address. The example buyer is made up and is labelled as such.

## Licence

MIT. See `LICENSE`.
