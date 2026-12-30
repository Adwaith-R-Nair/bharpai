"""Holes found by the second outside review, on 30 December 2026, each kept as a test.

The fixes for the first review were given back to the same two outside models and they were
asked to break them. See docs/ATTACKS.md, round 3, for the list, for the findings that were
checked and are not bugs, and for one fix that was tried and taken out again.
"""

import argparse
import hashlib
import json
import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from bharpai import bounds, cases, cli, clerk, evidence, feeds, gate, ledger, llm, reader, registry, run, sla
from tests.helpers import at, new_ledger, raw_incident, rewrite_ledger
from tests.test_registry_clauses import GOOD
from tests.test_review import CLAUSE, EARLY, MID_JAN, PER_INCIDENT, TWO_SCOPES, WITH_LOGS
from tests.test_review import bare, decide_all, log, outage, parsed, sub, vendor_from
from tests.test_run import NOW, SLA_PAGE, World


class NameFromTheModelTest(unittest.TestCase):
    """A name that only a model reading supplied must never earn a flagged minute."""

    def setUp(self):
        # The feed lists no components but its updates do move one: R2-style, here "API".
        self.odd = parsed(incident_id="n2", created="2026-12-10T10:00:00Z", resolved="2026-12-10T10:10:00Z",
                          components=(), updates=[
                              ("2026-12-10T10:00:00Z", "investigating", "x", [("API", "operational", "major_outage")]),
                              ("2026-12-10T10:10:00Z", "resolved", "y", [("API", "major_outage", "operational")])])
        self.reading = {"n2": {bounds.UNATTRIBUTED: [(at("2026-12-10T10:00:00Z"), at("2026-12-10T10:01:00Z"))]}}

    def test_a_reading_filed_under_unattributed_adds_no_flagged_minute(self):
        vendor = vendor_from(WITH_LOGS)
        subscription = sub(["API", bounds.UNATTRIBUTED], ["API", bounds.UNATTRIBUTED])
        read = decide_all(vendor, subscription, [self.odd], MID_JAN, log("2026-12-10T10:00:00Z", 10), self.reading)
        loose = read["acme/unattributed/2026-12"]
        self.assertEqual((loose.facts.broad_s, loose.facts.customer_s, loose.decision.defensible_s), (0, 0, 0))
        self.assertNotEqual(loose.decision.outcome, gate.CLAIM_READY)

    def test_it_cannot_bring_a_passed_deadline_back(self):
        vendor = vendor_from(PER_INCIDENT)
        subscription = sub([bounds.UNATTRIBUTED], [bounds.UNATTRIBUTED])
        old = bare("n1", "2026-12-01T10:00:00Z", "2026-12-01T11:00:00Z")
        before = decide_all(vendor, subscription, [old, self.odd], MID_JAN)["acme/unattributed/2026-12"]
        self.assertEqual(before.decision.reasons[0], "DEADLINE_PASSED")
        after = decide_all(vendor, subscription, [old, self.odd], MID_JAN, None, self.reading)["acme/unattributed/2026-12"]
        self.assertEqual((after.decision.reasons[0], after.deadline, after.facts.broad_s),
                         ("DEADLINE_PASSED", before.deadline, before.facts.broad_s))

    def test_the_unattributed_span_is_only_for_an_incident_with_no_component_data(self):
        self.assertEqual(bounds.windows_for(self.odd, bounds.UNATTRIBUTED, MID_JAN).broad, ())


class CaseIdTest(unittest.TestCase):
    def test_two_cases_never_share_an_id(self):
        vendor = vendor_from(TWO_SCOPES)
        mapped = outage("s1", "CDN", "2026-12-10T10:00:00Z", "2026-12-10T11:00:00Z")
        # Unmapped names that come out the same as the scope "Content serving", and as each other.
        twins = [outage("s2", "Content-serving", "2026-12-11T10:00:00Z", "2026-12-11T11:00:00Z"),
                 outage("s3", "content serving", "2026-12-12T10:00:00Z", "2026-12-12T11:00:00Z")]
        uses = ["Content serving", "Content-serving", "content serving"]
        built = cases.build(vendor, sub(uses), [mapped] + twins, MID_JAN, EARLY, True)
        ids = [case.id for case in built]
        self.assertEqual(len(ids), 3)
        self.assertEqual(len(set(ids)), 3, ids)
        covered = {case.id: case.covered for case in built}
        self.assertIs(covered["acme/content-serving/2026-12"], True)       # the registry's own scope keeps the plain id
        self.assertEqual(sorted(value is None for value in covered.values()), [False, True, True])


