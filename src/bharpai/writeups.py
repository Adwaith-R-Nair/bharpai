"""Which vendor write-ups the model reads in a run, in what order, and when to stop asking."""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, Callable, Protocol

from . import cases, gate
from .derive import Inputs, assess
from .feeds import Incident, iso, parse_time
from .registry import MINUTES, Vendor

CHEAP_REFUSALS = ("NOT_COVERED_SERVICE", "CLAUSE_UNVERIFIED", "DEADLINE_PASSED", "PLAN_NOT_COVERED")
READ_HORIZON_DAYS = 75   # older incidents are past every deadline in the registry
GIVE_UP = 3              # failed model calls in a row before the run stops asking
RETRY_FIRST = timedelta(minutes=20)   # doubles with each failure of the same write-up
RETRY_MOST = timedelta(hours=3)       # short, because the fault is often the model's and not the write-up's


class Reader(Protocol):
    """The seam the model sits behind. See reader.py."""

    def cached(self, incident: Incident) -> bool: ...
    def read(self, vendor: Vendor, incident: Incident) -> Any: ...
    def stats(self) -> dict[str, Any]: ...


@dataclass
class Budget:
    """Model calls one run may make, whoever makes them: one count, one gap between calls and one
    point at which to give up. A failed call spends too, and a model that fails several times in
    a row is left alone until the next run. The investigator uses it as it uses its own Budget."""
    limit: int
    gap_s: float = 0.0
    sleep: Callable[[float], None] = time.sleep
    spent: int = 0
    failed_in_a_row: int = 0
    _last: float | None = field(default=None, repr=False)

    @property
    def unreachable(self) -> bool:
        return self.failed_in_a_row >= GIVE_UP

    @property
    def open(self) -> bool:
        return self.spent < self.limit and not self.unreachable

    def take(self) -> bool:
        """Spend one call and wait until it may be made. False: no call may be made any more."""
        if not self.open:
            return False
        if self._last is not None:
            # After a failure the model gets longer to recover: 3 times the gap, then 5 times.
            gap = self.gap_s * (1 + 2 * self.failed_in_a_row)
            self.sleep(max(0.0, gap - (time.monotonic() - self._last)))
        self.spent += 1
        self._last = time.monotonic()
        return True

    def answered(self, worked: bool) -> None:
        self.failed_in_a_row = 0 if worked else self.failed_in_a_row + 1


def wanted(inputs: Inputs, assessments: list[cases.Assessment]) -> list[Incident]:
    """The write-ups that could still matter to a case that is not already refused for good."""
    needed: dict[str, Incident] = {}      # a case still in play rests on this incident
    for assessment in assessments:
        if assessment.decision.reasons[0] in CHEAP_REFUSALS or assessment.case.measured_in != MINUTES:
            continue    # settled, or it waits for the buyer's own records whatever a write-up says
        needed.update({c.incident.id: c.incident for c in assessment.case.counted})
        if assessment.decision.outcome == gate.REFUSED:
            # Refused for want of minutes. Another incident's write-up may hold some.
            needed.update({incident.id: incident for incident in inputs.incidents
                           if cases.can_add_minutes(inputs.vendor, assessment.case, incident)})
    horizon = inputs.now - timedelta(days=READ_HORIZON_DAYS)
    out = dict(needed)
    for incident in inputs.incidents:
        # No component data at all: only the written account can place this incident. An old one
        # in no live case is left. One a live case rests on is read however old it is.
        if not incident.components and not incident.has_timeline and incident.created_at >= horizon:
            out.setdefault(incident.id, incident)
    return [incident for incident in out.values() if incident.impact != "maintenance"]


class Failures:
    """Which write-ups the reader asked about and got no answer for, kept from run to run. One
    that failed waits behind every one that did not, so it cannot starve them. An edited
    write-up starts with a clean record."""

    def __init__(self, kept: dict[str, dict[str, dict[str, Any]]]) -> None:
        self._kept = kept

    def _entry(self, incident: Incident) -> dict[str, Any] | None:
        entry = self._kept.get(incident.vendor, {}).get(incident.id)
        return entry if entry and entry["hash"] == incident.content_hash else None

    def place(self, incident: Incident) -> tuple[int, str]:
        """Sort key: never failed, then fewest failures, then the one asked about longest ago."""
        entry = self._entry(incident)
        return (entry["count"], entry["last"]) if entry else (0, "")

    def next_try(self, incident: Incident) -> datetime | None:
        entry = self._entry(incident)
        if entry is None:
            return None
        wait = min(RETRY_FIRST * 2 ** min(entry["count"] - 1, 10), RETRY_MOST)
        return parse_time(entry["last"], "last") + wait

    def add(self, incident: Incident, now: datetime) -> int:
        count = self.place(incident)[0] + 1
        self._kept.setdefault(incident.vendor, {})[incident.id] = {
            "hash": incident.content_hash, "count": count, "last": iso(now)}
        return count

    def clear(self, incident: Incident) -> None:
        self._kept.get(incident.vendor, {}).pop(incident.id, None)


def read_all(reader: Reader, jobs: list[Inputs], budget: Budget, failures: Failures, counts: dict[str, int],
             record: Callable[..., Any], veto: Callable[..., None]) -> list[Inputs]:
    """Read the write-ups that matter, for every vendor in one queue, and return the inputs with
    the readings added. A write-up that should have been read and was not is named in `unread`."""
    queue = [(place, incident) for place, inputs in enumerate(jobs) if inputs.clause.ok
             for incident in wanted(inputs, assess(inputs))]
    queue.sort(key=lambda item: item[1].created_at, reverse=True)
    queue.sort(key=lambda item: failures.place(item[1]))
    readings: list[dict[str, Any]] = [{} for _ in jobs]
    unread: list[set[str]] = [set() for _ in jobs]
    for place, incident in queue:
        vendor, now = jobs[place].vendor, jobs[place].now
        if not reader.cached(incident):
            due = failures.next_try(incident)
            if (due is not None and now < due) or not budget.take():
                unread[place].add(incident.id)
                continue
        reading = reader.read(vendor, incident)
        if reading is None:
            budget.answered(worked=False)
            counts["reading_failures"] += 1
            count = failures.add(incident, now)
            record("READING_FAILED", {
                "vendor": vendor.id, "incident": incident.id, "hash": incident.content_hash,
                "error": str(getattr(reader, "last_error", ""))[:160] or "no answer",
                "failures": count, "not_again_before": iso(failures.next_try(incident) or now)})
            unread[place].add(incident.id)
            continue
        if reading.unusable or reading.doubt_unchecked:
            # No checked answer on who was affected or why. The case waits for a person.
            unread[place].add(incident.id)
        if reading.fresh:
            # Only a real call that worked clears the count of failures. A stored answer says
            # nothing about whether the model can be reached now.
            budget.answered(worked=True)
            failures.clear(incident)
            counts["readings"] += 1
            receipt = record("READING", reading.receipt)
            if reading.seal is not None:
                reading.seal(receipt)
            if reading.refused_copy:
                veto("stored_answer", "STORED_ANSWER_REFUSED", reading.refused_copy,
                     vendor=vendor.id, incident=incident.id)
            for item in reading.vetoes:
                veto("reading", item.get("code", "REJECTED"), item.get("detail", ""),
                     vendor=vendor.id, incident=incident.id)
        readings[place][incident.id] = reading
    return [replace(inputs, readings=read, unread=frozenset(missed))
            for inputs, read, missed in zip(jobs, readings, unread)]
