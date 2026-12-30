"""Run the investigator on the public run's real open cases and keep what it hands over.

    python eval/investigate/real_cases.py <data dir> <max calls> <file>

This is a trial, not a score: there are no labels. The data dir is a copy of `data/` on the
ledger branch. The 41 held-out incidents, and any newer incident the same hash rule would hold
out, are taken away first, so the minutes here are lower than on the public page. Writes
<file>. With 0 calls it plays the stored replies back.
real_cases.json is the first trial and is never overwritten.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "eval")]

from bharpai import cases, clauses, feeds, investigator, registry, tenant  # noqa: E402
from split import held_out  # noqa: E402

NOW = datetime(2026, 12, 30, 16, 0, tzinfo=timezone.utc)
WANTED = ("cloudflare/r2/2026-12", "cloudflare/workers/2026-12", "cloudflare/unattributed/2026-12",
          "supabase/unattributed/2026-12")


def main(data: Path, limit: int, name: str) -> None:
    if (HERE / name).exists():
        raise SystemExit(f"{name} already exists; pass another file name")
    state = json.loads((data / "state.json").read_text(encoding="utf-8"))
    profile = tenant.load(ROOT / "tenants" / "example.toml")
    budget = investigator.Budget(limit)
    store = investigator.Transcripts(HERE / "transcripts")   # shared with the test, so no question is asked twice
    out = []
    for vendor in registry.load():
        subscription = profile.subscription(vendor.id)
        if subscription is None or not any(case.startswith(vendor.id + "/") for case in WANTED):
            continue
        incidents = [feeds.incident_from_record(json.loads(
            (data / "snapshots" / vendor.id / f"{key}.{digest[:16]}.json").read_text(encoding="utf-8")))
            for key, digest in state["incidents"][vendor.id].items() if not held_out(key)]
        since = feeds.parse_time(state["coverage_start"][vendor.id], "coverage_start")
        clause = clauses.ClauseCheck(vendor.id, True, "OK", None, (), (), "")
        page = (HERE / "sla" / f"{vendor.id}.txt").read_text(encoding="utf-8")
        built = {case.id: case for case in cases.build(vendor, subscription, incidents, NOW, since, True)}
        for case_id in WANTED:
            if case_id not in built:
                continue
            before = cases.assess(built[case_id], vendor, clause, subscription, NOW)
            result = investigator.investigate(vendor, built[case_id], before.facts, incidents, page, budget, store)
            out.append({"case": case_id, "outcome": before.decision.outcome, "reasons": list(before.decision.reasons),
                        "calls": result.calls, "view": result.view})
            print(case_id, before.decision.reasons[0], [(g["kind"], g["stop"]) for g in result.view["goals"]],
                  "calls", result.calls, flush=True)
            for line in result.view["asks"]:
                print("   ", line)
    (HERE / name).write_text(json.dumps(
        {"left_out": "held-out incidents", "kinds": list(investigator.DEFAULT_KINDS), "cases": out}, indent=1, ensure_ascii=False)
        + "\n", encoding="utf-8")
    print("calls made:", budget.spent)


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3])
