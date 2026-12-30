# Held-out results for the narrative reader

One model run, on 30 December 2026. The numbers under "First result" are the first pass over the held-out incidents, before anything was changed. A later re-score of the same stored answers, after the outside review made the code checks stricter, is listed under it in its own section and its own file. The first section stays as it is.

## What was measured

The reader is the one place a model is used. It reads a vendor's incident write-up and proposes time windows in which the vendor's own sentences say customers were affected. Code then checks every proposal and keeps or vetoes it.

This test asks: on incidents the prompt never saw, do the windows that survive the code checks match what an independent labeller found in the same text?

It does not measure the gate. The gate is plain code and is covered by unit tests, including the property test that a model window cannot create a claim.

## How it was kept honest

1. **Split fixed first.** An incident is held out when `int(sha256(id)[:8], 16) % 4 == 0`. That gave 41 of 175 incidents (Cloudflare 13, Vercel 11, GitHub 10, Supabase 7). The split was committed and pushed before the reader was run on anything (`split.json`).
2. **Prompt frozen on other incidents.** Prompt r1 was tried on 10 development incidents and r2 on 20. No held-out incident was read during that work.
3. **Labels from a different model family, from a written spec.** Codex CLI was given only `LABELLING.md` and `held_out_logs.txt`. It never saw the reader's prompt, code or answers. Labels were committed and pushed before scoring (`labels.json`).
4. **Raw answers kept.** The model's unedited answers are in `answers/`, committed before scoring. The incidents themselves are in `snapshots/`. Anyone can re-run the checks and the scoring with no model and no key.
5. **Strict matching.** An accepted window counts as correct only if its start and end both equal a labelled window to the minute.

Order of commits: split, labelling spec and logs, labels, raw answers, first report.

## First result

From `report.json`:

| Measure | Value |
|---|---|
| Held-out incidents with an answer from the model | 41 of 41 |
| Windows the labeller found | 32 |
| Distinct windows the agent accepted | 28 |
| Accepted windows that match a label | 28 of 28 |
| Accepted windows with no label (unsupported) | 0 |
| Labelled windows the agent found | 28 of 32 (87.5%) |
| Incidents where the two agree exactly | 38 of 41 (92.7%) |
| Proposals vetoed by code | 5 |
| Labelled minutes beyond what the agent already counts from the feed | 4,767 |
| Of those, minutes the agent recovered | 4,066 (85.3%) |
| Unsupported minutes added | 0 |

"What the agent already counts from the feed" is the status flags, or the whole incident span where the feed gives no per-component timeline. An earlier version of this page called that "the status flags alone", which was too narrow a name for it.

The run's own log showed no failed model call. That log was not committed, so the files here show only that all 41 incidents have an answer.

"Distinct" means a start and end pair. The reader files one window per service, so the same pair can appear more than once: 37 service windows were accepted, covering 28 distinct pairs.

## What the code checks did

From `checks.json`, on the same answers:

| | Distinct windows | Match a label |
|---|---|---|
| Model's raw proposals | 32 | 28 (87.5%) |
| After the code checks | 28 | 28 (100%) |

All 4 raw proposals that matched no label were vetoed, and no labelled window was vetoed. In each of the 4 the model had taken an end time from a header line that we added, not from the vendor's sentences, so the clock time was not inside its quote (three vetoed as TIME_NOT_IN_QUOTE, one as QUOTE_NOT_IN_SOURCE).

The fifth veto was a quote the model had shortened with "..." in the middle. The same window was accepted for other services with true quotes, so only the copy for one service was lost.

## After the outside review (not an unseen number)

Two other model families attacked the code after the first result (see `docs/ATTACKS.md`). Four reader checks were made stricter: a quote must sit inside one update and not run across two, it must match as whole words so that "5:10" cut out of "15:10" fails, a twelve-hour time needs its am or pm, and a proposed time with seconds is thrown out.

The model was not called again. The same stored answers were re-checked and re-scored into `report_after_review.json` and `checks_after_review.json`. Every row is the same as in the first report: 28 of 28 accepted windows match a label, 28 of 32 labelled windows found, 38 of 41 incidents exact, 5 vetoes.

