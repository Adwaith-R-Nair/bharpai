"""The whole pipeline, offline, against hand-written fixtures."""

import json
import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from bharpai import ledger, netpolicy, registry, run
from tests.helpers import at, feed_bytes, raw_incident
from tests.test_registry_clauses import GOOD

SLA_PAGE = b"<p>at least 99.9% of the time</p><p>within 30 days</p><p>below 99.9%: 10% credit</p>"
NOW = at("2026-12-30T08:00:00Z")


class World:
    """Stands in for the internet. Only the two fixture addresses exist."""

    def __init__(self):
        self.sla = SLA_PAGE
        self.incidents = [raw_incident(components=("API",), updates=[
            ("2026-12-10T10:00:00Z", "investigating", "Errors.", [("API", "operational", "major_outage")]),
            ("2026-12-10T11:00:00Z", "monitoring", "Recovering.", [("API", "major_outage", "degraded_performance")]),
            ("2026-12-10T12:00:00Z", "resolved", "Resolved.", [("API", "degraded_performance", "operational")]),
        ])]
        self.feed_down = False

    def fetch(self, policy, url, **_kwargs):
        policy.check(url)
        if url.endswith("/sla"):
            body = self.sla
        elif self.feed_down:
            raise netpolicy.FetchFailed("HTTP 503 from status.acme.example after 3 tries")
        else:
            body = feed_bytes(*self.incidents)
        return netpolicy.Fetched(url, url, 200, "text/html", body, ledger.sha256_hex(body.decode()), 1, 1)


class RunTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        self.tenant = self.root / "tenant.toml"
        self.tenant.write_text('name = "T"\n[[subscription]]\nvendor = "acme"\nplan = "Enterprise"\nuses = ["API"]\n')
        self.vendors = registry.parse(GOOD)
        self.world = World()
        seed = ledger.generate_seed_b64()
        self.env = mock.patch.dict(os.environ, {ledger.SIGNING_KEY_ENV: seed})
        self.env.start()
        key = ledger.load_private_key(seed)
        self.trusted = {ledger.key_id(ledger.public_b64(key)): ledger.public_b64(key)}
        self.clock = NOW

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def go(self):
        self.clock += timedelta(hours=1)
        summary = run.run(self.root / "data", self.tenant, now=self.clock, fetch=self.world.fetch,
                          registry=self.vendors, log=lambda _line: None)
        ledger.verify_file(self.root / "data" / "ledger.jsonl", self.trusted)
        return summary

    def receipts(self, kind=None):
        bodies = [r.body() for r in ledger.read(self.root / "data" / "ledger.jsonl")]
        return [b for b in bodies if kind is None or b["kind"] == kind]

    def case(self):
        return json.loads((self.root / "data" / "site" / "cases.json").read_text())["cases"][0]

    def test_admitted_breach_becomes_a_claim_with_a_receipt(self):
        summary = self.go()
        self.assertEqual(summary["counts"], {"CLAIM_READY": 1, "EVIDENCE_REQUEST": 0, "REFUSED": 0})
        case = self.case()
        self.assertEqual(case["id"], "acme/api/2026-12")
        self.assertEqual([r["code"] for r in case["reasons"]], ["ADMITTED_BREACH", "PERIOD_OPEN"])
        self.assertEqual((case["numbers"]["strict_min"], case["numbers"]["upper_min"],
                          case["numbers"]["allowance_min"], case["numbers"]["credit_pct"]),
                         ("60.0", "120.0", "44.6", 10))
        self.assertIn("DRAFT. Nothing has been sent.", case["claim_draft"])
        kinds = [b["kind"] for b in self.receipts()]
        self.assertEqual(kinds, ["RUN_STARTED", "CLAUSE_CHECK", "SNAPSHOT", "FEED", "DECISION", "RUN_FINISHED"])
        decision = self.receipts("DECISION")[0]["body"]
        self.assertEqual((decision["outcome"], decision["strict_s"], decision["supersedes"]),
                         ("CLAIM_READY", 3600, None))

    def test_a_quiet_hour_writes_no_new_decision(self):
        self.go()
        self.go()
        self.assertEqual(len(self.receipts("DECISION")), 1)
        self.assertEqual(len(self.receipts("RUN_FINISHED")), 2)

    def test_vendor_edit_reopens_the_case(self):
        self.go()
        # The vendor quietly shortens the outage after the fact.
        self.world.incidents[0]["incident_updates"][1]["created_at"] = "2026-12-10T10:20:00Z"
        self.go()
        snapshots = self.receipts("SNAPSHOT")
        self.assertEqual(len(snapshots), 2)
        self.assertEqual(snapshots[1]["body"]["prior"], snapshots[0]["body"]["hash"])
        first, second = [b["body"] for b in self.receipts("DECISION")]
        self.assertEqual((second["was"], second["outcome"], second["strict_s"]),
                         ("CLAIM_READY", "EVIDENCE_REQUEST", 1200))
        self.assertIsNotNone(second["supersedes"])
        # Both versions of the incident are kept, so the edit can be shown.
        self.assertEqual(len(list((self.root / "data" / "snapshots" / "acme").iterdir())), 2)

    def test_changed_sla_page_quarantines_the_vendor(self):
        self.go()
        self.world.sla = SLA_PAGE.replace(b"99.9% of the time", b"99.5% of the time")
        summary = self.go()
        self.assertEqual(summary["counts"]["REFUSED"], 1)
        self.assertEqual(self.case()["reasons"][0]["code"], "CLAUSE_UNVERIFIED")
        self.assertEqual(self.receipts("CLAUSE_CHECK")[-1]["body"]["missing"], ["commitment"])
        self.assertEqual(self.case()["claim_draft"], "")

    def test_feed_outage_keeps_what_we_already_hold(self):
        self.go()
        self.world.feed_down = True
        summary = self.go()
        self.assertEqual(summary["counts"]["CLAIM_READY"], 1)   # a lower bound stays a lower bound
        feed = self.receipts("FEED")[-1]["body"]
        self.assertEqual((feed["ok"], feed["incidents"]), (False, 0))
        self.assertFalse(self.case()["history_complete"])

    def test_first_run_with_the_feed_down_makes_no_cases(self):
        self.world.feed_down = True
        summary = self.go()
        self.assertEqual(summary["cases"], 0)

    def test_logs_required_vendor_needs_the_buyers_log(self):
        self.vendors = registry.parse(GOOD.replace("customer_logs_required = false",
                                                   "customer_logs_required = true"))
        self.go()
        self.assertEqual(self.case()["outcome"], "EVIDENCE_REQUEST")
        self.assertTrue(any("2026-12-10T10:00:00Z to 2026-12-10T12:00:00Z" in line
                            for line in self.case()["evidence_request"]))
        log = "\n".join(f"2026-12-10T10:{m:02d}:00Z,https://t.example/health,fail" for m in range(0, 50))
        (self.root / "probe.csv").write_text(log + "\n2026-12-10T10:50:00Z,https://t.example/health,ok\n")
        self.tenant.write_text(self.tenant.read_text() + 'evidence = "probe.csv"\nevidence_for = ["API"]\n')
        self.go()
        case = self.case()
        # Fifty failed checks a minute apart: 49 minutes between the first and the last.
        self.assertEqual((case["outcome"], case["numbers"]["customer_min"]), ("CLAIM_READY", "49.0"))
        self.assertEqual(case["reasons"][0]["code"], "CUSTOMER_EVIDENCE_CONFIRMS")

    def test_a_log_that_missed_the_window_asks_for_more_and_does_not_refuse(self):
        self.vendors = registry.parse(GOOD.replace("customer_logs_required = false",
                                                   "customer_logs_required = true"))
        # Checks every minute, all passing, but only for the first ten minutes of a two hour window.
        log = "\n".join(f"2026-12-10T10:{m:02d}:00Z,https://t.example/health,ok" for m in range(0, 10))
        (self.root / "probe.csv").write_text(log + "\n")
        self.tenant.write_text(self.tenant.read_text() + 'evidence = "probe.csv"\nevidence_for = ["API"]\n')
        self.go()
        case = self.case()
        self.assertEqual((case["outcome"], case["reasons"][0]["code"]), ("EVIDENCE_REQUEST", "LOG_GAP"))
        self.assertEqual(case["numbers"]["customer_min"], "0.0")
        self.assertEqual(case["unwatched_windows"], [["2026-12-10T10:09:00Z", "2026-12-10T12:00:00Z"]])
        self.assertTrue(any("2026-12-10T10:09:00Z to 2026-12-10T12:00:00Z" in line
                            for line in case["evidence_request"]))

    def test_a_log_that_watched_the_whole_window_and_saw_nothing_is_a_refusal(self):
        self.vendors = registry.parse(GOOD.replace("customer_logs_required = false",
                                                   "customer_logs_required = true"))
        lines = [f"2026-12-10T{h:02d}:{m:02d}:00Z,https://t.example/health,ok"
                 for h in (9, 10, 11, 12) for m in range(0, 60, 4)]
        (self.root / "probe.csv").write_text("\n".join(lines) + "\n")
        self.tenant.write_text(self.tenant.read_text() + 'evidence = "probe.csv"\nevidence_for = ["API"]\n')
        self.go()
        case = self.case()
        self.assertEqual((case["outcome"], case["reasons"][0]["code"]),
                         ("REFUSED", "CUSTOMER_EVIDENCE_BELOW_THRESHOLD"))
        self.assertEqual(case["unwatched_windows"], [])

    def test_a_broken_log_is_rejected_and_recorded(self):
        self.vendors = registry.parse(GOOD.replace("customer_logs_required = false",
                                                   "customer_logs_required = true"))
        (self.root / "probe.csv").write_text("this is not a log\n")
        self.tenant.write_text(self.tenant.read_text() + 'evidence = "probe.csv"\nevidence_for = ["API"]\n')
        self.go()
        self.assertEqual(self.case()["outcome"], "EVIDENCE_REQUEST")
        self.assertEqual(self.receipts("VETO")[0]["body"]["code"], "LOG_REJECTED")

    def test_no_signing_key_means_no_run(self):
        with mock.patch.dict(os.environ, {ledger.SIGNING_KEY_ENV: ""}):
            with self.assertRaises(ledger.LedgerError):
                self.go()
        self.assertFalse((self.root / "data" / "ledger.jsonl").exists())

    def test_tenant_naming_an_unknown_vendor_is_refused(self):
        self.tenant.write_text('name = "T"\n[[subscription]]\nvendor = "nope"\nuses = ["x"]\n')
        with self.assertRaises(Exception):
            self.go()


if __name__ == "__main__":
    unittest.main()
