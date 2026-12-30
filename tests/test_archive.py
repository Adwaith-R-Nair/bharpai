"""An archived SLA text can ask a person for evidence. It can never make a claim."""

import itertools
import random
import unittest
from dataclasses import replace
from datetime import timedelta

from bharpai import cases, clauses, gate, ledger, netpolicy, registry, replay
from tests.helpers import at
from tests.test_gate import BASE
from tests.test_registry_clauses import GOOD
from tests.test_replay import ReplayHarness
from tests.test_review import EARLY, MID_JAN, WITH_LOGS, log, outage, sub, vendor_from
from tests.test_run import SLA_PAGE

LIVE_URL = "https://acme.example/sla"
COPY = "https://web.archive.org/web/20261113091739/https://acme.example/sla"


def with_archive(text, url=COPY):
    return text.replace(f'sla_url = "{LIVE_URL}"', f'sla_url = "{LIVE_URL}"\narchive_url = "{url}"')


ARCHIVED = with_archive(GOOD)


class RegistryTest(unittest.TestCase):
    def test_only_a_dated_copy_of_the_same_page_is_accepted(self):
        self.assertEqual(registry.parse(ARCHIVED)[0].archive_url, COPY)
        for bad in (COPY.replace("https://web", "http://web", 1), COPY.replace("web.archive.org", "archive.example"),
                    COPY.replace("web.archive.org", "web.archive.org.evil.example"),
                    COPY.replace("20261113091739", "2026"), COPY.replace("20261113091739", "20261113091739*"),
                    COPY + "/other", COPY.replace("acme.example", "other.example"),
                    COPY.replace("https://web.archive.org", "https://web.archive.org@evil.example")):
            with self.assertRaises(registry.RegistryError, msg=bad):
                registry.parse(with_archive(GOOD, bad))

    def test_the_archive_is_not_a_host_the_agent_may_reach(self):
        vendors = registry.parse(ARCHIVED)
        self.assertNotIn("web.archive.org", registry.allowed_hosts(vendors))
        policy = netpolicy.Policy(registry.allowed_hosts(vendors), registry.allowed_urls(vendors))
        self.assertEqual(policy.check(COPY), "web.archive.org")
        for url in (COPY + "?x=1", COPY + "/", COPY + "#a", COPY.replace("20261113091739", "20200101000000"),
                    "https://web.archive.org/", "https://web.archive.org/save/" + LIVE_URL,
                    COPY.replace("https", "http", 1), COPY.replace("archive.org/", "archive.org:8443/")):
            with self.assertRaises(netpolicy.Denied, msg=url):
                policy.check(url)
        with self.assertRaises(netpolicy.Denied):
            policy.check(COPY, "POST")


