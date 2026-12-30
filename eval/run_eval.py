"""Held-out evaluation of the narrative reader.

    python eval/run_eval.py bundle <data dir>   write the logs for the labeller
    python eval/run_eval.py read   <data dir>   run the reader once on the held-out incidents
    python eval/run_eval.py score  <data dir>   compare with the labels, write report.json
    python eval/run_eval.py checks <data dir>   what the code checks removed, write checks.json
    python eval/run_eval.py refused <data dir>  every refused proposal with its quotes, for the page

The split is fixed in split.json (see split.py). The reader's raw answers are kept
in eval/answers/ so anyone can re-run the checks and the scoring without a model.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from bharpai import bounds, feeds, reader, registry  # noqa: E402

SPLIT = json.loads((HERE / "split.json").read_text(encoding="utf-8"))
VENDORS = {vendor.id: vendor for vendor in registry.load()}


def load(data: Path, key: str) -> feeds.Incident:
    vendor = key.split("/")[0]
    path = data / "snapshots" / vendor / SPLIT["snapshots"][key]["snapshot"]
    return feeds.incident_from_record(json.loads(path.read_text(encoding="utf-8")))


def bundle(data: Path) -> None:
    parts = []
    for key in SPLIT["held_out_ids"]:
        parts.append(f"=== KEY {key}\n{reader.source_text(load(data, key))}\n")
    (HERE / "held_out_logs.txt").write_text("\n".join(parts), encoding="utf-8")
    print(f"wrote {len(parts)} logs")


def read(data: Path) -> None:
    rd = reader.GeminiReader(HERE / "answers")
    for key in SPLIT["held_out_ids"]:
        incident = load(data, key)
        result = rd.read(VENDORS[incident.vendor], incident)
        print(key, "FAILED " + rd.last_error if result is None else
              f"accepted={len(result.accepted)} vetoed={len(result.vetoes)}")
    print(rd.stats())


def minutes(intervals: list) -> int:
    return bounds.total_seconds(intervals) // 60


def score(data: Path) -> None:
    labels = {row["key"]: {(a, b) for a, b in row["windows"]}
              for row in json.loads((HERE / "labels.json").read_text(encoding="utf-8"))["labels"]}
    rd = reader.GeminiReader(HERE / "answers")
    rows = []
    totals = {"incidents": 0, "unread": 0, "labelled": 0, "accepted": 0, "matched": 0, "vetoed": 0,
              "exact_incidents": 0, "label_minutes_beyond_flags": 0, "recovered_minutes_beyond_flags": 0,
              "unsupported_minutes": 0}
    for key in SPLIT["held_out_ids"]:
        incident = load(data, key)
        totals["incidents"] += 1
        want = labels.get(key, set())
        # Baseline: what the agent already counts from the feed without the model, any component.
        # That is the status flags, or the whole incident span where the feed gives no
        # per-component timeline (the agent's upper bound for such an incident).
        flagged = []
        for component in bounds.component_names(incident):
            flagged += bounds.windows_for(incident, component, incident.resolved_at or incident.created_at).broad
        flagged = bounds.merge(flagged)

        def beyond(pairs: set) -> int:
            spans = bounds.merge([(feeds.parse_time(a, "a"), feeds.parse_time(b, "b")) for a, b in pairs])
            covered = sum(bounds.total_seconds(bounds.clip(flagged, a, b)) for a, b in spans)
            return (bounds.total_seconds(spans) - covered) // 60

        if not rd.cached(incident):
            # An incident with no answer still counts everywhere: its labels and their minutes
            # are missed and it is not exact.
            totals["unread"] += 1
            totals["labelled"] += len(want)
            totals["label_minutes_beyond_flags"] += beyond(want)
            rows.append({"key": key, "name": incident.name, "labelled": sorted(want),
                         "accepted": [], "unsupported": [], "missed": sorted(want),
                         "vetoes": [], "exact": False, "unread": True})
            continue
        result = rd.read(VENDORS[incident.vendor], incident)
        got = {(w["start"], w["end"]) for w in result.accepted}
        matched = got & want
        totals["labelled"] += len(want)
        totals["accepted"] += len(got)
        totals["matched"] += len(matched)
        totals["vetoed"] += len(result.vetoes)
        totals["exact_incidents"] += got == want
        totals["label_minutes_beyond_flags"] += beyond(want)
        totals["recovered_minutes_beyond_flags"] += beyond(matched)
        totals["unsupported_minutes"] += beyond(got - want)
        rows.append({"key": key, "name": incident.name, "labelled": sorted(want), "accepted": sorted(got),
                     "unsupported": sorted(got - want), "missed": sorted(want - got),
                     "vetoes": result.vetoes, "exact": got == want})
    read_count = totals["incidents"]      # unread incidents stay in the denominator
    report = {
        "split_rule": SPLIT["rule"], "model": rd.stats()["name"], "prompt_version": reader.PROMPT_VERSION,
        "totals": totals,
        "incident_exact_pct": round(100 * totals["exact_incidents"] / read_count, 1) if read_count else None,
        "window_precision_pct": round(100 * totals["matched"] / totals["accepted"], 1) if totals["accepted"] else None,
        "window_recall_pct": round(100 * totals["matched"] / totals["labelled"], 1) if totals["labelled"] else None,
        "rows": rows,
    }
    out = HERE / (sys.argv[3] if len(sys.argv) > 3 else "report.json")
    if out.exists():
        # The first score is the one that counts. A later run must name a new file.
        raise SystemExit(f"{out.name} already exists and is never overwritten; pass another file name")
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=1))
    for row in rows:
        if not row["exact"]:
            print("DIFF", row["key"], "| unsupported", row["unsupported"], "| missed", row["missed"])


def checks(data: Path) -> None:
    """What the code checks changed: the model's raw proposals against what survived them."""
    labels = {row["key"]: {(a, b) for a, b in row["windows"]}
              for row in json.loads((HERE / "labels.json").read_text(encoding="utf-8"))["labels"]}
    rd = reader.GeminiReader(HERE / "answers")
    raw_total = raw_match = kept_total = kept_match = unreadable = unread = 0
    blocked = []
    for key in SPLIT["held_out_ids"]:
        incident = load(data, key)
        path = rd._path(incident)
        if not path.exists():
            unread += 1          # no stored answer: nothing was proposed and nothing kept
            continue
        answer = json.loads(path.read_text(encoding="utf-8"))["answer"]
        want = labels.get(key, set())
        raw = set()
        for item in answer.get("windows") or []:
            try:
                start = feeds.parse_time(item.get("start_utc"), "start")
                end = feeds.parse_time(item.get("end_utc"), "end")
            except feeds.FeedError:
                unreadable += 1
                continue
            raw.add((feeds.iso(start), feeds.iso(end)))
        kept = {(w["start"], w["end"]) for w in reader.check(VENDORS[incident.vendor], incident, answer).accepted}
        raw_total += len(raw)
        raw_match += len(raw & want)
        kept_total += len(kept)
        kept_match += len(kept & want)
        for pair in sorted(raw - kept):
            blocked.append({"key": key, "window": list(pair), "labelled": pair in want})
    out = {
        "what": "distinct start and end pairs, before and after the code checks, on the held-out answers",
        "model_raw": {"windows": raw_total, "match_a_label": raw_match,
                      "pct": round(100 * raw_match / raw_total, 1) if raw_total else None},
        "after_checks": {"windows": kept_total, "match_a_label": kept_match,
                         "pct": round(100 * kept_match / kept_total, 1) if kept_total else None},
        "unreadable_times": unreadable,
        "incidents_with_no_stored_answer": unread,
        "blocked_by_checks": blocked,
        "blocked_that_were_labelled": sum(1 for row in blocked if row["labelled"]),
    }
    target = HERE / (sys.argv[3] if len(sys.argv) > 3 else "checks.json")
    if target.exists():
        # Like the first score, the first comparison is kept. A later one names a new file.
        raise SystemExit(f"{target.name} already exists and is never overwritten; pass another file name")
    target.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=1))


