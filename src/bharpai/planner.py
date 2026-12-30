"""The planner: which missing facts could still change this case?

Plain code asks the gate itself. It changes one uncertain fact at a time, calls
`gate.decide` again and keeps the facts whose answer would matter. Only those
become goals. So the agent never spends a model call on a question whose answer
could not move the case, and every goal can say which outcome it is about.

    CHECK_SCOPE     the registry does not map this component: find the SLA sentence a person must read
    PLACE_INCIDENT  the feed names no product: find the vendor's words that do
    CHECK_CAUSE     a claim is ready: look for the reason the vendor could refuse it
    READ_WRITEUP    minutes that only the prose holds could lift the case over the allowance
    ASK_BUYER       only the buyer holds the answer: no model call

A new reason for the same refusal, or for the same claim, is not a goal: the case ends the same
way. A new reason for asking the buyer is one, because the buyer is then asked something else.

This module must never import the model client (see tests/test_investigator.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any, Iterable, Mapping

from . import bounds, gate
from .bounds import UNATTRIBUTED
from .cases import Case, Contribution
from .feeds import Incident
from .registry import Vendor

CHECK_SCOPE, PLACE_INCIDENT, CHECK_CAUSE = "CHECK_SCOPE", "PLACE_INCIDENT", "CHECK_CAUSE"
READ_WRITEUP, ASK_BUYER = "READ_WRITEUP", "ASK_BUYER"
KINDS = (CHECK_CAUSE, CHECK_SCOPE, PLACE_INCIDENT, READ_WRITEUP, ASK_BUYER)   # the order they are worked in
_CLOCK = re.compile(r"(?<![\d:.])(\d{1,2}:\d{2})(?![\d:])")


@dataclass(frozen=True)
class Goal:
    kind: str
    case: str
    incidents: tuple[str, ...]        # the only incidents the agent may read for this goal
    question: str
    why: str                          # which outcome the answer is about, in plain words
    could_become: tuple[str, ...]     # "OUTCOME (REASON)" for every change that matters
    names: tuple[str, ...] = ()       # CHECK_SCOPE: the component. PLACE_INCIDENT: products the text names
    settled: str = ""                 # code has already answered it, so no model call is spent

    @property
    def needs_model(self) -> bool:
        return self.kind != ASK_BUYER and not self.settled

    def to_body(self) -> dict[str, object]:
        return {"kind": self.kind, "incidents": list(self.incidents), "question": self.question,
                "why": self.why, "could_become": list(self.could_become),
                **({"settled": self.settled} if self.settled else {})}


def _name(decision: gate.Decision) -> str:
    return f"{decision.outcome} ({decision.reasons[0]})"


def _matters(before: gate.Decision, after: gate.Decision) -> bool:
    if before.outcome == after.outcome != gate.EVIDENCE_REQUEST:
        return False
    return _name(before) != _name(after)


def probe(facts: gate.CaseFacts) -> dict[str, tuple[str, ...]]:
    """Change one uncertain fact at a time. Returns what each could turn the case into, and
    leaves out the ones that would change nothing."""
    before = gate.decide(facts)
    whole = facts.period.seconds
    with_logs = facts.customer_s is not None
    trials: dict[str, list[gate.CaseFacts]] = {
        "coverage": [replace(facts, covered=True), replace(facts, covered=False)] if facts.covered is None else [],
        "doubt": [replace(facts, exclusion_risk=True), replace(facts, audience_risk=True)],
        "wider": [replace(facts, upper_s=whole, customer_upper_s=whole if with_logs else None)],
        "plan": [replace(facts, plan_declared=facts.plan_required)] if facts.plan_declared is None else [],
        # The buyer's log watched every flagged window and every check in them failed.
        "logs": [replace(facts, customer_s=facts.broad_s, customer_upper_s=facts.upper_s, customer_unwatched_s=0)]
        if not with_logs or facts.customer_unwatched_s else [],
    }
    out = {}
    for fact, changed in trials.items():
        after = [gate.decide(item) for item in changed]
        names = tuple(dict.fromkeys(_name(item) for item in after if _matters(before, item)))
        if names:
            out[fact] = names
    return out


def clock_times(incident: Incident) -> list[str]:
    """Every clock time written in the vendor's own sentences, repeats included."""
    return [match for text in [incident.name] + [update.body for update in incident.updates]
            for match in _CLOCK.findall(text)]


def could_hold_window(incident: Incident) -> bool:
    """A window needs a start and an end that can both be quoted. Fewer than two clock times
    in the text means no window can pass the checks, so code answers this with no model call."""
    return len(clock_times(incident)) >= 2


def times_left_over(incident: Incident, windows: Iterable[Mapping[str, Any]]) -> list[str]:
    """Clock times in the vendor's words that no window found so far starts or ends at. The one-shot
    reader tends to find the main window and miss a second one, and a time it did not use is
    where a second one would be."""
    used = {window[edge][11:16] for window in windows for edge in ("start", "end")}
    return [time for time in clock_times(incident) if time.zfill(5) not in used]


