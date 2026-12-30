"""From when do we hold every incident? Never earlier than the feed's page supports."""

import unittest
from datetime import timedelta

from bharpai import feeds, run
from tests.helpers import at, feed_bytes, raw_incident


def item(number, start, posted=None, started=None):
    """One incident on the page. `posted` is when the vendor wrote it up, if later than its start."""
    raw = raw_incident(incident_id=f"p{number}", created=start, resolved=start, components=("API",),
                       updates=[(posted or start, "resolved", "Done.", [])])
    raw["started_at"] = started or start
    return raw


def full_page(*extra):
    first = at("2026-12-01T00:00:00Z")
    days = [feeds.iso(first + timedelta(hours=12 * n)) for n in range(run.FEED_PAGE_SIZE - len(extra))]
    return [item(n, day) for n, day in enumerate(days)] + list(extra)


class CoverageTest(unittest.TestCase):
    def coverage(self, page, state=None, known=()):
        return run._coverage(state or run.State(), "acme", feeds.parse_feed("acme", feed_bytes(*page)), set(known))

    def test_an_ordinary_full_page_reaches_back_to_its_oldest_incident(self):
        self.assertEqual(self.coverage(full_page()), at("2026-12-01T00:00:00Z"))

    def test_one_incident_posted_late_does_not_pull_a_full_page_back_by_months(self):
        # Two shapes seen on real pages: the posting time in started_at, and in created_at.
        in_started = item(90, "2026-06-01T00:00:00Z", "2026-12-20T00:00:00Z", started="2026-12-20T00:00:00Z")
        in_created = item(91, "2026-12-20T00:00:00Z", "2026-12-20T00:00:00Z", started="2026-06-01T00:00:00Z")
        # And a third: both times are old and only the first update says when it was written.
        in_update = item(92, "2026-06-01T00:00:00Z", "2026-12-20T00:00:00Z")
        for odd in (in_started, in_created, in_update):
            self.assertEqual(self.coverage(full_page(odd)), at("2026-12-01T00:00:00Z"), odd["id"])

    def test_the_incident_itself_keeps_its_old_start(self):
        odd = item(90, "2026-06-01T00:00:00Z", "2026-12-20T00:00:00Z")
        self.assertEqual(feeds.parse_incident("acme", odd).created_at, at("2026-06-01T00:00:00Z"))

    def test_a_page_that_joins_what_we_held_keeps_the_earlier_start(self):
        state = run.State(coverage_start={"acme": "2026-10-01T00:00:00Z"})
        self.assertEqual(self.coverage(full_page(), state, {"p3"}), at("2026-10-01T00:00:00Z"))

    def test_a_full_page_with_nothing_we_know_starts_again(self):
        state = run.State(coverage_start={"acme": "2026-10-01T00:00:00Z"})
        self.assertEqual(self.coverage(full_page(), state), at("2026-12-01T00:00:00Z"))


if __name__ == "__main__":
    unittest.main()
