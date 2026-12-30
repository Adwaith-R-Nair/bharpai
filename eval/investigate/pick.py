"""Pick the incidents for the investigator test, before the investigator is written.

Rule, in this order:
1. Only development incidents from eval/split.json. The 41 held-out ones are never used here.
2. Leave out the 20 the reader's prompt was written on (PROMPT_WORK) and any incident whose id
   appears in docs/, tests/ or web/, because somebody has already looked at its text there.
3. Sort what is left by sha256("investigate:" + incident id) and take the first 20.

The list of prompt-work ids comes from the stored r1 and r2 answers of that work.

    python eval/investigate/pick.py > eval/investigate/picked.json
"""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPLIT = json.loads((ROOT / "eval" / "split.json").read_text(encoding="utf-8"))
COUNT = 20
PROMPT_WORK = (
    "cloudflare/4x5x2l0xduu8", "cloudflare/uyxfli4eltgp", "cloudflare/v17wnpxzsg3p", "cloudflare/wwzyc199f9ae",
    "github/189rrqcfhc75", "github/1h2wbly1y72t", "github/pyynvrm1vskw", "github/q0dkk20h8d4g",
    "github/t1q0vzcsl87y", "github/t89g2q1800fr",
    "supabase/01M7M28VB7RPQ89T93T9T1SBZ2", "supabase/01M8CAPAKR35CS7HFN1FZH01AY",
    "supabase/01M8SDGTEFNA0KGTD36RK1MDB7", "supabase/01MA1W338ZY39240D1MZ6A67RX",
    "supabase/01MA2ZK3KQ2T2N9DRQD9PF7P3T", "supabase/01MAVFEPVR4XFCJBSM1VV12RW1",
    "vercel/5m8qxy05bly7", "vercel/c83fx5n8008f", "vercel/g5svdyg45c5b", "vercel/s6hljjh3n822",
)


def named_in_repo() -> set[str]:
    text = ""
    for folder in ("docs", "tests", "web"):
        for path in sorted((ROOT / folder).rglob("*.*")):
            text += path.read_text(encoding="utf-8", errors="ignore")
    return {key for key in SPLIT["dev_ids"] if key.split("/")[1] in text}


def main() -> None:
    unknown = set(PROMPT_WORK) - set(SPLIT["dev_ids"])
    if unknown:
        raise SystemExit(f"not development incidents: {sorted(unknown)}")
    seen = named_in_repo()
    pool = [key for key in SPLIT["dev_ids"] if key not in PROMPT_WORK and key not in seen]
    pool.sort(key=lambda key: hashlib.sha256(f"investigate:{key.split('/')[1]}".encode()).hexdigest())
    json.dump({
        "rule": 'development incidents, minus prompt work, minus ids named in docs, tests or web, '
                'sorted by sha256("investigate:" + id), first 20',
        "development": len(SPLIT["dev_ids"]), "left_out_prompt_work": sorted(PROMPT_WORK),
        "left_out_named_in_repo": sorted(seen), "pool": len(pool),
        "picked": sorted(pool[:COUNT]),
        "snapshots": {key: SPLIT["snapshots"][key]["snapshot"] for key in sorted(pool[:COUNT])},
    }, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