class GateTest(unittest.TestCase):
    def test_what_would_be_a_claim_asks_a_person_to_read_the_live_page(self):
        facts = replace(BASE, customer_s=1800, customer_upper_s=1800)
        self.assertEqual(gate.decide(facts).outcome, gate.CLAIM_READY)
        held = gate.decide(replace(facts, clause_archived=True))
        self.assertEqual((held.outcome, held.reasons, held.credit_pct),
                         (gate.EVIDENCE_REQUEST, ("SLA_ARCHIVED", "CUSTOMER_EVIDENCE_CONFIRMS"), None))

    def test_no_case_in_the_grid_is_ready_and_every_other_answer_stands(self):
        claims = checked = 0
        for covered, ok, logs, plan, complete, late, model, strict, extra, customer, unread, risk in itertools.product(
                (True, False, None), (True, False), (True, False), ("Enterprise", "Pro", None), (True, False),
                (True, False), ("tiers", "formula"), (0, 200, 268, 3600, 90000), (0, 268, 3600),
                (None, 0, 268, 3600), (True, False), (True, False)):
            live = replace(BASE, covered=covered, clause_ok=ok, logs_required=logs, plan_declared=plan,
                           history_complete=complete, credit_model=model, strict_s=strict, broad_s=strict + extra,
                           upper_s=strict + extra, customer_s=customer, customer_upper_s=customer,
                           writeup_unread=unread, exclusion_risk=risk,
                           now=at("2027-02-01T00:00:00Z") if late else at("2027-01-05T00:00:00Z"))
            before, after = gate.decide(live), gate.decide(replace(live, clause_archived=True))
            checked += 1
            self.assertIn("SLA_ARCHIVED", after.reasons)
            if before.outcome == gate.CLAIM_READY:
                claims += 1
                self.assertEqual((after.outcome, after.reasons[0]), (gate.EVIDENCE_REQUEST, "SLA_ARCHIVED"), live)
            else:
                self.assertEqual((after.outcome, after.reasons[0]), (before.outcome, before.reasons[0]), live)
        self.assertGreater(claims, 0)
        self.assertEqual(checked, 69120)

    def test_random_cases_on_an_archived_text_are_never_ready(self):
        rng = random.Random(20261231)
        vendors = [vendor_from(text) for text in (
            WITH_LOGS, GOOD, WITH_LOGS.replace("days_after_period_end", "days_after_eligibility"))]
        texts = [clauses.ClauseCheck("acme", True, reason, "abc", ("commitment", "deadline", "tier"), (), "",
                                     source, "https://x.example/")
                 for reason, source in (("OK", clauses.LIVE), ("ARCHIVED", clauses.ARCHIVE))]
        ready = 0
        for _ in range(400):
            vendor, incidents = rng.choice(vendors), []
            for number in range(rng.randint(1, 4)):
                start = at("2026-12-01T00:00:00Z") + timedelta(minutes=rng.randint(0, 43000))
                incidents.append(outage(f"r{number}", "API", f"{start:%Y-%m-%dT%H:%M:%SZ}",
                                        f"{start + timedelta(minutes=rng.randint(1, 600)):%Y-%m-%dT%H:%M:%SZ}"))
            probes = log(f"{incidents[0].created_at:%Y-%m-%dT%H:%M:%SZ}", rng.randint(1, 400)) \
                if rng.random() < .7 else None
            subscription = sub(["API"], ["API"])
            now = rng.choice((at("2026-12-30T00:00:00Z"), MID_JAN))
            for case in cases.build(vendor, subscription, incidents, now, EARLY, True):
                live, copy = (cases.assess(case, vendor, text, subscription, now, probes) for text in texts)
                ready += live.decision.outcome == gate.CLAIM_READY
                self.assertNotEqual(copy.decision.outcome, gate.CLAIM_READY)
                self.assertEqual(copy.decision.outcome == gate.REFUSED, live.decision.outcome == gate.REFUSED)
        self.assertGreater(ready, 50)


