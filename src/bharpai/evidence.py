"""The tenant's own evidence: a probe or request log.

Format, one line per check, oldest first:

    2026-12-20T20:21:00Z,https://shop.example/health,fail
    2026-12-20T20:22:00Z,https://shop.example/health,ok

A failure interval runs from a failed check to the next check. A gap in the log
is never counted as downtime: if the next check is further away than
`max_gap_s`, or there is no next check, that failed check adds nothing. One
failed line on its own proves no minutes at all.

A gap is never counted as uptime either. Time the log did not watch is reported
as unwatched, and the gate will not refuse a claim on the strength of a log
that was not looking.

This module must never import the model client (see tests/test_boundaries.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .bounds import Interval, clip, merge, total_seconds
from .feeds import FeedError, parse_time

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
            at = parse_time(parts[0], f"line {lineno}")
        except FeedError as exc:
            raise EvidenceError(str(exc)) from exc
        if probes and at < probes[-1].at:
            raise EvidenceError(f"line {lineno}: times go backwards")
        probes.append(Probe(at, parts[1][:300], parts[2] == "ok"))
    return tuple(probes)


def _spans(probes: tuple[Probe, ...], max_gap_s: int, only_failed: bool) -> list[Interval]:
    """From each check to the next one, when the next one is close enough to trust."""
    intervals: list[Interval] = []
    cap = timedelta(seconds=max_gap_s)
    for index, probe in enumerate(probes[:-1]):
        nxt = probes[index + 1].at
        if nxt - probe.at > cap or (only_failed and probe.ok):
            continue
        intervals.append((probe.at, nxt))
    return merge(intervals)


def failure_intervals(probes: tuple[Probe, ...], max_gap_s: int = 300) -> list[Interval]:
    """Downtime the log shows: from a failed check to the next check, never across a gap."""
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
