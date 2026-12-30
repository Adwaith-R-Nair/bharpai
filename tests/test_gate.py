import itertools
import unittest
from dataclasses import replace

from bharpai import gate, sla
from tests.helpers import at

DEC = sla.period_of("month", at("2026-12-10T00:00:00Z"))
TIERS = (sla.Tier("99.1", "99.98", True, True, 10), sla.Tier("95", "99", True, True, 25),
         sla.Tier(None, "95", False, False, 50))
BASE = gate.CaseFacts(
    covered=True, clause_ok=True, commitment="99.99", period=DEC, credit_model="tiers", tiers=TIERS,
    logs_required=True, plan_required="Enterprise", plan_declared="Enterprise",
    strict_s=0, broad_s=3600, upper_s=3600, customer_s=None, customer_upper_s=None,
    history_complete=True, deadline=at("2027-01-19T00:00:00Z"), now=at("2027-01-05T00:00:00Z"))


def decide(**changes):
    return gate.decide(replace(BASE, **changes))


class OutcomeTest(unittest.TestCase):
    def check(self, decision, outcome, *reasons):
        self.assertEqual((decision.outcome, decision.reasons), (outcome, reasons))

    def test_excluded_service_is_refused_first(self):
        self.check(decide(covered=False, strict_s=3600), gate.REFUSED, "NOT_COVERED_SERVICE")

    def test_unverified_clause_is_refused_even_with_a_huge_outage(self):
        self.check(decide(clause_ok=False, strict_s=86400, broad_s=86400, upper_s=86400,
                          logs_required=False), gate.REFUSED, "CLAUSE_UNVERIFIED")

    def test_below_threshold(self):
        self.check(decide(broad_s=200, upper_s=200), gate.REFUSED, "BELOW_THRESHOLD")

    def test_incomplete_history_cannot_say_all_clear(self):
        self.check(decide(broad_s=200, upper_s=200, history_complete=False),
                   gate.REFUSED, "INCOMPLETE_HISTORY")

    def test_deadline_passed(self):
        self.check(decide(now=at("2027-01-19T00:00:01Z")), gate.REFUSED, "DEADLINE_PASSED")

    def test_wrong_plan(self):
        self.check(decide(plan_declared="Pro"), gate.REFUSED, "PLAN_NOT_COVERED")

    def test_unknown_plan_and_unknown_coverage_ask_a_person(self):
        self.check(decide(plan_declared=None), gate.EVIDENCE_REQUEST, "PLAN_UNKNOWN")
        self.check(decide(covered=None), gate.EVIDENCE_REQUEST, "COVERAGE_UNKNOWN")

    def test_logs_required_and_none_given(self):
        self.check(decide(strict_s=3600), gate.EVIDENCE_REQUEST, "CUSTOMER_LOGS_REQUIRED")

    def test_logs_confirm_a_breach(self):
        decision = decide(customer_s=1800, customer_upper_s=1800)
        self.check(decision, gate.CLAIM_READY, "CUSTOMER_EVIDENCE_CONFIRMS")
        self.assertEqual(decision.credit_pct, 10)
        self.assertEqual(decision.defensible_s, 1800)

    def test_logs_cannot_count_more_than_the_vendor_admits(self):
        decision = decide(broad_s=300, upper_s=300, customer_s=99999, customer_upper_s=99999)
        self.assertEqual(decision.defensible_s, 300)

    def test_logs_show_too_little(self):
        self.check(decide(customer_s=100, customer_upper_s=100),
                   gate.REFUSED, "CUSTOMER_EVIDENCE_BELOW_THRESHOLD")

    def test_a_log_that_was_not_looking_cannot_refuse_a_claim(self):
        # The vendor flagged 3600 s. The log saw 100 s of failure and missed 3000 s of the window.
        self.check(decide(customer_s=100, customer_upper_s=100, customer_unwatched_s=3000),
                   gate.EVIDENCE_REQUEST, "LOG_GAP")
        # A small gap that could not reach the allowance (267 s) changes nothing.
        self.check(decide(customer_s=100, customer_upper_s=100, customer_unwatched_s=100),
                   gate.REFUSED, "CUSTOMER_EVIDENCE_BELOW_THRESHOLD")

    def test_unwatched_time_never_creates_a_claim(self):
        for customer, unwatched in itertools.product((0, 100, 267, 268, 3600), (0, 1, 268, 3600, 10**6)):
            with_gap = decide(customer_s=customer, customer_upper_s=customer, customer_unwatched_s=unwatched)
            without = decide(customer_s=customer, customer_upper_s=customer)
            if with_gap.outcome == gate.CLAIM_READY:
                self.assertEqual(without.outcome, gate.CLAIM_READY)
            self.assertEqual(with_gap.defensible_s, without.defensible_s)

    def test_minutes_resting_only_on_the_narrative_go_to_a_person(self):
        self.check(decide(broad_s=3600, upper_s=7200, customer_s=100, customer_upper_s=2000),
                   gate.EVIDENCE_REQUEST, "NARRATIVE_ONLY_WINDOW")

    def test_admitted_breach_without_logs_when_the_sla_does_not_ask_for_them(self):
        decision = decide(logs_required=False, strict_s=3600)
        self.check(decision, gate.CLAIM_READY, "ADMITTED_BREACH")
        self.assertEqual(decision.credit_pct, 10)

    def test_degraded_only_is_not_an_admitted_breach(self):
        self.check(decide(logs_required=False, strict_s=0), gate.EVIDENCE_REQUEST,
                   "BREACH_ONLY_AT_UPPER_BOUND")

    def test_exclusion_risk_blocks_a_claim(self):
        self.check(decide(customer_s=1800, customer_upper_s=1800, exclusion_risk=True),
                   gate.EVIDENCE_REQUEST, "EXCLUSION_RISK")

    def test_tier_gap_and_formula_carry_no_percentage(self):
        gap = decide(customer_s=300, customer_upper_s=300)   # 99.993%: over the allowance, no row
        self.check(gap, gate.CLAIM_READY, "CUSTOMER_EVIDENCE_CONFIRMS", "TIER_GAP")
        self.assertIsNone(gap.credit_pct)
        formula = decide(credit_model="formula", commitment="100", customer_s=60, customer_upper_s=60)
        self.check(formula, gate.CLAIM_READY, "CUSTOMER_EVIDENCE_CONFIRMS", "FORMULA_CREDIT")

    def test_open_period_is_flagged(self):
        decision = decide(now=at("2026-12-30T00:00:00Z"))
        self.check(decision, gate.EVIDENCE_REQUEST, "CUSTOMER_LOGS_REQUIRED", "PERIOD_OPEN")

    def test_every_reason_code_is_documented(self):
        self.assertTrue(all(text.endswith(".") for text in gate.REASONS.values()))


