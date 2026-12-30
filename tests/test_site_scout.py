"""The page says a scouted vendor that is already live agrees with its draft. This checks the terms the browser cannot see."""

import json
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEADLINES = {"days_after_period_end": "{} days after period end"}


class ScoutAgainstLive(unittest.TestCase):
    def setUp(self):
        self.scout = json.loads((ROOT / "web" / "scout.json").read_text())
        registry = tomllib.loads((ROOT / "src" / "bharpai" / "registry" / "vendors.toml").read_text())
        self.live = {v["name"]: v for v in registry["vendor"]}

    def test_a_live_vendor_agrees_with_its_draft_on_all_but_the_plan(self):
        for vendor in self.scout["vendors"]:
            live = self.live.get(vendor["name"])
            if not live:
                continue
            with self.subTest(vendor["name"]):
                draft = {f["name"]: f["value"] for f in vendor["fields"]}
                self.assertEqual(draft["commitment"], live["commitment"])
                self.assertEqual(draft["period"], live["period"])
                self.assertEqual(draft["credit_model"], live["credit_model"])
                self.assertEqual(draft["deadline"], DEADLINES[live["deadline_rule"]].format(live["deadline_days"]))
                self.assertEqual(draft["customer_logs_required"], "yes" if live["customer_logs_required"] else "no")
                self.assertEqual(draft["tiers"], f"{len(live['tier'])} rows")

    def test_every_state_and_outcome_has_words(self):
        code = (ROOT / "web" / "scout.js").read_text()
        for vendor in self.scout["vendors"]:
            self.assertIn(vendor["outcome"], code)
            for field in vendor["fields"]:
                self.assertIn(f"{field['state']}:", code)
                self.assertIn(f"{field['name']}:", code)


if __name__ == "__main__":
    unittest.main()
