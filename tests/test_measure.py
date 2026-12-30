"""Not every SLA counts minutes. GitHub's counts Actions runs that failed to start, so there the
minutes the vendor flagged can neither make a claim nor refuse one."""

import itertools
import json
import re
import unittest
from dataclasses import replace

from bharpai import cases, clauses, clerk, evidence_help, gate, registry, writeups
from bharpai.derive import Inputs, assess
from tests.helpers import at
from tests.test_gate import BASE
from tests.test_registry_clauses import GOOD
from tests.test_replay import ReplayHarness
from tests.test_review import EARLY, MID_JAN, WITH_LOGS, log, outage, sub, vendor_from
from tests.test_run import SLA_PAGE

RUNS_QUOTE = "An execution failed to run when no output came in five (5) minutes."
RUNS = GOOD.replace('  [[vendor.scope]]\n  name = "API"\n', f'''  [[vendor.quote]]
  key = "runs"
  text = "{RUNS_QUOTE}"
  [[vendor.scope]]
  name = "API"
  measured_in = "executions"
  measure_quote = "runs"
''')
GITHUB = next(vendor for vendor in registry.load() if vendor.id == "github")
TEXT = clauses.ClauseCheck("github", True, "OK", "abc", tuple(q.key for q in GITHUB.quotes), (), "",
                           clauses.LIVE, GITHUB.sla_url)
OCT_30 = at("2026-10-30T17:50:54Z")


def github_case(scope="Actions", clause=TEXT, now=at("2026-12-30T16:00:00Z"), minutes=(("10:00", "14:00"),)):
    subscription = replace(sub([scope]), vendor="github", plan="Enterprise Cloud")
    incidents = [replace(outage(f"g{n}", scope, f"2026-12-{10 + n}T{a}:00Z", f"2026-12-{10 + n}T{b}:00Z"),
                         vendor="github") for n, (a, b) in enumerate(minutes)]
    built = cases.build(GITHUB, subscription, incidents, now, OCT_30, True)
    return cases.assess(built[0], GITHUB, clause, subscription, now)


class RegistryTest(unittest.TestCase):
    def test_a_measure_needs_a_known_name_and_the_sentence_that_says_so(self):
        self.assertEqual(registry.parse(RUNS)[0].scopes[0].measured_in, "executions")
        self.assertEqual(registry.parse(GOOD)[0].scopes[0].measured_in, "minutes")
        for old, new in (('measured_in = "executions"', 'measured_in = "vibes"'),
                         ('  measure_quote = "runs"\n', ""), ('measure_quote = "runs"', 'measure_quote = "none"'),
                         ("days_after_period_end", "days_after_eligibility")):
            with self.assertRaises(registry.RegistryError, msg=new):
                registry.parse(RUNS.replace(old, new))

    def test_the_github_entry(self):
        self.assertFalse(GITHUB.unpinned)
        measures = {scope.name: scope.measured_in for scope in GITHUB.scopes if scope.covered}
        self.assertEqual({name for name, measure in measures.items() if measure == "minutes"},
                         {"Issues", "Pull Requests", "Git Operations", "API Requests", "Webhooks", "Pages"})
        self.assertEqual((measures["Actions"], measures["Packages"]), ("executions", "transactions"))
        self.assertIs(GITHUB.scope_of("Codespaces").covered, False)
        self.assertIn("five (5) minutes after the trigger", GITHUB.quote("measure_executions").text)