class UnreadWriteUpTest(unittest.TestCase):
    """A refusal that rests on a total cannot stand while a write-up that could add minutes is unread."""

    def first(self, **changes):
        decision = decide(writeup_unread=True, **changes)
        return decision.outcome, decision.reasons[0]

    def test_refusals_that_rest_on_a_total_become_open_questions(self):
        want = (gate.EVIDENCE_REQUEST, "WRITEUP_UNREAD")
        self.assertEqual(self.first(broad_s=200, upper_s=200), want)
        self.assertEqual(self.first(broad_s=200, upper_s=200, history_complete=False), want)
        self.assertEqual(self.first(customer_s=100, customer_upper_s=100, customer_anywhere_s=2000), want)

    def test_refusals_that_hold_whatever_the_write_up_says_stay(self):
        low = {"broad_s": 200, "upper_s": 200}
        for changes, code in (
                ({"covered": False}, "NOT_COVERED_SERVICE"), ({"clause_ok": False}, "CLAUSE_UNVERIFIED"),
                ({**low, "now": at("2027-02-01T00:00:00Z")}, "DEADLINE_PASSED"),
                ({**low, "plan_declared": "Pro"}, "PLAN_NOT_COVERED"),
                # The buyer's own log shows 100 s of failures in the whole month. No window helps.
                ({"customer_s": 100, "customer_upper_s": 100, "customer_anywhere_s": 100},
                 "CUSTOMER_EVIDENCE_BELOW_THRESHOLD"),
                ({**low, "customer_s": 100, "customer_upper_s": 100, "customer_anywhere_s": 100},
                 "CUSTOMER_EVIDENCE_BELOW_THRESHOLD"),
                # The unread write-up holds no clock time, so no reading of it can add a minute.
                ({**low, "unread_could_add": False}, "BELOW_THRESHOLD")):
            self.assertEqual(self.first(**changes), (gate.REFUSED, code))


