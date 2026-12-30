# Bharpai

**The SLA claim agent that refuses what it cannot defend.**

When a cloud or SaaS vendor misses its uptime promise, you are owed a service credit. You only get it if you ask, with evidence, before a deadline. Bharpai (Hindi: making good a loss) is an autonomous agent that watches your vendors' public status feeds, reads every outage, and decides whether a claim under the vendor's published SLA can be defended.

Every case ends one of three ways:

- **Claim ready**: a packet with the quoted clause, the vendor's own admission, the computed downtime bounds and the deadline, waiting for a person to approve.
- **Evidence request**: the exact thing that is missing, such as your own error logs for a named window.
- **Refused**: with the reason code, when the published rules do not support a claim.

Built for the Zyrelyx Global AI Hackathon, 30 to 31 December 2026.

## Status

This table is the only place that says what works. A row says "run" only after the command beside it has been run.

| Part | State |
|---|---|
| Plan, rubric, attacks | written, see `docs/` |
| Status feed reader | not built |
| Downtime bounds | not built |
| Investigator and auditor | not built |
| Eligibility gate | not built |
| Signed receipts and verifier | not built |
| Dashboard | not built |
| Unseen-case score | not measured |

## Why it is built this way

- **None of the SLAs we read pays automatically.** Each one needs a request inside a window of 15 to 60 days, usually with evidence. The sources are listed in `docs/EVENT.md` and `docs/ATTACKS.md`.
- **A status page is not the SLA measure.** It is the vendor's own admission, so it is a lower bound, and it often disagrees with the vendor's own written summary. Tools that turn status pages straight into "you are owed money" are wrong most of the time.
- **So the model proposes and code decides.** The model reads incident text and gathers evidence under a call budget. Plain tested code computes downtime, checks every quote against the source, applies the clause, and picks the outcome. Every decision is written as a signed, hash-chained receipt that anyone can verify.

## What this does not do

- It does not prove a breach. It prepares a claim candidate and says which evidence only you can supply.
- It does not file anything. A person approves and sends.
- It does not know your contract. It reads the vendor's public SLA; a negotiated agreement overrides it.
- It does not measure your own traffic unless you give it your logs.

## Other tools in this space

Complaya, Fintropy, SLA Witness, SLA Credit Watch, Uptime Audit and StackShare Stack Monitor work on SLA credits. We did not copy any of them and have not used them. Where Bharpai differs is the refusal outcome, the evidence gate and the public, verifiable decision log.

## Credits and disclosure

- All code, prompts and assets in this repository were written inside the event window.
- Third-party components are listed in `pyproject.toml` and credited here as they are added.
- Built with AI coding assistants. Claude Code wrote code under the owner's direction; Codex CLI and Gemini CLI were used as independent reviewers. Every result in this repository comes from a command that was run.
- Data: public vendor status feeds and public SLA pages, fetched live and cited by URL.

## Licence

MIT. See `LICENSE`.
