"""The clerk writes the text a person reads. Templates only, no model.

Every sentence is filled from numbers the gate already fixed. The clerk cannot
change an outcome and never sends anything anywhere.
"""

from __future__ import annotations

from . import bounds, gate, sla
from .cases import Assessment
from .feeds import iso
from .registry import Vendor


def _minutes(seconds: int) -> str:
    return sla.fmt_minutes(seconds)


def _windows(intervals: list[bounds.Interval], limit: int = 12) -> list[str]:
    lines = [f"{iso(start)} to {iso(end)}" for start, end in intervals[:limit]]
    if len(intervals) > limit:
        lines.append(f"and {len(intervals) - limit} more windows listed in the case data")
    return lines


def headline(assessment: Assessment, vendor: Vendor) -> str:
    decision, case = assessment.decision, assessment.case
    upper_min = _minutes(assessment.facts.upper_s)
    allowance = sla.fmt_minutes(decision.allowance_s)
    first = decision.reasons[0]
    if first == "NOT_COVERED_SERVICE":
        return f"{vendor.name}'s SLA does not cover {case.scope}. No claim."
    if first == "CLAUSE_UNVERIFIED":
        return f"We could not confirm {vendor.name}'s SLA wording today, so we will not rely on it."
    if first == "BELOW_THRESHOLD":
        return (f"{vendor.name} admits at most {upper_min} minutes; "
                f"the SLA allows {allowance}. No breach.")
    if first == "INCOMPLETE_HISTORY":
        return "We do not hold the whole period yet, so we cannot say the commitment was met or missed."
    if first == "DEADLINE_PASSED":
        return f"The window to ask {vendor.name} for this credit has closed."
    if first == "PLAN_NOT_COVERED":
        return f"The SLA covers the {vendor.plan} plan, which is not the plan you declared."
    if first == "COVERAGE_UNKNOWN":
        return f"We cannot tell from the SLA text whether {case.scope} is covered. A person must confirm."
    if first == "PLAN_UNKNOWN":
        return f"Tell us whether you are on the {vendor.plan} plan."
    if first == "EXCLUSION_RISK":
        return f"{vendor.name}'s own account points at a cause its SLA excludes. Check before filing."
    if first == "CUSTOMER_LOGS_REQUIRED":
        return (f"{vendor.name} admits up to {upper_min} minutes against an allowance of {allowance}. "
                "The SLA needs your own logs to turn that into a claim.")
    if first == "BREACH_ONLY_AT_UPPER_BOUND":
        return ("A breach exists only if the degraded minutes count as downtime. "
                "Your logs for the listed windows decide.")
    if first == "CUSTOMER_EVIDENCE_BELOW_THRESHOLD":
        return ("Your logs watched every window the vendor flagged and show "
                f"{_minutes(assessment.facts.customer_s or 0)} minutes of failures, "
                f"against an allowance of {allowance}. No claim.")
    if first == "LOG_GAP":
        return (f"Your logs missed {_minutes(assessment.facts.customer_unwatched_s)} of the "
                f"{_minutes(assessment.facts.broad_s)} minutes {vendor.name} flagged. "
                "We will not call that uptime.")
    if decision.outcome == gate.CLAIM_READY:
        credit = f"{decision.credit_pct}% of the monthly fee" if decision.credit_pct else "a credit set by formula"
        return (f"Defensible claim: {_minutes(decision.defensible_s)} minutes of downtime against "
                f"an allowance of {allowance}. Published credit: {credit}. Waiting for your approval.")
    return gate.REASONS[first]


def evidence_request(assessment: Assessment, vendor: Vendor) -> list[str]:
    """Exactly what the buyer needs to bring. Empty unless the outcome is EVIDENCE_REQUEST."""
    decision = assessment.decision
    if decision.outcome != gate.EVIDENCE_REQUEST:
        return []
    asks: list[str] = []
    reasons = decision.reasons
    if "COVERAGE_UNKNOWN" in reasons:
        asks.append(f"Confirm with {vendor.name}, or from your order form, whether "
                    f"{assessment.case.scope} is inside the SLA.")
    if "PLAN_UNKNOWN" in reasons:
        asks.append(f"Confirm that your contract is the {vendor.plan} plan.")
    if "EXCLUSION_RISK" in reasons:
        asks.append("Read the vendor's stated cause for these incidents against the SLA exclusions.")
    if "CUSTOMER_LOGS_REQUIRED" in reasons or "BREACH_ONLY_AT_UPPER_BOUND" in reasons:
        asks.append("Export your request or probe logs for these windows (UTC). Only failures "
                    "inside them can be counted:")
        asks.extend("  " + line for line in _windows(assessment.case.upper))
        asks.append(f"You need more than {sla.fmt_minutes(decision.allowance_s)} minutes of failures "
                    "inside those windows for a claim to stand.")
    if "LOG_GAP" in reasons:
        asks.append("Your logs have no checks in these flagged windows (UTC). Export logs that cover them:")
        asks.extend("  " + line for line in _windows(list(assessment.unwatched)))
        asks.append(f"You need more than {sla.fmt_minutes(decision.allowance_s)} minutes of failures "
                    "inside flagged windows for a claim to stand. So far your logs show "
                    f"{_minutes(assessment.facts.customer_s or 0)}.")
    if "NARRATIVE_ONLY_WINDOW" in reasons:
        asks.append("Part of your downtime falls outside the vendor's status flags and inside windows "
                    "taken from its written updates. Read the quoted sentences and decide whether to "
                    "rely on them.")
    if "PERIOD_OPEN" in reasons:
        asks.append("The period is still open. Totals can grow until it ends.")
    if assessment.deadline:
        asks.append(f"Earliest reading of the deadline to notify {vendor.name}: {iso(assessment.deadline)}.")
    return asks


def claim_draft(assessment: Assessment, vendor: Vendor, tenant_name: str, sample: bool) -> str:
    """A draft for a person to review and send themselves. Empty unless CLAIM_READY."""
    decision, case = assessment.decision, assessment.case
    if decision.outcome != gate.CLAIM_READY:
        return ""
    lines = []
    if sample:
        lines.append("SAMPLE: the customer log behind this draft is made-up test data.")
    lines += [
        "DRAFT. Nothing has been sent. A person must review and send this.",
        "",
        f"To: {vendor.name} support",
        f"Subject: Service credit request, {case.scope}, {case.period.label}",
        "",
        f"We are a {vendor.plan} customer ({tenant_name}). Under your SLA ({vendor.sla_url}) "
        f"you commit to {vendor.commitment}% availability per {vendor.period}.",
        f"For {case.period.label} our records show {_minutes(decision.defensible_s)} minutes of "
        f"unavailability for {case.scope}, inside windows your own status page reports. "
        f"The allowance at {vendor.commitment}% is {sla.fmt_minutes(decision.allowance_s)} minutes.",
        f"That is an availability of {sla.fmt_pct(decision.uptime_at_defensible)}%.",
    ]
    if decision.credit_pct is not None:
        lines.append(f"Your published table gives a credit of {decision.credit_pct}% for that level.")
    else:
        lines.append("Your SLA sets the credit by formula. Please confirm the amount.")
    lines += ["", "Windows (UTC), each inside an incident on your status page:"]
    lines += ["  " + line for line in _windows(list(assessment.customer_windows) or case.strict)]
    lines += ["", "Status page incidents relied on:"]
    lines += [f"  {c.incident.name} ({c.incident.shortlink or c.incident.id})" for c in case.contributions]
    if vendor.customer_logs_required:
        lines += ["", "Our log files for these windows are attached."]
    return "\n".join(lines)
