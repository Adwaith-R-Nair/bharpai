"""Hand-written fixtures in the shape of a Statuspage feed. Not real incidents."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from bharpai import ledger


def at(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def raw_incident(incident_id="abc123", name="Elevated errors", impact="major",
                 created="2026-12-10T10:00:00Z", resolved="2026-12-10T12:00:00Z",
                 components=("Functions",), updates=None):
    if updates is None:
        updates = [
            ("2026-12-10T10:00:00Z", "investigating", "We are investigating.",
             [("Functions", "operational", "partial_outage")]),
            ("2026-12-10T10:30:00Z", "identified", "Requests are failing.",
             [("Functions", "partial_outage", "major_outage")]),
            ("2026-12-10T11:30:00Z", "monitoring", "A fix is out.",
             [("Functions", "major_outage", "degraded_performance")]),
            ("2026-12-10T12:00:00Z", "resolved", "Resolved.",
             [("Functions", "degraded_performance", "operational")]),
        ]
    return {
        "id": incident_id, "name": name, "impact": impact, "created_at": created,
        "started_at": created, "resolved_at": resolved, "shortlink": "https://stspg.io/x",
        "components": [{"name": c} for c in components],
        "incident_updates": [
            {"created_at": when, "status": status, "body": body,
             "affected_components": [{"name": n, "old_status": o, "new_status": s} for n, o, s in changes]}
            for when, status, body, changes in reversed(updates)
        ],
    }


def feed_bytes(*incidents) -> bytes:
    return json.dumps({"page": {"name": "Fixture"}, "incidents": list(incidents)}).encode()


def rewrite_ledger(path: Path, edit) -> None:
    """Sign the whole ledger again with the key in the environment, after `edit(kind, body)` has
    changed each receipt's body in place. Used to make a ledger an older version would have written."""
    old = ledger.read(path)
    path.unlink()
    book = ledger.Ledger(path, ledger.load_private_key())
    for receipt in old:
        payload = receipt.body()
        edit(payload["kind"], payload["body"])
        book.append(payload["kind"], payload["ts"], payload["run"], payload["body"])


def new_ledger(path: Path) -> tuple[ledger.Ledger, dict[str, str]]:
    key = ledger.load_private_key(ledger.generate_seed_b64())
    book = ledger.Ledger(path, key)
    return book, {book.key_id: book.public_b64}
