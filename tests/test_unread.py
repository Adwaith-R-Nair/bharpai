"""What an unread write-up does to a case, through the whole run."""

import unittest

from bharpai import cases, feeds
from tests.helpers import raw_incident
from tests.test_registry_clauses import GOOD
from tests.test_review import EARLY, MID_JAN, parsed, sub, vendor_from
from tests.test_review3 import FINE, FakeReader, RunHarness, api_outage

TIMED = "Between 14:00 and 16:00 UTC, API requests failed."


def short_outage(incident_id, day, body="Errors.", components=("API",)):
    """Ten flagged minutes: far below the 44.6 the fixture SLA allows."""
    start, end = f"2026-12-{day:02d}T10:00:00Z", f"2026-12-{day:02d}T10:10:00Z"
    updates = [(start, "investigating", body, [(c, "operational", "major_outage") for c in components]),
               (end, "resolved", "Resolved.", [(c, "major_outage", "operational") for c in components])]
    return raw_incident(incident_id=incident_id, name="Errors", created=start, resolved=end,
                        components=components, updates=updates)


# Gives the feed a start before December, so the month is fully held. It touches nothing we use.
NOVEMBER = raw_incident(incident_id="n1", name="Other", created="2026-11-20T10:00:00Z",
                        resolved="2026-11-20T10:05:00Z", components=("Billing",), updates=[])


class UnreadRunTest(RunHarness):
    def test_a_refusal_waits_for_a_write_up_that_could_add_minutes(self):
        self.world.incidents = [NOVEMBER, short_outage("s1", 10, TIMED)]
        self.go(FakeReader({}))                       # the call fails
        self.assertEqual(self.first_reason(), ("EVIDENCE_REQUEST", "WRITEUP_UNREAD"))
        self.assertIn("not a refusal", self.case()["headline"])
        self.go(FakeReader({"s1": FINE}))             # read, and it adds nothing
        self.assertEqual(self.first_reason(), ("REFUSED", "BELOW_THRESHOLD"))

    def test_a_write_up_with_no_clock_time_cannot_hold_a_refusal_open(self):
        self.world.incidents = [NOVEMBER, short_outage("s1", 10, "Requests failed for most of the day.")]
        self.go(FakeReader({}))
        self.assertEqual(self.first_reason(), ("REFUSED", "BELOW_THRESHOLD"))

    def test_an_unread_incident_outside_the_case_counts_when_its_text_names_the_service(self):
        # The second incident has no component data. Its status flags touch no case of ours.
        elsewhere = raw_incident(incident_id="s2", name="Trouble", created="2026-12-12T16:30:00Z",
                                 resolved="2026-12-12T16:30:00Z", components=(),
                                 updates=[("2026-12-12T16:30:00Z", "resolved", TIMED, [])])
        self.world.incidents = [NOVEMBER, short_outage("s1", 10), elsewhere]
        self.go(FakeReader({"s1": FINE}))
        self.assertEqual(self.first_reason(), ("EVIDENCE_REQUEST", "WRITEUP_UNREAD"))

    def test_it_does_not_hold_back_a_claim_that_rests_on_other_incidents(self):
        # Reading the second incident could only widen the upper bound. The claim does not use that.
        elsewhere = raw_incident(incident_id="s2", name="Trouble", created="2026-12-12T16:30:00Z",
                                 resolved="2026-12-12T16:30:00Z", components=(),
                                 updates=[("2026-12-12T16:30:00Z", "resolved", TIMED, [])])
        self.world.incidents = [NOVEMBER, api_outage("q10", 10), elsewhere]
        self.go(FakeReader({"q10": FINE}))
        self.assertEqual(self.first_reason(), ("CLAIM_READY", "ADMITTED_BREACH"))

    def test_a_run_with_no_reader_keeps_the_code_only_outcome(self):
        self.world.incidents = [NOVEMBER, short_outage("s1", 10, TIMED)]
        self.go()
        self.assertEqual(self.first_reason(), ("REFUSED", "BELOW_THRESHOLD"))


class CanAddMinutesTest(unittest.TestCase):
    def setUp(self):
        self.vendor = vendor_from(GOOD)
        flagged = feeds.parse_incident("acme", short_outage("s1", 10))
        self.case = cases.build(self.vendor, sub(["API"]), [flagged], MID_JAN, EARLY, True)[0]

    def can(self, body, name="Trouble", created="2026-12-12T16:30:00Z", **more):
        incident = parsed(incident_id="s2", name=name, created=created, resolved=created, components=(),
                          updates=[(created, "resolved", body, [])], **more)
        return cases.can_add_minutes(self.vendor, self.case, incident)

    def test_it_needs_a_clock_time_the_service_and_the_right_month(self):
        self.assertTrue(self.can(TIMED))
        self.assertFalse(self.can("The API was down all day."))
        self.assertFalse(self.can("Between 14:00 and 16:00 UTC, billing pages failed."))
        self.assertFalse(self.can(TIMED, created="2026-11-12T16:30:00Z"))
        self.assertTrue(self.can(TIMED, created="2027-01-02T16:30:00Z"))    # a write-up can reach back
        self.assertFalse(self.can(TIMED, impact="maintenance"))


if __name__ == "__main__":
    unittest.main()
