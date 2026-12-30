# Borrowed

The owner's earlier competition repositories were read as a library of ideas and failure patterns. No file, module, prompt text or commit was copied. Everything in this repository was written inside the event window.

## Taken (ideas only)

| From | Idea | How it shows up here |
|---|---|---|
| Praman | The model proposes, plain code decides. Closed list of reason codes. A CI check that decision code never imports a model client | `gate`, `sla`, `bounds` and `ledger` may not import the model client; a test enforces it |
| Praman | Split the eval set by a hash fixed before tuning. Never overwrite the first score | `eval/` split and the score table in RUBRIC.md |
| Praman | Refusals must not leak limits; untrusted text is delimited as data | Incident text is passed as data; prompts say so and tests feed hostile text |
| Exhibita | Mark each exhibit as Record or Inference. Show coverage, never a win probability | Each line of a claim packet is marked Admission, Clause, Computed or Missing |
| Exhibita | A fresh account found more bugs than any review | Judge dry run from a clean clone and a private window |
| Samjho | Record separate facts separately; sign the record | One receipt per decision, signed, covering the whole decision body |
| plumbline | A fresh-context auditor that cannot edit; a checker must see different inputs from the worker | The auditor recomputes from the component timeline, never from the narrative |
| last-good-dollar | Arithmetic belongs to code, in integers | Downtime in whole seconds, uptime as exact fractions |
| glintkite | Reject stale results by revision; read back after acting | A case reopens when the vendor edits an incident (content hash changes) |
| sandeha | A decision made from a score must beat a simple baseline at the same cost | The agent is scored against a status-page-only baseline on the same unseen cases |

## Rejected, with reasons

| From | What | Why not |
|---|---|---|
| Praman | One global ledger lock | Would not scale past one tenant; our ledger is per run and append-only in git |
| Praman, last-good-dollar | Corpus and policy written by the same author; retest on disclosed cases reported as quality | Labels here come from a different model family plus an owner spot check, and the first run is the headline |
| plumbline | Same-model second solution; late review pass; reviewer that may rewrite | Measured there as no gain or a loss; both copies share the misreading |
| Exhibita | Phrase lexicon as the classifier | Misreads never ended by adding phrases |
| AegisAI | Confidence computed inside a prompt | A number the model invents is not evidence |
| Praman | Hosting and story left to the last days; 91,000 words of logs | Deploy on day one; short docs |

## Where this goes further than the library

- The agent runs unattended on live public data and its decisions are published as they are made (the earlier agents stopped at a decision behind a demo button, or were read-only).
- The audit uses a second input, not a second opinion from the same input.
- The held-out labels are not written by the author of the prompts.
