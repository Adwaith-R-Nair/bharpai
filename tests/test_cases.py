import unittest

from bharpai import cases, clauses, feeds, registry, tenant
from tests.helpers import at, raw_incident
from tests.test_registry_clauses import GOOD

VENDOR = registry.parse(GOOD)[0]
SUB = tenant.Subscription("acme", "Enterprise", ("API", "Unattributed", "Billing"), None)
CLAUSE = clauses.ClauseCheck("acme", True, "OK", "abc", ("commitment", "deadline", "tier"), (), "")
NOW = at("2027-01-05T00:00:00Z")
EARLY = at("2026-01-01T00:00:00Z")


def parsed(**kwargs):
    return feeds.parse_incident("acme", raw_incident(**kwargs))


def api_incident(incident_id, start, end, status="major_outage"):
    return parsed(incident_id=incident_id, created=start, resolved=end, components=("API",), updates=[
        (start, "investigating", "x", [("API", "operational", status)]),
        (end, "resolved", "y", [("API", status, "operational")])])


class CaseTest(unittest.TestCase):
    def test_incidents_in_one_period_add_up_and_overlaps_count_once(self):
        a = api_incident("a1", "2026-12-10T10:00:00Z", "2026-12-10T11:00:00Z")
        b = api_incident("b1", "2026-12-10T10:30:00Z", "2026-12-10T11:30:00Z")
        built = cases.build(VENDOR, SUB, [a, b], NOW, EARLY, True)
        self.assertEqual([c.id for c in built], ["acme/api/2026-12"])
        assessment = cases.assess(built[0], VENDOR, CLAUSE, SUB, NOW)
        self.assertEqual(assessment.facts.strict_s, 5400)

    def test_incident_across_midnight_of_a_month_end_is_split(self):
        spanning = api_incident("s1", "2026-11-30T23:00:00Z", "2026-12-01T02:00:00Z")
        built = cases.build(VENDOR, SUB, [spanning], NOW, EARLY, True)
        totals = {c.period.label: cases.assess(c, VENDOR, CLAUSE, SUB, NOW).facts.strict_s for c in built}
        self.assertEqual(totals, {"2026-11": 3600, "2026-12": 7200})

    def test_only_what_the_buyer_uses_becomes_a_case(self):
        other = parsed(incident_id="o1", components=("Functions",))
        self.assertEqual(cases.build(VENDOR, SUB, [other], NOW, EARLY, True), [])

    def test_unmapped_component_has_unknown_coverage(self):
        billing = parsed(incident_id="b2", components=("Billing",), updates=[
            ("2026-12-10T10:00:00Z", "investigating", "x", [("Billing", "operational", "major_outage")]),
            ("2026-12-10T12:00:00Z", "resolved", "y", [("Billing", "major_outage", "operational")])])
        case = cases.build(VENDOR, SUB, [billing], NOW, EARLY, True)[0]
        self.assertIsNone(case.covered)
        self.assertEqual(cases.assess(case, VENDOR, CLAUSE, SUB, NOW).decision.reasons[0], "COVERAGE_UNKNOWN")

    def test_history_is_complete_only_if_we_hold_the_whole_period(self):
        incident = api_incident("h1", "2026-12-10T10:00:00Z", "2026-12-10T11:00:00Z")
        late_start = at("2026-12-05T00:00:00Z")
        self.assertFalse(cases.build(VENDOR, SUB, [incident], NOW, late_start, True)[0].history_complete)
        self.assertTrue(cases.build(VENDOR, SUB, [incident], NOW, EARLY, True)[0].history_complete)
        self.assertFalse(cases.build(VENDOR, SUB, [incident], NOW, EARLY, False)[0].history_complete)
        self.assertFalse(cases.build(VENDOR, SUB, [incident], NOW, None, True)[0].history_complete)

    def test_narrative_window_widens_the_upper_bound_only(self):
        incident = api_incident("n1", "2026-12-10T10:00:00Z", "2026-12-10T10:20:00Z", status="degraded_performance")
        narrative = {"n1": {"API": [(at("2026-12-10T09:00:00Z"), at("2026-12-10T10:20:00Z"))]}}
        plain = cases.assess(cases.build(VENDOR, SUB, [incident], NOW, EARLY, True)[0], VENDOR, CLAUSE, SUB, NOW)
        wide = cases.assess(cases.build(VENDOR, SUB, [incident], NOW, EARLY, True, narrative)[0],
                            VENDOR, CLAUSE, SUB, NOW)
        self.assertEqual((plain.facts.broad_s, plain.facts.upper_s), (1200, 1200))
        self.assertEqual((wide.facts.strict_s, wide.facts.broad_s, wide.facts.upper_s), (0, 1200, 4800))
        self.assertEqual(plain.decision.reasons[0], "BELOW_THRESHOLD")
        # The model's window raised a doubt. It did not, and cannot, raise a claim.
        self.assertEqual((wide.decision.outcome, wide.decision.reasons[0]),
                         ("EVIDENCE_REQUEST", "BREACH_ONLY_AT_UPPER_BOUND"))

    def test_narrative_for_an_incident_with_no_feed_components_creates_the_case(self):
        bare = parsed(incident_id="u1", components=(), created="2026-12-10T12:00:00Z",
                      resolved="2026-12-10T12:00:00Z",
                      updates=[("2026-12-10T12:00:00Z", "resolved", "From 09:00 to 11:00 UTC the API failed.", [])])
        narrative = {"u1": {"API": [(at("2026-12-10T09:00:00Z"), at("2026-12-10T11:00:00Z"))]}}
        built = cases.build(VENDOR, SUB, [bare], NOW, EARLY, True, narrative)
        self.assertEqual([c.id for c in built], ["acme/api/2026-12"])
        facts = cases.assess(built[0], VENDOR, CLAUSE, SUB, NOW).facts
        self.assertEqual((facts.strict_s, facts.broad_s, facts.upper_s), (0, 0, 7200))

    def test_deadline_counts_from_the_end_of_the_period(self):
        incident = api_incident("d1", "2026-12-10T10:00:00Z", "2026-12-10T11:00:00Z")
        assessment = cases.assess(cases.build(VENDOR, SUB, [incident], NOW, EARLY, True)[0],
                                  VENDOR, CLAUSE, SUB, NOW)
        self.assertEqual(assessment.deadline, at("2027-01-31T00:00:00Z"))


if __name__ == "__main__":
    unittest.main()
