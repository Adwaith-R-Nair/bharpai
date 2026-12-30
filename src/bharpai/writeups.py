"""Which vendor write-ups the model reads in a run, in what order, and when to stop asking."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Any, Callable, Protocol

from . import cases, gate
from .derive import Inputs, assess
from .feeds import Incident
from .registry import Vendor

CHEAP_REFUSALS = ("NOT_COVERED_SERVICE", "CLAUSE_UNVERIFIED", "DEADLINE_PASSED", "PLAN_NOT_COVERED")
READ_HORIZON_DAYS = 75   # older incidents are past every deadline in the registry
GIVE_UP = 3              # failed model calls in a row before the run stops asking


class Reader(Protocol):
    """The seam the model sits behind. See reader.py."""

    def cached(self, incident: Incident) -> bool: ...
    def read(self, vendor: Vendor, incident: Incident) -> Any: ...
    def stats(self) -> dict[str, Any]: ...


@dataclass
class Budget:
    """Model calls one run may make, whoever makes them. A failed call spends too, and a
    model that fails several times in a row is left alone until the next run."""
    limit: int
    spent: int = 0
    failed_in_a_row: int = 0

    @property
    def open(self) -> bool:
        return self.spent < self.limit and self.failed_in_a_row < GIVE_UP

    def spend(self, worked: bool) -> None:
        self.spent += 1
        self.failed_in_a_row = 0 if worked else self.failed_in_a_row + 1


def wanted(inputs: Inputs, assessments: list[cases.Assessment]) -> list[Incident]:
    """The write-ups that could still matter to a case that is not already refused for good."""
    needed: dict[str, Incident] = {}      # a case still in play rests on this incident
    for assessment in assessments:
        if assessment.decision.reasons[0] in CHEAP_REFUSALS:
            continue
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


def read_all(reader: Reader, jobs: list[Inputs], budget: Budget, counts: dict[str, int],
             record: Callable[..., Any], veto: Callable[..., None]) -> list[Inputs]:
    """Read the write-ups that matter, for every vendor in one queue, and return the inputs with
    the readings added. A write-up that should have been read and was not is named in `unread`."""
    queue = [(place, incident) for place, inputs in enumerate(jobs) if inputs.clause.ok
             for incident in wanted(inputs, assess(inputs))]
    queue.sort(key=lambda item: item[1].created_at, reverse=True)
    readings: list[dict[str, Any]] = [{} for _ in jobs]
    unread: list[set[str]] = [set() for _ in jobs]
    for place, incident in queue:
        vendor = jobs[place].vendor
        if not reader.cached(incident) and not budget.open:
            unread[place].add(incident.id)
            continue
        reading = reader.read(vendor, incident)
        if reading is None:
            budget.spend(worked=False)
            counts["reading_failures"] += 1
            unread[place].add(incident.id)
            continue
        if reading.unusable or reading.doubt_unchecked:
            # No checked answer on who was affected or why. The case waits for a person.
            unread[place].add(incident.id)
        if reading.fresh:
            # Only a real call that worked clears the count of failures. A stored answer says
            # nothing about whether the model can be reached now.
            budget.spend(worked=True)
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
