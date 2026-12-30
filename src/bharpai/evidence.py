"""The tenant's own evidence: a probe or request log.

Format, one line per check, oldest first:

    2026-12-20T20:21:00Z,https://shop.example/health,fail
    2026-12-20T20:22:00Z,https://shop.example/health,ok

Downtime is the time between two failed checks in a row. A failed check followed
by a passing one adds nothing, because the service may have come back a second
after the failure. A gap in the log is never counted as downtime: if the next
check is further away than `max_gap_s`, or there is no next check, that failed
check adds nothing. One failed line on its own proves no minutes at all.

One log watches one target. A log that mixes targets is rejected whole, because
a failure on one address followed by a check of another says nothing about how
long either was down.

A gap is never counted as uptime either. Time the log did not watch is reported
as unwatched, and the gate will not refuse a claim on the strength of a log
that was not looking.

This module must never import the model client (see tests/test_boundaries.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .bounds import Interval, clip, merge, total_seconds
from .feeds import FeedError, exact_time, parse_time

RESULTS = ("ok", "fail")
MAX_LINES = 500_000


class EvidenceError(Exception):
    """The log is not in the format we accept. A bad log is rejected whole."""


@dataclass(frozen=True)
class Probe:
    at: datetime
    target: str
    ok: bool


def parse_log(text: str) -> tuple[Probe, ...]:
    probes: list[Probe] = []
    target = ""
    for lineno, line in enumerate(text.splitlines(), start=1):
        if lineno > MAX_LINES:
            raise EvidenceError("log is too long")
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [part.strip() for part in line.split(",")]
        if len(parts) != 3 or parts[2] not in RESULTS:
            raise EvidenceError(f"line {lineno}: expected `time,target,ok|fail`")
        try:
            parse_time(parts[0], f"line {lineno}")
            # Kept to the thousandth, so that a gap just over the limit is not rounded down to it.
            at = exact_time(parts[0])
            at = at.replace(microsecond=at.microsecond // 1000 * 1000)
        except FeedError as exc:
            raise EvidenceError(str(exc)) from exc
        if probes and at < probes[-1].at:
            raise EvidenceError(f"line {lineno}: times go backwards")
        if probes and parts[1] != target:
            raise EvidenceError(f"line {lineno}: a second target; one log watches one target")
        target = parts[1]
        probes.append(Probe(at, target[:300], parts[2] == "ok"))
    return tuple(probes)


def _spans(probes: tuple[Probe, ...], max_gap_s: int, only_failed: bool) -> list[Interval]:
    """From each check to the next one, when the next one is close enough to trust.
    With only_failed, both checks must have failed."""
    intervals: list[Interval] = []
    cap = timedelta(seconds=max_gap_s)
    for index, probe in enumerate(probes[:-1]):
        nxt = probes[index + 1]
        if nxt.at - probe.at > cap or (only_failed and (probe.ok or nxt.ok)):
            continue
        intervals.append((probe.at.replace(microsecond=0), nxt.at.replace(microsecond=0)))
    return merge(intervals)


def failure_intervals(probes: tuple[Probe, ...], max_gap_s: int = 300) -> list[Interval]:
    """Downtime the log shows: between two failed checks in a row, never across a gap."""
    return _spans(probes, max_gap_s, only_failed=True)


def watched_intervals(probes: tuple[Probe, ...], max_gap_s: int = 300) -> list[Interval]:
    """The time the log actually watched: from each check to the next, never across a gap."""
    return _spans(probes, max_gap_s, only_failed=False)


def subtract(a: list[Interval], b: list[Interval]) -> list[Interval]:
    """The parts of a that b does not cover."""
    out: list[Interval] = []
    cover = merge(b)
    for start, end in merge(a):
        cursor = start
        for lo, hi in cover:
            if hi <= cursor:
                continue
            if lo >= end:
                break
            if lo > cursor:
                out.append((cursor, lo))
            cursor = max(cursor, hi)
        if cursor < end:
            out.append((cursor, end))
    return out


def intersect(a: list[Interval], b: list[Interval]) -> list[Interval]:
    out: list[Interval] = []
    for start, end in merge(a):
        out.extend(clip(merge(b), start, end))
    return merge(out)


def confirmed_seconds(probes: tuple[Probe, ...], admitted: list[Interval]) -> int:
    """Seconds where the tenant's log shows failure AND the vendor admits a problem."""
    return total_seconds(intersect(failure_intervals(probes), admitted))
