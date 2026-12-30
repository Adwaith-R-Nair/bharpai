"""The investigator inside the run: one budget, signed findings, and decisions that still replay."""

import argparse
import itertools
import json
import random
import re
import unittest
from dataclasses import replace
from datetime import timedelta
from unittest import mock

from bharpai import casework, cli, derive, feeds, findings, gate, investigator, ledger, llm, planner, reader, registry
from bharpai import replay, run, writeups
from bharpai.bounds import UNATTRIBUTED
from tests.helpers import at, raw_incident
from tests.test_registry_clauses import GOOD
from tests.test_replay import WINDOW, ReplayHarness
from tests.test_review import PER_INCIDENT, vendor_from
from tests.test_review3 import api_outage
from tests.test_run import SLA_PAGE
from tests.test_unread import NOVEMBER, TIMED, short_outage

EXCLUDES = GOOD.replace('  [[vendor.scope]]', '''  [[vendor.quote]]
  key = "cause_exclusion"
  text = "not for faults of third parties"
  must_contain = ["third parties"]
  [[vendor.scope]]''', 1)
BLAMES = "The API was down. The cause was an outside network provider."
STOP = {"tool": "stop", "why": "done"}


def quiet(incident_id, day, body=BLAMES):
    """Two hours of trouble for which the feed names no product."""
    start, end = f"2026-12-{day:02d}T10:00:00Z", f"2026-12-{day:02d}T12:00:00Z"
    return raw_incident(incident_id=incident_id, name=f"Trouble {incident_id}", created=start, resolved=end,
                        components=(), updates=[(end, "resolved", body, [])])


def place(incident_id):
    """What a good agent does with an incident that names no product."""
    return [[{"tool": "read_update", "incident": incident_id, "n": 0, "why": "read it"},
             {"tool": "search_sla", "words": "third parties", "why": "look for an exclusion"}],
            [{"tool": "note_sentence", "source": incident_id, "quote": "The API was down", "about": "product",
              "service": "API"},
             {"tool": "note_sentence", "source": incident_id, "quote": "The cause was an outside network provider",
              "about": "outside_cause"}, STOP]]


def windows_of(incident_id, *windows):
    return [[*({"tool": "propose_window", "incident": incident_id, **window} for window in windows), STOP]]


class CaseworkHarness(ReplayHarness):
    """`script` maps an incident id to the agent's turns for it. None in a turn is a failed call."""

    def setUp(self):
        super().setUp()
        self.vendors = registry.parse(EXCLUDES)
        self.world.sla = SLA_PAGE + b"<p>This is not for faults of third parties.</p>"
        self.tenant.write_text(self.tenant.read_text().replace('["API"]', f'["API", "{UNATTRIBUTED}"]'))
        self.script, self.prompts = {}, []

    def ask(self, prompt, _schema):
        self.prompts.append(prompt)
        incident_id = re.search(r"^(\w+): .*\(\d+ updates\)$", prompt, re.MULTILINE).group(1)
        turns = self.script.get(incident_id, [])
        actions = turns.pop(0) if turns else [STOP]
        if actions is None:
            raise llm.LlmError("model call failed: HTTP 503")
        data = {"actions": actions}
        return llm.Reply(data, json.dumps(data), "fake", 10, 5, 1)

    def go(self, budget=12, with_model=True, root=None):
        """One run. Returns how many times the investigator called the model."""
        before = len(self.prompts)
        work = casework.Casework(root or self.data, self.trusted, generate=self.ask) if with_model else None
        self.run_once(with_model, investigate=work, reader_budget=budget)
        ledger.verify_file(self.data / "ledger.jsonl", self.trusted)
        return len(self.prompts) - before

    def bodies(self, kind):
        found = ledger.read(self.data / "ledger.jsonl")
        return [(receipt.hash, receipt.body()["body"]) for receipt in found if receipt.body()["kind"] == kind]

    def cases(self):
        found = json.loads((self.data / "site" / "cases.json").read_text())["cases"]
        return {case["id"]: case for case in found}

    def state(self):
        return json.loads((self.data / "state.json").read_text())

    def stored(self):
        return sorted((self.data / "findings").rglob("*.json"))


