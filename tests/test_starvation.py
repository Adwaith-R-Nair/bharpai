"""A write-up that always fails must not stop the others from being read."""

import json
import unittest
from datetime import timedelta

from bharpai import feeds, ledger
from tests.helpers import at
from tests.test_review3 import FINE, FakeReader, RunHarness, api_outage


class StarvationTest(RunHarness):
    def receipts(self, kind):
        found = ledger.read(self.root / "data" / "ledger.jsonl")
        return [body["body"] for body in (receipt.body() for receipt in found) if body["kind"] == kind]

    def test_three_newest_that_always_fail_do_not_starve_the_older_ones(self):
        self.world.incidents = [api_outage(f"q{day}", day) for day in (10, 11, 12, 13, 14)]
        fake = FakeReader({"q11": FINE, "q10": FINE})
        fake.last_error = "model call failed: HTTP 503"
        self.go(fake)
        self.assertEqual(fake.calls, ["q14", "q13", "q12"])      # and then the model looks down
        fake.calls.clear()
        self.go(fake)
        self.assertEqual(fake.calls[:2], ["q11", "q10"])
        self.assertEqual(set(fake.calls[2:]), {"q12", "q13", "q14"})

    def test_each_failure_leaves_a_signed_receipt_that_names_the_incident(self):
        self.world.incidents = [api_outage("q10", 10)]
        fake = FakeReader({})
        fake.last_error = "model call failed: HTTP 503"
        self.go(fake)
        failed = self.receipts("READING_FAILED")
        self.assertEqual(len(failed), 1)
        self.assertEqual((failed[0]["vendor"], failed[0]["incident"], failed[0]["error"], failed[0]["failures"]),
                         ("acme", "q10", "model call failed: HTTP 503", 1))
        self.assertEqual(self.receipts("RUN_FINISHED")[-1]["reading_failures"], 1)

    def test_a_write_up_that_keeps_failing_is_asked_about_less_often(self):
        self.world.incidents = [api_outage("q10", 10)]
        fake = FakeReader({})
        asked = []
        for _run in range(12):          # one run an hour
            before = len(fake.calls)
            self.go(fake)
            asked.append(len(fake.calls) > before)
        self.assertEqual(asked[:3], [True, True, True])
        self.assertLess(sum(asked), 12)
        self.assertTrue(any(asked[-3:]), "it is never given up for good")
        # And a run that did not ask still says the write-up is unread.
        self.assertEqual(self.first_reason(), ("EVIDENCE_REQUEST", "WRITEUP_UNREAD"))

    def test_an_edit_by_the_vendor_or_an_answer_clears_the_record(self):
        self.world.incidents = [api_outage("q10", 10)]
        self.go(FakeReader({}))
        state = json.loads((self.root / "data" / "state.json").read_text())
        self.assertEqual(state["reading_failures"]["acme"]["q10"]["count"], 1)
        self.go(FakeReader({"q10": FINE}))
        state = json.loads((self.root / "data" / "state.json").read_text())
        self.assertEqual(state["reading_failures"]["acme"], {})

    def test_the_wait_doubles_and_has_a_ceiling(self):
        from bharpai import writeups
        incident = feeds.parse_incident("acme", api_outage("q10", 10))
        failures, now = writeups.Failures({}), at("2026-12-30T00:00:00Z")
        waits = []
        for _try in range(6):
            failures.add(incident, now)
            waits.append(failures.next_try(incident) - now)
        self.assertEqual([wait // timedelta(minutes=1) for wait in waits], [20, 40, 80, 160, 180, 180])


if __name__ == "__main__":
    unittest.main()
