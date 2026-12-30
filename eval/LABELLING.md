# Labelling spec for the held-out incidents

This spec is given to a labeller that is not the model under test. It describes the task, not our code.

You get incident logs from public vendor status pages. Each log has a TITLE line, then updates. Each update starts with a header line like `[U2] 2026-12-10T16:00:00Z resolved`, which we added, followed by the vendor's own sentences.

For each incident, list every time window that meets all of these:

1. The vendor's own sentences (or the title) say customers were affected in that window: unavailable, failing, errors, degraded, slow or delayed.
2. The sentences give a clock time for the start and a clock time for the end. Words like "about" or "approximately" before a time are fine.
3. Neither time is taken from a `[U]` header line. A window whose start or end you would have to read off a header line does not count.

Rules:

- Write times in UTC as `YYYY-MM-DDTHH:MM:00Z`. If the sentence gives a clock time with no date, take the date from the text or from the nearest header line.
- An end can be the time the vendor says impact stopped, was mitigated, recovered or was resolved.
- If the vendor states a smaller window inside a larger one (for example one region), list both.
- List each distinct start and end pair once, even if the vendor repeats it.
- Do not record which service was affected.
- If no window meets the rules, give an empty list.

Answer with JSON only, in this shape:

```json
{"labels": [{"key": "vendor/incident-id", "windows": [["2026-12-10T15:10:00Z", "2026-12-10T15:40:00Z"]]}]}
```