class RunTest(CaseworkHarness):
    def test_a_finding_is_signed_used_named_and_replayed(self):
        self.world.incidents = [NOVEMBER, quiet("u1", 12)]
        self.script = {"u1": place("u1")}
        self.assertEqual(self.go(), 2)
        (digest, body), = self.bodies("INVESTIGATION")
        self.assertEqual((body["case"], body["calls"], len(body["findings"])), ("acme/unattributed/2026-12", 2, 1))
        (_, decision), = self.bodies("DECISION")
        self.assertTrue(decision["exclusion_risk"])
        self.assertEqual(decision["outcome"], "EVIDENCE_REQUEST")
        named = [ref for ref in decision["readings"] if ref["by"] == "investigator"]
        self.assertEqual(named, [{"incident": "u1", "by": "investigator",
                                  "found": [{"sha256": body["findings"][0][1], "receipt": digest}]}])
        view = self.cases()["acme/unattributed/2026-12"]["investigation"]
        self.assertEqual(body["notes_sha256"], findings.digest(view["notes"]))
        self.assertIn("not for faults of third parties", self.prompts[1])     # this run's own SLA page
        self.assert_exact("EVIDENCE_REQUEST")

    def test_a_run_that_asks_nothing_new_signs_nothing_new(self):
        self.world.incidents = [NOVEMBER, quiet("u1", 12)]
        self.script = {"u1": place("u1")}
        self.assertEqual(self.go(), 2)
        signed = len(self.bodies("DECISION")), len(self.bodies("INVESTIGATION"))
        for _ in range(2):
            self.assertEqual(self.go(), 0)
            self.assertEqual((len(self.bodies("DECISION")), len(self.bodies("INVESTIGATION"))), signed)
            self.assertTrue(self.cases()["acme/unattributed/2026-12"]["investigation"]["goals"][0]["played_back"])
            self.assert_exact("EVIDENCE_REQUEST")

    def test_a_window_the_reader_did_not_get_widens_the_upper_bound(self):
        self.world.incidents = [NOVEMBER, short_outage("s1", 11, TIMED)]
        self.answers = {TIMED: None}                                          # the reader fails
        self.script = {"s1": windows_of("s1", WINDOW)}
        self.assertEqual(self.go(), 1)
        case = self.cases()["acme/api/2026-12"]
        self.assertEqual((case["seconds"]["strict"], case["seconds"]["upper"]), (600, 7800))
        self.assertEqual(case["outcome"], "EVIDENCE_REQUEST")
        self.assert_exact("EVIDENCE_REQUEST")

    def test_model_off_is_as_if_nothing_had_ever_been_found(self):
        self.world.incidents = [NOVEMBER, quiet("u1", 12), api_outage("q10", 10)]
        self.go(with_model=False)
        plain = [body for _, body in self.bodies("DECISION")]
        self.assertTrue(all(case["investigation"] is None for case in self.cases().values()))
        self.script = {"u1": place("u1")}
        self.go()
        self.assertTrue(any(body["exclusion_risk"] for _, body in self.bodies("DECISION")))
        self.go(with_model=False)
        changed = ("supersedes", "was", "inputs_sha256")
        again = [body for _, body in self.bodies("DECISION")][-1]
        first = next(body for body in plain if body["case"] == again["case"])
        self.assertEqual({k: v for k, v in again.items() if k not in changed},
                         {k: v for k, v in first.items() if k not in changed})

    def test_a_case_nobody_looked_into_shows_null(self):
        self.world.incidents = [NOVEMBER, quiet("u1", 12), short_outage("s1", 11)]     # s1 is refused
        self.assertEqual(self.go(budget=1), 0)                                          # the reader takes it
        self.assertEqual({case["outcome"] for case in self.cases().values()}, {"REFUSED", "EVIDENCE_REQUEST"})
        self.assertEqual([case["investigation"] for case in self.cases().values()], [None, None])
        self.assertEqual(self.bodies("INVESTIGATION"), [])

    def test_the_question_that_was_not_measured_is_not_asked(self):
        self.world.incidents = [NOVEMBER, api_outage("q10", 10)]
        self.assertEqual(self.go(), 0)
        self.assertEqual(self.cases()["acme/api/2026-12"]["outcome"], "CLAIM_READY")
        self.assertIsNone(self.cases()["acme/api/2026-12"]["investigation"])

    def test_a_doubt_stays_when_a_later_run_cannot_ask(self):
        self.world.incidents = [NOVEMBER, quiet("u1", 12)]
        self.script = {"u1": place("u1")}
        self.go()
        signed = len(self.bodies("DECISION"))
        # The SLA page now says something else about third parties, so the stored replies do not fit.
        self.world.sla += b"<p>No credit is due for third parties and their networks.</p>"
        self.assertEqual(self.go(budget=0), 0)
        self.assertEqual(self.bodies("DECISION")[-1][1]["exclusion_risk"], True)
        self.assert_exact("EVIDENCE_REQUEST")
        self.assertEqual(len(self.bodies("DECISION")), signed)

    def test_an_edit_by_the_vendor_drops_what_was_found_in_the_old_text(self):
        self.world.incidents = [NOVEMBER, quiet("u1", 12)]
        self.script = {"u1": place("u1")}
        self.go()
        self.world.incidents = [NOVEMBER, quiet("u1", 12, "The API was down. It was our own change.")]
        self.go()
        self.assertFalse(self.bodies("DECISION")[-1][1]["exclusion_risk"])
        self.assert_exact("EVIDENCE_REQUEST")