class DeadlineStartTest(unittest.TestCase):
    def test_an_incident_over_midnight_at_month_end_has_one_deadline(self):
        vendor = vendor_from(PER_INCIDENT)
        incident = outage("m1", "API", "2026-12-31T23:00:00Z", "2027-01-01T00:05:00Z")
        built = cases.build(vendor, sub(["API"]), [incident], at("2027-01-05T00:00:00Z"), EARLY, True)
        own = {case.period.label: case.contributions[0].own_deadline for case in built}
        self.assertEqual(set(own), {"2026-12", "2027-01"})
        # Dated from 23:00 on 31 December for both halves. The January half used to be dated
        # from midnight, which gave it an extra day.
        self.assertEqual(own["2026-12"], sla.add_month(at("2026-12-31T23:00:00Z")))
        self.assertEqual(own["2027-01"], own["2026-12"])


class UpdateOrderTest(unittest.TestCase):
    def test_two_updates_inside_one_second_keep_their_order(self):
        # Down at 10:00:00.1 and back at 10:00:00.9, resolved ten minutes later. Cut to whole
        # seconds the two updates tie, and the feed lists the newest first. Read in feed order
        # the outage came last and ran for ten minutes.
        incident = parsed(incident_id="o1", created="2026-12-10T10:00:00Z", resolved="2026-12-10T10:10:00Z",
                          components=("API",), updates=[
                              ("2026-12-10T10:00:00.100Z", "investigating", "x", [("API", "operational", "major_outage")]),
                              ("2026-12-10T10:00:00.900Z", "monitoring", "y", [("API", "major_outage", "operational")]),
                              ("2026-12-10T10:10:00Z", "resolved", "z", [])])
        self.assertEqual([update.status for update in incident.updates], ["investigating", "monitoring", "resolved"])
        windows = bounds.windows_for(incident, "API", MID_JAN)
        self.assertEqual((bounds.total_seconds(list(windows.strict)), bounds.total_seconds(list(windows.broad))), (0, 0))
        again = feeds.incident_from_record(incident.to_record())
        self.assertEqual(bounds.windows_for(again, "API", MID_JAN), windows)


class LogInTheReceiptTest(unittest.TestCase):
    def test_a_log_with_the_same_total_at_other_times_is_a_different_decision(self):
        vendor = vendor_from(WITH_LOGS)
        incident = outage("r1", "API", "2026-12-10T10:00:00Z", "2026-12-10T12:00:00Z")
        subscription = sub(["API"], ["API"])
        first = decide_all(vendor, subscription, [incident], MID_JAN, log("2026-12-10T10:00:00Z", 50))["acme/api/2026-12"]
        last = decide_all(vendor, subscription, [incident], MID_JAN, log("2026-12-10T11:00:00Z", 50))["acme/api/2026-12"]
        self.assertEqual(first.facts.customer_s, last.facts.customer_s)
        one, two = first.receipt_body(CLAUSE), last.receipt_body(CLAUSE)
        self.assertEqual(one["customer_windows"], [["2026-12-10T10:00:00Z", "2026-12-10T10:49:00Z"]])
        self.assertNotEqual(ledger.canonical(one), ledger.canonical(two))


