import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bharpai import ledger
from tests.helpers import new_ledger


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "ledger.jsonl"
        self.book, self.trusted = new_ledger(self.path)
        for n in range(5):
            self.book.append("NOTE", "2026-12-30T00:00:00Z", "run1", {"n": n})

    def tearDown(self):
        self.dir.cleanup()

    def lines(self):
        return self.path.read_text().splitlines()

    def rewrite(self, lines):
        self.path.write_text("\n".join(lines) + "\n")

    def test_clean_chain_verifies(self):
        report = ledger.verify_file(self.path, self.trusted)
        self.assertEqual(report.count, 5)
        self.assertEqual(report.keys, (self.book.key_id,))

    def test_edited_payload_is_caught(self):
        lines = self.lines()
        row = json.loads(lines[2])
        row["payload"] = row["payload"].replace('"n":2', '"n":9')
        lines[2] = json.dumps(row)
        self.rewrite(lines)
        with self.assertRaisesRegex(ledger.LedgerError, "receipt 3: payload does not match"):
            ledger.verify_file(self.path, self.trusted)

    def test_removed_receipt_is_caught(self):
        lines = self.lines()
        del lines[1]
        self.rewrite(lines)
        with self.assertRaises(ledger.LedgerError):
            ledger.verify_file(self.path, self.trusted)

    def test_reordered_receipts_are_caught(self):
        lines = self.lines()
        lines[1], lines[2] = lines[2], lines[1]
        self.rewrite(lines)
        with self.assertRaises(ledger.LedgerError):
            ledger.verify_file(self.path, self.trusted)

    def test_rehashed_forgery_fails_the_signature(self):
        # An attacker who rewrites a payload and recomputes every hash still cannot sign.
        lines = [json.loads(line) for line in self.lines()]
        lines[4]["payload"] = lines[4]["payload"].replace('"n":4', '"n":400')
        lines[4]["hash"] = ledger.chain_hash(lines[4]["prev"], lines[4]["payload"])
        self.rewrite([json.dumps(line) for line in lines])
        with self.assertRaisesRegex(ledger.LedgerError, "bad signature"):
            ledger.verify_file(self.path, self.trusted)

    def test_unknown_key_is_refused(self):
        other = ledger.public_b64(ledger.load_private_key(ledger.generate_seed_b64()))
        with self.assertRaisesRegex(ledger.LedgerError, "unknown key"):
            ledger.verify_file(self.path, {ledger.key_id(other): other})

    def test_reopening_continues_the_chain(self):
        key = ledger.generate_seed_b64()
        path = Path(self.dir.name) / "second.jsonl"
        first = ledger.Ledger(path, ledger.load_private_key(key))
        first.append("A", "t", "r", {})
        second = ledger.Ledger(path, ledger.load_private_key(key))
        receipt = second.append("B", "t", "r", {})
        self.assertEqual(receipt.seq, 2)
        ledger.verify_file(path, {first.key_id: first.public_b64})

    def test_will_not_extend_a_broken_chain(self):
        lines = self.lines()
        lines[0] = lines[0].replace('\\"n\\":0', '\\"n\\":7')
        self.rewrite(lines)
        with self.assertRaises(ledger.LedgerError):
            new_ledger(self.path)

    def test_floats_are_refused(self):
        with self.assertRaises(ledger.LedgerError):
            self.book.append("NOTE", "t", "r", {"x": 0.1})

    def test_no_key_means_no_writing(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ledger.LedgerError, "refusing to write unsigned"):
                ledger.load_private_key()

    def test_payload_is_stable_text(self):
        self.assertEqual(ledger.canonical({"b": 1, "a": [2, "é"]}), '{"a":[2,"é"],"b":1}')


if __name__ == "__main__":
    unittest.main()