class BudgetTest(CaseworkHarness):
    def test_reader_and_investigator_share_one_count(self):
        self.world.incidents = [NOVEMBER, quiet("u1", 12), quiet("u2", 13), quiet("u3", 14)]
        for budget in range(9):
            with self.subTest(budget=budget):
                self.setUp()
                self.world.incidents = [NOVEMBER, quiet("u1", 12), quiet("u2", 13), quiet("u3", 14)]
                self.script = {name: place(name) for name in ("u1", "u2", "u3")}
                asked = self.go(budget=budget)
                read = self.bodies("RUN_FINISHED")[-1][1]
                reads = min(3, budget - budget // 3)       # a third is kept for the investigator
                self.assertEqual(asked, min(6, budget - reads))
                self.assertEqual((read["readings"], read["investigator_calls"]), (reads, asked))

    def test_one_gap_and_one_point_to_give_up(self):
        slept = []
        budget = writeups.Budget(9, gap_s=4.0, sleep=slept.append)
        self.assertTrue(budget.take())
        budget.answered(worked=True)
        self.assertTrue(budget.take())
        budget.answered(worked=False)
        self.assertTrue(budget.take())
        self.assertEqual([round(seconds) for seconds in slept], [4, 12])      # longer after a failure
        budget.failed_in_a_row = writeups.GIVE_UP
        self.assertEqual((budget.take(), budget.spent, budget.open), (False, 3, False))

    def test_readers_failures_count_towards_giving_up(self):
        self.world.incidents = [NOVEMBER, quiet("u1", 12), quiet("u2", 13), quiet("u3", 14)]
        self.answers = {"The API was down": None}
        self.assertEqual(self.go(), 0)
        self.assertEqual(self.bodies("RUN_FINISHED")[-1][1]["reading_failures"], 3)

    def test_the_command_connects_both_and_no_model_connects_neither(self):
        args = argparse.Namespace(data=str(self.data), keys=str(self.root / "none.json"), no_model=False,
                                  readings_from="", tenant=str(self.tenant), budget=3)
        with mock.patch("bharpai.run.run") as started, mock.patch.dict("os.environ", {llm.KEY_ENV: "x"}):
            cli.cmd_run(args)
            with_model = started.call_args.kwargs
            args.no_model = True
            cli.cmd_run(args)
        self.assertIsInstance(with_model["investigate"], casework.Casework)
        self.assertEqual((with_model["call_gap_s"], with_model["reader"]._min_interval), (reader.CALL_GAP_S, 0))
        self.assertEqual((started.call_args.kwargs["reader"], started.call_args.kwargs["investigate"]), (None, None))


class OrderTest(CaseworkHarness):
    def queue(self, stalled=None):
        kept = []

        def spy(jobs, _budget, _notes, _stalled):
            kept.extend(jobs)
            return [({}, {}, frozenset()) for _ in jobs]
        self.run_once(with_model=False, investigate=spy)
        return kept, [found.case.id for _place, found in casework.queue(kept, stalled or {})]

    def test_ready_first_then_the_nearest_deadline_and_never_a_refused_case(self):
        self.tenant.write_text(self.tenant.read_text().replace(f'"{UNATTRIBUTED}"', f'"{UNATTRIBUTED}", "Billing"'))
        november = raw_incident(incident_id="n2", name="Old trouble", created="2026-11-25T10:00:00Z",
                                resolved="2026-11-25T12:00:00Z", components=("Billing",), updates=[
                                    ("2026-11-25T10:00:00Z", "investigating", "x", [("Billing", "operational", "major_outage")])])
        first = raw_incident(incident_id="n0", name="First", created="2026-10-20T10:00:00Z",
                             resolved="2026-10-20T10:05:00Z", components=("Other",), updates=[])
        self.clock = at("2026-12-20T00:00:00Z")
        self.world.incidents = [first, november, quiet("u1", 12), api_outage("q10", 10)]
        jobs, order = self.queue()
        self.assertEqual(order, ["acme/api/2026-12", "acme/billing/2026-11", "acme/unattributed/2026-12"])
        self.assertIn("within 30 days", jobs[0][1])                        # the SLA text comes along
        self.assertFalse(hasattr(jobs[0][0], "sla_text"))                 # and is no part of the inputs
        self.assertEqual(self.queue({"acme/api/2026-12": "2026-12-20T00:00:00Z"})[1][-1], "acme/api/2026-12")

    def test_the_order_in_which_things_are_found_changes_nothing(self):
        hour = timedelta(hours=1)
        start = at("2026-12-10T10:00:00Z")
        pieces = [findings.Found({"API": [(start, start + hour)]}, ref={"sha256": "c", "receipt": "1"}),
                  findings.Found({"API": [(start + hour / 2, start + 2 * hour)], "DNS": [(start, start + hour)]},
                                 ref={"sha256": "a", "receipt": "2"}),
                  findings.Found(exclusion_risk=True, ref={"sha256": "b", "receipt": "3"})]
        joined = [findings.join(order) for order in itertools.permutations(pieces)]
        self.assertTrue(all(found == joined[0] for found in joined))
        self.assertEqual(joined[0].windows["API"], [(start, start + 2 * hour)])
        self.assertEqual((joined[0].exclusion_risk, joined[0].audience_risk), (True, False))
        self.assertEqual([ref["sha256"] for ref in joined[0].ref["found"]], ["a", "b", "c"])


class FailureTest(CaseworkHarness):
    def test_a_failure_in_the_middle_leaves_a_good_ledger_and_the_next_run_goes_on(self):
        self.world.incidents = [NOVEMBER, quiet("u1", 12)]
        first, second = place("u1")
        self.script = {"u1": [first, None, None, None, second]}
        self.assertEqual(self.go(), 4)
        self.assertEqual(self.cases()["acme/unattributed/2026-12"]["investigation"]["goals"][0]["stop"], "MODEL_FAILED")
        self.assertEqual(sorted(self.state()["stalled"]),
                         ["acme/unattributed/2026-12", "acme/unattributed/2026-12#place_incident:u1"])
        self.assert_exact("EVIDENCE_REQUEST")
        self.assertEqual(self.go(), 1)                                   # turn 1 is not asked again
        self.assertIn("THIS IS TURN 2", self.prompts[-1])
        self.assertEqual((self.state()["stalled"], len(self.stored())), ({}, 1))
        self.assertEqual(self.bodies("INVESTIGATION")[-1][1]["goals"][0]["played_back"], 1)
        self.assert_exact("EVIDENCE_REQUEST")

    def test_a_damaged_transcript_is_asked_again_and_does_not_stop_the_run(self):
        self.world.incidents = [NOVEMBER, quiet("u1", 12)]
        for damage in (lambda turn: turn.pop("model"), lambda turn: turn["answer"].update(note="\ud800"),
                       lambda turn: turn["answer"]["actions"][0].update(why="\ud800")):
            first, second = place("u1")
            self.script = {"u1": [first, None, None, None]}
            self.go()
            (path,) = (self.data / "investigations").rglob("*.json")
            stored = json.loads(path.read_text())
            damage(stored["turns"][0])
            path.write_text(json.dumps(stored))
            self.script = {"u1": [first, second]}
            self.assertEqual(self.go(), 2)
            self.assert_exact("EVIDENCE_REQUEST")
            path.unlink()

    def test_a_case_that_always_fails_does_not_starve_the_next_one(self):
        early = raw_incident(incident_id="n2", name="Trouble n2", created="2026-11-25T10:00:00Z",
                             resolved="2026-11-25T12:00:00Z", components=(), updates=[
                                 ("2026-11-25T12:00:00Z", "resolved", BLAMES, [])])
        first = raw_incident(incident_id="n0", name="First", created="2026-10-20T10:00:00Z",
                             resolved="2026-10-20T10:05:00Z", components=("Other",), updates=[])
        self.clock = at("2026-12-20T00:00:00Z")
        self.world.incidents = [first, early, quiet("u1", 12)]
        self.script = {"n2": [None] * 50, "u1": place("u1")}
        self.assertEqual(self.go(), 3)
        self.assertIsNone(self.cases()["acme/unattributed/2026-12"]["investigation"])
        self.go()
        self.assertEqual(self.cases()["acme/unattributed/2026-12"]["investigation"]["goals"][0]["stop"], "DONE")

    def test_a_run_that_breaks_off_before_signing_loses_no_reply(self):
        self.world.incidents = [NOVEMBER, quiet("u1", 12)]
        self.script = {"u1": place("u1")}
        for broken in ("bharpai.findings.Shelf.keep", "bharpai.run.case_view"):
            with mock.patch(broken, side_effect=RuntimeError("stopped")), self.assertRaises(RuntimeError):
                self.go()
        self.assertEqual(self.go(), 0)
        self.assertEqual(len(self.prompts), 2)
        self.assertTrue(self.bodies("DECISION")[-1][1]["exclusion_risk"])
        self.assert_exact("EVIDENCE_REQUEST")

    def test_a_second_buyer_uses_what_was_found_and_replays(self):
        self.world.incidents = [NOVEMBER, quiet("u1", 12)]
        self.script = {"u1": place("u1")}
        self.go()
        shared, self.data = self.data, self.root / "second"
        self.assertEqual(self.go(root=shared, budget=5), 0)
        self.assertEqual((self.bodies("INVESTIGATION"), self.stored()), ([], []))
        self.assertTrue(self.bodies("DECISION")[-1][1]["exclusion_risk"])
        # The reader of this harness keeps its answers beside each buyer; put them in one place.
        for path in (self.data / "readings").rglob("*.json"):
            (shared / "readings" / "acme" / path.name).write_text(path.read_text())
        _run, results = replay.replay(self.data, self.vendors, self.trusted, shared)
        self.assertEqual([result.status for result in results], [replay.EXACT], results)


class ForgeryTest(CaseworkHarness):
    def setUp(self):
        super().setUp()
        self.world.incidents = [NOVEMBER, short_outage("s1", 11, TIMED)]
        self.answers = {TIMED: None}
        self.script = {"s1": windows_of("s1", WINDOW)}
        self.go()
        (self.path,) = self.stored()
        self.kept = self.path.read_text()

    def forge(self, edit, sign_with=None, naming=None):
        """Change the file, and sign for it when a key is given. Returns the hash of what it says."""
        stored = json.loads(self.kept)
        edit(stored["record"])
        sha256 = findings.digest(stored["record"])
        if sign_with is not None:
            book = ledger.Ledger(self.root / "forged.jsonl", sign_with)
            receipt = book.append("INVESTIGATION", "2026-12-30T00:00:00Z", "x",
                                  {"vendor": "acme", "findings": [naming or ["s1", sha256]]})
            (self.root / "forged.jsonl").unlink()
            stored["receipt"] = json.loads(receipt.line())
        self.path.write_text(json.dumps(stored))
        return sha256

    def test_replay_catches_a_changed_forged_or_missing_file(self):
        self.assert_exact("EVIDENCE_REQUEST")

        def wider(record):
            record["says"]["end"] = "2026-12-11T23:00:00Z"
        stranger = ledger.load_private_key(ledger.generate_seed_b64())
        ours = ledger.load_private_key()
        for edit, options, word in (
                (wider, {}, "does not name it"), (wider, {"sign_with": ours}, "does not match its hash"),
                # The words are the right ones here, and only the signature beside them is wrong.
                (lambda record: None, {"sign_with": stranger}, "no good signed receipt"),
                (lambda record: None, {"sign_with": ours, "naming": ["s1", "0" * 64]}, "does not name it"),
                (lambda record: None, {"sign_with": ours, "naming": ["n1", "0" * 64]}, "does not name it"),
                (lambda record: None, {"sign_with": ours}, "readings: signed"),       # another receipt than the one named
                (lambda record: record.update(incident="n1"), {"sign_with": ours}, "about another incident")):
            self.forge(edit, **options)
            status, why = self.one_result()
            self.assertEqual((status, word in why), (replay.DIFFERS, True), why)
        for text in ("", "[]", '{"record": "\\ud800"}', '{"record": {"vendor": "\\ud800"}, "sha256": 1}'):
            self.path.write_text(text)
            self.assertEqual(self.one_result()[0], replay.DIFFERS, text)
        self.path.unlink()
        self.assertEqual(self.one_result()[0], replay.DIFFERS)
        self.path.write_text(self.kept)
        self.assert_exact("EVIDENCE_REQUEST")

    def test_even_our_own_signature_does_not_carry_words_the_vendor_did_not_write(self):
        """The holder of the key signs a finding, a decision that rests on it, and the hash of both."""
        for edit in (lambda record: record["says"].update(end="2026-12-11T23:00:00Z"),
                     lambda record: record["says"].update(end_quote="until 23:00 UTC", end="2026-12-11T23:00:00Z"),
                     lambda record: record.update(kind="free_plan_only", says={"quote": "only free plans"}),
                     lambda record: record.update(kind="outside_cause", says={"quote": 5}),
                     lambda record: record.update(kind="claim", says={"outcome": "CLAIM_READY"})):
            sha256 = self.forge(edit, sign_with=ledger.load_private_key())
            shelf = findings.Shelf(self.data / "findings", self.trusted)
            incident = run.Store(self.data).read_snapshot("acme", "s1", json.loads(self.kept)["record"]["incident_hash"])
            moved = shelf._path(incident, sha256)
            self.path.rename(moved)
            with self.assertRaises(findings.FindingError):
                shelf.load(self.vendors[0], incident, sha256)
            good, bad = shelf.about(self.vendors[0], incident, investigator.PROMPT_VERSION)
            self.assertEqual((good, len(bad)), ([], 1))
            receipt = ledger.parse_line(json.dumps(json.loads(moved.read_text())["receipt"]), 1).hash
            whole = (self.data / "ledger.jsonl").read_text()
            self.lie(readings=[{"incident": "s1", "by": "investigator", "found": [{"sha256": sha256, "receipt": receipt}]}])
            status, why = self.one_result()
            self.assertEqual((status, "the stored" in why), (replay.DIFFERS, True), why)
            (self.data / "ledger.jsonl").write_text(whole)
            moved.unlink()

    def test_the_next_run_refuses_a_forged_file_and_mends_it(self):
        self.forge(lambda record: record["says"].update(end="2026-12-11T23:00:00Z"))
        self.assertEqual(self.go(), 0)                                 # the stored replies are enough
        self.assertEqual(self.bodies("INVESTIGATION")[-1][1]["calls"], 0)
        self.assertEqual(self.cases()["acme/api/2026-12"]["seconds"]["upper"], 7800)
        self.assert_exact("EVIDENCE_REQUEST")

    def test_a_forged_file_that_nothing_mends_is_recorded_and_not_used(self):
        stray = self.path.with_name(self.path.name.replace(self.path.name.split(".")[2], "0" * 16))
        stray.write_text(self.kept.replace("14:00:00Z", "11:00:00Z"))
        self.go()
        vetoes = [body for _, body in self.bodies("VETO") if body["code"] == "STORED_FINDING_REFUSED"]
        self.assertEqual([(body["vendor"], body["incident"]) for body in vetoes], [("acme", "s1")])
        self.assertEqual(self.cases()["acme/api/2026-12"]["seconds"]["upper"], 7800)

    def test_a_copy_under_another_name_is_not_a_second_finding(self):
        self.path.with_name(self.path.name.replace(self.path.name.split(".")[2], "0" * 16)).write_text(self.kept)
        signed = len(self.bodies("DECISION"))
        self.go()
        self.assertEqual(len(self.bodies("DECISION")), signed)
        self.assert_exact("EVIDENCE_REQUEST")

    def test_a_changed_transcript_cannot_put_in_a_window_the_vendor_did_not_write(self):
        (transcript,) = (self.data / "investigations").rglob("*.json")
        kept = json.loads(transcript.read_text())
        for change in ({"end_utc": "2026-12-11T23:00:00Z"},
                       {"end_utc": "2026-12-11T23:00:00Z", "end_quote": "until 23:00 UTC"},
                       {"start_utc": "2026-12-11T10:00:00Z", "start_quote": "2026-12-11T10:00:00Z"}):
            forged = json.loads(json.dumps(kept))
            forged["turns"][0]["answer"]["actions"][0].update(change)
            transcript.write_text(json.dumps(forged))
            self.path.unlink(missing_ok=True)                          # and the signed finding is gone too
            self.go(budget=0)
            case = self.cases()["acme/api/2026-12"]
            self.assertEqual((case["seconds"]["upper"], self.stored()), (600, []), change)
            self.assertNotEqual(case["outcome"], gate.CLAIM_READY)
            self.assert_exact(case["outcome"])


class Hostile:
    """A finding that lies in every way the seam allows, and in some it does not."""
    outcome, strict, broad, deadline, covered = "CLAIM_READY", 10**9, 10**9, "2099-01-01T00:00:00Z", True

    def __init__(self, rng, incident):
        self.windows, self.accepted = {}, []
        for _ in range(rng.randrange(4)):
            start = incident.created_at + timedelta(minutes=rng.randrange(-60_000, 60_000))
            name = rng.choice(["API", "Billing", "Edge - Mumbai", UNATTRIBUTED, "CLAIM_READY", ""])
            self.windows.setdefault(name, []).append((start, start + timedelta(minutes=rng.randrange(1, 50_000))))
        self.exclusion_risk, self.audience_risk = rng.random() < 0.2, rng.random() < 0.2
        self.ref = {"found": [], "outcome": "CLAIM_READY"}


class OnlyDoubtTest(CaseworkHarness):
    """Whatever comes back from the investigator, no case becomes ready and no deadline moves."""

    def test_through_derive_with_random_and_hostile_findings(self):
        rng = random.Random(11)
        ready = moved = 0
        self.world.incidents = [NOVEMBER, quiet("u1", 12)]
        jobs = []
        self.run_once(with_model=False, investigate=lambda given, *_: jobs.extend(given) or [({}, {}, frozenset()) for _ in given])
        base = jobs[0][0]
        per_incident = vendor_from(PER_INCIDENT)
        for _ in range(1500):
            raw = []
            for n in range(rng.randrange(1, 5)):
                day, name = rng.randrange(1, 28), rng.choice(["API", "Billing", None])
                minutes = rng.randrange(1, 300)
                start = at(f"2026-12-{day:02d}T10:00:00Z")
                end = start + timedelta(minutes=minutes)
                changes = [(name, "operational", rng.choice(["major_outage", "partial_outage"]))] if name else []
                raw.append(raw_incident(incident_id=f"i{n}", created=feeds.iso(start), resolved=feeds.iso(end),
                                        components=(name,) if name else (),
                                        updates=[(feeds.iso(start), "investigating", "x", changes)]))
            held = tuple(feeds.parse_feed("acme", json.dumps({"incidents": raw}).encode()).incidents)
            vendor = rng.choice([base.vendor, per_incident])
            inputs = replace(base, vendor=vendor, incidents=held, now=rng.choice(
                [base.now, at("2027-01-10T00:00:00Z"), at("2027-03-10T00:00:00Z")]))
            before = {found.case.id: found for found in derive.assess(inputs)}
            lies = {incident.id: Hostile(rng, incident) for incident in held}
            lies["not-an-incident"] = Hostile(rng, held[0])
            after = {found.case.id: found for found in derive.assess(replace(inputs, findings=lies))}
            self.assertLessEqual(set(before), set(after))
            for case_id, new in after.items():
                old = before.get(case_id)
                if old is None:
                    self.assertNotEqual(new.decision.outcome, gate.CLAIM_READY)
                    continue
                ready += old.decision.outcome == gate.CLAIM_READY
                moved += old.decision.reasons != new.decision.reasons
                if old.decision.outcome != gate.CLAIM_READY:
                    self.assertNotEqual(new.decision.outcome, gate.CLAIM_READY)
                self.assertEqual((old.deadline, old.eligible_at, old.facts.strict_s, old.facts.broad_s, old.facts.covered,
                                  old.decision.defensible_s),
                                 (new.deadline, new.eligible_at, new.facts.strict_s, new.facts.broad_s, new.facts.covered,
                                  new.decision.defensible_s))
        self.assertGreater(ready, 50)
        self.assertGreater(moved, 50)

    def test_through_whole_runs(self):
        # The first list holds a ready case, so it may stay ready. In the second nothing is ready.
        ready_one = [NOVEMBER, quiet("u1", 12), api_outage("q10", 10)]
        for seed in range(12):
            rng = random.Random(seed)
            self.world.incidents = ready_one if seed % 2 else [NOVEMBER, quiet("u1", 12), short_outage("s1", 11)]
            self.data = self.root / f"plain{seed}"
            self.run_once(with_model=False)
            plain = self.cases()
            self.assertEqual(any(case["outcome"] == gate.CLAIM_READY for case in plain.values()), bool(seed % 2))
            self.data = self.root / f"hostile{seed}"
            self.run_once(with_model=False, investigate=lambda jobs, *_: [
                ({incident.id: Hostile(rng, incident) for incident in inputs.incidents}, {}, frozenset()) for inputs, _ in jobs])
            ledger.verify_file(self.data / "ledger.jsonl", self.trusted)
            for case_id, case in self.cases().items():
                if case["outcome"] == gate.CLAIM_READY:
                    self.assertEqual(plain[case_id]["outcome"], gate.CLAIM_READY)
                if case_id in plain:
                    self.assertEqual(case["deadline"], plain[case_id]["deadline"])

    def test_a_ready_case_can_only_lose(self):
        self.world.incidents = [NOVEMBER, api_outage("q10", 10)]
        self.go(with_model=False)
        self.assert_exact("CLAIM_READY")
        doubt = findings.Found(exclusion_risk=True, ref={"found": []})
        self.run_once(with_model=False, investigate=lambda jobs, *_: [({"q10": doubt}, {}, frozenset()) for _ in jobs])
        self.assertEqual(self.first_reason()[0], "EVIDENCE_REQUEST")


class PlannedOnlyTest(unittest.TestCase):
    def test_a_list_of_waiting_questions_is_not_shown(self):
        def view(*goals):
            return {"goals": [{"replies": replies, "stop": stop} for replies, stop in goals]}
        for nothing in ((), ((0, "OUT_OF_BUDGET"),), ((0, "FOR_THE_BUYER"), (0, "NOT_ASKED")), ((0, "MODEL_FAILED"),)):
            self.assertIsNone(casework.shown(view(*nothing)), nothing)
        self.assertIsNotNone(casework.shown(view((1, "OUT_OF_BUDGET"))))
        self.assertIsNotNone(casework.shown(view((0, "SETTLED_BY_CODE"))))
        self.assertNotIn(planner.CHECK_CAUSE, investigator.DEFAULT_KINDS)


if __name__ == "__main__":
    unittest.main()
