"""Holes found by outside reviewers on 30 December 2026, each kept as a test.

Two other model families were given the repository and asked to break it. Every
test here is one concrete input they found, or the general rule behind it.
See docs/ATTACKS.md for the list and for the findings that turned out not to be bugs.
"""

import os
import random
import unittest
import urllib.request
from dataclasses import replace
from datetime import timedelta

from bharpai import bounds, cases, clauses, clerk, evidence, feeds, gate, ledger, llm, netpolicy, reader
from bharpai import registry, sla, tenant
from tests.helpers import at, new_ledger, raw_incident
from tests.test_gate import BASE
from tests.test_registry_clauses import GOOD

WITH_LOGS = GOOD.replace("customer_logs_required = false", "customer_logs_required = true")
PER_INCIDENT = (WITH_LOGS
                .replace('deadline_rule = "days_after_period_end"', 'deadline_rule = "billing_month_after_incident"')
                .replace("deadline_days = 30", "deadline_days = 0")
                .replace('text = "within 30 days"\n  must_contain = ["30"]',
                         'text = "by the end of the billing month following"\n  must_contain = ["billing month"]'))
TWO_SCOPES = WITH_LOGS + '''
  [[vendor.scope]]
  name = "Content serving"
  covered = true
  components = ["CDN"]
'''
CLAUSE = clauses.ClauseCheck("acme", True, "OK", "abc", ("commitment", "deadline", "tier"), (), "")
EARLY = at("2026-01-01T00:00:00Z")
MID_JAN = at("2027-01-05T00:00:00Z")


def vendor_from(text):
    return registry.parse(text)[0]


def parsed(**kwargs):
    return feeds.parse_incident("acme", raw_incident(**kwargs))


def outage(incident_id, component, start, end, status="major_outage"):
    return parsed(incident_id=incident_id, created=start, resolved=end, components=(component,), updates=[
        (start, "investigating", "x", [(component, "operational", status)]),
        (end, "resolved", "y", [(component, status, "operational")])])


def bare(incident_id, start, end):
    """An incident with no component data at all, like every incident on Supabase's feed."""
    return parsed(incident_id=incident_id, created=start, resolved=end, components=(),
                  updates=[(start, "investigating", "Something is wrong.", []), (end, "resolved", "Fixed.", [])])


def log(start, minutes, result="fail"):
    first = at(start)
    lines = [f"{feeds.iso(first + timedelta(minutes=m))},https://t.example/health,{result}" for m in range(minutes)]
    lines.append(f"{feeds.iso(first + timedelta(minutes=minutes))},https://t.example/health,ok")
    return evidence.parse_log("\n".join(lines))


def sub(uses, evidence_for=()):
    return tenant.Subscription("acme", "Enterprise", tuple(uses), None, tuple(evidence_for))


def decide_all(vendor, subscription, incidents, now, probes=None, narrative=None):
    built = cases.build(vendor, subscription, incidents, now, EARLY, True, narrative)
    return {case.id: cases.assess(case, vendor, CLAUSE, subscription, now, probes) for case in built}


