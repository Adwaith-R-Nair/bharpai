"""Faults an outside reviewer (Codex, asked only whether the arithmetic and the rules are right)
found on 30 Dec. Each test failed before its fix. See round 4 in docs/ATTACKS.md."""

import argparse
import json
import shutil
import subprocess
import unittest
from contextlib import suppress
from datetime import timedelta
from unittest import mock

from bharpai import cli, evidence, evidence_help, netpolicy, registry, replay, run
from tests.helpers import at, feed_bytes, raw_incident
from tests.test_casework import STOP, CaseworkHarness, place, quiet, windows_of
from tests.test_registry_clauses import GOOD
from tests.test_replay import ReplayHarness
from tests.test_review import PER_INCIDENT, WITH_LOGS
from tests.test_review3 import api_outage
from tests.test_run import SLA_PAGE
from tests.test_site_tiers import WEB
from tests.test_unread import NOVEMBER, TIMED, short_outage

LONG = "https://t.example/" + "x" * 282      # exactly 300 characters
TWO_TARGETS = f"2026-12-10T10:00:00Z,{LONG}A,fail\n2026-12-10T10:05:00Z,{LONG}B,fail"
JUST_OVER = "2026-12-10T10:00:00.100Z,X,fail\n2026-12-10T10:05:00.900Z,X,fail"
FIVE_MINUTES = "2026-12-10T10:00:00.900Z,X,fail\n2026-12-10T10:05:00.100Z,X,fail"


