"""Score the scout field by field against labels a reader wrote from the same pages.

    python eval/scout/score.py run dev   PAGES_DIR OUT_NAME CALL_LOG
    python eval/scout/score.py run unseen PAGES_DIR OUT_NAME CALL_LOG [vendor,vendor]

PAGES_DIR holds <vendor>.html as fetched. The pages are not in the repository: they are the
vendors' text. The labels hold the hash of each page's text, and a page that differs is refused.
Results go to eval/scout/OUT_NAME/, which must not exist yet: a score is never overwritten.

    python eval/scout/score.py report          (no model: adds up the stored scores in report.json)

A field ends in one of these:
    right               accepted (or "cannot express") and equal to the label
    wrong_caught        code refused it, so it is not in any draft
    right_refused       equal to the label but code refused it
    wrong_not_caught    accepted and not equal to the label. The number that matters.
    no_answer           the page or the model could not be read, so nothing was said
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
from bharpai import clauses, scout  # noqa: E402
from bharpai.scout_checks import FIELDS, REJECTED, on_page  # noqa: E402
from bharpai.sla import pct  # noqa: E402

VERDICTS = ("right", "wrong_caught", "right_refused", "wrong_not_caught", "no_answer")


def tier_key(tier: dict) -> tuple:
    return (pct(tier["lo"]) if tier["lo"] else None, pct(tier["hi"]) if tier["hi"] else None,
            bool(tier["lo"]) and tier["lo_inclusive"], tier["hi_inclusive"], tier["credit_pct"])


def plan_key(text: str) -> str:
    return " ".join(w for w in text.lower().replace('"', "").split() if w not in ("the", "plan", "plans", "tier"))


def same(name: str, value, want, page: str) -> bool:
    """Is the scout's value the labelled one?"""
    try:
        if name == "commitment":
            return pct(value) == pct(want)
        if name == "plan":
            return plan_key(value) in {plan_key(w) for w in want}
        if name == "tiers":
            return {tier_key(t) for t in value} == {tier_key(t) for t in want}
        if name == "exclusions":      # every quote must come from the part of the page the label marks
            spans = [(page.index(a), page.index(b, page.index(a)) + len(b)) for a, b in want]
            places = [(on_page(q, page), len(q)) for q in value]
            return bool(value) == bool(want) and all(
                any(a <= at and at + size <= b for a, b in spans) for at, size in places)
        if isinstance(want, dict) and "any_of" in want:
            return value in want["any_of"]
        return value == want
    except Exception:                 # a value that cannot even be read is not the label
        return False


def score_one(result: dict, label: dict, page: str) -> dict[str, str]:
    got = {item["field"]: item for item in result["fields"]}
    if not got:
        return {name: "no_answer" for name in FIELDS if name in label}
    out = {}
    for name in FIELDS:
        if name not in label:
            continue                  # a table row question where the label says there is no table
        item = got.get(name)
        if item is None:
            out[name] = "wrong_caught" if result["outcome"] != "PROPOSED" else "wrong_not_caught"
            continue
        right = same(name, item["value"], label[name], page)
        refused = item["status"] == REJECTED
        out[name] = (("right_refused" if right else "wrong_caught") if refused
                     else ("right" if right else "wrong_not_caught"))
    for name in got:
        if name not in label:
            out[name] = "wrong_caught" if got[name]["status"] == REJECTED else "wrong_not_caught"
    return out


def report(rows: list[dict]) -> dict:
    totals = {v: sum(list(r["fields"].values()).count(v) for r in rows) for v in VERDICTS}
    return {"vendors": len(rows), "fields": sum(totals.values()), "totals": totals,
            "outcomes": {r["id"]: r["outcome"] for r in rows},
            "outcome_expected": {r["id"]: r["expected_outcome"] for r in rows},
            "requests": sum(r["requests"] for r in rows), "seconds": round(sum(r["seconds"] for r in rows), 1),
            "refusals_in_all_rounds": sum(r["refusals"] for r in rows), "rows": rows}


