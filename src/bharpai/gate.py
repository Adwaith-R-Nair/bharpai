"""The eligibility gate. Plain code picks the outcome; the model has no vote here.

Three outcomes, from a closed list of reason codes:

    CLAIM_READY        worth filing, waits for a person to approve
    EVIDENCE_REQUEST   names exactly what is missing
    REFUSED            the published rules do not support a claim (or we could not check them)

Safety property (tested over every combination): nothing that came through the
model can turn another outcome into CLAIM_READY. The model can add doubt, never
entitlement. Nor can an SLA text read from an archive, or an outage flag for a service
whose SLA does not count minutes. A claim rests only on the vendor's structured status flags and, where
the SLA asks for them, the buyer's own logs inside those flagged windows.

This module must never import the model client (see tests/test_boundaries.py).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from fractions import Fraction

from . import sla
from .registry import MINUTES
from .sla import Period, Tier

CLAIM_READY = "CLAIM_READY"
EVIDENCE_REQUEST = "EVIDENCE_REQUEST"
REFUSED = "REFUSED"
OUTCOMES = (CLAIM_READY, EVIDENCE_REQUEST, REFUSED)

REASONS = {
    "NOT_COVERED_SERVICE": "The SLA text excludes this part of the product.",
    "CLAUSE_UNVERIFIED": "The SLA sentences we rely on could not be confirmed on the vendor's live page.",
    "SLA_ARCHIVED": "The SLA text is an archived copy. The live page did not load.",
    "BELOW_THRESHOLD": "Even counting every minute the vendor admits, uptime stays within the commitment.",
    "INCOMPLETE_HISTORY": "We do not hold every incident for this period, so the total is not known.",
    "DEADLINE_PASSED": "The window to request this credit has closed.",
    "PLAN_UNKNOWN": "We do not know whether you are on the plan the SLA covers.",
    "PLAN_NOT_COVERED": "Your plan is not the one the SLA covers.",
    "COVERAGE_UNKNOWN": "We could not map this component to the SLA's scope; a person must confirm.",
    "ADMITTED_BREACH": "The vendor's own major-outage flags alone exceed the allowance.",
    "CUSTOMER_EVIDENCE_CONFIRMS": "Your logs show failures inside windows the vendor admits, beyond the allowance.",
    "CUSTOMER_EVIDENCE_BELOW_THRESHOLD": "Your logs show less downtime than the allowance.",
    "LOG_GAP": "Your logs do not cover every window the vendor flagged or wrote about. "
               "The time they missed could still pass the allowance.",
    "AUDIENCE_RISK": "The vendor's write-up says an incident in this case hit a plan or "
                     "group of customers that may not include you.",
    "WRITEUP_UNREAD": "The vendor's write-up for an incident that bears on this case was not read, "
                      "or a doubt in it could not be checked.",
    "NOTICE_REQUIRED": "The SLA also sets a notice step with its own time limit. "
                       "Confirm you met it before filing.",
    "CUSTOMER_LOGS_REQUIRED": "The SLA says you must supply your own log files.",
    "BREACH_ONLY_AT_UPPER_BOUND": "The allowance is passed only if degraded minutes count; your logs decide.",
    "EXCLUSION_RISK": "The vendor's own text points at a cause the SLA excludes.",
    "NARRATIVE_ONLY_WINDOW": "Passing the allowance takes minutes that appear only in the vendor's write-up, "
                             "not in its status flags. A person must check the quoted sentences.",
    "TIER_GAP": "The vendor's credit table has no row for this uptime.",
    "FORMULA_CREDIT": "The credit is set by a formula that needs your own traffic figures.",
    "PERIOD_OPEN": "The measurement period has not ended; the totals can still grow.",
}


@dataclass(frozen=True)
class CaseFacts:
    """Everything the gate may look at. Fields marked (model) came through the model."""
    covered: bool | None            # None: component not mapped to any scope
    clause_ok: bool
    commitment: str
    period: Period
    credit_model: str
    tiers: tuple[Tier, ...]
    logs_required: bool
    plan_required: str
    plan_declared: str | None       # None: the buyer has not said
    strict_s: int                   # seconds the vendor flagged as a major outage
    broad_s: int                    # seconds the vendor flagged as anything but operational
    upper_s: int                    # (model) broad_s widened by quoted narrative windows
    customer_s: int | None          # buyer failures inside flagged windows; None: no logs given
    customer_upper_s: int | None    # (model) buyer failures inside flagged or narrative windows
    history_complete: bool
    deadline: datetime | None
    now: datetime
    exclusion_risk: bool = False    # (model) a verified quote blames an excluded cause
    customer_unwatched_s: int = 0   # flagged seconds the buyer's log did not watch
    customer_unwatched_upper_s: int = 0    # (model) the same for flagged or narrative windows
    customer_dark_s: int = 0        # seconds of the whole period the buyer's log did not watch
    audience_risk: bool = False     # (model) a verified quote limits the incident to another audience
    writeup_unread: bool = False    # the reader is on and failed to read an incident in this case
    unread_could_add: bool | None = None   # an unread write-up could add minutes to this case;
                                           # None: not worked out, so taken to be as writeup_unread
    customer_anywhere_s: int | None = None  # buyer failures anywhere in the period; None: not worked out
    notice_required: bool = False   # the registry pins a notice sentence for this vendor
    clause_archived: bool = False   # the sentences were found on an archived copy, not on the live page
    measured_in: str = MINUTES      # what this SLA adds up. The vendor's flags only ever give minutes

    def without_model(self) -> "CaseFacts":
        """The same case as if the model had said nothing."""
        return replace(self, upper_s=self.broad_s, customer_upper_s=self.customer_s,
                       customer_unwatched_upper_s=self.customer_unwatched_s,
                       exclusion_risk=False, audience_risk=False)


@dataclass(frozen=True)
class Decision:
    outcome: str
    reasons: tuple[str, ...]
    defensible_s: int
    allowance_s: Fraction
    uptime_at_defensible: Fraction
    uptime_at_upper: Fraction
    credit_pct: int | None
    period_open: bool

    def to_body(self) -> dict[str, object]:
        return {
            "outcome": self.outcome, "reasons": list(self.reasons),
            "defensible_s": self.defensible_s,
            "allowance_min": sla.fmt_minutes(self.allowance_s),
            "uptime_at_defensible_pct": sla.fmt_pct(self.uptime_at_defensible),
            "uptime_at_upper_pct": sla.fmt_pct(self.uptime_at_upper),
            "credit_pct": self.credit_pct, "period_open": self.period_open,
        }


def decide(facts: CaseFacts) -> Decision:
    numbers = (facts.strict_s, facts.broad_s, facts.upper_s, facts.customer_s or 0,
               facts.customer_upper_s or 0, facts.customer_unwatched_s, facts.customer_anywhere_s or 0,
               facts.customer_unwatched_upper_s, facts.customer_dark_s)
    if min(numbers) < 0:
        raise ValueError("durations cannot be negative")
    period = facts.period
    minutes_count = facts.measured_in == MINUTES
    broad_s = max(facts.broad_s, facts.strict_s)
    upper_s = max(facts.upper_s, broad_s)
    period_open = facts.now < period.end
    allowance = sla.allowance_seconds(period, facts.commitment)
    reach = 0
    if not minutes_count:
        # No number of minutes, the vendor's or the buyer's, can be set against this SLA.
        defensible = 0
    elif facts.customer_s is not None:
        # The buyer's failures count only inside windows the vendor itself flagged.
        defensible = min(facts.customer_s, broad_s)
        reach = min(max(facts.customer_upper_s or 0, defensible), upper_s)
    elif facts.logs_required:
        defensible = 0
    else:
        defensible = facts.strict_s
    up_def = sla.uptime_pct(period, defensible)
    up_upper = sla.uptime_pct(period, upper_s)
    # A write-up nobody has read can hold minutes nobody has counted. A refusal that rests on a
    # total is then an open question. One that rests on scope, wording, plan or date is not.
    could_add = facts.writeup_unread if facts.unread_could_add is None else facts.unread_could_add
    # Even then, minutes the vendor wrote about help the buyer only where the buyer's log failed, or
    # where it was not looking.
    log_could_reach = facts.customer_s is None or facts.customer_anywhere_s is None \
        or sla.breaches(period, facts.commitment, max(facts.customer_anywhere_s, reach) + facts.customer_dark_s)

    def done(outcome: str, *reasons: str, credit: int | None = None) -> Decision:
        codes = list(reasons)
        if facts.clause_archived and "SLA_ARCHIVED" not in codes:
            codes.append("SLA_ARCHIVED")
        if outcome == CLAIM_READY and (facts.clause_archived or not minutes_count):
            raise ValueError("a claim needs the live SLA text and an SLA that counts minutes")
        if period_open and (outcome != REFUSED or "BELOW_THRESHOLD" in codes):
            codes.append("PERIOD_OPEN")
        for code in codes:
            if code not in REASONS:
                raise ValueError(f"unknown reason code {code}")
        return Decision(outcome, tuple(codes), defensible, allowance, up_def, up_upper,
                        credit, period_open)

    # Order matters: the cheapest, most certain refusals come first.
    if facts.covered is False:
        return done(REFUSED, "NOT_COVERED_SERVICE")
    if not facts.clause_ok:
        return done(REFUSED, "CLAUSE_UNVERIFIED")
    total_open = minutes_count and not sla.breaches(period, facts.commitment, upper_s)
    if total_open and not could_add:
        if not facts.history_complete:
            return done(REFUSED, "INCOMPLETE_HISTORY")
        return done(REFUSED, "BELOW_THRESHOLD")
    if facts.deadline is not None and facts.now >= facts.deadline:
        return done(REFUSED, "DEADLINE_PASSED")
    if facts.plan_declared is not None and facts.plan_declared != facts.plan_required:
        return done(REFUSED, "PLAN_NOT_COVERED")
    if total_open:
        if facts.covered and facts.plan_declared is not None and not log_could_reach:
            return done(REFUSED, "CUSTOMER_EVIDENCE_BELOW_THRESHOLD")
        return done(EVIDENCE_REQUEST, "WRITEUP_UNREAD")
    if facts.covered is None:
        return done(EVIDENCE_REQUEST, "COVERAGE_UNKNOWN")
    if facts.plan_declared is None:
        return done(EVIDENCE_REQUEST, "PLAN_UNKNOWN")
    if not minutes_count:
        # The flags say where to look. Few flagged minutes do not mean few failures, so this is
        # never a refusal for want of minutes either.
        return done(EVIDENCE_REQUEST, "CUSTOMER_LOGS_REQUIRED")

    if sla.breaches(period, facts.commitment, defensible):
        # Anything that casts doubt sends the case to a person. Doubt can only block.
        if facts.exclusion_risk:
            return done(EVIDENCE_REQUEST, "EXCLUSION_RISK")
        if facts.audience_risk:
            return done(EVIDENCE_REQUEST, "AUDIENCE_RISK")
        if facts.writeup_unread:
            return done(EVIDENCE_REQUEST, "WRITEUP_UNREAD")
        basis = ["CUSTOMER_EVIDENCE_CONFIRMS" if facts.customer_s is not None else "ADMITTED_BREACH"]
        if facts.clause_archived:
            return done(EVIDENCE_REQUEST, "SLA_ARCHIVED", *basis)
        tail = ["NOTICE_REQUIRED"] if facts.notice_required else []
        if facts.credit_model == "formula":
            return done(CLAIM_READY, *basis, "FORMULA_CREDIT", *tail)
        tier = sla.tier_for(facts.tiers, up_def)
        if tier is None:
            return done(CLAIM_READY, *basis, "TIER_GAP", *tail)
        return done(CLAIM_READY, *basis, *tail, credit=tier.credit_pct)
    if facts.customer_s is not None:
        # A log that was not looking is not evidence of uptime.
        possible = min(defensible + facts.customer_unwatched_s, broad_s)
        if sla.breaches(period, facts.commitment, possible):
            return done(EVIDENCE_REQUEST, "LOG_GAP")
        if sla.breaches(period, facts.commitment, reach):
            return done(EVIDENCE_REQUEST, "NARRATIVE_ONLY_WINDOW")
        if sla.breaches(period, facts.commitment, min(reach + facts.customer_unwatched_upper_s, upper_s)):
            return done(EVIDENCE_REQUEST, "LOG_GAP")
        if could_add and log_could_reach:
            return done(EVIDENCE_REQUEST, "WRITEUP_UNREAD")
        return done(REFUSED, "CUSTOMER_EVIDENCE_BELOW_THRESHOLD")
    if facts.logs_required:
        return done(EVIDENCE_REQUEST, "CUSTOMER_LOGS_REQUIRED")
    return done(EVIDENCE_REQUEST, "BREACH_ONLY_AT_UPPER_BOUND")