class ModelCannotCreateAClaimTest(unittest.TestCase):
    """The headline promise, tested where the reviewers broke it: above the gate."""

    def test_a_window_read_by_the_model_cannot_move_a_deadline(self):
        vendor = vendor_from(PER_INCIDENT)
        incident = outage("d1", "API", "2026-12-10T10:00:00Z", "2026-12-10T11:00:00Z")
        probes = log("2026-12-10T10:00:00Z", 10)
        late = at("2027-02-02T00:00:00Z")
        subscription = sub(["API"], ["API"])
        before = decide_all(vendor, subscription, [incident], late, probes)["acme/api/2026-12"]
        self.assertEqual(before.decision.reasons[0], "DEADLINE_PASSED")
        # A later incident with no components, whose write-up the model read as an API window
        # running across the end of the month. It used to push the December deadline out.
        other = bare("d2", "2026-12-31T23:40:00Z", "2027-01-01T00:10:00Z")
        narrative = {"d2": {"API": [(at("2026-12-31T23:50:00Z"), at("2027-01-01T00:00:00Z"))]}}
        after = decide_all(vendor, subscription, [incident, other], late, probes, narrative)["acme/api/2026-12"]
        self.assertEqual((after.decision.outcome, after.decision.reasons[0]), ("REFUSED", "DEADLINE_PASSED"))
        self.assertEqual(after.deadline, before.deadline)

    def test_a_window_read_by_the_model_cannot_change_coverage(self):
        vendor = vendor_from(TWO_SCOPES)
        # The feed uses a component literally named like a scope, which the registry does not map.
        odd = outage("c1", "Content serving", "2026-12-10T10:00:00Z", "2026-12-10T11:00:00Z")
        probes = log("2026-12-10T10:00:00Z", 10)
        subscription = sub(["Content serving"], ["Content serving"])
        before = decide_all(vendor, subscription, [odd], MID_JAN, probes)
        self.assertEqual([a.decision.reasons[0] for a in before.values()], ["COVERAGE_UNKNOWN"])
        earlier = bare("c0", "2026-12-02T10:00:00Z", "2026-12-02T10:30:00Z")
        narrative = {"c0": {"CDN": [(at("2026-12-02T10:00:00Z"), at("2026-12-02T10:01:00Z"))]}}
        after = decide_all(vendor, subscription, [earlier, odd], MID_JAN, probes, narrative)
        self.assertEqual(after["acme/content-serving-unmapped/2026-12"].decision.reasons[0], "COVERAGE_UNKNOWN")
        self.assertNotIn(gate.CLAIM_READY, [a.decision.outcome for a in after.values()])

    def test_no_reading_can_create_a_claim_or_touch_what_code_decided(self):
        """Random model readings against fixed incidents, three deadline rules, with and without logs."""
        rng = random.Random(20261230)
        incidents = [
            outage("i1", "API", "2026-12-10T10:00:00Z", "2026-12-10T11:00:00Z"),
            outage("i2", "CDN", "2026-12-12T10:00:00Z", "2026-12-12T10:20:00Z", "degraded_performance"),
            outage("i3", "Content serving", "2026-12-14T10:00:00Z", "2026-12-14T12:00:00Z"),
            outage("i4", "Billing", "2026-12-16T10:00:00Z", "2026-12-16T12:00:00Z"),
            outage("i5", "API", "2026-11-30T23:00:00Z", "2026-12-01T01:00:00Z"),
            bare("i6", "2026-12-20T10:00:00Z", "2026-12-20T13:00:00Z"),
            bare("i7", "2026-12-31T23:00:00Z", "2027-01-01T02:00:00Z"),
        ]
        names = ["API", "CDN", "Content serving", "Billing", "Unattributed", "Edge - Mumbai"]
        uses = ["API", "Content serving", "Billing", "Unattributed"]
        variants = [TWO_SCOPES,
                    TWO_SCOPES.replace('deadline_rule = "days_after_period_end"', 'deadline_rule = "days_after_eligibility"'),
                    PER_INCIDENT + TWO_SCOPES[len(WITH_LOGS):],
                    TWO_SCOPES.replace("customer_logs_required = true", "customer_logs_required = false")]
        probes = log("2026-12-10T10:00:00Z", 60)
        checked = claims = 0
        for text in variants:
            vendor = vendor_from(text)
            for now in (at("2026-12-30T00:00:00Z"), MID_JAN, at("2027-01-18T00:00:00Z"), at("2027-02-02T00:00:00Z")):
                for with_logs in (True, False):
                    subscription = sub(uses, uses if with_logs else ())
                    given = probes if with_logs else None
                    plain = decide_all(vendor, subscription, incidents, now, given)
                    claims += sum(a.decision.outcome == gate.CLAIM_READY for a in plain.values())
                    for _ in range(40):
                        narrative: cases.Narrative = {}
                        for incident in rng.sample(incidents, rng.randint(1, len(incidents))):
                            start = at("2026-11-28T00:00:00Z") + timedelta(minutes=rng.randint(0, 40 * 24 * 60))
                            narrative.setdefault(incident.id, {})[rng.choice(names)] = [
                                (start, start + timedelta(minutes=rng.randint(1, 3 * 24 * 60)))]
                        read = decide_all(vendor, subscription, incidents, now, given, narrative)
                        for case_id, after in read.items():
                            checked += 1
                            before = plain.get(case_id)
                            if after.decision.outcome == gate.CLAIM_READY:
                                self.assertIsNotNone(before, case_id)
                                self.assertEqual(before.decision.outcome, gate.CLAIM_READY, case_id)
                            if before is not None:
                                self.assertEqual(
                                    (after.deadline, after.case.covered, after.facts.strict_s, after.facts.broad_s,
                                     after.facts.customer_s, after.decision.defensible_s, after.eligible_at),
                                    (before.deadline, before.case.covered, before.facts.strict_s, before.facts.broad_s,
                                     before.facts.customer_s, before.decision.defensible_s, before.eligible_at), case_id)
                            else:
                                # A case that exists only because of a reading rests on no flag at all.
                                self.assertEqual((after.facts.broad_s, after.decision.defensible_s), (0, 0), case_id)
        self.assertGreater(checked, 9000)      # 9,175 on the day it was written
        self.assertGreater(claims, 0)   # the fixtures do hold real claims, so the test has teeth