class ArchiveRunTest(ReplayHarness):
    """Through the whole run: which text is fetched, what is signed, and that it replays."""

    def setUp(self):
        super().setUp()
        self.vendors = registry.parse(ARCHIVED)
        self.pages = {LIVE_URL: SLA_PAGE, COPY: b"<i>an archive banner</i>" + SLA_PAGE}
        self.moved = {}
        self.asked = []
        feed = self.world.fetch

        def fetch(policy, url, **kwargs):
            if url not in self.pages:
                return feed(policy, url, **kwargs)
            policy.check(url)
            self.asked.append(url)
            body = self.pages[url]
            if body is None:
                raise netpolicy.FetchFailed("HTTP 500 from there")
            return netpolicy.Fetched(url, self.moved.get(url, url), 200, "text/html", body, ledger.sha256_hex(body.decode()), 1, 1)
        self.world.fetch = fetch

    def signed(self, kind):
        found = [receipt.body()["body"] for receipt in ledger.read(self.data / "ledger.jsonl")
                 if receipt.body()["kind"] == kind]
        return found[-1]

    def test_a_live_page_that_loads_is_the_only_one_read(self):
        self.run_once()
        self.assertEqual(self.asked, [LIVE_URL])
        self.assertEqual(self.first_reason(), ("CLAIM_READY", "ADMITTED_BREACH"))
        self.assertEqual((self.signed("CLAUSE_CHECK")["source"], self.signed("DECISION")["clause_url"]),
                         ("live", LIVE_URL))
        self.assertEqual(self.case()["sla_text"]["source"], "live")

    def test_a_live_address_that_leads_to_the_old_copy_is_not_a_live_text(self):
        self.moved[LIVE_URL] = COPY
        self.run_once()
        self.assertEqual(self.first_reason(), ("EVIDENCE_REQUEST", "SLA_ARCHIVED"))
        self.assertEqual((self.signed("CLAUSE_CHECK")["source"], self.signed("DECISION")["clause_url"]),
                         ("archive", COPY))
        self.assert_exact("EVIDENCE_REQUEST")

    def test_the_receipt_names_the_address_the_text_came_from(self):
        self.moved[LIVE_URL] = "https://acme.example/legal/sla"
        self.run_once()
        check = self.signed("CLAUSE_CHECK")
        self.assertEqual((check["url"], check["text_url"], check["source"]),
                         (LIVE_URL, "https://acme.example/legal/sla", "live"))
        self.assertEqual(self.first_reason(), ("CLAIM_READY", "ADMITTED_BREACH"))
        self.assert_exact("CLAIM_READY")

    def test_a_live_page_that_lost_a_sentence_is_not_rescued_by_the_archive(self):
        self.pages[LIVE_URL] = SLA_PAGE.replace(b"30 days", b"10 days")
        self.run_once()
        self.assertEqual(self.asked, [LIVE_URL])
        self.assertEqual(self.first_reason(), ("REFUSED", "CLAUSE_UNVERIFIED"))
        self.assert_exact("REFUSED")

    def test_the_archived_copy_holds_a_claim_back_and_says_so(self):
        self.pages[LIVE_URL] = None
        self.run_once()
        self.assertEqual(self.asked, [LIVE_URL, COPY])
        case = self.case()
        self.assertEqual((case["outcome"], [reason["code"] for reason in case["reasons"]]),
                         ("EVIDENCE_REQUEST", ["SLA_ARCHIVED", "ADMITTED_BREACH", "PERIOD_OPEN"]
                          if case["period_open"] else ["SLA_ARCHIVED", "ADMITTED_BREACH"]))
        self.assertEqual(case["claim_draft"], "")
        self.assertTrue(any(COPY in line and LIVE_URL in line for line in case["evidence_request"]))
        self.assertTrue(all(quote["on_archived_copy"] and not quote["on_live_page"] for quote in case["quotes"]))
        digest = ledger.sha256_hex(self.pages[COPY].decode())
        self.assertEqual(case["sla_text"], {"source": "archive", "url": COPY, "sha256": digest})
        check = self.signed("CLAUSE_CHECK")
        self.assertEqual((check["ok"], check["reason"], check["source"], check["text_url"], check["page_sha256"]),
                         (True, "ARCHIVED", "archive", COPY, digest))
        self.assertIn("HTTP 500", check["detail"])
        decision = self.signed("DECISION")
        self.assertEqual((decision["clause_source"], decision["clause_url"]), ("archive", COPY))
        self.assert_exact("EVIDENCE_REQUEST")

    def test_the_claim_comes_back_with_the_live_page(self):
        self.pages[LIVE_URL] = None
        self.run_once()
        self.pages[LIVE_URL] = SLA_PAGE
        self.run_once()
        self.assertEqual(self.first_reason(), ("CLAIM_READY", "ADMITTED_BREACH"))
        self.assert_exact("CLAIM_READY")

    def test_neither_page_or_a_copy_without_the_sentences_is_a_refusal(self):
        self.pages[LIVE_URL] = None
        for copy in (None, b"<p>This page is not in the archive.</p>"):
            self.pages[COPY] = copy
            self.run_once()
            self.assertEqual(self.first_reason(), ("REFUSED", "CLAUSE_UNVERIFIED"))
            self.assertEqual(self.case()["evidence_help"], None)
            self.assert_exact("REFUSED")

    def test_a_copy_signed_as_the_live_page_does_not_replay(self):
        self.pages[LIVE_URL] = None
        self.run_once()
        self.lie(outcome="CLAIM_READY", reasons=["ADMITTED_BREACH"])
        self.assertEqual(self.one_result()[0], replay.DIFFERS)


if __name__ == "__main__":
    unittest.main()