class ChecklistTest(unittest.TestCase):
    def assessment(self, start):
        vendor = vendor_from(WITH_LOGS)
        incident = parsed(incident_id="k1", created="2026-12-10T10:00:00Z", resolved="2026-12-10T12:00:00Z",
                          components=("API",), updates=[
                              ("2026-12-10T10:00:00Z", "investigating", "Errors.", [("API", "operational", "major_outage")]),
                              ("2026-12-10T11:00:00Z", "monitoring", "A fix is out.", []),
                              ("2026-12-10T12:00:00Z", "resolved", "Resolved.", [("API", "major_outage", "operational")])])
        found = decide_all(vendor, sub(["API"], ["API"]), [incident], MID_JAN, log(start, 50))["acme/api/2026-12"]
        self.assertEqual(found.decision.outcome, gate.CLAIM_READY)
        return " ".join(clerk.before_filing(found, vendor, model_on=False))

    def test_minutes_claimed_after_a_posted_fix_are_pointed_out(self):
        # The vendor's flag stayed up while it wrote that a fix was out. The flag still counts,
        # and the person filing is told which minutes will be questioned.
        self.assertIn("posted that a fix was in place", self.assessment("2026-12-10T11:05:00Z"))
        self.assertNotIn("posted that a fix was in place", self.assessment("2026-12-10T10:05:00Z"))


class ReaderRound3Test(unittest.TestCase):
    def reading(self, body, created="2026-12-10T16:00:00Z", **window):
        vendor = vendor_from(GOOD)
        incident = parsed(name="Elevated errors", components=("API",), created=created, resolved=created,
                          updates=[(created, "resolved", body, [])])
        base = {"service": "API", "severity": "unavailable"}
        return reader.check(vendor, incident, {"windows": [{**base, **window}], "cause": "unstated",
                                               "cause_quote": "", "audience": "all", "audience_quote": ""})

    def codes(self, reading):
        return [v["code"] for v in reading.vetoes]

    def test_a_quote_cannot_drop_the_pm_that_follows_its_time(self):
        body = "Errors began at 3:35 PM UTC. Recovery began at 4:05 PM UTC."
        cut = self.reading(body, start_utc="2026-12-10T03:35:00Z", end_utc="2026-12-10T04:05:00Z",
                           start_quote="Errors began at 3:35", end_quote="Recovery began at 4:05")
        self.assertEqual((cut.accepted, self.codes(cut)), ([], ["QUOTE_NOT_IN_SOURCE"]))
        whole = self.reading(body, start_utc="2026-12-10T15:35:00Z", end_utc="2026-12-10T16:05:00Z",
                             start_quote="Errors began at 3:35 PM UTC", end_quote="Recovery began at 4:05 PM UTC")
        self.assertEqual(len(whole.accepted), 1)

    def test_a_time_written_in_another_zone_is_not_used(self):
        body = "Errors from 14:05 PST to 14:35 PST."
        as_is = self.reading(body, start_utc="2026-12-10T14:05:00Z", end_utc="2026-12-10T14:35:00Z",
                             start_quote=body[:-1], end_quote=body[:-1])
        self.assertEqual((as_is.accepted, self.codes(as_is)), ([], ["TIME_NOT_IN_QUOTE"]))
        cut = self.reading(body, start_utc="2026-12-10T14:05:00Z", end_utc="2026-12-10T14:35:00Z",
                           start_quote="Errors from 14:05", end_quote="to 14:35")
        self.assertEqual((cut.accepted, self.codes(cut)), ([], ["QUOTE_NOT_IN_SOURCE"]))

    def test_a_quote_that_names_a_day_holds_the_window_to_that_day(self):
        body = "Between 15:10 and 15:40 UTC on December 10, API requests failed."
        quote = "Between 15:10 and 15:40 UTC on December 10"
        day_before = self.reading(body, start_utc="2026-12-09T15:10:00Z", end_utc="2026-12-09T15:40:00Z",
                                  start_quote=quote, end_quote=quote)
        self.assertEqual((day_before.accepted, self.codes(day_before)), ([], ["DATE_NOT_IN_QUOTE"]))
        same_day = self.reading(body, start_utc="2026-12-10T15:10:00Z", end_utc="2026-12-10T15:40:00Z",
                                start_quote=quote, end_quote=quote)
        self.assertEqual(len(same_day.accepted), 1)
        # A window that runs past midnight may end on the day after the one the quote names.
        late = "From 23:50 UTC on 10 December to 00:20 UTC, API requests failed."
        over = self.reading(late, created="2026-12-11T01:00:00Z", start_utc="2026-12-10T23:50:00Z",
                            end_utc="2026-12-11T00:20:00Z", start_quote=late[:-1], end_quote=late[:-1])
        self.assertEqual(len(over.accepted), 1)

    def test_a_fraction_of_a_second_is_a_veto_too(self):
        quote = "Between 15:10 and 15:40 UTC"
        odd = self.reading(quote + ".", start_utc="2026-12-10T15:10:00Z", end_utc="2026-12-10T15:40:00.999Z",
                           start_quote=quote, end_quote=quote)
        self.assertEqual((odd.accepted, self.codes(odd)), ([], ["TIME_NOT_IN_QUOTE"]))

    def test_an_answer_with_missing_fields_says_nothing(self):
        vendor = vendor_from(GOOD)
        incident = parsed(components=("API",))
        self.assertTrue(reader.check(vendor, incident, {}).unusable)
        self.assertTrue(reader.check(vendor, incident, {"windows": []}).unusable)
        whole = {"windows": [], "cause": "unstated", "cause_quote": "", "audience": "all", "audience_quote": ""}
        self.assertFalse(reader.check(vendor, incident, whole).unusable)

    def test_a_doubt_the_model_cannot_quote_is_still_a_doubt(self):
        vendor = vendor_from(GOOD)
        incident = parsed(components=("API",))
        answer = {"windows": [], "cause": "unstated", "cause_quote": "", "audience": "free_plan_only",
                  "audience_quote": "only Free Plan projects"}       # not in the vendor's text
        reading = reader.check(vendor, incident, answer)
        self.assertEqual((reading.audience_risk, reading.doubt_unchecked), (False, True))
        subset = reader.check(vendor, incident, {**answer, "audience": "subset"})
        self.assertFalse(subset.doubt_unchecked)       # "subset" would not have held a claim anyway


