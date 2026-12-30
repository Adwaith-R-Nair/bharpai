"""The page's log preview must agree with the agent's own rule.

web/logcheck.js repeats the buyer-log rule from src/bharpai/evidence.py so a visitor can
try a log in the browser. Two copies of a rule drift apart, so this test runs both on the
same made-up logs and windows and requires the same seconds. It needs Node.js to run the
JavaScript and is skipped where there is none.
"""

import json
import random
import shutil
import subprocess
import unittest
from datetime import timedelta
from pathlib import Path

from bharpai import bounds, evidence, feeds
from tests.helpers import at

SCRIPT = Path(__file__).resolve().parent.parent / "web" / "logcheck.js"
RUNNER = """
const { checkLog } = require(process.argv[1]);
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
console.log(JSON.stringify(cases.map((c) => checkLog(c.log, c.flagged))));
"""


def made_up(rng: random.Random) -> tuple[str, list[bounds.Interval]]:
    start = at("2026-12-10T10:00:00Z")
    moment, lines = start + timedelta(seconds=rng.randrange(0, 3600)), []
    for _ in range(rng.randrange(0, 120)):
        moment += timedelta(seconds=rng.choice((30, 60, 60, 60, 120, 299, 300, 301, 900, 0)))
        lines.append(f"{feeds.iso(moment)},https://t.example/health,{rng.choice(('ok', 'fail', 'fail'))}")
    flagged = []
    for _ in range(rng.randrange(0, 4)):
        begin = start + timedelta(seconds=rng.randrange(0, 4 * 3600))
        flagged.append((begin, begin + timedelta(seconds=rng.randrange(1, 5400))))
    return "\n".join(lines), bounds.merge(flagged)


@unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
class LogPreviewTest(unittest.TestCase):
    def run_js(self, cases):
        done = subprocess.run(["node", "-e", RUNNER, str(SCRIPT)], input=json.dumps(cases), text=True,
                              capture_output=True, timeout=60, check=True)
        return json.loads(done.stdout)

    def test_the_browser_rule_and_the_agent_rule_give_the_same_seconds(self):
        rng = random.Random(20261230)
        fixtures = [made_up(rng) for _ in range(300)]
        got = self.run_js([{"log": log, "flagged": [[feeds.iso(a), feeds.iso(b)] for a, b in flagged]}
                           for log, flagged in fixtures])
        nonzero = 0
        for (log, flagged), result in zip(fixtures, got):
            probes = evidence.parse_log(log)
            failing = evidence.intersect(evidence.failure_intervals(probes), flagged)
            unwatched = evidence.subtract(flagged, evidence.watched_intervals(probes))
            self.assertEqual((result["failing_s"], result["unwatched_s"]),
                             (bounds.total_seconds(failing), bounds.total_seconds(unwatched)), log[:200])
            self.assertEqual(result["failing"], [[feeds.iso(a), feeds.iso(b)] for a, b in failing])
            nonzero += result["failing_s"] > 0
        self.assertGreater(nonzero, 30)     # the fixtures do exercise the overlap

    def test_bad_logs_are_rejected_whole_in_both(self):
        bad = ["2026-12-10T10:00:00Z,x,maybe", "2026-12-10T10:00:00Z,x", "yesterday,x,fail",
               "2026-12-10T10:05:00Z,x,ok\n2026-12-10T10:00:00Z,x,fail",
               "2026-12-10T10:00:00Z,x,fail\n2026-12-10T10:01:00Z,y,fail"]
        for text, result in zip(bad, self.run_js([{"log": text, "flagged": []} for text in bad])):
            self.assertIn("error", result, text)
            with self.assertRaises(evidence.EvidenceError):
                evidence.parse_log(text)


if __name__ == "__main__":
    unittest.main()
