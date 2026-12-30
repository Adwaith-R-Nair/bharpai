"""Measure the investigator, and the one-shot reader beside it, on the 20 picked incidents.

    python eval/investigate/evaluate.py run <max calls> [part ...]
                                                          work on every goal; needs a key. Run it again
                                                          to go on after failed calls or a used-up budget.
                                                          A part is READER or the start of "KIND vendor/id"
    python eval/investigate/evaluate.py score <file>      play the stored replies back, compare with the
                                                          labels, write <file>; no key, no network. The
                                                          first score is report.json and is never overwritten

The labels, the rules in CORRECT.md and the prompt were committed before `run` was first used.
A goal that is finished is never asked again, so there is one answer per goal and no choosing
between answers. Failed calls are counted in calls.json.

The reader is asked only about incidents where its answer could count: two or more clock times in
the vendor's words, or a CHECK_CAUSE label. On the others no window can pass the checks, whoever
proposes it. Four of its answers are the public run's own (same prompt, same model).
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))

from bharpai import feeds, investigator, llm, planner, reader, registry, tools  # noqa: E402

VENDORS = {vendor.id: vendor for vendor in registry.load()}
# What plain code would search for with no model: words any SLA uses for what it covers.
FIXED_WORDS = ("service", "content", "exclude", "apply")


def load(name: str):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def save(name: str, value: object) -> None:
    (HERE / name).write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


LABELS, PICKED = load("labels.json"), load("picked.json")
INCIDENTS = {key: feeds.incident_from_record(load(f"snapshots/{key.split('/')[0]}/{name}"))
             for key, name in PICKED["snapshots"].items()}
SLA = {path.stem: tools.Sentences(path.read_text(encoding="utf-8")) for path in (HERE / "sla").glob("*.txt")}
STORE = investigator.Transcripts(HERE / "transcripts")


def goals() -> list[tuple[str, str, planner.Goal]]:
    """(label key, vendor, goal), in the order they are worked on."""
    out = []

    def add(kind: str, key: str, vendor: str, question: str, incidents: tuple = (), names: tuple = (), settled: str = ""):
        out.append((key, vendor, planner.Goal(kind, "eval", incidents, question, "", (), names, settled)))

    for key, incident in INCIDENTS.items():
        vendor = VENDORS[incident.vendor]
        add(planner.READ_WRITEUP, key, vendor.id, planner.writeup_question(vendor), (incident.id,),
            settled="" if planner.could_hold_window(incident) else "no pair of clock times")
    for vendor_id, component in LABELS["scope"]["questions"]:
        add(planner.CHECK_SCOPE, f"{vendor_id}/{component}", vendor_id,
            planner.scope_question(VENDORS[vendor_id], component), names=(component,))
    known = load("known_names.json")
    for key in LABELS["place"]:
        incident = INCIDENTS[key]
        vendor = VENDORS[incident.vendor]
        names = planner.products_in(vendor, incident, tuple(known[vendor.id]))
        add(planner.PLACE_INCIDENT, key, vendor.id, planner.place_question(vendor), (incident.id,), names,
            settled="" if names else "no product name we know")
    for key in LABELS["cause"]:
        vendor = VENDORS[INCIDENTS[key].vendor]
        add(planner.CHECK_CAUSE, key, vendor.id, planner.cause_question(vendor), (INCIDENTS[key].id,))
    return out


def work(vendor_id: str, goal: planner.Goal, budget: investigator.Budget, generate) -> investigator.Worked:
    held = {i.id: i for i in INCIDENTS.values() if i.vendor == vendor_id}
    vendor = VENDORS[vendor_id]
    path = STORE.path(goal, vendor, held)
    done = investigator.work(goal, vendor, held, SLA.get(vendor_id, tools.Sentences("")), budget,
                             generate=generate, saved=STORE.load(path))
    if done.fresh_turns:
        STORE.save(path, done)
    return done


def reader_keys() -> list[str]:
    return [key for key, i in INCIDENTS.items() if planner.could_hold_window(i) or key in LABELS["cause"]]


def run(limit: int, parts: list[str]) -> None:
    def chosen(name: str) -> bool:
        return not parts or any(name.startswith(part) for part in parts)

    budget = investigator.Budget(limit)
    counts = load("calls.json") if (HERE / "calls.json").exists() else {"investigator": {}, "reader_failed": {}}
    for key, vendor_id, goal in goals():
        if goal.settled or not chosen(f"{goal.kind} {key}"):
            continue
        done = work(vendor_id, goal, budget, investigator._ask_once)
        row = counts["investigator"].setdefault(f"{goal.kind} {key}", {"calls": 0, "failed_calls": 0})
        row["calls"] += done.fresh_calls
        row["failed_calls"] += done.fresh_calls - done.fresh_turns
        save("calls.json", counts)
        print(goal.kind, key, done.stop, "calls", row["calls"], "failed", row["failed_calls"], flush=True)
    receipts = load("reader_receipts.json")
    for key in reader_keys():
        if key in receipts or not chosen("READER") or not budget.take():
            continue
        incident = INCIDENTS[key]
        one_shot = reader.GeminiReader(HERE / "reader_answers")
        reading = one_shot.read(VENDORS[incident.vendor], incident)
        failed = counts["reader_failed"].get(key, 0)
        if reading is None:
            budget.failed_in_a_row += 1
            counts["reader_failed"][key] = failed + 1
            save("calls.json", counts)
            print("reader", key, "FAILED", one_shot.last_error, flush=True)
            continue
        budget.failed_in_a_row = 0
        receipts[key] = {"from": "this test", "calls": failed + 1, "failed_calls": failed,
                         **{name: reading.receipt[name] for name in ("tokens_in", "tokens_out", "ms")}}
        save("reader_receipts.json", receipts)
        print("reader", key, "accepted", len(reading.accepted), flush=True)
    print("calls made now:", budget.spent)


# ---------------------------------------------------------------- scoring


def pairs(windows: list) -> set[tuple[str, str]]:
    return {(w["start"], w["end"]) for w in windows}


def window_score(found: dict[str, set]) -> dict:
    out = {"labelled": 0, "found": 0, "accepted": 0, "either": 0, "unsupported": 0, "incidents_exact": 0,
           "missed": [], "unsupported_list": []}
    for key in INCIDENTS:
        want = {tuple(w) for w in LABELS["windows"][key]}
        maybe = {tuple(w) for w in LABELS["windows_either"].get(key, [])}
        got = found.get(key, set())
        out["labelled"] += len(want)
        out["accepted"] += len(got)
        out["found"] += len(got & want)
        out["either"] += len(got & maybe)
        out["unsupported"] += len(got - want - maybe)
        out["incidents_exact"] += got - maybe == want
        out["missed"] += [[key, *w] for w in sorted(want - got)]
        out["unsupported_list"] += [[key, *w] for w in sorted(got - want - maybe)]
    return out


def same(sentence: str, label: str) -> bool:
    return tools.squash(label) in sentence or sentence in tools.squash(label)


def grade(sentences: list[str], labels: dict) -> dict:
    kinds = ["useful" if any(same(s, x) for x in labels["useful"]) else
             "related" if any(same(s, x) for x in labels.get("related", [])) else "wrong" for s in sentences]
    return {"handed_over": len(sentences), **{kind: kinds.count(kind) for kind in ("useful", "related", "wrong")}}


def total(rows: list[dict]) -> dict:
    return {name: sum(row[name] for row in rows) for name in rows[0]} if rows else {}


def second_look(read: dict[str, list], windows: dict[str, set], cost: dict[str, dict], receipts: dict) -> dict:
    """What run.py would do: the reader first, then the investigator only where the reader gave no
    answer or left a clock time unused. Worked out from the same stored answers, not a new run."""
    found, looked, calls, tokens = {}, [], 0, 0
    for key in windows:
        found[key] = pairs(read.get(key, []))
        if key in read:
            calls += receipts[key]["calls"] - receipts[key]["failed_calls"]
            tokens += receipts[key]["tokens_in"] + receipts[key]["tokens_out"]
        if key not in read or planner.times_left_over(INCIDENTS[key], read[key]):
            looked.append(key)
            found[key] = found[key] | windows[key]
            calls += cost[key]["replies"]
            tokens += cost[key]["tokens_in"] + cost[key]["tokens_out"]
    return {"looked_at_again": looked, "replies": calls, "tokens": tokens, **window_score(found)}


def score(name: str) -> None:
    if (HERE / name).exists():
        raise SystemExit(f"{name} already exists and is never overwritten; pass another file name")

    def no_model(_prompt, _schema):
        raise llm.LlmError("scoring never calls the model")

    counts, receipts = load("calls.json"), load("reader_receipts.json")
    windows: dict[str, set] = {}
    rows, cost, by_key = [], {}, {}
    for key, vendor_id, goal in goals():
        row = {"goal": goal.kind, "key": key}
        if goal.settled:
            row |= {"stop": "SETTLED_BY_CODE", "names": [], "sentences": []}
            rows.append(row)
            continue
        done = work(vendor_id, goal, investigator.Budget(0), no_model)
        made = counts["investigator"].get(f"{goal.kind} {key}", {"calls": 0, "failed_calls": 0})
        used = {**made, "replies": len(done.turns), "tokens_in": done.total("tokens_in"),
                "tokens_out": done.total("tokens_out"), "ms": done.total("ms"), "actions": len(done.steps),
                "refused": done.refused, "outside_grant": done.outside}
        cost.setdefault(goal.kind, []).append(used)
        if goal.kind == planner.READ_WRITEUP:
            windows[key] = pairs(done.windows)
            by_key[key] = used
        row |= {"stop": done.stop, **used, "refusals": [[s.tool, s.code] for s in done.steps if not s.ok],
                "names": sorted({n["service"] for n in done.notes if n["about"] == "product"}),
                "doubts": sorted({n["about"] for n in done.notes if n["about"] in ("outside_cause", "free_plan_only")}),
                "sentences": [n["sentence"] for n in done.notes if n["source"] == "sla"],
                "windows": sorted(windows.get(key, [])) if goal.kind == planner.READ_WRITEUP else []}
        rows.append(row)

    read, accepted, read_cost, read_doubts = {}, {}, [], {}
    for key in reader_keys():
        incident = INCIDENTS[key]
        one_shot = reader.GeminiReader(HERE / "reader_answers")
        if not one_shot.cached(incident):
            continue
        reading = one_shot.read(VENDORS[incident.vendor], incident)
        read[key] = pairs(reading.accepted)
        if planner.could_hold_window(incident):
            accepted[key] = reading.accepted
            read_cost.append({name: receipts[key][name] for name in ("calls", "failed_calls", "tokens_in", "tokens_out", "ms")}
                             | {"refused": len(reading.vetoes)})
        read_doubts[key] = {"third_party": reading.cause == "third_party", "free_plan_only": reading.audience_risk}

    scope = []
    for row in (r for r in rows if r["goal"] == planner.CHECK_SCOPE):
        vendor_id, component = row["key"].split("/", 1)
        labels, page = LABELS["scope"]["sentences"][vendor_id], SLA[vendor_id]
        fixed = list(dict.fromkeys(s for word in (component, *FIXED_WORDS) for s in page.search([word])[1]))
        scope.append({"key": row["key"], "stop": row["stop"], "investigator": grade(row["sentences"], labels),
                      "name_search": grade(page.search([component])[1], labels), "fixed_words": grade(fixed, labels)})
    place = []
    for row in (r for r in rows if r["goal"] == planner.PLACE_INCIDENT):
        label = LABELS["place"][row["key"]]
        wrong = [name for name in row["names"] if name not in label["right"]]
        placed = bool(row["names"]) and not wrong
        nothing_is_right = not label["right"] or label.get("none_is_right", False)
        place.append({"key": row["key"], "stop": row["stop"], "names": row["names"], "right": label["right"],
                      "correct": placed or (not row["names"] and nothing_is_right), "wrong_names": wrong,
                      "sla": grade(row["sentences"], {"useful": label["sla"]})})
    cause = []
    for row in (r for r in rows if r["goal"] == planner.CHECK_CAUSE):
        label = LABELS["cause"][row["key"]]
        said = {"third_party": "outside_cause" in row["doubts"], "free_plan_only": "free_plan_only" in row["doubts"]}
        cause.append({"key": row["key"], "stop": row["stop"], "label": label, "investigator": said,
                      "reader": read_doubts.get(row["key"])})
    report = {
        "prompt_version": investigator.PROMPT_VERSION, "reader_prompt_version": reader.PROMPT_VERSION,
        "unfinished": [f"{r['goal']} {r['key']}" for r in rows if r["stop"] in ("OUT_OF_BUDGET", "MODEL_FAILED")],
        "windows": {"investigator": window_score(windows), "reader": window_score(read),
                    "reader_gave_no_answer": [key for key in windows if key not in read],
                    "reader_first_then_a_second_look": second_look(accepted, windows, by_key, receipts),
                    "settled_by_code": sum(1 for r in rows if r["goal"] == planner.READ_WRITEUP
                                           and r["stop"] == "SETTLED_BY_CODE")},
        "cost": {"investigator": {kind: total(items) for kind, items in cost.items()},
                 "reader_on_the_same_window_incidents": total(read_cost)},
        "scope": {"questions": scope, "answered": {who: sum(1 for q in scope if q[who]["useful"])
                                                   for who in ("investigator", "name_search", "fixed_words")},
                  "sentences": {who: total([q[who] for q in scope]) for who in
                                ("investigator", "name_search", "fixed_words")}},
        "place": {"questions": place, "correct": sum(1 for q in place if q["correct"]), "of": len(place),
                  "settled_by_code": sum(1 for q in place if q["stop"] == "SETTLED_BY_CODE")},
        "cause": cause, "rows": rows,
    }
    save(name, report)
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    if sys.argv[1:2] == ["run"]:
        run(int(sys.argv[2]), sys.argv[3:])
    elif sys.argv[1:2] == ["score"] and len(sys.argv) == 3:
        score(sys.argv[2])
    else:
        raise SystemExit(__doc__)
