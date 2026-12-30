"""The screen for a buyer's own GitHub Actions runs. Made-up runs, not real ones."""

import argparse
import contextlib
import io
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from bharpai import actions_check, cli, evidence_help
from tests.test_boundaries import SRC, imports_of
from tests.test_measure import GITHUB, github_case

WINDOW = "2026-12-10T09:55:00Z..2026-12-10T14:00:00Z"
PERIOD = "2026-10-01T00:00:00Z..2026-12-31T23:59:59Z"


def run_line(number, started, conclusion="success", file=".github/workflows/ci.yml"):
    return f"run,shop/web,{number},push,2026-12-10T10:00:00Z,{started},{conclusion},{file}"


ON_TIME, EDGE, LATE = "2026-12-10T10:00:09Z", "2026-12-10T10:05:00Z", "2026-12-10T10:05:01Z"
FILE = "\n".join([f"total,shop/web,{PERIOD},4000", f"window,shop/web,{WINDOW},5", run_line(1, ON_TIME),
                  run_line(2, EDGE), run_line(3, LATE), run_line(4, LATE), run_line(5, "", "cancelled")])


def report(text):
    return actions_check.report(actions_check.parse(text), GITHUB)


class CountTest(unittest.TestCase):
    def test_late_means_more_than_five_minutes_after_the_trigger(self):
        text = report(FILE)
        self.assertRegex(text, r"Executions listed: 5\n.*within 5 minutes: 2\n.*later than that:  2\n.*started: +1 \(1 cancelled\)")

    def test_the_formula_is_the_slas_own(self):
        text = report(FILE)
        self.assertIn(": 4000\n", text)
        self.assertIn("99.9250%", text)                         # (4000 - 3) / 4000
        self.assertIn("not enough on their own", text)
        enough = report(FILE.replace(",4000", ",2999"))         # 3 of 2999 is just over 0.1%
        self.assertIn("99.8999%", enough)
        self.assertIn("could be enough, but only if GitHub was the cause", enough)
        self.assertIn("not enough on their own", report(FILE.replace(",4000", ",3000")))   # exactly 99.9%

    def test_what_is_missing_is_said_and_not_guessed(self):
        self.assertIn("no total for every repository", report("\n".join(FILE.splitlines()[1:])))
        self.assertIn("no total for every repository", report(FILE + "\n" + run_line(6, ON_TIME).replace("shop/", "other/")))
        self.assertIn("smaller than the number of runs", report(FILE.replace(",4000", ",4")))
        self.assertIn("No run was triggered", report(f"total,shop/web,{PERIOD},0"))
        self.assertIn("NOT COMPLETE: shop/web", report(FILE.replace(f"{WINDOW},5", f"{WINDOW},1200")))
        self.assertNotIn("NOT COMPLETE", report(FILE))
        for told in ("wait timer", "made no run at all", "outside the windows", "one execution"):
            self.assertIn(told, report(FILE))

    def test_a_run_listed_in_two_windows_counts_once(self):
        self.assertEqual(report(FILE + "\n" + run_line(3, LATE)), report(FILE))

    def test_a_bad_file_is_rejected_whole(self):
        for bad in ("", "hello", run_line(1, "2026-12-10T09:59:59Z"), run_line("x", ON_TIME), run_line(1, "soon"),
                    run_line(1, ON_TIME, file="\x1b[31mred"), run_line(1, ON_TIME, conclusion="\x1b[2J"),
                    run_line(1, "unread"), f"total,shop/web,{PERIOD},", f"total,shop/web,{PERIOD},-4",
                    "window,shop/web,2026-12-10,4", "run,shop/web,1,push",
                    f"total,a/b,{PERIOD},4\ntotal,c/d,{WINDOW},4"):
            with self.assertRaises(actions_check.ActionsFileError, msg=bad):
                actions_check.parse(bad)

    def test_the_example_line_on_the_page_is_one_the_check_accepts(self):
        self.assertEqual(len(actions_check.parse(evidence_help.RUN_FORMAT).runs), 1)
        self.assertEqual(actions_check.START_LIMIT, evidence_help.START_LIMIT)


class CommandLineTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name)

    def check(self, path):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.cmd_actions_check(argparse.Namespace(file=str(path)))
        return code, out.getvalue(), err.getvalue()

    def test_exit_codes(self):
        good, bad = self.root / "good.csv", self.root / "bad.csv"
        good.write_text(FILE)
        bad.write_text("nonsense")
        self.assertEqual(self.check(good)[0], 0)
        self.assertEqual(self.check(bad)[0], 1)
        self.assertEqual(self.check(self.root / "none.csv")[0], 1)

    def test_the_command_from_the_case_writes_a_file_the_check_reads(self):
        """The real command, in a real shell, with a stand-in for GitHub's tool that has no network."""
        gh = self.root / "gh"
        gh.write_text("""#!/bin/sh
case "$*" in
  *jobs*77/*|*77/jobs*) [ -z "$BROKEN" ] || exit 1
    printf '2026-12-10T10:09:00Z\\n2026-12-10T10:08:00Z\\n';;
  *78/jobs*) ;;
  *per_page=1\\ *) echo 2;;
  *) printf '77\\tpush\\t2026-12-10T10:00:00Z\\tsuccess\\t.github/workflows/ci.yml\\n'
     printf '78\\tpush\\t2026-12-10T10:00:00Z\\tnone\\t.github/workflows/ci.yml\\n';;
esac
""")
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
        command = evidence_help.build(github_case(), GITHUB)["command"].replace("OWNER/REPO", "shop/web")

        def go(**more):
            subprocess.run(["bash", "-c", command], cwd=self.root, check=True,
                           env={"PATH": f"{self.root}:{os.environ['PATH']}", **more})
            return self.check(self.root / "actions-runs.csv")
        code, out, _err = go()
        self.assertEqual(code, 0)
        self.assertIn("2026-12-10T10:00:00Z started 8.0 minutes later", out)     # the earliest step, not the first listed
        self.assertIn("(1 not finished)", out)
        # A call that failed must not read as a run that never started.
        code, _out, err = go(BROKEN="1")
        self.assertEqual(code, 1)
        self.assertIn("could not be read", err)


class BoundaryTest(unittest.TestCase):
    def test_no_module_but_the_command_line_can_reach_the_screen(self):
        users = {path.stem for path in SRC.rglob("*.py") if "actions_check" in imports_of(path)}
        self.assertEqual(users, {"cli"})

    def test_the_screen_and_the_help_cannot_reach_the_gate_or_the_model(self):
        self.assertEqual(imports_of(SRC / "actions_check.py") & {"gate", "cases", "derive", "ledger", "llm", "reader"}, set())
        self.assertEqual(imports_of(SRC / "evidence_help.py") & {"llm", "reader", "investigator"}, set())


if __name__ == "__main__":
    unittest.main()
