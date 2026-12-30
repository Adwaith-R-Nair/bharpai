"""Fix the held-out split before any prompt work.

An incident is held out when the first 8 hex digits of sha256(incident id),
read as a number, leave remainder 0 when divided by 4. The rule depends on
nothing but the id, so it cannot be tuned.

Usage: python eval/split.py <data dir with snapshots/> > eval/split.json
"""

import hashlib
import json
import sys
from pathlib import Path


def held_out(incident_id: str) -> bool:
    return int(hashlib.sha256(incident_id.encode()).hexdigest()[:8], 16) % 4 == 0


def main() -> None:
    root = Path(sys.argv[1]) / "snapshots"
    rows = {}
    for path in sorted(root.glob("*/*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        rows[f"{record['vendor']}/{record['id']}"] = {
            "held_out": held_out(record["id"]), "snapshot": path.name, "created_at": record["created_at"]}
    held = sorted(key for key, row in rows.items() if row["held_out"])
    json.dump({"rule": "int(sha256(id)[:8], 16) % 4 == 0", "total": len(rows), "held_out": len(held),
               "held_out_ids": held, "dev_ids": sorted(set(rows) - set(held)), "snapshots": rows},
              sys.stdout, indent=1, sort_keys=True)


if __name__ == "__main__":
    main()
