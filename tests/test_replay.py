"""Every decision can be worked out again from what was stored, with no network and no model."""

import argparse
import json
import unittest
from datetime import timedelta
from unittest import mock

from bharpai import cli, derive, ledger, llm, netpolicy, reader, registry, replay, run
from tests.helpers import raw_incident, rewrite_ledger
from tests.test_registry_clauses import GOOD
from tests.test_review3 import FINE, RunHarness, api_outage
from tests.test_unread import NOVEMBER, TIMED, short_outage

WINDOW = {"service": "API", "start_utc": "2026-12-11T14:00:00Z", "end_utc": "2026-12-11T16:00:00Z",
          "severity": "unavailable", "start_quote": "Between 14:00 and 16:00 UTC",
          "end_quote": "Between 14:00 and 16:00 UTC"}


class ReplayHarness(RunHarness):
    def setUp(self):
        super().setUp()
        self.data = self.root / "data"
        self.answers = {TIMED: {**FINE, "windows": [WINDOW]}}
        self.logs = []

    def generate(self, prompt, _schema):
        answer = next((found for text, found in self.answers.items() if text in prompt), FINE)
        if answer is None:
            raise llm.LlmError("model call failed: HTTP 503")
        return llm.Reply(answer, json.dumps(answer, indent=2), llm.model_name(), 10, 5, 1)

    def run_once(self, with_model=True, **more):
        rd = None
        if with_model:
            rd = reader.GeminiReader(self.data / "readings", generate=self.generate, min_interval_s=0,
                                     trusted=self.trusted)
        self.clock += timedelta(hours=1)
        run.run(self.data, self.tenant, now=self.clock, fetch=self.world.fetch, registry=self.vendors,
                reader=rd, log=lambda _line: None, **more)

    def replay(self):
        """No network and no model: both doors are nailed shut while the replay runs."""
        shut = mock.Mock(side_effect=AssertionError("replay must not call out"))
        with mock.patch.object(netpolicy, "fetch", shut), mock.patch.object(llm, "_post", shut), \
                mock.patch.object(llm, "generate", shut), mock.patch("socket.socket", shut):
            _run_id, results = replay.replay(self.data, self.vendors, self.trusted, logs=self.logs)
        return results

    def assert_exact(self, *outcomes):
        results = self.replay()
        self.assertEqual([(r.status, r.why) for r in results], [(replay.EXACT, ())] * len(results))
        self.assertEqual(tuple(r.outcome for r in results), outcomes)

    def lie(self, **changes):
        """The holder of the signing key signs a decision that its own inputs do not support."""
        rewrite_ledger(self.data / "ledger.jsonl",
                       lambda kind, body: body.update(changes) if kind == "DECISION" else None)

    def one_result(self):
        results = self.replay()
        self.assertEqual(len(results), 1)
        return results[0].status, " ".join(results[0].why)