This is a regression check, not a second unseen result. The first version of the whole-word rule threw out one correct window, whose end quote began with a hyphen ("-07:43 UTC"). The re-score showed that, the rule was fixed, and a test now holds the case. So the held-out set has now been used once to find a mistake.

## After the second outside review (not an unseen number)

The same two outside models were asked to break the fixes (see `docs/ATTACKS.md`, round 3). Four more reader checks came out of it: a quote may not stop at a clock time when the vendor's text goes on with am or pm, a time written in a zone other than UTC is not used, a quote that names a day holds the window to that day, and a proposed time with a fraction of a second is thrown out.

The model was not called again. The stored answers were re-checked and re-scored into `report_after_round3.json` and `checks_after_round3.json`. Every row is again the same as in the first report.

One more check was tried and taken out. It refused any time later than the posting time of the update it was quoted from, to stop "we expect to be back by 15:00" being read as an end time. On these same stored answers it threw out 3 correct windows (25 of 32 found instead of 28), because vendors backdate a write-up to the start of the incident it describes. The held-out set has now been used twice to find a mistake in a check. Neither time was the prompt or the model changed.

Two holes in the scoring script itself were fixed as well. An incident with no stored answer now counts in the minute totals, not only in the window and incident counts, and `checks` no longer stops when an answer is missing. All 41 incidents have an answer, so no number here moved.

## After the fourth review round (not an unseen number)

A time written with an offset, such as "14:05 UTC+2", is now refused. Re-scoring the same stored answers gives the first table again, row for row: `eval/report_after_round4.json`.

## Failures

All 4 missed windows are second windows inside incidents where the main window was found:

| Incident | Missed window | The vendor's words |
|---|---|---|
| `github/121bhnw0ptrb` | 2 Dec 16:00 to 23:00 | "notification delivery recovered shortly after 23:00 UTC" |
| `github/qn8mfv6q5hlx` | 25 Nov 15:43 to 16:21 | "Between 15:43 and 16:21 UTC, server errors averaged" |
| `github/xxb3l2bm76dr` | 9 Nov 09:23 to 10:37 | "Until mitigation at 10:37 UTC" |
| `github/xxb3l2bm76dr` | 9 Nov 01:00 to 11:40 | "delays for a small share began as early as 01:00 UTC" |

A missed window makes the upper bound too small. That can turn a question for a person into a refusal. It cannot create a claim.

## Limits of this test

- **Small.** 41 incidents and 32 labelled windows. One run. Read the percentages as counts.
- **The labeller is a model.** The labels were not checked line by line by a person. As a spot check, every miss and every veto above was read against the vendor text, and the 17 incidents with no label were scanned for clock times. Three of those contain a start time with no end time in the vendor's sentences, which the spec leaves out.
- **Start-only windows are left out on purpose.** When a vendor writes "beginning at 21:05 UTC" and never states an end, no window is accepted, because the end would have to come from a timestamp and not from the vendor's words. The model is told to propose nothing in that case. In one of the three held-out cases (`vercel/j0ll7yc1jscj`) it proposed an end taken from the resolved stamp anyway, and code vetoed it. Where the feed carries status flags they cover the time from when the incident was posted. The time before it was posted is not counted. In the three held-out cases that is 17 minutes, 98 minutes and 6 hours.
- **Which service a window belongs to was not scored.** Code keeps the model's service only when the feed lists it or the text names it, and files the rest as Unattributed.
- **Every held-out incident was read here. The scheduled run reads fewer.** To stay inside a call budget it reads only incidents that can still change a case for the buyer it is run for, newest first. This test says how well the reader reads, not how much of the feed a given run will read.
- **Four vendors, one feed format.** Each feed returns only its latest page, so the incidents run from June to December 2026 and the span differs by vendor.

## Run it again

The 41 held-out incidents are stored in `snapshots/` as the agent keeps them, which is the validated record and not the raw feed bytes. So this needs no network, no model and no key:

```sh
export PYTHONPATH=src
python3 eval/run_eval.py score eval second.json     # re-runs the code checks on answers/ and scores them
python3 eval/run_eval.py checks eval second_checks.json
```

`score` and `checks` refuse to overwrite `report.json` and `checks.json`, so a later run has to name its own files. An incident with no stored answer stays in every denominator and counts as a miss.
