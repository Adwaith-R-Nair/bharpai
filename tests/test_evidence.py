import unittest

from bharpai import bounds, evidence
from tests.helpers import at

LOG = """# time,target,result
2026-12-10T10:28:00Z,https://shop.example/health,ok
2026-12-10T10:29:00Z,https://shop.example/health,fail
2026-12-10T10:30:00Z,https://shop.example/health,fail
2026-12-10T10:31:00Z,https://shop.example/health,ok
2026-12-10T11:00:00Z,https://shop.example/health,fail
"""


class EvidenceTest(unittest.TestCase):
    def test_failure_runs_until_the_next_passing_check(self):
        intervals = evidence.failure_intervals(evidence.parse_log(LOG))
        self.assertEqual(intervals[0], (at("2026-12-10T10:29:00Z"), at("2026-12-10T10:31:00Z")))

    def test_a_gap_in_the_log_is_not_downtime(self):
        intervals = evidence.failure_intervals(evidence.parse_log(LOG), max_gap_s=300)
        self.assertEqual(intervals[1], (at("2026-12-10T11:00:00Z"), at("2026-12-10T11:05:00Z")))
        sparse = evidence.parse_log("2026-12-10T10:00:00Z,x,fail\n2026-12-11T10:00:00Z,x,ok\n")
        self.assertEqual(bounds.total_seconds(evidence.failure_intervals(sparse)), 300)

    def test_only_failures_inside_admitted_windows_count(self):
        admitted = [(at("2026-12-10T10:30:00Z"), at("2026-12-10T10:45:00Z"))]
        self.assertEqual(evidence.confirmed_seconds(evidence.parse_log(LOG), admitted), 60)
        self.assertEqual(evidence.confirmed_seconds(evidence.parse_log(LOG), []), 0)

    def test_bad_logs_are_rejected_whole(self):
        for bad in ("2026-12-10T10:00:00Z,x,maybe\n", "not a line\n", "10:00,x,ok\n",
                    "2026-12-10T10:00:00Z,x,ok\n2026-12-10T09:00:00Z,x,ok\n"):
            with self.assertRaises(evidence.EvidenceError, msg=bad):
                evidence.parse_log(bad)


if __name__ == "__main__":
    unittest.main()
