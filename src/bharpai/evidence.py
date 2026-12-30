"""The tenant's own evidence: a probe or request log.

Format, one line per check, oldest first:

    2026-12-20T20:21:00Z,https://shop.example/health,fail
    2026-12-20T20:22:00Z,https://shop.example/health,ok

A failure interval runs from a failed check to the next check that passes. A
gap in the log is never counted as downtime: if the next check is further away
than `max_gap_s`, the interval stops at the failed check plus `max_gap_s`.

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


def failure_intervals(probes: tuple[Probe, ...], max_gap_s: int = 300) -> list[Interval]:
    intervals: list[Interval] = []
    cap = timedelta(seconds=max_gap_s)
    for index, probe in enumerate(probes):
        if probe.ok:
            continue
        nxt = probes[index + 1].at if index + 1 < len(probes) else probe.at + cap
        intervals.append((probe.at, min(nxt, probe.at + cap)))
    return merge(intervals)


def intersect(a: list[Interval], b: list[Interval]) -> list[Interval]:
    out: list[Interval] = []
    for start, end in merge(a):
        out.extend(clip(merge(b), start, end))
    return merge(out)


def confirmed_seconds(probes: tuple[Probe, ...], admitted: list[Interval]) -> int:
    """Seconds where the tenant's log shows failure AND the vendor admits a problem."""
    return total_seconds(intersect(failure_intervals(probes), admitted))
