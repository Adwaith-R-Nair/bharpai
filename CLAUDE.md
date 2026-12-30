# Bharpai: working notes for coding agents

Bharpai is an autonomous agent that decides whether an SLA service-credit claim against a vendor can be defended, for teams that buy cloud and SaaS.
Read `docs/PLAN.md`, `docs/DECISIONS.md` and `docs/RUBRIC.md` before changing behaviour. Re-read them after any context compaction.

## Invariants (do not break these)

1. **The model never decides.** `gate`, `sla`, `bounds` and `ledger` must not import the model client. A test enforces it. (D-02)
2. **No quote, no claim.** Every quote in a finding is string-matched against the fetched source text by code. (D-02)
3. **Missing data is never a yes.** Unreadable, late or absent input ends as EVIDENCE_REQUEST or REFUSED, never CLAIM_READY. A claim that hashed copies already support stays when a feed is down; nothing new is claimed from missing data. (D-02)
4. **Default-deny network.** Only hosts in the registry, GET only, every call with a timeout. (D-05) The scout is apart from the run: it reads one SLA page on one host that a person typed, and nothing it writes is used until a person approves it.
5. **One signed receipt per decision.** The ledger is append-only and hash-chained; `verify` must pass in CI. (D-04)
6. **Nothing is filed automatically.** A person approves; the agent never sends anything to a vendor. (D-02)
7. **No unmeasured number.** Every figure in the README, site, video and form comes from a committed report file. (EVENT.md: fabricated results disqualify)
8. **The first unseen-case score is never overwritten.** The held-out split is fixed by hash before prompt work. (D-06)
9. **Built in the window, nothing copied.** No file from any other repository. Third-party code is credited. (EVENT.md)
10. **The README status table is the truth.** A row says "run" only after its command was run.

## Event facts

- Deadline: 31 Dec 2026, 8:45 PM IST (GMT+5:30)
- Criteria: Technical Architecture & Engineering Depth 35%, Innovation & Originality 25%, Real-World Utility & Scalability 25%, Execution & Demo Clarity 15%. Source: https://zyrelyx-global-ai-hackathon.devpost.com/
- Required: live or inspectable deployment, public repository with README, 2 to 4 minute video, architecture and setup summary
- Banned: code from outside the window, uncredited third-party code, fabricated numbers

## Style

- No em dashes or en dashes anywhere. Plain English, short sentences.
- Commits: Conventional Commits, one logical change, the owner as sole author, no AI trailer lines. Stage named files.
- Short docs. Decisions in `docs/DECISIONS.md`, progress in `docs/BUILD_LOG.md`.
- One heavy job at a time on this laptop.
