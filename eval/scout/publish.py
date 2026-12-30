"""Writes web/scout.json: what the scout did on its first run over ten unseen vendors.

    python eval/scout/publish.py          write the file
    python eval/scout/publish.py --check  exit 1 if the file is not what the stored run gives

The page shows the first run, not the later runs on pages the fixes were made for.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
RUN = HERE / "unseen_first"
OUT = HERE.parent.parent / "web" / "scout.json"
STATUS = {"PROPOSED": "waiting for a person", "INCOMPLETE": "no draft: code still refused a term",
          "FAILED": "no draft: the page or the model could not be read", "CANNOT_EXPRESS": "no draft"}
ORDER = ("PROPOSED", "INCOMPLETE", "CANNOT_EXPRESS", "FAILED")


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, str):
        return value
    if isinstance(value, dict) and set(value) == {"rule", "days"}:
        return f"{value['days']} {str(value['rule']).replace('_', ' ')}"
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return "; ".join(value)
    if isinstance(value, list):
        return f"{len(value)} rows"
    return json.dumps(value)


def _field(item: dict[str, Any]) -> dict[str, Any]:
    problems = "; ".join(problem["detail"] for problem in item["problems"])
    return {"name": item["field"], "value": _text(item["value"]), "quote": (item["quotes"] or [""])[0],
            "accepted": item["status"] == "accepted", "state": item["status"],
            "reason": problems or item["reason"] or "; ".join(item["notes"]), "round": item["round"]}


def _vendor(result: dict[str, Any]) -> dict[str, Any]:
    prefix = "cannot express yet: "
    return {
        "name": result["vendor"]["name"], "sla_url": result["vendor"]["sla_url"], "outcome": result["outcome"],
        "status": STATUS[result["outcome"]], "fields": [_field(item) for item in result["fields"]],
        "objections": [{"about": f"{item['field'].replace('_', ' ')}: {item['why']}", "quote": item["quote"]}
                       for item in result["objections"]],
        "rounds": len(result["rounds"]),
        "refused": sum(len(entry["refused"]) for entry in result["rounds"]),
        "cannot": result["reason"].removeprefix(prefix) if result["outcome"] == "CANNOT_EXPRESS" else "",
    }


def _in_drafts() -> str:
    runs = json.loads((HERE / "report.json").read_text(encoding="utf-8"))["runs"]
    missed = next(run for run in runs if run["run"] == RUN.name)["missed_by_code"]
    count = sum(1 for item in missed if item["in_a_draft"])
    return str(count) if count else "none"


def build() -> dict[str, Any]:
    score = json.loads((RUN / "score.json").read_text(encoding="utf-8"))
    results = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(RUN.glob("*.json"))
               if path.name != "score.json"]
    results.sort(key=lambda result: (ORDER.index(result["outcome"]), result["vendor"]["name"].lower()))
    totals = score["totals"]
    return {
        "page_note": f"A person gave the scout {len(results)} SLA pages it had never seen. On that first run "
                     f"{totals['right']} of {score['fields']} terms came out right. Code stopped {totals['wrong_caught']} wrong ones "
                     f"and refused {totals['right_refused']} that were right. It missed {totals['wrong_not_caught']} wrong "
                     f"ones, and {_in_drafts()} of those reached a draft. "
                     "Nothing here is in use until a person approves it.",
        "totals": {"vendors": len(results), "fields": score["fields"], **totals},
        "vendors": [_vendor(result) for result in results],
    }


def main() -> int:
    text = json.dumps(build(), indent=1) + "\n"
    if "--check" in sys.argv[1:]:
        return 0 if OUT.exists() and OUT.read_text(encoding="utf-8") == text else 1
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