def run(which: str, pages: Path, out: Path, call_log: Path, limit: int, only: str = "") -> None:
    labels = json.loads((HERE / f"labels_{which}.json").read_text(encoding="utf-8"))["vendors"]
    labels = [label for label in labels if not only or label["id"] in only.split(",")]
    out.mkdir()                       # fails if it is there: a score is never overwritten
    rows = []
    for label in labels:
        vendor = scout.vendor_input(label["id"], label["name"], label["sla_url"], label["status_host"])
        body = (pages / f"{label['id']}.html").read_bytes()
        page = clauses.page_text(body)
        caller = scout.Caller(12, call_log, limit)
        result = scout.draft(vendor, body, caller, label["read_at"])
        if result["page"]["text_sha256"] != label["text_sha256"]:
            raise SystemExit(f"{label['id']}: this is not the page the labels were written from")
        scout.write({**result, "toml": ""}, out)      # the JSON holds it all; drafts live in the proposals file
        fields = score_one(result, label["fields"], page)
        rows.append({"id": label["id"], "outcome": result["outcome"], "expected_outcome": label["outcome"],
                     "fields": fields, "requests": result["model"]["requests"], "seconds": result["model"]["seconds"],
                     "failed_requests": result["model"]["failed_requests"],
                     "answer_seconds": result["model"]["answer_seconds"],
                     "refusals": sum(len(r["refused"]) for r in result["rounds"]),
                     "objections": len(result["objections"])})
        print(label["id"], result["outcome"], result["reason"][:200], fields, flush=True)
    summary = {"set": which, "prompt_version": scout.PROMPT_VERSION, "model": result["model"]["name"], **report(rows)}
    (out / "score.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=1))


def summary(name: str) -> dict:
    """One stored run, added up. Splits what code missed by whether it reached a draft."""
    stored = json.loads((HERE / name / "score.json").read_text(encoding="utf-8"))
    missed = [{"vendor": r["id"], "field": f, "in_a_draft": r["outcome"] == "PROPOSED"}
              for r in stored["rows"] for f, v in r["fields"].items() if v == "wrong_not_caught"]
    refused = repaired = 0
    for row in stored["rows"]:
        rounds = json.loads((HERE / name / f"{row['id']}.json").read_text(encoding="utf-8"))["rounds"]
        first = {r["field"] for r in rounds[0]["refused"]} if rounds else set()
        refused += len(first)
        repaired += sum(row["fields"].get(f) == "right" for f in first)
    return {"run": name, "prompt_version": stored["prompt_version"], "model": stored["model"],
            "vendors": stored["vendors"], "fields": stored["fields"], "totals": stored["totals"],
            "outcomes_as_labelled": sum(r["outcome"] == r["expected_outcome"] for r in stored["rows"]),
            "missed_by_code": missed, "refused_in_round_1": refused, "of_those_right_at_the_end": repaired,
            "per_vendor": [{k: r[k] for k in ("id", "outcome", "expected_outcome", "requests", "failed_requests",
                                              "answer_seconds", "seconds", "objections") if k in r} for r in stored["rows"]]}


if __name__ == "__main__":
    if sys.argv[1:] == ["report"]:
        runs = [summary(name) for name in ("dev_1", "dev_2", "unseen_first", "unseen_after_fix")]
        (HERE / "report.json").write_text(json.dumps({
            "first_unseen_score": "unseen_first",
            "notes": ["dev_1 has no no_answer verdict yet: its 7 wrong_caught fields are Cloudflare, where every call got HTTP 503.",
                      "unseen_after_fix is on pages the fixes were made for, so it is not an unseen score.",
                      "seconds include the waits between calls and after a 503. answer_seconds is the model alone."],
            "runs": runs}, indent=1) + "\n",
                                          encoding="utf-8")
        for item in runs:
            print(json.dumps({k: v for k, v in item.items() if k != "per_vendor"}))
        raise SystemExit
    if len(sys.argv) not in (6, 7) or sys.argv[1] != "run" or sys.argv[2] not in ("dev", "unseen"):
        raise SystemExit(__doc__)
    run(sys.argv[2], Path(sys.argv[3]), HERE / sys.argv[4], Path(sys.argv[5]), 80, *sys.argv[6:])