class FakeReader:
    """Answers from a table. None is a failed call. Ids in `stored` are served as cached."""

    def __init__(self, answers, stored=()):
        self.answers, self.stored, self.calls = answers, set(stored), []

    def cached(self, incident):
        return incident.id in self.stored

    def read(self, vendor, incident):
        if incident.id not in self.stored:
            self.calls.append(incident.id)
        answer = self.answers.get(incident.id)
        if answer is None:
            return None
        reading = reader.check(vendor, incident, answer)
        reading.fresh = incident.id not in self.stored
        reading.receipt = {"vendor": vendor.id, "incident": incident.id}
        return reading

    def stats(self):
        return {"enabled": True, "name": "fake", "calls": len(self.calls)}


FINE = {"windows": [], "cause": "unstated", "cause_quote": "", "audience": "all", "audience_quote": ""}


def api_outage(incident_id, day, created=None):
    start, end = f"2026-12-{day:02d}T10:00:00Z", f"2026-12-{day:02d}T11:00:00Z"
    return raw_incident(incident_id=incident_id, created=created or start, resolved=end, components=("API",), updates=[
        (start, "investigating", "Errors.", [("API", "operational", "major_outage")]),
        (end, "resolved", "Resolved.", [("API", "major_outage", "operational")])])


class RunHarness(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        self.tenant = self.root / "tenant.toml"
        self.tenant.write_text('name = "T"\n[[subscription]]\nvendor = "acme"\nplan = "Enterprise"\nuses = ["API"]\n')
        self.vendors = registry.parse(GOOD)
        self.world = World()
        seed = ledger.generate_seed_b64()
        self.env = mock.patch.dict(os.environ, {ledger.SIGNING_KEY_ENV: seed})
        self.env.start()
        key = ledger.load_private_key(seed)
        self.trusted = {ledger.key_id(ledger.public_b64(key)): ledger.public_b64(key)}
        self.clock = NOW

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def go(self, fake=None, budget=12):
        self.clock += timedelta(hours=1)
        return run.run(self.root / "data", self.tenant, now=self.clock, fetch=self.world.fetch,
                       registry=self.vendors, reader=fake, reader_budget=budget, log=lambda _line: None)

    def case(self):
        return json.loads((self.root / "data" / "site" / "cases.json").read_text())["cases"][0]

    def first_reason(self):
        case = self.case()
        return case["outcome"], case["reasons"][0]["code"]


class ReaderLoopTest(RunHarness):
    def test_a_stored_answer_does_not_restart_a_model_that_keeps_failing(self):
        # Newest first: three failed calls, then one answer from the cache, then one more incident.
        # The stored answer used to clear the count, and the run called the model a fourth time.
        self.world.incidents = [api_outage(f"q{day}", day) for day in (10, 11, 12, 13, 14)]
        fake = FakeReader({"q11": FINE, "q10": FINE}, stored=["q11"])
        self.go(fake)
        self.assertEqual(fake.calls, ["q14", "q13", "q12"])
        self.assertEqual(self.first_reason(), ("EVIDENCE_REQUEST", "WRITEUP_UNREAD"))

    def test_a_checked_reading_of_every_incident_lets_the_claim_through(self):
        self.world.incidents = [api_outage("q10", 10)]
        self.go(FakeReader({"q10": FINE}))
        self.assertEqual(self.first_reason(), ("CLAIM_READY", "ADMITTED_BREACH"))

    def test_an_empty_answer_holds_the_claim_like_a_failed_call(self):
        self.world.incidents = [api_outage("q10", 10)]
        self.go(FakeReader({"q10": {}}, stored=["q10"]))
        self.assertEqual(self.first_reason(), ("EVIDENCE_REQUEST", "WRITEUP_UNREAD"))

    def test_a_doubt_without_a_quote_holds_the_claim(self):
        self.world.incidents = [api_outage("q10", 10)]
        self.go(FakeReader({"q10": {**FINE, "audience": "free_plan_only", "audience_quote": "Free Plan only"}}))
        self.assertEqual(self.first_reason(), ("EVIDENCE_REQUEST", "WRITEUP_UNREAD"))

    def test_an_old_incident_a_live_case_rests_on_is_still_read(self):
        # Opened in September, flagged in December. It used to be skipped for its age, and
        # the checklist then said the write-ups had been read.
        self.world.incidents = [api_outage("q10", 10, created="2026-09-01T00:00:00Z")]
        fake = FakeReader({"q10": FINE})
        self.go(fake)
        self.assertEqual(fake.calls, ["q10"])
        self.assertEqual(self.first_reason(), ("CLAIM_READY", "ADMITTED_BREACH"))

    def test_an_incident_past_its_own_deadline_cannot_hold_a_live_one_back(self):
        text = PER_INCIDENT.replace("customer_logs_required = true", "customer_logs_required = false")
        self.vendors = registry.parse(text)
        self.world.sla = SLA_PAGE.replace(b"within 30 days", b"by the end of the billing month following")
        self.world.incidents = [api_outage("q01", 1), api_outage("q20", 20)]
        self.clock = at("2027-01-05T00:00:00Z")
        fake = FakeReader({"q20": FINE})          # a call about q01 would fail
        self.go(fake)
        self.assertEqual(fake.calls, ["q20"])
        self.assertEqual(self.first_reason(), ("CLAIM_READY", "ADMITTED_BREACH"))

    def test_one_request_is_one_unit_of_budget(self):
        seen = []

        def post(url, body, key, timeout):
            seen.append(url)
            return 503, b"busy"

        # The reader asks once and does not retry inside one unit of budget.
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), \
                mock.patch("bharpai.llm.generate", side_effect=llm.LlmError("busy")) as generate:
            real = reader.GeminiReader(self.root / "readings", min_interval_s=0)
            incident = feeds.parse_incident("acme", api_outage("q10", 10))
            self.assertIsNone(real.read(self.vendors[0], incident))
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(generate.call_args.kwargs, {"retries": 0})
        # And with no retries the client sends exactly one request. Nothing here touches the network.
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            with self.assertRaises(llm.LlmError):
                llm.generate("p", {}, retries=0, post=post, sleep=lambda _s: None)
        self.assertEqual(len(seen), 1)


