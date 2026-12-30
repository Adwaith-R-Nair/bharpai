"""Downtime bounds, computed by code only.

For one component in one incident the vendor's own feed gives a status
timeline. From it we take two numbers:

    strict  seconds flagged `major_outage`              (lower bound)
    broad   seconds flagged anything but operational    (upper bound, feed only)

Narrative windows that the model reads, and that code has matched to exact
quotes, can only widen the upper bound. Nothing the model says can raise the
lower bound. That is the rule the whole product rests on.

This module must never import the model client (see tests/test_boundaries.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction

from .feeds import Incident

UNATTRIBUTED = "Unattributed"   # the feed names no component for this incident
STRICT = frozenset({"major_outage"})
BROAD = frozenset({"degraded_performance", "partial_outage", "major_outage"})

Interval = tuple[datetime, datetime]


def merge(intervals: list[Interval]) -> list[Interval]:
    """Union of intervals, sorted, with overlaps and touching ends joined."""
    cleaned = sorted((start, end) for start, end in intervals if end > start)
    merged: list[Interval] = []
    for start, end in cleaned:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def clip(intervals: list[Interval], lo: datetime, hi: datetime) -> list[Interval]:
    out = []
    for start, end in intervals:
        start, end = max(start, lo), min(end, hi)
        if end > start:
            out.append((start, end))
    return out


def total_seconds(intervals: list[Interval]) -> int:
    return sum(int((end - start).total_seconds()) for start, end in merge(intervals))


def crossing_time(intervals: list[Interval], allowance_s: Fraction) -> datetime | None:
    """The moment cumulative downtime first exceeds the allowance, or None if it never does.
    Rounded down to the second, so a deadline counted from it errs on the early side."""
    used = Fraction(0)
    for start, end in merge(intervals):
        length = Fraction(int((end - start).total_seconds()))
        if used + length > allowance_s:
            return start + timedelta(seconds=(allowance_s - used).__floor__())
        used += length
    return None


@dataclass(frozen=True)
class ComponentWindows:
    component: str
    strict: tuple[Interval, ...]
    broad: tuple[Interval, ...]
    has_timeline: bool   # False: the feed gave no per-component status changes
    open_ended: bool     # True: the incident is unresolved, the end is `now`


def component_names(incident: Incident) -> tuple[str, ...]:
    names = list(incident.components)
    for update in incident.updates:
        for change in update.changes:
            if change.name not in names:
                names.append(change.name)
    return tuple(names) or (UNATTRIBUTED,)


def windows_for(incident: Incident, component: str, now: datetime) -> ComponentWindows:
    """Status intervals for one component, straight from the vendor's feed.

    `now` is the last moment we know the feed's view of this incident. No window
    runs past it, and none runs past the time the vendor marked the incident resolved.
    """
    end_of_incident = min(incident.resolved_at, now) if incident.resolved_at else now
    open_ended = incident.resolved_at is None
    start_of_incident = min(incident.created_at, end_of_incident)
    points: list[tuple[datetime, str]] = []
    for update in incident.updates:
        for change in update.changes:
            if change.name == component:
                points.append((update.at, change.new))
    whole = merge([(start_of_incident, end_of_incident)])
    if component == UNATTRIBUTED and not incident.components and incident.impact != "maintenance" \
            and not any(update.changes for update in incident.updates):
        # The feed says something was wrong for this long, and does not say what.
        return ComponentWindows(component, (), tuple(whole), False, open_ended)
    if not points:
        # No per-component timeline. The feed still admits the incident touched
        # this component, so the whole span is the broad bound and strict is zero.
        if component in incident.components and incident.impact != "maintenance":
            return ComponentWindows(component, (), tuple(whole), False, open_ended)
        return ComponentWindows(component, (), (), False, open_ended)
    strict: list[Interval] = []
    broad: list[Interval] = []
    for index, (start, status) in enumerate(points):
        end = points[index + 1][0] if index + 1 < len(points) else end_of_incident
        end = min(end, end_of_incident)
        if end <= start:
            continue
        if status in STRICT:
            strict.append((start, end))
        if status in BROAD:
            broad.append((start, end))
    return ComponentWindows(component, tuple(merge(strict)), tuple(merge(broad)), True, open_ended)