class GateTest(unittest.TestCase):
    def test_flagged_minutes_never_decide_a_case_that_is_not_counted_in_minutes(self):
        """Over a grid: never ready, never refused for want of minutes, and the same answer whatever
        the minutes are."""
        answers = {}
        for covered, ok, archived, logs, plan, complete, late, strict, extra, customer, unread, risk in \
                itertools.product((True, False, None), (True, False), (True, False), (True, False),
                                  ("Enterprise", "Pro", None), (True, False), (True, False), (0, 268, 90000),
                                  (0, 3600), (None, 0, 3600), (True, False), (True, False)):
            decision = gate.decide(replace(
                BASE, measured_in="executions", covered=covered, clause_ok=ok, clause_archived=archived,
                logs_required=logs, plan_declared=plan, history_complete=complete, strict_s=strict,
                broad_s=strict + extra, upper_s=strict + extra, customer_s=customer, customer_upper_s=customer,
                writeup_unread=unread, exclusion_risk=risk,
                now=at("2027-02-01T00:00:00Z") if late else at("2027-01-05T00:00:00Z")))
            self.assertNotEqual(decision.outcome, gate.CLAIM_READY)
            self.assertEqual(decision.defensible_s, 0)
            self.assertIsNone(decision.credit_pct)
            self.assertFalse({"BELOW_THRESHOLD", "INCOMPLETE_HISTORY", "CUSTOMER_EVIDENCE_BELOW_THRESHOLD"}
                             & set(decision.reasons))
            answers.setdefault((covered, ok, archived, plan, late), set()).add((decision.outcome, decision.reasons))
        self.assertTrue(all(len(found) == 1 for found in answers.values()))
        self.assertEqual(answers[True, True, False, "Enterprise", False],
                         {(gate.EVIDENCE_REQUEST, ("CUSTOMER_LOGS_REQUIRED",))})
        self.assertEqual(answers[True, True, False, "Enterprise", True], {(gate.REFUSED, ("DEADLINE_PASSED",))})

    def test_a_minute_log_from_the_buyer_is_not_used(self):
        vendor = vendor_from(RUNS)
        subscription = sub(["API"], ["API"])
        incident = outage("a", "API", "2026-12-10T10:00:00Z", "2026-12-10T14:00:00Z")
        case = cases.build(vendor, subscription, [incident], MID_JAN, EARLY, True)[0]
        clause = clauses.check(vendor, (SLA_PAGE.decode() + RUNS_QUOTE).encode(), "abc")
        found = cases.assess(case, vendor, clause, subscription, MID_JAN, log("2026-12-10T10:00:00Z", 200))
        self.assertEqual((found.facts.customer_s, found.eligible_at, found.decision.reasons),
                         (None, None, ("CUSTOMER_LOGS_REQUIRED",)))

    def test_the_model_is_not_asked_to_read_for_a_case_it_cannot_change(self):
        incident = outage("a", "API", "2026-12-10T10:00:00Z", "2026-12-10T14:00:00Z")
        for text, wanted in ((RUNS, []), (WITH_LOGS, ["a"])):
            vendor = vendor_from(text)
            page = " ".join(quote.text for quote in vendor.quotes).encode()
            inputs = Inputs(MID_JAN, vendor, sub(["API"]), clauses.check(vendor, page, "abc"), (incident,), {}, EARLY, True)
            self.assertEqual([i.id for i in writeups.wanted(inputs, assess(inputs))], wanted)


class WordsTest(unittest.TestCase):
    ALLOWANCE = re.compile(r"allowance|allows|\d+\.\d minutes|minutes of (downtime|failures)", re.I)

    def test_nothing_we_write_sets_flagged_minutes_against_this_sla(self):
        archived = replace(TEXT, reason="ARCHIVED", source=clauses.ARCHIVE, text_url=GITHUB.archive_url)
        for clause, minutes in itertools.product((TEXT, archived), ((("10:00", "14:00"),), (("10:00", "10:01"),))):
            found = github_case(clause=clause, minutes=minutes)
            asks = clerk.evidence_request(found, GITHUB, clause, OCT_30)
            texts = [clerk.headline(found, GITHUB), *asks,
                     *(clerk.reason_text(code, found) for code in found.decision.reasons)]
            for text in texts:
                self.assertIsNone(self.ALLOWANCE.search(text), text)
            self.assertIn("not minutes", texts[0])
            self.assertIn("more than 0.1% of them", " ".join(asks))
            self.assertIn(GITHUB.quote("measure_executions").text, " ".join(asks))
            self.assertEqual(clerk.claim_draft(found, GITHUB, "T", False), "")

    def test_a_service_that_is_counted_in_minutes_keeps_its_minutes(self):
        found = github_case("Pull Requests")
        self.assertEqual(found.decision.reasons[0], "ADMITTED_BREACH")
        self.assertIn("240.0 minutes of downtime", clerk.headline(found, GITHUB))

    def test_the_case_says_what_part_of_the_period_the_feed_does_not_hold(self):
        note = clerk.coverage_note(github_case(), GITHUB, OCT_30)
        self.assertIn("starts at 2026-10-30T17:50:54Z", note)
        self.assertIn("2026-10-01T00:00:00Z", note)
        self.assertIn(note, clerk.evidence_request(github_case(), GITHUB, TEXT, OCT_30))
        whole = replace(github_case(), case=replace(github_case().case, history_complete=True))
        self.assertEqual(clerk.coverage_note(whole, GITHUB, OCT_30), "")

    def test_text_a_reader_sees_never_uses_the_banned_words(self):
        for text in gate.REASONS.values():
            self.assertNotRegex(text.lower(), r"breach|proves")
        source = (registry.resources.files("bharpai") / "clerk.py").read_text(encoding="utf-8")
        self.assertNotRegex(" ".join(re.findall(r'"[^"\n]* [^"\n]*"', source)).lower(), r"breach|proves")


