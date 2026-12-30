"""How unattended runs start. GitHub's schedule did not fire in this repository's first
hours, so each run arms a timer workflow that starts the next one. These tests hold the
pieces that keep that chain honest and keep it from running away."""

import os
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from bharpai import run

ROOT = Path(__file__).resolve().parent.parent
WATCH = (ROOT / ".github" / "workflows" / "watch.yml").read_text(encoding="utf-8")
TICK = (ROOT / ".github" / "workflows" / "tick.yml").read_text(encoding="utf-8")


class TriggerNameTest(unittest.TestCase):
    def name(self, **env):
        clean = {k: v for k, v in os.environ.items() if k not in ("BHARPAI_TRIGGER", "GITHUB_EVENT_NAME")}
        with mock.patch.dict(os.environ, {**clean, **env}, clear=True):
            return run.trigger_name()

    def test_a_laptop_run_is_local(self):
        self.assertEqual(self.name(), "local")

    def test_github_names_the_event(self):
        self.assertEqual(self.name(GITHUB_EVENT_NAME="schedule"), "schedule")
        self.assertEqual(self.name(GITHUB_EVENT_NAME="workflow_dispatch", BHARPAI_TRIGGER=""), "workflow_dispatch")

    def test_only_the_exact_word_names_the_timer(self):
        self.assertEqual(self.name(GITHUB_EVENT_NAME="workflow_dispatch", BHARPAI_TRIGGER="timer"), "timer")
        # Nothing else typed into that variable can dress a run up as something it was not.
        self.assertEqual(self.name(GITHUB_EVENT_NAME="push", BHARPAI_TRIGGER="schedule"), "push")


class WorkflowTest(unittest.TestCase):
    def test_a_run_is_called_timer_only_when_the_tick_workflow_started_it(self):
        self.assertIn("github.event_name == 'workflow_dispatch' && inputs.by == 'timer' && 'timer' || ''", WATCH)
        self.assertIn("gh workflow run watch.yml", TICK)
        self.assertIn("-f by=timer", TICK)

    def test_every_run_arms_the_next_one_even_when_it_failed(self):
        arm = WATCH.split("- name: Arm the timer for the next run", 1)[1]
        self.assertIn("if: always()", arm.split("run:", 1)[0])
        self.assertIn("gh workflow run tick.yml", arm)

    def test_a_replay_difference_is_loud_and_costs_no_receipt(self):
        order = [WATCH.index(name) for name in (
            "- name: Commit the receipts", "- name: Work every decision out again", "- name: Assemble the static site",
            "- name: Arm the timer for the next run", "- name: Fail the run if a decision did not come out as signed")]
        self.assertEqual(order, sorted(order))
        step = WATCH[order[1]:order[2]]
        self.assertIn("continue-on-error: true", step)
        self.assertIn("timeout-minutes: 3", step)
        self.assertIn("if: always() && steps.replay.outcome == 'failure'", WATCH[order[4]:])
        script = textwrap.dedent(step.split("run: |\n", 1)[1])
        for codes, want, word in (({"data": 0, "sample": 0}, 0, ""), ({"data": 1, "sample": 0}, 1, "::error"),
                                  ({"data": 0, "sample": 1}, 1, "::error"), ({"data": 2, "sample": 2}, 0, "::warning"),
                                  ({"data": 2, "sample": 1}, 1, "::error")):
            with tempfile.TemporaryDirectory() as folder:
                fake = Path(folder, "python")
                fake.write_text("#!/bin/sh\ncase \"$*\" in\n" + "".join(
                    f"  *'--data _ledger/{buyer} '*) echo report {buyer}; exit {code};;\n"
                    for buyer, code in codes.items()) + "esac\n")
                fake.chmod(0o755)
                done = subprocess.run(["bash", "-e", "-c", script], cwd=folder, capture_output=True, text=True, env={
                    "PATH": f"{folder}:{os.environ['PATH']}", "BUYERS": "data sample",
                    "GITHUB_STEP_SUMMARY": str(Path(folder, "summary.md"))})
                self.assertEqual(done.returncode, want, (codes, done.stderr))
                self.assertIn(word, done.stdout)
                self.assertEqual("::" in done.stdout, bool(word))
                self.assertIn("report sample", Path(folder, "summary.md").read_text())   # both are always tried

    def test_the_timer_waits_without_a_runner_and_there_is_only_one(self):
        nxt = TICK.split("\n  next:", 1)[1].split("\n  backstop:", 1)[0]
        self.assertIn("environment: half-hour-timer", nxt)
        self.assertRegex(nxt, r"concurrency:\n      group: tick-next\n      cancel-in-progress: true")

    def test_a_lost_timer_cannot_stop_the_agent_for_good(self):
        back = TICK.split("\n  backstop:", 1)[1]
        self.assertIn("environment: ninety-minute-timer", back)
        # It must not share the half-hour timer's group, or the next timer would cancel it.
        self.assertNotIn("concurrency", back)
        # It looks at runs that succeeded, and stays quiet while the chain is alive.
        self.assertIn("--status success", back)
        guard, start = back.index("-lt 2700"), back.index("gh workflow run watch.yml")
        self.assertLess(guard, start)
        self.assertIn("exit 0", back[guard:start])
        self.assertIn("-f by=timer", back)
        # While runs keep failing the chain is alive, so it also looks at runs that merely began.
        # Without this every failed run would add one more run 90 minutes later.
        self.assertLess(back.index("-lt 1500"), back.index("--status success"))

    def test_the_timer_cannot_chase_its_own_tail(self):
        # With the wait timer missing, the tick job would start at once. It must then start nothing.
        self.assertIn('if [ "$age" -lt 1500 ]', TICK)
        guard, start = TICK.index('-lt 1500'), TICK.index("gh workflow run watch.yml")
        self.assertLess(guard, start)
        self.assertIn("exit 0", TICK[guard:start])

    def test_the_page_has_words_for_a_timer_started_run(self):
        script = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn('timer: "the agent\'s own half-hour timer"', script)


if __name__ == "__main__":
    unittest.main()