class DoubtTest(unittest.TestCase):
    def test_free_plan_only_audience_sends_a_claim_to_a_person(self):
        decision = gate.decide(replace(BASE, customer_s=1800, customer_upper_s=1800, audience_risk=True))
        self.assertEqual((decision.outcome, decision.reasons[0]), (gate.EVIDENCE_REQUEST, "AUDIENCE_RISK"))
        clean = replace(BASE, customer_s=1800, customer_upper_s=1800, audience_risk=True).without_model()
        self.assertEqual(gate.decide(clean).outcome, gate.CLAIM_READY)

    def test_the_reader_flags_a_free_plan_audience_only_with_a_real_quote(self):
        vendor = vendor_from(GOOD)
        incident = parsed(components=("API",), updates=[
            ("2026-12-10T12:00:00Z", "resolved", "Deployments on the Hobby plan failed to build.", [])])
        real = reader.check(vendor, incident, {"windows": [], "cause": "unstated", "cause_quote": "",
                                               "audience": "free_plan_only",
                                               "audience_quote": "Deployments on the Hobby plan"})
        self.assertTrue(real.audience_risk)
        fake = reader.check(vendor, incident, {"windows": [], "cause": "unstated", "cause_quote": "",
                                               "audience": "free_plan_only", "audience_quote": "free users only"})
        self.assertFalse(fake.audience_risk)

    def test_an_unread_write_up_holds_a_claim_back(self):
        decision = gate.decide(replace(BASE, customer_s=1800, customer_upper_s=1800, writeup_unread=True))
        self.assertEqual((decision.outcome, decision.reasons[0]), (gate.EVIDENCE_REQUEST, "WRITEUP_UNREAD"))

    def test_now_equal_to_the_deadline_is_too_late(self):
        decision = gate.decide(replace(BASE, customer_s=1800, customer_upper_s=1800, now=BASE.deadline))
        self.assertEqual(decision.reasons[0], "DEADLINE_PASSED")

    def test_a_notice_clause_is_carried_onto_the_claim(self):
        decision = gate.decide(replace(BASE, customer_s=1800, customer_upper_s=1800, notice_required=True))
        self.assertEqual((decision.outcome, decision.reasons), (gate.CLAIM_READY, ("CUSTOMER_EVIDENCE_CONFIRMS", "NOTICE_REQUIRED")))


