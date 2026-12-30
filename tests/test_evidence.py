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
        # The last failed check (11:00) has no check after it, so it proves no minutes.
        self.assertEqual(evidence.failure_intervals(evidence.parse_log(LOG)),
                         [(at("2026-12-10T10:29:00Z"), at("2026-12-10T10:31:00Z"))])
        sparse = evidence.parse_log("2026-12-10T10:00:00Z,x,fail\n2026-12-11T10:00:00Z,x,ok\n")
        self.assertEqual(evidence.failure_intervals(sparse), [])

    def test_one_failed_line_on_its_own_proves_nothing(self):
        lone = evidence.parse_log("2026-12-10T10:00:00Z,unrelated,fail\n")
        self.assertEqual(evidence.failure_intervals(lone), [])
        self.assertEqual(evidence.watched_intervals(lone), [])

    def test_only_failures_inside_admitted_windows_count(self):
        admitted = [(at("2026-12-10T10:30:00Z"), at("2026-12-10T10:45:00Z"))]
        self.assertEqual(evidence.confirmed_seconds(evidence.parse_log(LOG), admitted), 60)
        self.assertEqual(evidence.confirmed_seconds(evidence.parse_log(LOG), []), 0)

    def test_a_gap_in_the_log_is_not_uptime_either(self):
        probes = evidence.parse_log(LOG)
        watched = evidence.watched_intervals(probes)
        self.assertEqual(watched, [(at("2026-12-10T10:28:00Z"), at("2026-12-10T10:31:00Z"))])
        flagged = [(at("2026-12-10T10:00:00Z"), at("2026-12-10T12:00:00Z"))]
        self.assertEqual(evidence.subtract(flagged, watched), [
            (at("2026-12-10T10:00:00Z"), at("2026-12-10T10:28:00Z")),
            (at("2026-12-10T10:31:00Z"), at("2026-12-10T12:00:00Z"))])

    def test_subtract_edges(self):
        a = [(at("2026-12-10T10:00:00Z"), at("2026-12-10T11:00:00Z"))]
        self.assertEqual(evidence.subtract(a, []), a)
        self.assertEqual(evidence.subtract(a, a), [])
        self.assertEqual(evidence.subtract([], a), [])
        whole = [(at("2026-12-09T00:00:00Z"), at("2026-12-11T00:00:00Z"))]
        self.assertEqual(evidence.subtract(a, whole), [])
        inside = [(at("2026-12-10T10:20:00Z"), at("2026-12-10T10:30:00Z"))]
        self.assertEqual(bounds.total_seconds(evidence.subtract(a, inside)), 3000)
        # Watched plus unwatched always adds back to the whole.
        self.assertEqual(bounds.total_seconds(evidence.subtract(a, inside))
                         + bounds.total_seconds(evidence.intersect(a, inside)), 3600)

    def test_bad_logs_are_rejected_whole(self):
        for bad in ("2026-12-10T10:00:00Z,x,maybe\n", "not a line\n", "10:00,x,ok\n",
                    "2026-12-10T10:00:00Z,x,ok\n2026-12-10T09:00:00Z,x,ok\n"):
            with self.assertRaises(evidence.EvidenceError, msg=bad):
                evidence.parse_log(bad)


if __name__ == "__main__":
    unittest.main()