class ReplayTest(ReplayHarness):
    def test_a_decision_with_a_model_reading_replays_exactly(self):
        self.world.incidents = [NOVEMBER, short_outage("s1", 11, TIMED)]
        self.run_once()
        self.assertEqual(self.first_reason(), ("EVIDENCE_REQUEST", "BREACH_ONLY_AT_UPPER_BOUND"))
        self.assert_exact("EVIDENCE_REQUEST")
        # Runs later the decision still stands, and it replays at the time it was signed.
        self.run_once()
        self.assert_exact("EVIDENCE_REQUEST")

    def test_a_claim_with_the_buyers_log_replays_when_the_log_is_at_hand(self):
        log = "\n".join(f"2026-12-10T10:{m:02d}:00Z,https://t.example/health,fail" for m in range(0, 50))
        (self.root / "probe.csv").write_text(log + "\n")
        self.tenant.write_text(self.tenant.read_text() + 'evidence = "probe.csv"\nevidence_for = ["API"]\n')
        self.run_once()
        status, why = self.one_result()
        self.assertEqual(status, replay.SKIPPED)
        self.assertIn("log that is not here", why)
        self.logs = [self.root / "probe.csv"]
        self.assert_exact("CLAIM_READY")

    def test_awkward_feeds_replay_too(self):
        # One incident leaves the feed while still open, then the feed goes down, then a write-up fails.
        still_open = raw_incident(incident_id="o1", created="2026-12-28T10:00:00Z", resolved=None, components=("API",),
                                  updates=[("2026-12-28T10:00:00Z", "investigating", "Errors.",
                                            [("API", "operational", "partial_outage")])])
        self.world.incidents = [NOVEMBER, still_open]
        self.run_once()
        self.assert_exact("EVIDENCE_REQUEST")
        self.world.incidents = [NOVEMBER, short_outage("s1", 11, TIMED)]
        self.answers = {TIMED: None}
        self.run_once()
        self.assertEqual(self.case()["incidents"][0]["id"], "s1")
        self.assert_exact("EVIDENCE_REQUEST")
        self.world.feed_down = True
        self.run_once(with_model=False)
        self.assertFalse(self.case()["history_complete"])
        self.assert_exact("EVIDENCE_REQUEST")

    def test_an_unread_write_up_outside_the_case_replays(self):
        elsewhere = raw_incident(incident_id="s2", name="Trouble", created="2026-12-12T16:30:00Z",
                                 resolved="2026-12-12T16:30:00Z", components=(),
                                 updates=[("2026-12-12T16:30:00Z", "resolved", TIMED, [])])
        self.world.incidents = [NOVEMBER, short_outage("s1", 10), elsewhere]
        self.answers = {TIMED: None}
        self.run_once()
        self.assertEqual(self.first_reason(), ("EVIDENCE_REQUEST", "WRITEUP_UNREAD"))
        self.assert_exact("EVIDENCE_REQUEST")

    def test_a_signed_decision_its_inputs_do_not_support_is_caught(self):
        self.world.incidents = [api_outage("q10", 10)]
        self.run_once()
        self.assert_exact("CLAIM_READY")
        for changes, word in (({"outcome": "REFUSED"}, "outcome"), ({"strict_s": 3601}, "strict_s"),
                              ({"reasons": ["ADMITTED_BREACH"]}, "reasons"), ({"credit_pct": 25}, "credit_pct"),
                              ({"incidents": []}, "incidents"), ({"inputs_sha256": "0" * 64}, "inputs_sha256")):
            kept = (self.data / "ledger.jsonl").read_text()
            self.lie(**changes)
            status, why = self.one_result()
            self.assertEqual(status, replay.DIFFERS, changes)
            self.assertIn(f"{word}: signed", why)
            (self.data / "ledger.jsonl").write_text(kept)

    def test_changed_or_missing_evidence_is_caught(self):
        self.world.incidents = [NOVEMBER, short_outage("s1", 11, TIMED)]
        self.run_once()
        for pattern, word in (("snapshots/acme/s1.*.json", "snapshot"), ("snapshots/acme/n1.*.json", "snapshot"),
                              ("readings/acme/s1.*.json", "stored reading")):
            path = next(self.data.glob(pattern))
            kept = path.read_text()
            path.write_text(kept.replace("16:00", "17:00").replace("Other", "Changed"))
            status, why = self.one_result()
            self.assertEqual(status, replay.DIFFERS, pattern)
            self.assertIn(word, why)
            path.unlink()
            self.assertEqual(self.one_result()[0], replay.DIFFERS, pattern)
            path.write_text(kept)
        self.assert_exact("EVIDENCE_REQUEST")

    def test_older_decisions_are_named_as_too_old_and_not_as_different(self):
        self.world.incidents = [api_outage("q10", 10)]
        self.run_once()
        self.vendors = registry.parse(GOOD.replace("credit_pct = 10", "credit_pct = 10\n  # same"))
        self.assert_exact("CLAIM_READY")            # a comment is not a change
        with mock.patch.object(derive, "RULES", derive.RULES + 1):
            status, why = self.one_result()
        self.assertEqual((status, "made under rules" in why), (replay.SKIPPED, True))
        self.vendors = registry.parse(GOOD.replace('"Edge - *"', '"Edge *"'))
        status, why = self.one_result()
        self.assertEqual((status, "registry entry" in why), (replay.SKIPPED, True))
        self.vendors = registry.parse(GOOD)
        rewrite_ledger(self.data / "ledger.jsonl", lambda _kind, body: body.pop("inputs_sha256", None))
        status, why = self.one_result()
        self.assertEqual((status, "before decisions named their inputs" in why), (replay.SKIPPED, True))

    def test_a_ledger_from_before_all_this_goes_on_and_then_replays(self):
        self.world.incidents = [api_outage("q10", 10)]
        self.run_once(with_model=False)
        new = ("inputs_sha256", "rules", "registry_entry_sha256", "readings", "unread", "state_sha256",
               "coverage_start", "frozen", "subscriptions")

        def older(kind, body):
            for name in new:
                if not (kind == "RUN_FINISHED" and name == "readings"):
                    body.pop(name, None)
        rewrite_ledger(self.data / "ledger.jsonl", older)
        state = json.loads((self.data / "state.json").read_text())
        state["cases"]["acme/api/2026-12"]["fingerprint"] = "what the older version worked out"
        (self.data / "state.json").write_text(json.dumps(state))
        self.assertEqual(self.one_result()[0], replay.SKIPPED)
        self.run_once(with_model=False)
        self.assert_exact("CLAIM_READY")
        decisions = [body for body in (r.body() for r in ledger.read(self.data / "ledger.jsonl"))
                     if body["kind"] == "DECISION"]
        self.assertEqual([d["body"]["was"] for d in decisions], [None, "CLAIM_READY"])

    def test_the_receipts_of_a_run_that_broke_off_are_not_in_force(self):
        self.world.incidents = [api_outage("q10", 10)]
        self.run_once()
        self.world.incidents = [api_outage("q10", 10), api_outage("q12", 12)]
        with mock.patch("bharpai.run.case_view", side_effect=RuntimeError("stopped")):
            with self.assertRaises(RuntimeError):
                self.run_once()
        self.assert_exact("CLAIM_READY")

    def test_the_command_exits_non_zero_on_a_difference_and_when_nothing_was_checked(self):
        self.world.incidents = [api_outage("q10", 10)]
        self.run_once()
        keys = self.root / "keys.json"
        keys.write_text(json.dumps({"keys": [{"id": key_id, "alg": "ed25519", "public": public}
                                             for key_id, public in self.trusted.items()]}))
        args = argparse.Namespace(data=str(self.data), keys=str(keys), readings_from="", tenant=str(self.tenant))

        def command():
            with mock.patch("bharpai.registry.load", return_value=self.vendors), mock.patch("sys.stderr"), \
                    mock.patch("builtins.print") as said:
                return cli.cmd_replay(args), "\n".join(str(call.args[0]) for call in said.call_args_list)
        code, said = command()
        self.assertEqual(code, 0)
        self.assertIn("1 replayed exactly", said)
        self.lie(strict_s=1)
        code, said = command()
        self.assertEqual(code, 1)
        self.assertIn("strict_s: signed 1, worked out again 3600", said)
        self.lie(rules=0)
        self.assertEqual(command()[0], 2)