def known_names(vendor: Vendor, incidents: Iterable[Incident]) -> tuple[str, ...]:
    """Every product name we have a source for: the registry's, and the ones the vendor's feed has
    used. Data centre names, which the registry covers with a pattern, are left out."""
    found = set(vendor.service_names)
    for incident in incidents:
        found |= {name for name in bounds.component_names(incident) if vendor.scope_of(name) is None}
    return tuple(sorted(found - {UNATTRIBUTED}))


def names_product(vendor: Vendor, service: str, text: str) -> bool:
    """Is this product, or another word the registry allows for it, written in the text?

    A name of one word is often a plain word too: "issues with Actions", "an alert that pages us",
    "project lifecycle functions". So such a name counts only when the vendor wrote it with a
    capital letter. This misses a real "the dashboard is down", and then a person places the
    incident, which is the safe way to be wrong."""
    for word in vendor.aliases_of(service):
        for match in re.finditer(rf"(?<![A-Za-z]){re.escape(word)}(?![A-Za-z])", text, re.IGNORECASE):
            if " " in word or word.islower() or not match.group(0).islower():
                return True
    return False


def products_in(vendor: Vendor, incident: Incident, known: tuple[str, ...]) -> tuple[str, ...]:
    text = "\n".join([incident.name] + [update.body for update in incident.updates])
    return tuple(name for name in known if names_product(vendor, name, text))


def _largest_first(items: tuple[Contribution, ...]) -> list[Contribution]:
    return sorted(items, key=lambda c: (-bounds.total_seconds(list(c.broad)), c.incident.id))


def _why(before: gate.Decision, could: tuple[str, ...]) -> str:
    return f"Today the case is {_name(before)}. The answer could make it {' or '.join(could)}."


def plan(vendor: Vendor, case: Case, facts: gate.CaseFacts, *, known: tuple[str, ...] = (),
         read: Mapping[str, Iterable[Mapping[str, Any]]] | None = None) -> tuple[Goal, ...]:
    """The open questions for one case, most useful first. `known` comes from `known_names`.
    `read` holds the windows the one-shot reader accepted, by incident. An incident it has read is
    looked at again only when its words hold a clock time that no accepted window uses."""
    read = read or {}
    before, changes = gate.decide(facts), probe(facts)
    known = known or vendor.service_names
    goals: list[Goal] = []

    def add(kind: str, fact: str, question: str, incidents: tuple[str, ...] = (), names: tuple[str, ...] = (),
            settled: str = "") -> None:
        goals.append(Goal(kind, case.id, incidents, question, _why(before, changes[fact]), changes[fact],
                          names, settled))

    flagged = [c.incident for c in _largest_first(case.counted) if c.broad]
    if "doubt" in changes and flagged:
        add(CHECK_CAUSE, "doubt", cause_question(vendor), tuple(incident.id for incident in flagged))
    if "coverage" in changes and case.scope != UNATTRIBUTED:
        add(CHECK_SCOPE, "coverage", scope_question(vendor, case.scope), names=(case.scope,))
    if "coverage" in changes and case.scope == UNATTRIBUTED:
        for incident in flagged:
            names = products_in(vendor, incident, known)
            add(PLACE_INCIDENT, "coverage", place_question(vendor), (incident.id,), names,
                "" if names else "The vendor's words for this incident name no product we know.")
    if "wider" in changes:
        for incident in (c.incident for c in _largest_first(case.counted)):
            if incident.id not in read or times_left_over(incident, read[incident.id]):
                add(READ_WRITEUP, "wider", writeup_question(vendor), (incident.id,), settled=
                    "" if could_hold_window(incident) else "The vendor's words hold fewer than two clock times, "
                                                           "so no window can be quoted from them.")
    if "plan" in changes:
        add(ASK_BUYER, "plan", f"Is your contract the {vendor.plan} plan?")
    if "logs" in changes:
        add(ASK_BUYER, "logs", "Do your own logs show failures inside the windows the vendor flagged?")
    return tuple(goals)


def cause_question(vendor: Vendor) -> str:
    return (f"What in {vendor.name}'s own words or SLA could be used to refuse this claim? Look for a stated outside "
            "cause, a limit to some customers, or an SLA exclusion that fits what happened.")


def scope_question(vendor: Vendor, component: str) -> str:
    return (f"Which sentences of {vendor.name}'s SLA should a person read to decide whether \"{component}\" "
            "is inside the SLA?")


def place_question(vendor: Vendor) -> str:
    return (f"{vendor.name}'s feed lists no product for this incident. Which product do its own words say was "
            "affected, and which SLA sentence should a person read to decide whether that product is covered?")


def writeup_question(vendor: Vendor) -> str:
    return (f"In which time windows do {vendor.name}'s own sentences say customers were affected? "
            "Find every window that has a clock time for its start and for its end.")
