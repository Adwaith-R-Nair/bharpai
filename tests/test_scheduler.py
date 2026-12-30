"""How unattended runs start. GitHub's schedule did not fire in this repository's first
hours, so each run arms a timer workflow that starts the next one. These tests hold the
pieces that keep that chain honest and keep it from running away."""

import os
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