class LogTest(unittest.TestCase):
    def test_two_long_addresses_that_differ_at_the_end_are_two_targets(self):
        with self.assertRaisesRegex(evidence.EvidenceError, "second target"):
            evidence.parse_log(TWO_TARGETS)

    def test_a_gap_just_over_the_limit_is_a_gap(self):
        self.assertEqual(evidence.watched_intervals(evidence.parse_log(JUST_OVER)), [])
        self.assertEqual(evidence.watched_intervals(evidence.parse_log(FIVE_MINUTES)),
                         [(at("2026-12-10T10:00:00Z"), at("2026-12-10T10:05:00Z"))])

    @unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
    def test_the_page_says_the_same(self):
        script = (WEB / "logcheck.js").read_text() + """
          const flagged = [["2026-12-10T10:00:00Z", "2026-12-10T11:00:00Z"]];
          console.log(JSON.stringify(JSON.parse(require("fs").readFileSync(0, "utf8")).map((log) => checkLog(log, flagged))));"""
        done = subprocess.run(["node", "-e", script], input=json.dumps([TWO_TARGETS, JUST_OVER, FIVE_MINUTES]),
                              text=True, capture_output=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        two, over, under = json.loads(done.stdout)
        self.assertIn("second target", two["error"])
        self.assertEqual((over["failing_s"], under["failing_s"]), (0, 300))


class RegistryNumberTest(unittest.TestCase):
    def test_a_commitment_inside_a_longer_number_is_not_in_the_quote(self):
        text = GOOD.replace("at least 99.9% of the time", "at least 99.99% of the time")
        with self.assertRaisesRegex(registry.RegistryError, "not in its quote"):
            registry.parse(text)


class DecisionTest(ReplayHarness):
    def with_log(self, text, toml=WITH_LOGS):
        self.vendors = registry.parse(toml)
        (self.root / "probe.csv").write_text(text + "\n")
        if "evidence" not in self.tenant.read_text():
            self.tenant.write_text(self.tenant.read_text() + 'evidence = "probe.csv"\nevidence_for = ["API"]\n')
        self.logs = [self.root / "probe.csv"]

    def break_off(self):
        with mock.patch.object(run, "case_view", side_effect=InterruptedError("stopped")), suppress(InterruptedError):
            self.run_once(with_model=False)

    def test_a_late_first_flag_does_not_move_the_deadline(self):
        # Began 23:30 on 1 Dec, first flagged half an hour later, on the 2nd.
        start, flag, end = "2026-12-01T23:30:00Z", "2026-12-02T00:00:00Z", "2026-12-02T01:30:00Z"
        self.world.incidents = [raw_incident(incident_id="late", created=start, resolved=end, components=("API",), updates=[
            (start, "investigating", "Errors.", []),
            (flag, "identified", "Errors.", [("API", "operational", "major_outage")]),
            (end, "resolved", "Resolved.", [("API", "major_outage", "operational")])])]
        self.world.sla = SLA_PAGE + b"<p>by the end of the billing month following</p>"
        self.vendors = registry.parse(PER_INCIDENT)
        self.run_once(with_model=False)
        self.assertEqual(self.case()["deadline"][:10], "2027-01-01")

    def test_one_check_on_another_day_does_not_turn_missing_evidence_into_a_refusal(self):
        self.world.incidents = [NOVEMBER, short_outage("s1", 11, "Between 14:00 and 16:00 UTC the API was down.")]
        self.answers = {"Between 14:00": self.answers[TIMED]}
        self.with_log("2026-12-20T10:00:00Z,X,ok\n2026-12-20T10:05:00Z,X,ok")
        self.run_once()
        self.assertEqual(self.first_reason(), ("EVIDENCE_REQUEST", "LOG_GAP"))
        self.assertTrue(self.case()["unwatched_windows"])
        self.assert_exact("EVIDENCE_REQUEST")

    def test_an_edit_seen_by_a_run_that_broke_off_is_not_replayed(self):
        self.world.incidents = [NOVEMBER, short_outage("s1", 11)]
        self.run_once(with_model=False)
        self.world.incidents = [NOVEMBER, api_outage("s1", 11)]
        self.break_off()
        # It has left the page, so the next run goes by what it knew. A new incident makes it sign again.
        self.world.incidents = [short_outage("s2", 12), NOVEMBER]
        self.run_once(with_model=False)
        self.assert_exact(self.case()["outcome"])

    def test_a_vendor_taken_off_the_list_leaves_no_claim_in_force(self):
        self.world.incidents = [api_outage("q10", 10)]
        self.run_once(with_model=False)
        self.assertEqual(self.first_reason()[0], "CLAIM_READY")
        other = GOOD.replace('id = "acme"', 'id = "other"').replace('name = "Acme"', 'name = "Other"')
        self.vendors = registry.parse(GOOD + other.replace("\nschema = 1\n", "\n"))
        self.tenant.write_text(self.tenant.read_text().replace('vendor = "acme"', 'vendor = "other"'))
        self.world.incidents = []
        self.run_once(with_model=False)
        self.assertEqual(self.replay(), [])

    def test_an_unreadable_incident_still_counts_as_a_hole_after_it_leaves_the_page(self):
        bad = {**api_outage("bad", 5), "created_at": "not a time"}
        self.world.incidents = [short_outage("s1", 11), bad, NOVEMBER]
        self.run_once(with_model=False)
        self.assertFalse(self.case()["history_complete"])
        self.world.incidents = [short_outage("s1", 11), NOVEMBER]
        self.run_once(with_model=False)
        self.assertFalse(self.case()["history_complete"])
        self.world.incidents = [short_outage("s1", 11), short_outage("bad", 5), NOVEMBER]      # readable at last
        self.run_once(with_model=False)
        self.assertTrue(self.case()["history_complete"])

    def test_replay_does_not_end_well_when_a_decision_was_skipped(self):
        self.world.incidents = [api_outage("q10", 10)]
        self.with_log("\n".join(f"2026-12-10T10:{m:02d}:00Z,X,fail" for m in range(60)))
        self.run_once(with_model=False)
        keys = self.root / "keys.json"
        keys.write_text(json.dumps({"keys": [{"id": k, "alg": "ed25519", "public": v} for k, v in self.trusted.items()]}))
        args = argparse.Namespace(data=str(self.data), tenant=str(self.tenant), keys=str(keys), readings_from=None)
        with mock.patch.object(registry, "load", return_value=self.vendors), mock.patch("builtins.print"):
            self.assertEqual(cli.cmd_replay(args), 0)
            log = (self.root / "probe.csv").read_text()
            (self.root / "probe.csv").write_text(log + "2026-12-10T11:00:00Z,X,ok\n")
            self.assertEqual(cli.cmd_replay(args), 1)      # the log at hand is not the one that was signed
            (self.root / "probe.csv").unlink()
            self.assertEqual(cli.cmd_replay(args), 2)      # no log at hand, so nothing was worked out again


class JudgeTest(CaseworkHarness):
    """What a fresh reader of the live page found on 30 Dec."""

    def test_a_long_queue_of_write_ups_leaves_calls_for_the_investigator(self):
        # Ten write-ups to read and six calls. All six used to go to the reader, run after run.
        self.world.incidents = [quiet(f"u{day}", day) for day in range(10, 20)] + [NOVEMBER]
        self.assertGreater(self.go(budget=6), 0)
        self.assertEqual(len(self.bodies("READING")), 4)

    def test_only_flagged_windows_are_said_to_carry_a_claim(self):
        self.vendors = registry.parse(WITH_LOGS)
        flagged = {**api_outage("s1", 11), "name": TIMED}
        self.answers = {TIMED: self.answers[TIMED]}
        self.world.incidents = [NOVEMBER, flagged]
        self.run_once()
        asks = self.case()["evidence_request"]
        needs = next(place for place, ask in enumerate(asks) if "inside flagged windows" in ask)
        self.assertIn("  2026-12-11T10:00:00Z to 2026-12-11T11:00:00Z", asks[:needs])
        self.assertNotIn("  2026-12-11T14:00:00Z to 2026-12-11T16:00:00Z", asks[:needs])
        self.assertIn("  2026-12-11T14:00:00Z to 2026-12-11T16:00:00Z", asks[needs:])

    def test_a_command_for_old_logs_says_first_that_they_are_likely_gone(self):
        vendor = next(v for v in registry.load() if v.id == "vercel")
        window = [(at("2026-12-20T20:19:00Z"), at("2026-12-20T23:29:00Z"))]
        for now, first in (("2026-12-21T08:00:00Z", "Do this soon"), ("2026-12-30T08:00:00Z", "This is likely too late"),
                           ("2027-02-15T08:00:00Z", "These windows are too old")):
            assessment = mock.Mock()
            assessment.case.broad, assessment.case.measured_in = window, "minutes"
            assessment.decision.reasons, assessment.facts.now = ("CUSTOMER_LOGS_REQUIRED",), at(now)
            self.assertTrue(evidence_help.build(assessment, vendor)["steps"][0].startswith(first), now)


class RunsNotMinutesTest(ReplayHarness):
    def test_no_allowance_in_minutes_where_the_sla_counts_something_else(self):
        self.tenant.write_text('name = "T"\n[[subscription]]\nvendor = "github"\nplan = "Enterprise Cloud"\nuses = ["Actions"]\n')
        vendor = next(v for v in registry.load() if v.id == "github")
        self.assertIn("Actions", vendor.service_names)
        page = " ".join(quote.text for quote in vendor.quotes).encode()
        flagged = raw_incident(incident_id="act", components=("Actions",), resolved="2026-12-10T16:00:00Z", updates=[
            ("2026-12-10T10:00:00Z", "investigating", "Errors.", [("Actions", "operational", "major_outage")]),
            ("2026-12-10T16:00:00Z", "resolved", "Resolved.", [("Actions", "major_outage", "operational")])])

        def fetch(_policy, url, **_kwargs):
            body = page if url == vendor.sla_url else feed_bytes(flagged)
            return netpolicy.Fetched(url, url, 200, "", body, "0" * 64, 1, 1)
        self.world.fetch, self.vendors = fetch, (vendor,)
        self.run_once(with_model=False)
        case = self.case()
        self.assertNotEqual(case["measured_in"], "minutes")
        self.assertEqual([case["numbers"][key] for key in ("allowance_min", "uptime_at_upper_pct", "uptime_at_defensible_pct")],
                         [None] * 3)
        self.assertIsNone(case["seconds"]["allowance"])
        self.assert_exact("EVIDENCE_REQUEST")


class QueueTest(CaseworkHarness):
    def test_a_question_that_keeps_failing_does_not_starve_the_next_one(self):
        self.world.incidents = [NOVEMBER, quiet("bad", 12), quiet("good", 13)]
        self.script = {"bad": [None] * 20, "good": [[STOP]] * 3}
        for _ in range(3):
            self.go(budget=3)
        asked = [("bad: " in prompt, "good: " in prompt) for prompt in self.prompts]
        self.assertTrue(any(good for _bad, good in asked), asked)

    def test_a_case_refused_for_too_few_minutes_is_asked_about_when_a_window_was_missed(self):
        body = "The API failed from 08:00 to 10:00 UTC. It also failed from 11:00 to 11:20 UTC."
        self.world.incidents = [NOVEMBER, short_outage("s1", 11, body)]
        quote = {"service": "API", "severity": "unavailable", "start_quote": body, "end_quote": body}
        self.answers = {body: {"windows": [{**quote, "start_utc": "2026-12-11T11:00:00Z", "end_utc": "2026-12-11T11:20:00Z"}],
                               "cause": "unstated", "cause_quote": "", "audience": "all", "audience_quote": ""}}
        self.script = {"s1": windows_of("s1", {**quote, "start_utc": "2026-12-11T08:00:00Z",
                                               "end_utc": "2026-12-11T10:00:00Z"})}
        self.assertGreater(self.go(), 0)
        self.assertIn("propose_window", json.dumps(self.bodies("INVESTIGATION")[0][1]["goals"][0]["grant"]))
        self.assertEqual(self.cases()["acme/api/2026-12"]["outcome"], "EVIDENCE_REQUEST")
        self.assert_exact("EVIDENCE_REQUEST")

    def test_a_signed_finding_that_is_gone_holds_the_claim(self):
        self.world.incidents = [NOVEMBER, quiet("u1", 12)]
        self.script = {"u1": place("u1")}
        self.go()
        for path in self.stored():
            path.unlink()
        shutil.rmtree(self.data / "investigations")
        self.go(budget=0)
        vetoes = [body["code"] for _hash, body in self.bodies("VETO")]
        self.assertIn("STORED_FINDING_MISSING", vetoes)
        self.assertEqual(self.bodies("UNREAD")[-1][1]["incidents"], ["u1"])
        self.assertEqual({result.status for result in self.replay()}, {replay.EXACT})


if __name__ == "__main__":
    unittest.main()