class SafetyPropertyTest(unittest.TestCase):
    """Nothing that came through the model can create a claim. Checked over a grid of cases."""

    def test_model_fields_never_create_claim_ready(self):
        seconds = (0, 200, 268, 3600, 90000)
        checked = claims = 0
        for covered, clause_ok, logs, plan, complete, late, model, strict, broad_extra, customer in \
                itertools.product((True, False, None), (True, False), (True, False),
                                  ("Enterprise", "Pro", None), (True, False), (True, False),
                                  ("tiers", "formula"), seconds, (0, 268, 3600),
                                  (None, 0, 268, 3600)):
            code_facts = replace(
                BASE, covered=covered, clause_ok=clause_ok, logs_required=logs, plan_declared=plan,
                history_complete=complete, credit_model=model, strict_s=strict,
                broad_s=strict + broad_extra, upper_s=strict + broad_extra, customer_s=customer,
                customer_upper_s=customer,
                now=at("2027-02-01T00:00:00Z") if late else at("2027-01-05T00:00:00Z"))
            baseline = gate.decide(code_facts).outcome
            claims += baseline == gate.CLAIM_READY
            for widen, extra_customer, risk, audience in itertools.product(
                    (0, 500, 900000), (0, 500, 900000), (False, True), (False, True)):
                with_model = replace(
                    code_facts, upper_s=code_facts.broad_s + widen, exclusion_risk=risk,
                    audience_risk=audience,
                    customer_upper_s=None if customer is None else customer + extra_customer)
                checked += 1
                self.assertEqual(with_model.without_model(), code_facts)
                if gate.decide(with_model).outcome == gate.CLAIM_READY:
                    self.assertEqual(baseline, gate.CLAIM_READY, with_model)
        self.assertEqual(checked, 622080)   # the figure quoted in the README
        self.assertGreater(claims, 0)   # the grid does contain real claims, so the test has teeth

    def test_without_model_strips_exactly_the_model_fields(self):
        facts = replace(BASE, upper_s=9999, customer_s=10, customer_upper_s=500, exclusion_risk=True)
        clean = facts.without_model()
        self.assertEqual((clean.upper_s, clean.customer_upper_s, clean.exclusion_risk), (3600, 10, False))

    def test_an_unread_write_up_turns_exactly_the_refusals_it_could_overturn(self):
        """For every case in the grid: with a write-up unread, the answer is REFUSED if and only if
        it would be REFUSED whatever that write-up turns out to say."""
        seconds = (0, 200, 268, 3600)
        turned = kept = 0
        for covered, clause_ok, logs, plan, complete, late, strict, broad_extra, customer, elsewhere, unwatched in \
                itertools.product((True, False, None), (True, False), (True, False), ("Enterprise", "Pro", None),
                                  (True, False), (True, False), seconds, (0, 268), (None, 0, 200, 3600),
                                  (0, 100, 5000), (0, 3000)):
            broad = strict + broad_extra
            inside = None if customer is None else min(customer, broad)
            facts = replace(
                BASE, covered=covered, clause_ok=clause_ok, logs_required=logs, plan_declared=plan,
                history_complete=complete, strict_s=strict, broad_s=broad, upper_s=broad, customer_s=inside,
                customer_upper_s=inside, customer_unwatched_s=0 if inside is None else min(unwatched, broad),
                customer_anywhere_s=None if inside is None else inside + elsewhere,
                now=at("2027-02-01T00:00:00Z") if late else at("2027-01-05T00:00:00Z"))
            unread = gate.decide(replace(facts, unread_could_add=True))
            readings = [facts] + [
                replace(facts, upper_s=broad + widen,
                        customer_upper_s=None if inside is None else inside + min(share, elsewhere))
                for widen in (100, 5000, 900000) for share in (0, 100, 5000)]
            always_refused = all(gate.decide(read).outcome == gate.REFUSED for read in readings)
            self.assertEqual(unread.outcome == gate.REFUSED, always_refused, facts)
            before = gate.decide(facts)
            if before.outcome == gate.REFUSED and unread.outcome != gate.REFUSED:
                turned += 1
                self.assertEqual((unread.outcome, unread.reasons[0]), (gate.EVIDENCE_REQUEST, "WRITEUP_UNREAD"))
                self.assertIn(before.reasons[0], ("BELOW_THRESHOLD", "INCOMPLETE_HISTORY",
                                                  "CUSTOMER_EVIDENCE_BELOW_THRESHOLD"))
            elif before.outcome == gate.REFUSED:
                kept += 1
            # And an unread write-up creates nothing.
            for changed in (unread, gate.decide(replace(facts, writeup_unread=True))):
                if changed.outcome == gate.CLAIM_READY:
                    self.assertEqual(before.outcome, gate.CLAIM_READY, facts)
        self.assertGreater(turned, 0)
        self.assertGreater(kept, 0)

    def test_missing_data_is_never_a_yes(self):
        for change in ({"clause_ok": False}, {"covered": None}, {"plan_declared": None},
                       {"customer_s": None, "customer_upper_s": None}):
            fields = {"strict_s": 3600, "customer_s": 3600, "customer_upper_s": 3600, **change}
            facts = replace(BASE, **fields)
            self.assertNotEqual(gate.decide(facts).outcome, gate.CLAIM_READY, change)


if __name__ == "__main__":
    unittest.main()
