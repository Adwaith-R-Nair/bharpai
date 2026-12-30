import unittest
from fractions import Fraction

from bharpai import sla
from tests.helpers import at

DEC = sla.period_of("month", at("2026-12-10T00:00:00Z"))
Q4 = sla.period_of("quarter", at("2026-11-10T00:00:00Z"))
TIERS = (sla.Tier("99.1", "99.98", True, True, 10), sla.Tier("95", "99", True, True, 25),
         sla.Tier(None, "95", False, False, 50))


class SlaTest(unittest.TestCase):
    def test_periods(self):
        self.assertEqual((DEC.label, DEC.seconds), ("2026-12", 31 * 86400))
        self.assertEqual((Q4.label, Q4.start, Q4.end),
                         ("2026-Q4", at("2026-10-01T00:00:00Z"), at("2027-01-01T00:00:00Z")))
        self.assertEqual(sla.period_from_label("month", "2026-12"), DEC)
        self.assertEqual(sla.period_from_label("quarter", "2026-Q4"), Q4)
        labels = [p.label for p in sla.periods_touching("month", at("2026-11-30T23:00:00Z"),
                                                        at("2027-01-01T01:00:00Z"))]
        self.assertEqual(labels, ["2026-11", "2026-12", "2027-01"])

    def test_last_instant_of_a_month_belongs_to_that_month(self):
        self.assertEqual(sla.period_of("month", at("2026-12-31T23:59:59Z")).label, "2026-12")
        self.assertEqual(sla.period_of("month", at("2027-01-01T00:00:00Z")).label, "2027-01")

    def test_allowance_is_exact(self):
        # 31 days at 99.99% leaves 4.464 minutes.
        self.assertEqual(sla.allowance_seconds(DEC, "99.99"), Fraction(31 * 86400, 10000))
        self.assertEqual(sla.fmt_minutes(sla.allowance_seconds(DEC, "99.99")), "4.4")
        self.assertEqual(sla.allowance_seconds(DEC, "100"), 0)

    def test_breach_is_strict_inequality_at_the_boundary(self):
        allowance = 267  # 267.84 seconds allowed
        self.assertFalse(sla.breaches(DEC, "99.99", allowance))
        self.assertTrue(sla.breaches(DEC, "99.99", allowance + 1))
        self.assertFalse(sla.breaches(DEC, "100", 0))
        self.assertTrue(sla.breaches(DEC, "100", 1))

    def test_tiers_and_the_gaps_between_them(self):
        def tier(text):
            found = sla.tier_for(TIERS, sla.pct(text))
            return found.credit_pct if found else None
        self.assertEqual([tier(x) for x in ("99.98", "99.5", "99.1", "99", "95", "94.99", "0")],
                         [10, 10, 10, 25, 25, 50, 50])
        self.assertIsNone(tier("99.985"))   # the published table has no row here
        self.assertIsNone(tier("99.05"))

    def test_overlapping_tiers_are_an_error(self):
        with self.assertRaises(sla.SlaError):
            sla.tier_for((sla.Tier("90", "99", True, True, 10), sla.Tier("95", "99.5", True, True, 25)),
                         sla.pct("96"))

    def test_percentages_round_down_never_up(self):
        self.assertEqual(sla.fmt_pct(Fraction(9999999, 100000)), "99.9999")
        self.assertEqual(sla.fmt_pct(sla.uptime_pct(DEC, 268)), "99.9899")
        self.assertEqual(sla.fmt_pct(Fraction(100)), "100.0000")

    def test_bad_numbers_are_refused(self):
        for bad in ("abc", "101", "-1"):
            with self.assertRaises(sla.SlaError):
                sla.pct(bad)
        with self.assertRaises(sla.SlaError):
            sla.uptime_pct(DEC, -5)

    def test_deadlines(self):
        self.assertEqual(sla.deadline("days_after_period_end", 30, Q4, None, None),
                         at("2027-01-31T00:00:00Z"))
        self.assertEqual(sla.deadline("days_after_eligibility", 30, DEC, at("2026-12-20T20:23:39Z"), None),
                         at("2027-01-19T20:23:39Z"))
        self.assertIsNone(sla.deadline("days_after_eligibility", 30, DEC, None, None))
        # Billing month rule, earliest reading: one month after the incident began.
        self.assertEqual(sla.deadline("billing_month_after_incident", 0, DEC, None, at("2026-12-20T09:30:00Z")),
                         at("2027-01-20T09:30:00Z"))
        self.assertEqual(sla.add_month(at("2027-01-31T12:00:00Z")), at("2027-02-28T12:00:00Z"))
        self.assertEqual(sla.add_month(at("2026-12-31T23:59:59Z")), at("2027-01-31T23:59:59Z"))
        self.assertIsNone(sla.deadline("billing_month_after_incident", 0, DEC, None, None))
        with self.assertRaises(sla.SlaError):
            sla.deadline("whenever", 1, DEC, None, None)


if __name__ == "__main__":
    unittest.main()
