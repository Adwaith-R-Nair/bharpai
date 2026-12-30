"""How a buyer can get the evidence a case asks for: steps, a command, and the format we read.

Templates only, no model. Every window comes from the vendor's own status flags. A command or
an export step is given only where the vendor's public documents describe it, with the link.
The agent runs none of this. A person does, with their own sign-in.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from .bounds import Interval
from .cases import Assessment
from .feeds import iso
from .registry import MINUTES, Vendor

NEEDS_LOG = ("CUSTOMER_LOGS_REQUIRED", "BREACH_ONLY_AT_UPPER_BOUND", "LOG_GAP")
START_LIMIT = timedelta(minutes=5)     # GitHub: no output five minutes after the trigger
LOG_FORMAT = "2026-12-10T10:00:00Z,https://shop.example/health,fail"
RUN_FORMAT = ("run,OWNER/REPO,1234567890,push,2026-12-10T10:00:00Z,2026-12-10T10:07:30Z,success,"
              ".github/workflows/ci.yml")
GITHUB_DOCS = "https://docs.github.com/en/rest/actions/workflow-runs"
VERCEL_DOCS = "https://vercel.com/docs/cli/logs"
VERCEL_LIMITS = "https://vercel.com/docs/logs/runtime#limits"
SUPABASE_DOCS = "https://supabase.com/docs/guides/telemetry/logs"

# Written so that it works the same in bash and in zsh. It only reads.
_GITHUB_COMMAND = """\
# Put every repository of yours that runs Actions in the first line.
for repo in OWNER/REPO; do
  count() { gh api -X GET "repos/$repo/actions/runs" -f created="$1" -f per_page=1 --jq .total_count; }
  echo "total,$repo,%(period)s,$(count %(period)s)"
  for window in \\
%(windows)s
  do
    echo "window,$repo,$window,$(count "$window")"
    gh api --paginate -X GET "repos/$repo/actions/runs" -f created="$window" -f per_page=100 \\
      --jq '.workflow_runs[] | [.id, .event, .created_at, (.conclusion // "none"), .path] | @tsv' |
    while IFS="$(printf '\\t')" read -r id event created conclusion file; do
      times=$(gh api --paginate "repos/$repo/actions/runs/$id/jobs?filter=all&per_page=100" \\
        --jq '.jobs[].steps[]?.started_at // empty' < /dev/null) || times=unread
      first=$(printf '%%s\\n' "$times" | sort | head -n 1)
      echo "run,$repo,$id,$event,$created,$first,$conclusion,$file"
    done
  done
done > actions-runs.csv"""


def _span(start: Any, end: Any) -> str:
    return f"{iso(start)}..{iso(end)}"


def _github_actions(assessment: Assessment, windows: list[Interval]) -> dict[str, Any]:
    period = assessment.case.period
    # A run triggered just before the flag went up could still have been waiting five minutes later.
    listed = [_span(max(start - START_LIMIT, period.start), end) for start, end in windows]
    return {
        "title": "List your own workflow runs",
        "steps": [
            "Sign in to GitHub's command line tool with an account that can read your repositories: gh auth login.",
            "Copy the command and change OWNER/REPO to your own repositories, with a space between them. "
            f"It only reads. GitHub describes the calls it makes ({GITHUB_DOCS}).",
            "It writes actions-runs.csv: how many runs you triggered in the whole period, and each run created "
            "in the windows GitHub flagged, with the time it was created and the time its first step started. "
            "Each window opens 5 minutes before the flag, because a run triggered then could have been held up.",
            "Check the file with: python -m bharpai actions-check actions-runs.csv",
            "The SLA counts runs that failed to start at any time in the period, also outside these windows. "
            "To look wider, add your own windows to the list. GitHub returns at most 1,000 runs for one window.",
        ],
        "command": _GITHUB_COMMAND % {"period": _span(period.start, period.end - timedelta(seconds=1)),
                                      "windows": " \\\n".join(f"    {item}" for item in listed)},
        "paste_format": RUN_FORMAT,
    }


def _format_steps() -> list[str]:
    return ["Write one line for each check or request, oldest first, for one address only: "
            "the time in UTC, the address, and ok or fail.",
            "Keep the good requests as well as the failed ones. Time counts as down only between two "
            "failed lines in a row that are at most 5 minutes apart."]


VERCEL_KEEPS = timedelta(days=3)       # Enterprise. Observability Plus keeps 30
VERCEL_KEEPS_PLUS = timedelta(days=30)


def _vercel(windows: list[Interval], assessment: Assessment) -> dict[str, Any]:
    now = assessment.facts.now
    late = "Do this soon. "
    if all(end < now - VERCEL_KEEPS_PLUS for _start, end in windows):
        late = "These windows are too old for this command. "
    elif any(start < now - VERCEL_KEEPS for start, _end in windows):
        late = "This is likely too late unless you have Observability Plus. "
    lines = [f"vercel logs requests --environment production --since {iso(start)} --until {iso(end)} "
             "--limit 10000 --json >> vercel-requests.jsonl" for start, end in windows]
    return {
        "title": "Export your request records from Vercel",
        "steps": [
            f"{late}Vercel keeps runtime logs for 3 days on Enterprise, or 30 days with Observability "
            f"Plus ({VERCEL_LIMITS}). For an older window, use logs you kept yourself or an outside monitor.",
            f"Run the command from your project's folder. Vercel describes it ({VERCEL_DOCS}). It returns at most "
            "10,000 records for one window and says when there are more.",
            *_format_steps()],
        "command": "\n".join(lines), "paste_format": LOG_FORMAT}


def _supabase(windows: list[Interval]) -> dict[str, Any]:
    return {
        "title": "Download your logs from Supabase",
        "steps": [
            "In the Logs view of your project, set the time range to each window listed in this case, open "
            f"Download logs and choose CSV or JSON. Supabase describes this ({SUPABASE_DOCS}).",
            "One download holds at most 1,000 rows, so a busy project needs several short ranges. Supabase "
            "keeps API and database logs for 90 days on Enterprise.",
            *_format_steps()],
        "command": None, "paste_format": LOG_FORMAT}


def _any_log(_windows: list[Interval]) -> dict[str, Any]:
    return {
        "title": "Bring a log for these windows",
        "steps": ["Take it from your own monitoring or request logs, for the windows listed in this case.",
                  *_format_steps()],
        "command": None, "paste_format": LOG_FORMAT}


def build(assessment: Assessment, vendor: Vendor) -> dict[str, Any] | None:
    """None when no log of the buyer's would help this case, or when the vendor flagged nothing."""
    case, reasons = assessment.case, assessment.decision.reasons
    windows = list(assessment.unwatched) if "LOG_GAP" in reasons else case.broad
    if not windows or not any(code in reasons for code in NEEDS_LOG):
        return None
    if case.measured_in != MINUTES:
        # Only GitHub Actions has a recipe. A log of up and down minutes would not measure the others.
        return _github_actions(assessment, windows) if (vendor.id, case.scope) == ("github", "Actions") else None
    if vendor.id == "vercel":
        return _vercel(windows, assessment)
    return (_supabase if vendor.id == "supabase" else _any_log)(windows)
