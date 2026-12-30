"""state.json decides what the next run compares against, so the last receipt signs its hash."""

import argparse
import json
import unittest
from unittest import mock

from bharpai import cli, ledger
from tests.helpers import rewrite_ledger
from tests.test_review3 import RunHarness


class StateTest(RunHarness):
    def setUp(self):
        super().setUp()
        self.data = self.root / "data"
        self.state = self.data / "state.json"
        self.keys = self.root / "keys.json"
        self.keys.write_text(json.dumps({"keys": [{"id": key_id, "alg": "ed25519", "public": public}
                                                  for key_id, public in self.trusted.items()]}))

    def verify(self):
        with mock.patch("sys.stderr") as err, mock.patch("sys.stdout"):
            code = cli.cmd_verify(argparse.Namespace(data=str(self.data), keys=str(self.keys)))
        return code, "".join(call.args[0] for call in err.write.call_args_list)

    def test_a_changed_state_file_stops_the_next_run_and_fails_verify(self):
        self.go()
        self.assertEqual(self.verify()[0], 0)
        good = self.state.read_text()
        # Coverage moved back by a year: with it, a quiet month would look fully held.
        self.state.write_text(good.replace("2026-12-10T10:00:00Z", "2025-12-10T10:00:00Z", 1))
        before = (self.data / "ledger.jsonl").read_text()
        with self.assertRaisesRegex(ledger.LedgerError, "state.json is not the file the last run signed"):
            self.go()
        self.assertEqual((self.data / "ledger.jsonl").read_text(), before)     # nothing was written
        code, said = self.verify()
        self.assertEqual(code, 1)
        self.assertIn("state.json", said)
        self.state.write_text(good)
        self.go()
        self.assertEqual(self.verify()[0], 0)

    def test_a_missing_state_file_is_not_a_fresh_start(self):
        self.go()
        self.state.unlink()
        with self.assertRaisesRegex(ledger.LedgerError, "state.json is missing"):
            self.go()
        self.assertEqual(self.verify()[0], 1)

    def test_a_ledger_from_before_the_hash_still_verifies_and_runs(self):
        self.go()
        rewrite_ledger(self.data / "ledger.jsonl", lambda _kind, body: body.pop("state_sha256", None))
        summary = self.data / "site" / "summary.json"
        head = ledger.read(self.data / "ledger.jsonl")[-1].hash
        recorded = json.loads(summary.read_text())
        recorded["ledger"]["head"] = head
        summary.write_text(json.dumps(recorded))
        self.assertEqual(self.verify()[0], 0)
        self.go()                                   # goes on, and signs from here
        self.assertEqual(self.verify()[0], 0)
        self.assertIsNotNone(ledger.signed_state(ledger.read(self.data / "ledger.jsonl")))
        self.assertEqual(json.loads(self.state.read_text())["runs"], 2)

    def test_a_stop_between_the_last_receipt_and_the_state_file_is_mended(self):
        self.go()
        old = self.state.read_text()
        self.go()
        # As if the machine had stopped before the new state was put in place.
        self.state.rename(self.data / "state.json.next")
        self.state.write_text(old)
        self.go()
        self.assertEqual(json.loads(self.state.read_text())["runs"], 3)

    def test_a_run_that_broke_off_leaves_the_signed_state_usable(self):
        self.go()
        with mock.patch("bharpai.run.case_view", side_effect=RuntimeError("stopped")):
            with self.assertRaises(RuntimeError):
                self.go()
        self.go()
        self.assertEqual(json.loads(self.state.read_text())["runs"], 2)


if __name__ == "__main__":
    unittest.main()
