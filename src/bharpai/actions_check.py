"""A screen for a person: which of a buyer's GitHub Actions runs started late?

GitHub's SLA counts executions, not minutes: one "failed to run" when the history log held no
output five minutes after its trigger. This reads the file the case's own command wrote and
counts, as closely as that data allows. It decides nothing, signs nothing and is never an
input to a case (see tests/test_boundaries.py).

Lines of the file, in any order:

    total,OWNER/REPO,START..END,COUNT       every run created in the whole period
    window,OWNER/REPO,START..END,COUNT      every run created in one window
    run,OWNER/REPO,ID,EVENT,CREATED,FIRST STEP STARTED (may be empty),CONCLUSION,WORKFLOW FILE
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction

from . import sla
from .feeds import FeedError, iso, parse_time
from .registry import Vendor

START_LIMIT = timedelta(minutes=5)
MAX_LINES = 500_000
SHOWN = 20
_REPO = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+")
_WORD = re.compile(r"[a-z_]+")
_FILE = re.compile(r"[ -~]{1,300}")       # printable, so a file cannot send codes to the terminal


class ActionsFileError(Exception):
    """The file is not in the format above. It is rejected whole."""


@dataclass(frozen=True)
class Run:
    repo: str
    id: str
    event: str
    created: datetime
    started: datetime | None
    conclusion: str
    file: str

    @property
    def late(self) -> bool:
        return self.started is not None and self.started - self.created > START_LIMIT


@dataclass(frozen=True)
class Listing:
    runs: tuple[Run, ...]
    totals: dict[str, int]                       # repository -> runs in the whole period
    period: str                                  # START..END, or empty when no total was given
    windows: dict[tuple[str, str], int]          # repository and window -> runs GitHub said it holds

    @property
    def total(self) -> int | None:
        """Every execution in the period. None unless each repository in the file has its total."""
        repos = {run.repo for run in self.runs} | {repo for repo, _window in self.windows}
        return sum(self.totals.values()) if self.totals and repos <= set(self.totals) else None

    @property
    def cut_short(self) -> list[tuple[str, str, int, int]]:
        """Windows where fewer runs are listed than GitHub said there are."""
        out = []
        for (repo, window), count in self.windows.items():
            start, end = _span(window, "window")
            listed = sum(1 for run in self.runs if run.repo == repo and start <= run.created <= end)
            if listed < count:
                out.append((repo, window, listed, count))
        return out


def _span(text: str, where: str) -> tuple[datetime, datetime]:
    start, sep, end = text.partition("..")
    if not sep:
        raise ActionsFileError(f"{where}: expected START..END")
    first, last = parse_time(start, where), parse_time(end, where)
    if last < first:
        raise ActionsFileError(f"{where}: the end is before the start")
    return first, last


def _match(pattern: re.Pattern[str], text: str, where: str, name: str) -> str:
    if not pattern.fullmatch(text):
        raise ActionsFileError(f"{where}: {name} is not in the expected form")
    return text


def _count(text: str, where: str) -> int:
    if not re.fullmatch(r"[0-9]{1,12}", text):
        raise ActionsFileError(f"{where}: the count must be a whole number")
    return int(text)


def _run(parts: list[str], where: str) -> Run:
    if parts[5] == "unread":
        # The command writes this when a call failed. An empty time would read as "never started".
        raise ActionsFileError(f"{where}: the jobs of run {parts[2]} could not be read. Run the command again.")
    created = parse_time(parts[4], where)
    started = parse_time(parts[5], where) if parts[5] else None
    if started is not None and started < created:
        raise ActionsFileError(f"{where}: the run started before it was created")
    if not re.fullmatch(r"[0-9]{1,20}", parts[2]):
        raise ActionsFileError(f"{where}: the run id must be a number")
    return Run(parts[1], parts[2], _match(_WORD, parts[3], where, "the event"), created, started,
               _match(_WORD, parts[6], where, "the conclusion"), _match(_FILE, parts[7], where, "the workflow file"))


def parse(text: str) -> Listing:
    runs: dict[tuple[str, str], Run] = {}      # windows can overlap, so one run may be listed twice
    totals: dict[str, int] = {}
    windows: dict[tuple[str, str], int] = {}
    periods: set[str] = set()
    for number, raw in enumerate(text.splitlines(), start=1):
        where, line = f"line {number}", raw.strip()
        if number > MAX_LINES:
            raise ActionsFileError("the file is too long")
        if not line or line.startswith("#"):
            continue
        parts = [part.strip() for part in line.split(",", 7)]
        if len(parts) != {"total": 4, "window": 4, "run": 8}.get(parts[0]):
            raise ActionsFileError(f"{where}: expected a total, window or run line with all its fields")
        repo = _match(_REPO, parts[1], where, "the repository")
        try:
            if parts[0] == "run":
                run = _run(parts, where)
                runs[repo, run.id] = run
                continue
            _span(parts[2], where)
        except FeedError as exc:
            raise ActionsFileError(str(exc)) from exc
        if parts[0] == "window":
            windows[repo, parts[2]] = _count(parts[3], where)
        else:
            totals[repo] = _count(parts[3], where)
            periods.add(parts[2])
    if not runs and not totals and not windows:
        raise ActionsFileError("the file holds no runs")
    if len(periods) > 1:
        raise ActionsFileError("the total lines are for different periods")
    return Listing(tuple(sorted(runs.values(), key=lambda run: (run.created, run.repo, run.id))),
                   totals, next(iter(periods), ""), windows)


def _formula(listing: Listing, suspects: int, vendor: Vendor) -> list[str]:
    total = listing.total
    if total is None:
        return ["Uptime by the SLA's formula: cannot be worked out. The file has no total for every repository."]
    if total < len(listing.runs):
        return [f"Uptime by the SLA's formula: cannot be worked out. The total ({total}) is smaller than the "
                f"number of runs listed ({len(listing.runs)})."]
    if total == 0:
        return ["Uptime by the SLA's formula: cannot be worked out. No run was triggered in the period."]
    uptime = 100 * Fraction(total - suspects, total)
    lines = [f"All executions triggered, {listing.period}: {total}",
             "Uptime by the SLA's formula, (all - failed to run) / all, if every one of those "
             f"{suspects} counted: {sla.fmt_pct(uptime)}%. The SLA promises {vendor.commitment}%."]
    if uptime >= sla.pct(vendor.commitment):
        lines.append("So the runs in this file are not enough on their own, even if every one counted.")
    else:
        lines.append("So these runs could be enough, but only if GitHub was the cause. See what cannot be told below.")
    return lines


def _look_at(listing: Listing) -> list[str]:
    late = [run for run in listing.runs if run.late]
    if not late:
        return []
    every, slow = Counter((r.repo, r.file) for r in listing.runs), Counter((r.repo, r.file) for r in late)
    lines = ["", "Late starts by workflow. One that is late every time is more likely waiting on a setting:"]
    lines += [f"  {repo} {file}: {count} of {every[repo, file]} listed runs"
              for (repo, file), count in slow.most_common(SHOWN)]
    lines += ["", "Runs to look at:"]
    for run in late[:SHOWN]:
        assert run.started is not None
        minutes = sla.fmt_minutes(int((run.started - run.created).total_seconds()))
        lines.append(f"  {iso(run.created)} started {minutes} minutes later: "
                     f"https://github.com/{run.repo}/actions/runs/{run.id}")
    if len(late) > SHOWN:
        lines.append(f"  and {len(late) - SHOWN} more")
    return lines


def report(listing: Listing, vendor: Vendor) -> str:
    late = sum(run.late for run in listing.runs)
    missing = Counter(run.conclusion for run in listing.runs if run.started is None)
    unstarted = sum(missing.values())
    how = ", ".join(f"{count} {'not finished' if name == 'none' else name}" for name, count in missing.most_common())
    measure = vendor.quote("measure_executions")
    lines = ["A screen for a person. It is not a decision and no case uses it.", ""]
    if measure is not None:
        lines += [f'GitHub\'s SLA: "{measure.text}"', ""]
    lines += [f"Executions listed: {len(listing.runs)}",
              f"  first step started within 5 minutes: {len(listing.runs) - late - unstarted}",
              f"  first step started later than that:  {late}",
              f"  no step started:                     {unstarted}" + (f" ({how})" if how else "")]
    lines += _formula(listing, late + unstarted, vendor)
    for repo, window, listed, count in listing.cut_short:
        lines.append(f"NOT COMPLETE: {repo} {window} lists {listed} of {count} runs. Split that window in two.")
    lines += _look_at(listing)
    lines += ["", "What this file cannot tell:",
              "  Why a run was late. A wait timer, an approval, a concurrency limit or a busy runner of your own "
              "looks the same as a fault at GitHub.",
              "  A trigger that made no run at all. It leaves no line here.",
              "  Late runs outside the windows listed, and runs in repositories that are not in the file.",
              "  The first line of output itself. The start of the first step is the closest time GitHub's API gives.",
              "  Whether GitHub counts a workflow run or each of its jobs as one execution. This counts runs."]
    return "\n".join(lines)
