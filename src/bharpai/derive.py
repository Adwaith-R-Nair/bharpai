"""Inputs in, decisions out. No file, no clock, no network and no model.

A run gathers `Inputs` for one vendor and calls `assess`. The `replay` command gathers the
same inputs from what an earlier run stored and signed, and calls the same function. If the
two ever disagree, one of them did not decide by the rules in this repository.

This module must never import the model client (see tests/test_boundaries.py).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from . import cases, evidence, ledger
from .clauses import ClauseCheck
from .feeds import Incident, iso
from .registry import Vendor
from .tenant import Subscription

# Raise this by one whenever a change to the code can change a decision for the same inputs.
# Every case is then decided and signed again on the next run, and `replay` says that an older
# decision was made under older rules instead of calling it different.
RULES = 3


@dataclass(frozen=True)
class Inputs:
    """Everything the decisions about one vendor rest on. `readings` and `findings` came through
    the model and were then checked by code: incident id -> an object with `windows`,
    `exclusion_risk` and `audience_risk`."""
    now: datetime
    vendor: Vendor
    subscription: Subscription
    clause: ClauseCheck
    incidents: tuple[Incident, ...]
    known_until: dict[str, datetime]        # incident no longer on the feed -> when we last saw it
    coverage_start: datetime | None
    trustworthy: bool                       # the feed was read this run and nothing in it was skipped
    probes: tuple[evidence.Probe, ...] | None = None
    log_sha256: str | None = None
    sample_evidence: bool = False
    readings: dict[str, Any] = field(default_factory=dict)
    findings: dict[str, Any] = field(default_factory=dict)      # what an investigator step added
    unread: frozenset[str] = frozenset()    # the reader should have read these write-ups and could not


def _narrative(inputs: Inputs) -> cases.Narrative:
    out: cases.Narrative = {}
    for source in (inputs.readings, inputs.findings):
        for incident_id, reading in source.items():
            for service, windows in reading.windows.items():
                out.setdefault(incident_id, {}).setdefault(service, []).extend(windows)
    return out


def _doubted(inputs: Inputs, name: str) -> set[str]:
    return {incident_id for source in (inputs.readings, inputs.findings)
            for incident_id, reading in source.items() if getattr(reading, name)}


def _touches(case: cases.Case, ids: set[str] | frozenset[str]) -> bool:
    # Only incidents whose status flags the case rests on can cast doubt on it.
    # An incident whose own deadline has passed is out of the totals, so it casts none.
    return any(c.incident.id in ids for c in case.counted if c.broad)


def open_write_ups(inputs: Inputs, case: cases.Case) -> list[str]:
    """Unread write-ups that could still add minutes to this case, whether or not it holds them now."""
    return [incident.id for incident in inputs.incidents if incident.id in inputs.unread
            and cases.can_add_minutes(inputs.vendor, case, incident)]


def assess(inputs: Inputs) -> list[cases.Assessment]:
    built = cases.build(inputs.vendor, inputs.subscription, list(inputs.incidents), inputs.now,
                        inputs.coverage_start, inputs.trustworthy, _narrative(inputs),
                        known_until=inputs.known_until)
    risky, narrowed = _doubted(inputs, "exclusion_risk"), _doubted(inputs, "audience_risk")
    return [cases.assess(case, inputs.vendor, inputs.clause, inputs.subscription, inputs.now, inputs.probes,
                         exclusion_risk=_touches(case, risky), audience_risk=_touches(case, narrowed),
                         writeup_unread=_touches(case, inputs.unread),
                         unread_could_add=bool(open_write_ups(inputs, case)))
            for case in built]


def decision_body(assessment: cases.Assessment, inputs: Inputs) -> dict[str, Any]:
    """The part of a DECISION receipt that follows from the inputs alone."""
    body: dict[str, Any] = assessment.receipt_body(inputs.clause)
    with_log = assessment.facts.customer_s is not None
    body["sample_evidence"] = inputs.sample_evidence and with_log
    if with_log:
        # Which log file the buyer's minutes came from. A changed log is a new decision.
        body["log_sha256"] = inputs.log_sha256
    # From here on: which inputs this decision used, so that anyone can fetch them and decide again.
    body["rules"] = RULES
    body["registry_entry_sha256"] = vendor_sha256(inputs.vendor)
    body["readings"] = _readings_used(assessment.case, inputs)
    body["unread"] = _unread_here(assessment.case, inputs)
    return body


def vendor_sha256(vendor: Vendor) -> str:
    """The whole registry entry: quotes, tiers, scopes, deadline rule and all."""
    return ledger.sha256_hex(ledger.canonical(asdict(vendor)))


def _readings_used(case: cases.Case, inputs: Inputs) -> list[dict[str, Any]]:
    """The checked readings of this case's incidents, each named by the receipt that signed it."""
    return [{"incident": c.incident.id, "by": by, **source[c.incident.id].ref}
            for by, source in (("reader", inputs.readings), ("investigator", inputs.findings))
            for c in case.contributions if c.incident.id in source]


def _unread_here(case: cases.Case, inputs: Inputs) -> list[str]:
    flagged = {c.incident.id for c in case.counted if c.broad and c.incident.id in inputs.unread}
    return sorted(flagged | set(open_write_ups(inputs, case)))


def frozen(inputs: Inputs) -> list[list[str]]:
    """Incidents that left the feed before they were resolved, with the moment we last saw each.
    For every other one the last-seen time changes nothing."""
    ends = {incident.id: incident.resolved_at for incident in inputs.incidents}
    return [[incident_id, iso(seen)] for incident_id, seen in sorted(inputs.known_until.items())
            if ends[incident_id] is None or ends[incident_id] > seen]


def inputs_sha256(assessment: cases.Assessment, inputs: Inputs) -> str:
    """One hash over everything this decision was worked out from, the time included. All of it is
    in the ledger or in a file the ledger holds the hash of."""
    with_log = assessment.facts.customer_s is not None
    subscription = inputs.subscription
    return ledger.sha256_hex(ledger.canonical({
        "at": iso(inputs.now), "case": assessment.case.id, "rules": RULES,
        "registry_entry_sha256": vendor_sha256(inputs.vendor),
        "buyer": [subscription.plan, list(subscription.uses), list(subscription.evidence_for)],
        "log_sha256": inputs.log_sha256 if with_log else None,
        "clause": [inputs.clause.ok, inputs.clause.reason, inputs.clause.source, inputs.clause.text_url,
                   inputs.clause.page_sha256],
        "coverage_start": iso(inputs.coverage_start) if inputs.coverage_start else None,
        "trustworthy": inputs.trustworthy, "frozen": frozen(inputs),
        "incidents": sorted([incident.id, incident.content_hash] for incident in inputs.incidents),
        "readings": _readings_used(assessment.case, inputs), "unread": _unread_here(assessment.case, inputs),
    }))
