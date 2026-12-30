# Investigator test: results

Run on 30 December 2026 with `gemini-3.5-flash-lite`, prompt `i1`. The one-shot reader used prompt `r2` and the same model. Rules: `CORRECT.md`. First score: `report.json`. Raw replies: `transcripts/` and `reader_answers/`.

**Read this first.** The labeller is a model (Claude), and it also wrote the investigator. The labels were committed before any model output, but they are not independent. The set is small: 20 incidents, 13 labelled windows. There was one answer per goal, so nothing here says how much a second run would differ. The call limit ran out before 8 goals were finished.

## Windows: the loop found more, at a higher price

| | Investigator | One-shot reader |
|---|---|---|
| Labelled windows found, all 20 incidents | 13 of 13 | 8 of 13 |
| Labelled windows found, the 7 incidents both answered | 11 of 11 | 8 of 11 |
| Accepted windows with no label | 0 | 0 |
| Replies, those 7 incidents | 19 | 7 |
| Calls, with failed ones | 25 | 8 |
| Tokens in and out | 27,514 | 7,905 |
| Model seconds | 70.0 | 25.3 |

- The reader never answered `github/smtdswd1h2w4`: all 6 calls got HTTP 503. That costs it 2 windows in the first row. The second row leaves that incident out and is the fairer one.
- The reader's 3 other misses are second windows, where one part recovered later than another.
- One more accepted investigator window is in the `either` list, so it counts for neither side.
- Only 8 of the 20 incidents hold two clock times. On the other 12 no window can pass the checks, so code settles them with no call. That filter was written after the labels had been read.
- Four reader answers come from the public run, with the same prompt and model.

## Scope questions: the loop did not beat plain code

| Six questions | Answered | Sentences handed over | Useful | Related | Wrong |
|---|---|---|---|---|---|
| Investigator, first score | 2 | 5 | 3 | 2 | 0 |
| Search for the component name (the baseline set in advance) | 0 | 0 | 0 | 0 | 0 |
| Search for four fixed words (added with the scorer) | 6 | 60 | 16 | 2 | 42 |

The agent finished 4 of the 6 and answered 2. For Workers it kept two related sentences. For Email Sending it kept nothing. The other two were not started. A fixed search finds the right sentence every time, among many wrong ones. The four Cloudflare questions share one page, so they are not four separate tests.

## Placing an incident

6 of 7 correct, no wrong product accepted. Three of the 6 were settled by code with no call, because the text names no known product. The agent worked on 3 and got all 3 right. The seventh was not started and counts as not correct. Next to the product, it handed over 4 SLA sentences for those 3 incidents: 2 useful, 2 not.

## Doubts (CHECK_CAUSE): not measured

No call was left for these 5 goals. The `cause` rows in the report show empty investigator answers, which are not results. This kind is off by default.

## Refusals

106 actions, 4 refused, none outside the grant. So this run does not test the grant. The tests do, with a fake model that tries to leave it.

## Changed after seeing the first score

These were designed on the same 20 incidents, so `report_after.json` is **not** an unseen score. It plays the same replies back.

1. Code now adds the sentence that defines the covered service when the agent did not keep it. Scope goes from 2 of 6 to 6 of 6. Four of the 6 are the work of code, not of the model.
2. The reader goes first. The investigator reads an incident again only when the reader gave no answer or left a clock time unused. On the stored answers that looks at 3 of 8 incidents again and finds 13 of 13 windows with 17 replies and 24,379 tokens. The investigator alone used 22 replies and 32,474 tokens.

3. A one-word product name now counts only when the vendor wrote it with a capital letter. On a real case the older rule took "project lifecycle functions" for the product Functions. Of 177 stored incidents, 42 name fewer products under the new rule: most were plain words such as "issues" and "restrict access", some were real, such as "the Vercel dashboard", and those now go to a person. With this rule one placing question (`vercel/1s8rqbswvwqc`) shows the model a different list, so its stored reply cannot be played back and it was not asked again. Playing the rest back gives 5 of 7 for placing. Windows and scope are unchanged. The first score above, 6 of 7, is with the older rule.

## Real open cases (a trial, no labels)

`real_cases.json`, with held-out incidents taken away. No outcome changed and none could. The Workers and Studio answers are the ones from the test above, played back, so they are not extra evidence.

- R2 and Workers: the agent finished both. For R2 it kept the definition of "Service", and also a sentence with the postal address that is little use. For Workers the definition came from code, after change 1.
- Cloudflare incidents with no product: 1 of 3 named a product (R2) before the calls ran out. None was finished.
- Supabase incidents with no product: of 6, one was placed (Studio), two were settled by code, three were not started.
- `real_cases_after.json` is the same replies shown with the later code.

## Calls

149 of the 150 allowed calls were counted, 67 of them for tuning on other incidents. The first run was stopped by hand to save calls for the reader, so a call in flight at that moment may be missing from `calls.json`.