class HelpTest(unittest.TestCase):
    def test_the_actions_command_holds_the_real_windows_opened_five_minutes_early(self):
        found = github_case(minutes=(("10:00", "14:00"), ("09:30", "09:40")))
        help_ = evidence_help.build(found, GITHUB)
        self.assertEqual(set(help_), {"title", "steps", "command", "paste_format"})
        listed = re.findall(r"^    (\S+)\.\.(\S+?Z)", help_["command"], re.M)
        self.assertEqual(listed, [("2026-12-10T09:55:00Z", "2026-12-10T14:00:00Z"),
                                  ("2026-12-11T09:25:00Z", "2026-12-11T09:40:00Z")])
        self.assertIn("2026-10-01T00:00:00Z..2026-12-31T23:59:59Z", help_["command"])
        self.assertNotRegex(help_["command"], r"(-X|--method) (?!GET)|(?<!-)\bPOST\b|DELETE| -F ")

    def test_the_other_vendors(self):
        incident = outage("a", "API", "2026-12-10T10:00:00Z", "2026-12-10T14:00:00Z")
        vendor = vendor_from(WITH_LOGS)
        subscription = sub(["API"])
        case = cases.build(vendor, subscription, [incident], MID_JAN, EARLY, True)[0]
        clause = clauses.check(vendor, SLA_PAGE, "abc")
        found = cases.assess(case, vendor, clause, subscription, MID_JAN)
        for name, link, command in (("vercel", "https://vercel.com/docs/", True),
                                    ("supabase", "https://supabase.com/docs/", False), ("cloudflare", "", False)):
            help_ = evidence_help.build(found, replace(vendor, id=name))
            self.assertIn(link, " ".join(help_["steps"]))
            self.assertEqual(help_["command"] is not None, command)
            self.assertTrue(help_["paste_format"].endswith(",fail"))
            if command:
                self.assertIn("--since 2026-12-10T10:00:00Z --until 2026-12-10T14:00:00Z", help_["command"])

    def test_no_help_where_no_log_would_help(self):
        self.assertIsNone(evidence_help.build(github_case(now=at("2027-02-15T00:00:00Z")), GITHUB))
        self.assertIsNone(evidence_help.build(github_case("Packages"), GITHUB))   # we have no recipe for it


class MeasureRunTest(ReplayHarness):
    def test_the_case_file_carries_the_measure_and_the_decision_replays(self):
        self.vendors = registry.parse(RUNS)
        self.world.sla = SLA_PAGE + RUNS_QUOTE.encode()
        self.run_once()
        case = self.case()
        self.assertEqual((case["measured_in"], case["outcome"], case["reasons"][0]["code"]),
                         ("executions", "EVIDENCE_REQUEST", "CUSTOMER_LOGS_REQUIRED"))
        self.assertIn(RUNS_QUOTE, [quote["text"] for quote in case["quotes"]])
        self.assertIn("not minutes", case["reasons"][0]["text"])
        self.assertIn("starts at", case["coverage_note"])
        json.dumps(case)
        self.assert_exact("EVIDENCE_REQUEST")


if __name__ == "__main__":
    unittest.main()
