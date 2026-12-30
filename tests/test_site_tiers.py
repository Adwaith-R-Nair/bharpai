"""The page's credit arithmetic must use the registry's own published tiers.

web/tiers.json is a copy of the percentage rows, so the page can say which row a trial log
falls in. A copy drifts, so this test fails when the two differ. To write it again:

    PYTHONPATH=src python3 -m tests.test_site_tiers --write
"""

import json
import random
import shutil
import subprocess
import sys
import unittest
from fractions import Fraction
from pathlib import Path

from bharpai import registry, sla

WEB = Path(__file__).resolve().parent.parent / "web"
RUNNER = """
const { tierFor } = require(process.argv[1]);
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
console.log(JSON.stringify(cases.map((c) => { const t = tierFor(c.tiers, c.period, c.down); return t && t.credit_pct; })));
"""


def build() -> dict:
    vendors = registry.load()
    items = vendors.values() if isinstance(vendors, dict) else vendors
    return {"what": "published credit rows per vendor, copied from src/bharpai/registry by tests/test_site_tiers.py",
            "vendors": {v.id: {"tiers": [
                {"lo": t.lo, "hi": t.hi, "lo_inclusive": t.lo_inclusive, "hi_inclusive": t.hi_inclusive,
                 "credit_pct": t.credit_pct, "quote": quote} for t, quote in zip(v.tiers, v.tier_quotes)]}
                for v in items if v.credit_model == "tiers" and v.tiers}}


class SiteTiersTest(unittest.TestCase):
    def setUp(self):
        self.page = json.loads((WEB / "tiers.json").read_text(encoding="utf-8"))

    def test_the_page_file_is_the_registry(self):
        self.assertEqual(self.page, build(), "run: PYTHONPATH=src python3 -m tests.test_site_tiers --write")

    @unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
    def test_the_page_picks_the_same_row_as_the_agent(self):
        rng = random.Random(7)
        period = 31 * 86400
        fixtures = []
        for vendor in self.page["vendors"].values():
            for tier in vendor["tiers"]:
                for edge in filter(None, (tier["lo"], tier["hi"])):
                    down = Fraction(period) * (100 - Fraction(edge)) / 100
                    fixtures += [{"tiers": vendor["tiers"], "period": period, "down": int(down) + n} for n in (-1, 0, 1)]
            fixtures += [{"tiers": vendor["tiers"], "period": period, "down": rng.randrange(0, period)} for _ in range(300)]
        done = subprocess.run(["node", "-e", RUNNER, str(WEB / "geometry.js")], input=json.dumps(fixtures),
                              text=True, capture_output=True, timeout=60, check=True)
        for case, got in zip(fixtures, json.loads(done.stdout)):
            tiers = tuple(sla.Tier(t["lo"], t["hi"], t["lo_inclusive"], t["hi_inclusive"], t["credit_pct"]) for t in case["tiers"])
            up = Fraction(period - case["down"], period) * 100
            want = sla.tier_for(tiers, up)
            self.assertEqual(got, want.credit_pct if want else None, case["down"])


if __name__ == "__main__":
    if "--write" in sys.argv:
        (WEB / "tiers.json").write_text(json.dumps(build(), indent=1) + "\n", encoding="utf-8")
    else:
        unittest.main()