class SnapshotOnlyTest(RunHarness):
    def test_a_record_with_no_last_seen_time_keeps_its_resolved_span(self):
        self.world.incidents = [raw_incident(incident_id="v1", created="2026-12-10T10:00:00Z",
                                             resolved="2026-12-10T11:00:00Z", components=("API",), updates=[])]
        self.go()
        before = self.case()["numbers"]
        # A state file from before last-seen times were kept, and the incident gone from the feed.
        state_path = self.root / "data" / "state.json"
        state = json.loads(state_path.read_text())
        state["seen"] = {}
        state_path.write_text(json.dumps(state))
        # Such a run did not sign its state file either.
        rewrite_ledger(self.root / "data" / "ledger.jsonl", lambda _kind, body: body.pop("state_sha256", None))
        self.world.incidents = []
        self.go()
        self.assertEqual(self.case()["numbers"], before)


class CaseFileTest(RunHarness):
    def verify(self):
        keys = self.root / "keys.json"
        keys.write_text(json.dumps({"keys": [{"id": key_id, "alg": "ed25519", "public": public}
                                             for key_id, public in self.trusted.items()]}))
        with mock.patch("sys.stderr"), mock.patch("sys.stdout"):
            return cli.cmd_verify(argparse.Namespace(data=str(self.root / "data"), keys=str(keys)))

    def test_the_last_receipt_signs_the_case_file_and_verify_checks_it(self):
        self.go()
        cases_path = self.root / "data" / "site" / "cases.json"
        last = ledger.read(self.root / "data" / "ledger.jsonl")[-1].body()
        self.assertEqual(last["kind"], "RUN_FINISHED")
        self.assertEqual(last["body"]["cases_sha256"], hashlib.sha256(cases_path.read_bytes()).hexdigest())
        self.assertEqual(self.verify(), 0)
        # A changed deadline, a changed draft or a case taken off the page: all the same to a hash.
        cases_path.write_text(cases_path.read_text().replace("EVIDENCE_REQUEST", "CLAIM_READY").replace("2027", "2028"))
        self.assertEqual(self.verify(), 1)
        cases_path.write_text(json.dumps({"cases": []}))
        self.assertEqual(self.verify(), 1)