class EvidenceScopeTest(unittest.TestCase):
    def test_a_log_speaks_only_for_the_scopes_the_buyer_named(self):
        vendor = vendor_from(TWO_SCOPES)
        incidents = [outage("e1", "API", "2026-12-10T10:00:00Z", "2026-12-10T11:00:00Z"),
                     outage("e2", "CDN", "2026-12-10T10:00:00Z", "2026-12-10T11:00:00Z")]
        probes = log("2026-12-10T10:00:00Z", 60)     # the whole flagged hour, every check failed
        out = decide_all(vendor, sub(["API", "Content serving"], ["API"]), incidents, MID_JAN, probes)
        self.assertEqual(out["acme/api/2026-12"].decision.outcome, gate.CLAIM_READY)
        other = out["acme/content-serving/2026-12"]
        self.assertIsNone(other.facts.customer_s)
        self.assertEqual(other.decision.reasons[0], "CUSTOMER_LOGS_REQUIRED")

    def test_a_tenant_file_must_say_what_its_log_measures(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t.toml"
            path.write_text('name = "T"\n[[subscription]]\nvendor = "acme"\nuses = ["API"]\nevidence = "p.csv"\n')
            with self.assertRaisesRegex(tenant.TenantError, "what it measures"):
                tenant.load(path)
            path.write_text('name = "T"\n[[subscription]]\nvendor = "acme"\nuses = ["API"]\n'
                            'evidence = "p.csv"\nevidence_for = ["Billing"]\n')
            with self.assertRaisesRegex(tenant.TenantError, "also in uses"):
                tenant.load(path)


class PerIncidentDeadlineTest(unittest.TestCase):
    def test_an_incident_past_its_own_deadline_drops_out_of_the_claim(self):
        vendor = vendor_from(PER_INCIDENT)
        old = outage("p1", "API", "2026-12-01T10:00:00Z", "2026-12-01T11:00:00Z")
        new = outage("p2", "API", "2026-12-20T10:00:00Z", "2026-12-20T11:00:00Z")
        # Both flagged hours are watched from end to end. Sixty failed checks in a row are
        # 59 minutes between failures, and fifty are 49.
        probes = evidence.parse_log(
            "\n".join(f"2026-12-01T10:{m:02d}:00Z,x,fail" for m in range(60)) + "\n2026-12-01T11:00:00Z,x,ok\n"
            + "\n".join(f"2026-12-20T10:{m:02d}:00Z,x,fail" for m in range(50)) + "\n"
            + "\n".join(f"2026-12-20T10:{m:02d}:00Z,x,ok" for m in range(50, 60)) + "\n2026-12-20T11:00:00Z,x,ok\n")
        subscription = sub(["API"], ["API"])
        both = decide_all(vendor, subscription, [old, new], at("2026-12-30T00:00:00Z"), probes)["acme/api/2026-12"]
        self.assertEqual((both.decision.outcome, both.facts.customer_s), (gate.CLAIM_READY, 6480))
        self.assertEqual(both.deadline, at("2027-01-01T10:00:00Z"))      # the first one to run out
        # On 10 January the first incident's month is up. Only the second can still be claimed.
        later = decide_all(vendor, subscription, [old, new], at("2027-01-10T00:00:00Z"), probes)["acme/api/2026-12"]
        self.assertEqual((later.decision.outcome, later.facts.customer_s), (gate.CLAIM_READY, 2940))
        self.assertEqual(later.deadline, at("2027-01-20T10:00:00Z"))
        draft = clerk.claim_draft(later, vendor, "T", False)
        self.assertIn("2026-12-20T10:00:00Z", draft)
        self.assertNotIn("2026-12-01", draft)
        gone = decide_all(vendor, subscription, [old, new], at("2027-01-20T10:00:00Z"), probes)["acme/api/2026-12"]
        self.assertEqual(gone.decision.reasons[0], "DEADLINE_PASSED")


class WindowTest(unittest.TestCase):
    def test_no_window_runs_past_resolution(self):
        late_flag = parsed(created="2026-12-10T10:00:00Z", resolved="2026-12-10T10:01:00Z", components=("API",),
                           updates=[("2026-12-10T10:00:00Z", "investigating", "x", [("API", "operational", "major_outage")]),
                                    ("2026-12-10T11:00:00Z", "postmortem", "y", [("API", "major_outage", "operational")])])
        windows = bounds.windows_for(late_flag, "API", MID_JAN)
        self.assertEqual(bounds.total_seconds(list(windows.strict)), 60)

    def test_no_window_runs_into_the_future(self):
        ahead = outage("f1", "API", "2027-03-01T10:00:00Z", "2027-03-01T12:00:00Z")
        self.assertEqual(bounds.windows_for(ahead, "API", MID_JAN).broad, ())
        still_open = parsed(created="2026-12-10T10:00:00Z", resolved=None, components=("API",), updates=[
            ("2026-12-10T10:00:00Z", "investigating", "x", [("API", "operational", "major_outage")])])
        seen_until = at("2026-12-10T10:30:00Z")
        self.assertEqual(bounds.total_seconds(list(bounds.windows_for(still_open, "API", seen_until).strict)), 1800)

    def test_fractions_of_a_second_give_the_same_total_live_and_from_a_snapshot(self):
        raw = raw_incident(created="2026-12-10T10:00:00.900Z", resolved="2026-12-10T10:04:28.000Z",
                           components=("API",), updates=[
                               ("2026-12-10T10:00:00.900Z", "investigating", "x", [("API", "operational", "major_outage")]),
                               ("2026-12-10T10:04:28.000Z", "resolved", "y", [("API", "major_outage", "operational")])])
        live = feeds.parse_incident("acme", raw)
        reloaded = feeds.incident_from_record(live.to_record())
        totals = [bounds.total_seconds(list(bounds.windows_for(i, "API", MID_JAN).strict)) for i in (live, reloaded)]
        self.assertEqual(totals[0], totals[1])
        self.assertEqual(live.content_hash, reloaded.content_hash)


class ClerkTest(unittest.TestCase):
    def assessment(self, text, minutes):
        vendor = vendor_from(text)
        incident = outage("k1", "API", "2026-12-10T10:00:00Z", "2026-12-10T12:00:00Z")
        subscription = sub(["API"], ["API"])
        return vendor, decide_all(vendor, subscription, [incident], MID_JAN,
                                  log("2026-12-10T10:00:00Z", minutes))["acme/api/2026-12"]

    def test_an_unnamed_product_is_asked_about_in_plain_words(self):
        vendor = vendor_from(WITH_LOGS)
        case = decide_all(vendor, sub(["Unattributed"]), [bare("k2", "2026-12-10T10:00:00Z", "2026-12-10T12:00:00Z")],
                          MID_JAN)["acme/unattributed/2026-12"]
        self.assertIn("COVERAGE_UNKNOWN", case.decision.reasons)
        asks = " ".join(clerk.evidence_request(case, vendor))
        self.assertIn("which product these incidents hit", asks)
        self.assertNotIn("Unattributed", asks)

    def test_a_gap_in_the_credit_table_is_not_called_a_formula(self):
        gap = WITH_LOGS.replace('  hi = "99.9"\n  hi_inclusive = false', '  hi = "99.0"\n  hi_inclusive = false') \
                       .replace('text = "below 99.9%: 10% credit"', 'text = "below 99.0%: 10% credit"')
        vendor, assessment = self.assessment(gap, 60)       # 60 minutes down: about 99.87%, between the rows
        self.assertEqual(assessment.decision.reasons, ("CUSTOMER_EVIDENCE_CONFIRMS", "TIER_GAP"))
        draft = clerk.claim_draft(assessment, vendor, "T", False)
        self.assertIn("no row for that exact level", draft)
        self.assertNotIn("formula", draft)
        self.assertNotIn("formula", clerk.headline(assessment, vendor))

    def test_the_checklist_says_whether_the_write_ups_were_read(self):
        vendor, assessment = self.assessment(WITH_LOGS, 60)
        off = " ".join(clerk.before_filing(assessment, vendor, model_on=False))
        on = " ".join(clerk.before_filing(assessment, vendor, model_on=True))
        self.assertIn("did not read", off)
        self.assertIn("found no stated outside cause", on)

    def test_the_draft_lists_only_incidents_the_log_confirms(self):
        vendor = vendor_from(WITH_LOGS)
        hit = outage("h1", "API", "2026-12-10T10:00:00Z", "2026-12-10T12:00:00Z")
        missed = parsed(incident_id="h2", name="Other trouble", created="2026-12-15T10:00:00Z",
                        resolved="2026-12-15T12:00:00Z", components=("API",), updates=[
                            ("2026-12-15T10:00:00Z", "investigating", "x", [("API", "operational", "major_outage")]),
                            ("2026-12-15T12:00:00Z", "resolved", "y", [("API", "major_outage", "operational")])])
        assessment = decide_all(vendor, sub(["API"], ["API"]), [hit, missed], MID_JAN,
                                log("2026-12-10T10:00:00Z", 60))["acme/api/2026-12"]
        draft = clerk.claim_draft(assessment, vendor, "T", False)
        self.assertIn("Elevated errors", draft)
        self.assertNotIn("Other trouble", draft)


class LedgerTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "ledger.jsonl"

    def tearDown(self):
        self.dir.cleanup()

    def test_a_receipt_from_an_unknown_key_blocks_appending(self):
        stranger, _ = new_ledger(self.path)
        stranger.append("NOTE", "2026-12-30T00:00:00Z", "r1", {"n": 1})
        mine = ledger.load_private_key(ledger.generate_seed_b64())
        with self.assertRaisesRegex(ledger.LedgerError, "unknown key"):
            ledger.Ledger(self.path, mine)
        # Told to trust the older key, the same ledger can be extended.
        ledger.Ledger(self.path, mine, {stranger.key_id: stranger.public_b64}).append(
            "NOTE", "2026-12-30T00:00:00Z", "r1", {"n": 2})

    def test_an_empty_ledger_is_not_a_pass(self):
        self.path.write_text("")
        with self.assertRaisesRegex(ledger.LedgerError, "no receipts"):
            ledger.verify_file(self.path, {"k": "v"})

    def test_a_ledger_cut_short_is_caught_when_its_head_is_recorded_elsewhere(self):
        book, trusted = new_ledger(self.path)
        for n in range(3):
            book.append("NOTE", "2026-12-30T00:00:00Z", "r1", {"n": n})
        whole = ledger.verify_file(self.path, trusted)
        lines = self.path.read_text().splitlines()
        self.path.write_text("\n".join(lines[:2]) + "\n")
        ledger.verify_file(self.path, trusted)      # on its own, a shorter chain still links up
        with self.assertRaisesRegex(ledger.LedgerError, "recorded elsewhere"):
            ledger.verify_file(self.path, trusted, expect_head=whole.head, expect_count=whole.count)
        with self.assertRaisesRegex(ledger.LedgerError, "middle of a run"):
            ledger.verify_file(self.path, trusted, whole_runs=True)


class NetworkTest(unittest.TestCase):
    def test_no_proxy_is_taken_from_the_environment(self):
        for opener in (netpolicy._OPENER, llm._OPENER):
            proxies = [h for h in opener.handlers if isinstance(h, urllib.request.ProxyHandler)]
            self.assertTrue(all(not handler.proxies for handler in proxies))
            self.assertFalse(any(hasattr(handler, "https_open") and isinstance(handler, urllib.request.ProxyHandler)
                                 for handler in opener.handlers))

    def test_the_model_key_is_never_sent_to_another_host_or_along_a_redirect(self):
        with self.assertRaises(llm.LlmError):
            llm._post("https://elsewhere.example/v1beta/models/x:generateContent", b"{}", "key", 1.0)
        redirects = [h for h in llm._OPENER.handlers if isinstance(h, urllib.request.HTTPRedirectHandler)]
        self.assertTrue(redirects and all(h.redirect_request(None, None, 302, "", {}, "https://x.example/") is None
                                          for h in redirects))


class ReaderAnchorTest(unittest.TestCase):
    BODY = "Between 15:10 and 15:40 UTC on December 10, API requests failed. Recovery began at 4:05 AM UTC."

    def reading(self, body=None, title="Elevated errors", created="2026-12-10T16:00:00Z", **window):
        vendor = vendor_from(GOOD)
        incident = parsed(name=title, components=("API",), created=created, resolved=created,
                          updates=[(created, "resolved", body or self.BODY, [])])
        base = {"service": "API", "start_utc": "2026-12-10T15:10:00Z", "end_utc": "2026-12-10T15:40:00Z",
                "severity": "unavailable", "start_quote": "Between 15:10 and 15:40 UTC",
                "end_quote": "Between 15:10 and 15:40 UTC"}
        return reader.check(vendor, incident, {"windows": [{**base, **window}], "cause": "unstated",
                                               "cause_quote": "", "audience": "all", "audience_quote": ""})

    def test_the_plain_case_still_passes(self):
        self.assertEqual(len(self.reading().accepted), 1)

    def test_a_time_cut_out_of_a_longer_time_is_not_a_quote(self):
        cut = self.reading(start_utc="2026-12-10T05:10:00Z", start_quote="5:10 and 15:40 UTC")
        self.assertEqual([v["code"] for v in cut.vetoes], ["QUOTE_NOT_IN_SOURCE"])

    def test_a_quote_that_opens_on_punctuation_is_still_a_quote(self):
        # Found on the held-out set: the first whole-word rule threw this correct window out.
        ranged = self.reading(body="Between 07:16-07:43 UTC customers may have seen errors.",
                              created="2026-12-10T08:00:00Z", start_utc="2026-12-10T07:16:00Z",
                              end_utc="2026-12-10T07:43:00Z", start_quote="Between 07:16", end_quote="-07:43 UTC")
        self.assertEqual((len(ranged.accepted), ranged.vetoes), (1, []))

    def test_a_twelve_hour_time_needs_am_or_pm_and_must_match_it(self):
        wrong_half = self.reading(start_utc="2026-12-10T04:05:00Z", end_utc="2026-12-10T16:05:00Z",
                                  start_quote="Recovery began at 4:05 AM UTC", end_quote="Recovery began at 4:05 AM UTC")
        self.assertEqual([v["code"] for v in wrong_half.vetoes], ["TIME_NOT_IN_QUOTE"])
        pm = self.reading(body="Errors from 1:10 PM to 1:40 PM UTC.", start_utc="2026-12-10T13:10:00Z",
                          end_utc="2026-12-10T13:40:00Z", start_quote="Errors from 1:10 PM to 1:40 PM UTC",
                          end_quote="Errors from 1:10 PM to 1:40 PM UTC")
        self.assertEqual(len(pm.accepted), 1)
        bare_twelve = self.reading(body="Errors from 1:10 to 1:40 UTC.", start_utc="2026-12-10T13:10:00Z",
                                   end_utc="2026-12-10T13:40:00Z", start_quote="Errors from 1:10 to 1:40 UTC",
                                   end_quote="Errors from 1:10 to 1:40 UTC")
        self.assertEqual([v["code"] for v in bare_twelve.vetoes], ["TIME_NOT_IN_QUOTE"])

    def test_a_quote_cannot_be_stitched_from_the_title_and_an_update(self):
        stitched = self.reading(body="15:10 to 15:40 UTC resolved", title="API Outage",
                                start_quote="Outage 15:10 to 15:40", end_quote="Outage 15:10 to 15:40")
        self.assertEqual([v["code"] for v in stitched.vetoes], ["QUOTE_NOT_IN_SOURCE"])

    def test_seconds_mean_the_time_did_not_come_from_the_vendors_words(self):
        seconds = self.reading(end_utc="2026-12-10T15:40:28Z")
        self.assertEqual([v["code"] for v in seconds.vetoes], ["TIME_NOT_IN_QUOTE"])


class RegistryNumbersTest(unittest.TestCase):
    def test_deadline_days_must_be_in_the_deadline_quote(self):
        with self.assertRaisesRegex(registry.RegistryError, "deadline of 999 days is not in its quote"):
            registry.parse(GOOD.replace("deadline_days = 30", "deadline_days = 999"))

    def test_tier_bounds_must_be_in_the_tier_quote(self):
        with self.assertRaisesRegex(registry.RegistryError, "tier bound 99.3 is not in its quote"):
            registry.parse(GOOD.replace('  hi = "99.9"\n  hi_inclusive', '  hi = "99.3"\n  hi_inclusive'))

    def test_the_billing_month_rule_needs_its_own_wording(self):
        with self.assertRaisesRegex(registry.RegistryError, "billing month"):
            registry.parse(GOOD.replace('deadline_rule = "days_after_period_end"',
                                        'deadline_rule = "billing_month_after_incident"'))


if __name__ == "__main__":
    unittest.main()