FIRST_RUN_DATE = "30 Dec 2026"
PAGE_FILE = HERE.parent / "web" / "heldout.json"


def refused_view(data: Path) -> dict:
    """Every proposal the code checks refuse on the stored held-out answers, with the model's
    own quotes. The dashboard shows this, so a visitor can see the checks at work on real
    answers even when the public run has no model key. Nothing here is typed by hand."""
    first = json.loads((HERE / "report.json").read_text(encoding="utf-8"))
    raw = json.loads((HERE / "checks.json").read_text(encoding="utf-8"))["model_raw"]
    labels = {row["key"]: {(a, b) for a, b in row["windows"]}
              for row in json.loads((HERE / "labels.json").read_text(encoding="utf-8"))["labels"]}
    first_vetoes = {row["key"]: len(row["vetoes"]) for row in first["rows"]}
    rd = reader.GeminiReader(HERE / "answers")
    rows = []
    for key in SPLIT["held_out_ids"]:
        incident = load(data, key)
        path = rd._path(incident)
        if not path.exists():
            continue
        answer = json.loads(path.read_text(encoding="utf-8"))["answer"]
        vendor = VENDORS[incident.vendor]
        reading = reader.check(vendor, incident, answer)
        if len(reading.vetoes) != first_vetoes.get(key, 0):
            raise SystemExit(f"{key}: the checks now refuse {len(reading.vetoes)} proposals, "
                             f"the first report recorded {first_vetoes.get(key, 0)}")
        kept = {(w["start"], w["end"]) for w in reading.accepted}
        items = [item for item in answer.get("windows") or [] if isinstance(item, dict)]
        for veto in reading.vetoes:
            # A window veto is labelled with the service and the two times as the model wrote them.
            match = next((item for item in items if veto["detail"] ==
                          f"{item.get('service', '')} {item.get('start_utc')} to {item.get('end_utc')}"), None)
            if match is None:
                raise SystemExit(f"{key}: a veto that is not about a window: {veto}")
            items.remove(match)
            try:
                pair = (feeds.iso(feeds.parse_time(match.get("start_utc"), "start")),
                        feeds.iso(feeds.parse_time(match.get("end_utc"), "end")))
            except feeds.FeedError:
                pair = None
            rows.append({
                "key": key, "vendor_name": vendor.name, "incident": incident.name, "link": incident.shortlink,
                "service": str(match.get("service", "")),
                "start": str(match.get("start_utc")), "end": str(match.get("end_utc")),
                "start_quote": str(match.get("start_quote", "")), "end_quote": str(match.get("end_quote", "")),
                "code": veto["code"],
                "labelled": pair in labels.get(key, set()),
                "kept_from_another_proposal": pair in kept,
            })
    return {
        "what": "proposals the code checks refuse on the stored held-out answers, with the model's own quotes",
        "made_by": "python eval/run_eval.py refused eval",
        "sources": ["eval/report.json", "eval/checks.json", "eval/answers", "eval/labels.json"],
        "first_run_date": FIRST_RUN_DATE, "model": first["model"], "prompt_version": first["prompt_version"],
        "first_run": {name: first["totals"][name] for name in
                      ("incidents", "labelled", "accepted", "matched", "vetoed", "exact_incidents")},
        "raw_proposals": {"windows": raw["windows"], "match_a_label": raw["match_a_label"]},
        "refused": rows,
    }


def refused(data: Path) -> None:
    out = refused_view(data)
    PAGE_FILE.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {PAGE_FILE.name}: {len(out['refused'])} refused proposals")


if __name__ == "__main__":
    {"bundle": bundle, "read": read, "score": score, "checks": checks,
     "refused": refused}[sys.argv[1]](Path(sys.argv[2]))
