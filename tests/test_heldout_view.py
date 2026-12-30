"""The page shows proposals the code checks refused on the held-out answers.
That panel must be what the eval script builds from the committed files, never hand-edited."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "eval"))

import run_eval  # noqa: E402

from bharpai import reader  # noqa: E402


class HeldOutViewTest(unittest.TestCase):
    def setUp(self):
        self.page = json.loads((ROOT / "web" / "heldout.json").read_text(encoding="utf-8"))

    def test_the_page_file_is_what_the_script_builds(self):
        self.assertEqual(self.page, run_eval.refused_view(ROOT / "eval"))

    def test_its_totals_are_the_first_report(self):
        first = json.loads((ROOT / "eval" / "report.json").read_text(encoding="utf-8"))["totals"]
        for name, value in self.page["first_run"].items():
            self.assertEqual(value, first[name], name)
        self.assertEqual(len(self.page["refused"]), first["vetoed"])

    def test_no_refused_proposal_survives_the_checks_alone(self):
        # Each row, put back through the checks as the only window, is still refused for the same reason.
        split = run_eval.SPLIT
        rd = reader.GeminiReader(run_eval.HERE / "answers")
        for row in self.page["refused"]:
            self.assertIn(row["key"], split["held_out_ids"])
            incident = run_eval.load(ROOT / "eval", row["key"])
            answer = json.loads(rd._path(incident).read_text(encoding="utf-8"))["answer"]
            alone = {**answer, "windows": [{
                "service": row["service"], "start_utc": row["start"], "end_utc": row["end"],
                "start_quote": row["start_quote"], "end_quote": row["end_quote"], "severity": "degraded"}]}
            reading = reader.check(run_eval.VENDORS[incident.vendor], incident, alone)
            self.assertEqual(reading.accepted, [], row["key"])
            self.assertIn(row["code"], [veto["code"] for veto in reading.vetoes], row["key"])

    def test_the_page_has_words_for_every_veto_code(self):
        script = (ROOT / "web" / "words.js").read_text(encoding="utf-8")
        source = (ROOT / "src" / "bharpai" / "reader.py").read_text(encoding="utf-8")
        import re
        codes = set(re.findall(r'veto\("([A-Z_]+)"', source))
        self.assertTrue(codes)
        for code in codes:
            self.assertIn(f"{code}:", script, code)


if __name__ == "__main__":
    unittest.main()