class LedgerRound3Test(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "ledger.jsonl"
        self.book, self.trusted = new_ledger(self.path)
        for number in range(5):
            self.book.append("NOTE", "2026-12-30T12:00:00Z", "run", {"n": number})

    def tearDown(self):
        self.dir.cleanup()

    def test_nothing_checked_is_not_verified(self):
        with self.assertRaisesRegex(ledger.LedgerError, "no receipts"):
            ledger.verify_receipts([], {})

    def test_a_recorded_head_must_sit_in_the_chain_where_it_was_recorded(self):
        receipts = ledger.read(self.path)
        # Recorded at receipt 3, and the ledger has grown to 5 since: fine.
        ledger.verify_file(self.path, self.trusted, expect_head=receipts[2].hash, expect_count=3)
        # A longer ledger that does not contain the recorded head used to pass.
        with self.assertRaisesRegex(ledger.LedgerError, "receipt 3 is not the one recorded"):
            ledger.verify_file(self.path, self.trusted, expect_head="ab" * 32, expect_count=3)
        with self.assertRaisesRegex(ledger.LedgerError, "not the one recorded"):
            ledger.verify_file(self.path, self.trusted, expect_head="ab" * 32)


class RegistryRound3Test(unittest.TestCase):
    def test_a_credit_must_be_the_rows_last_percentage_as_a_whole_number(self):
        # "0%" is inside "10%". It used to pass.
        with self.assertRaisesRegex(registry.RegistryError, "tier credit 0% is not the last percentage"):
            registry.parse(GOOD.replace("credit_pct = 10", "credit_pct = 0"))

    def test_a_credit_cannot_pass_as_an_availability_bound(self):
        with self.assertRaisesRegex(registry.RegistryError, "tier bound 10 is not in its quote"):
            registry.parse(GOOD.replace('  hi = "99.9"\n  hi_inclusive', '  hi = "10"\n  hi_inclusive'))

    def test_the_deadline_number_must_be_a_number_of_days(self):
        loose = GOOD.replace('text = "within 30 days"', 'text = "within 30 days, 90 minutes"')
        registry.parse(loose)
        with self.assertRaisesRegex(registry.RegistryError, "deadline of 90 days is not in its quote"):
            registry.parse(loose.replace("deadline_days = 30", "deadline_days = 90"))
        registry.parse(GOOD.replace('text = "within 30 days"', 'text = "within thirty (30) days"'))


if __name__ == "__main__":
    unittest.main()
