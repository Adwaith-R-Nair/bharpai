"""How the code path scales. Made-up incidents in the real feed shape, no network, no model.

    PYTHONPATH=src python3 eval/bench.py

For each size it times the same steps a run takes after the fetch: validate the feed,
build cases, decide them, sign one receipt per decision into a ledger file with fsync,
and verify that ledger from scratch. It writes eval/bench.json.

The incidents are generated from a fixed seed. They say nothing about any vendor. The
numbers say how long plain code takes on this machine, and nothing about fetch time or
model time, which depend on other people's servers.
"""

from __future__ import annotations

import json
import platform
import random
import resource
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bharpai import cases, clauses, feeds, ledger, registry, tenant

HERE = Path(__file__).resolve().parent
START = datetime(2026, 7, 1, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
SIZES = (175, 1750, 17500)      # 175 is what the four live feeds returned on 30 December 2026


def made_up(count: int, components: list[str], rng: random.Random) -> list[dict]:
    span = int((NOW - START).total_seconds() // 60) - 600
    out = []
    for index in range(count):
        begin = START + timedelta(minutes=rng.randrange(span))
        length = rng.choice((7, 19, 43, 95, 240))
        mid = begin + timedelta(minutes=length // 2)
        end = begin + timedelta(minutes=length)
        name = rng.choice(components)
        stamp = feeds.iso
        out.append({
            "id": f"bench{index:06d}", "name": f"Made-up incident {index}", "impact": "major",
            "created_at": stamp(begin), "started_at": stamp(begin), "resolved_at": stamp(end),
            "shortlink": "https://stspg.io/bench", "components": [{"name": name}],
            "incident_updates": [
                {"created_at": stamp(end), "status": "resolved", "body": "Resolved.",
                 "affected_components": [{"name": name, "old_status": "major_outage", "new_status": "operational"}]},
                {"created_at": stamp(mid), "status": "identified", "body": "Requests are failing.",
                 "affected_components": [{"name": name, "old_status": "degraded_performance", "new_status": "major_outage"}]},
                {"created_at": stamp(begin), "status": "investigating", "body": "We are investigating.",
                 "affected_components": [{"name": name, "old_status": "operational", "new_status": "degraded_performance"}]},
            ],
        })
    return out


def one(count: int) -> dict:
    rng = random.Random(count)
    vendor = next(v for v in registry.load() if v.id == "vercel")
    components = [c for scope in vendor.scopes for c in scope.components] + ["Not in the registry"]
    uses = tuple(scope.name for scope in vendor.scopes)
    subscription = tenant.Subscription(vendor.id, vendor.plan, uses, None, ())
    clause = clauses.ClauseCheck(vendor.id, True, "OK", "0" * 64, tuple(q.key for q in vendor.quotes), (), "")
    raw = made_up(count, components, rng)
    marks = {}

    clock = time.perf_counter()
    incidents = [feeds.parse_incident(vendor.id, item) for item in raw]
    marks["validate_s"] = time.perf_counter() - clock

    clock = time.perf_counter()
    built = cases.build(vendor, subscription, incidents, NOW, START, True)
    assessments = [cases.assess(case, vendor, clause, subscription, NOW) for case in built]
    marks["decide_s"] = time.perf_counter() - clock

    # Beside this file, on the same disk as the repository, so each fsync is a real one.
    with tempfile.TemporaryDirectory(dir=HERE, prefix=".bench-") as folder:
        path = Path(folder) / "ledger.jsonl"
        book = ledger.Ledger(path, ledger.load_private_key(ledger.generate_seed_b64()))
        clock = time.perf_counter()
        for incident in incidents:
            book.append("SNAPSHOT", "2026-12-30T12:00:00Z", "bench", {"id": incident.id, "hash": incident.content_hash})
        for assessment in assessments:
            book.append("DECISION", "2026-12-30T12:00:00Z", "bench", assessment.receipt_body(clause))
        book.append("RUN_FINISHED", "2026-12-30T12:00:00Z", "bench", {"cases": len(assessments)})
        marks["sign_and_write_s"] = time.perf_counter() - clock
        receipts = len(incidents) + len(assessments) + 1
        size = path.stat().st_size
        clock = time.perf_counter()
        report = ledger.verify_file(path, {book.key_id: book.public_b64}, whole_runs=True)
        marks["verify_s"] = time.perf_counter() - clock
        assert report.count == receipts

    tally: dict[str, int] = {}
    for assessment in assessments:
        tally[assessment.decision.outcome] = tally.get(assessment.decision.outcome, 0) + 1
    return {
        "incidents": count, "cases": len(assessments), "outcomes": tally, "receipts": receipts,
        "ledger_bytes": size, **{name: round(value, 3) for name, value in marks.items()},
        "total_s": round(sum(marks.values()), 3),
        "peak_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
    }


def main() -> None:
    rows = [one(count) for count in SIZES]
    out = {
        "what": "code path only, made-up incidents in the real feed shape, one vendor's rules, no network, no model",
        "disk": "the ledger is written beside this file with one fsync per receipt",
        "note": "peak_rss_mib is the process high-water mark so far, so it only grows down the list",
        "python": sys.version.split()[0], "machine": platform.machine(), "system": platform.system(),
        "processor": platform.processor() or "not reported", "rows": rows,
    }
    (HERE / "bench.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