class DecisionReceiptTest(ReplayHarness):
    """What a DECISION receipt names, so that the replay has something to stand on."""

    def test_it_names_the_reading_receipts_it_used_and_hashes_its_inputs(self):
        self.world.incidents = [NOVEMBER, short_outage("s1", 11, TIMED)]
        self.run_once()
        bodies = [(r.hash, r.body()) for r in ledger.read(self.data / "ledger.jsonl")]
        signed = {body["body"]["incident"]: digest for digest, body in bodies if body["kind"] == "READING"}
        decision = next(body["body"] for _digest, body in bodies if body["kind"] == "DECISION")
        self.assertEqual([(ref["incident"], ref["by"], ref["receipt"]) for ref in decision["readings"]],
                         [("s1", "reader", signed["s1"])])
        self.assertEqual(len(decision["inputs_sha256"]), 64)


class RunCommandTest(ReplayHarness):
    def test_the_run_command_gives_the_reader_the_keys_and_the_signed_hashes(self):
        """A stored answer is only used again when a trusted key signed for it, so the reader must
        be told which keys those are, and what the ledgers at hand say about older answers."""
        self.world.incidents = [NOVEMBER, short_outage("s1", 11, TIMED)]
        self.run_once()
        args = argparse.Namespace(data=str(self.root / "other"), keys=str(self.root / "none.json"), no_model=False,
                                  readings_from=str(self.data), tenant=str(self.tenant), budget=3)
        with mock.patch("bharpai.run.run") as started, mock.patch.dict("os.environ", {llm.KEY_ENV: "x"}):
            self.assertEqual(cli.cmd_run(args), 0)
        rd = started.call_args.kwargs["reader"]
        incident = run.Store(self.data).read_snapshot("acme", "s1", next(iter(rd._signed))[1])
        self.assertEqual(rd._trusted, self.trusted)
        self.assertTrue(rd.cached(incident))
        rd._trusted = {}
        self.assertFalse(rd.cached(incident))


class InvestigatorSeamTest(ReplayHarness):
    def test_a_finding_widens_the_upper_bound_and_makes_no_claim(self):
        """A finding can widen the upper bound. It cannot make a claim, and it spends the shared budget."""
        self.world.incidents = [NOVEMBER, short_outage("s1", 11, "Errors.")]
        seen = []

        def investigate(inputs, assessments, budget, record):
            seen.append((budget.spent, budget.open, assessments[0].decision.outcome))
            budget.spend(worked=True)
            record("INVESTIGATION", {"case": assessments[0].case.id})
            incident = next(i for i in inputs.incidents if i.id == "s1")
            start = incident.created_at
            found = reader.Reading(windows={"API": [(start, start + timedelta(hours=5))]}, ref={"receipt": "x"})
            return {"s1": found}
        self.run_once(investigate=investigate, reader_budget=2)
        self.assertEqual(seen, [(1, True, "REFUSED")])
        self.assertEqual(self.first_reason(), ("EVIDENCE_REQUEST", "BREACH_ONLY_AT_UPPER_BOUND"))
        self.assertEqual(self.case()["seconds"]["strict"], 600)
        status, why = self.one_result()
        self.assertEqual((status, "investigator" in why), (replay.SKIPPED, True))


if __name__ == "__main__":
    unittest.main()
