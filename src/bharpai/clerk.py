"""The clerk writes the text a person reads. Templates only, no model.

Every sentence is filled from numbers the gate already fixed. The clerk cannot
change an outcome and never sends anything anywhere.
"""

from __future__ import annotations

from . import bounds, evidence, gate, sla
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
    if first == "AUDIENCE_RISK":
        return (f"{vendor.name}'s own account says an incident here hit free-plan customers. "
                "Check that it reached you before filing.")
    if first == "WRITEUP_UNREAD":
        return ("The numbers support a claim, but the vendor's write-up could not be read this run. "
                "Held until it is read.")
    if decision.outcome == gate.CLAIM_READY:
        return (f"Defensible claim: {_minutes(decision.defensible_s)} minutes of downtime against "
                f"an allowance of {allowance}. {_credit_line(decision)} Waiting for your approval.")
    return gate.REASONS[first]


def _credit_line(decision: gate.Decision) -> str:
    if decision.credit_pct is not None:
        return f"Published credit tier: {decision.credit_pct}%."
    if "TIER_GAP" in decision.reasons:
        return "The SLA's credit table has no row for this exact level, so the vendor must say what applies."
    return "The SLA sets the credit by a formula that needs figures only the vendor holds."


def _relied(assessment: Assessment) -> list:
    """The incidents a claim rests on: flagged by the vendor, not past their own deadline, and,
    where the buyer's log is the evidence, overlapping a window that log confirms."""
    flagged = [c for c in assessment.case.counted if c.broad]
    if assessment.facts.customer_s is None:
        return [c for c in flagged if c.strict]
    confirmed = list(assessment.customer_windows)
    return [c for c in flagged if evidence.intersect(list(c.broad), confirmed)]


def _after_fix(assessment: Assessment) -> bool:
    """Do any of the minutes a claim rests on fall after the vendor posted that a fix was in
    and it was watching? The status flags still count them. A person should know."""
    relied = list(assessment.customer_windows) if assessment.facts.customer_s is not None \
        else list(assessment.case.strict)
    for contribution in _relied(assessment):
        incident = contribution.incident
        for index, update in enumerate(incident.updates):
            if update.status != "monitoring":
                continue
            later = incident.updates[index + 1].at if index + 1 < len(incident.updates) else incident.resolved_at
            watching = [(update.at, later)] if later and later > update.at else []
            if evidence.intersect(evidence.intersect(watching, list(contribution.broad)), relied):
                return True
    return False


def before_filing(assessment: Assessment, vendor: Vendor, model_on: bool) -> list[str]:
    """What a person must still check. Empty unless the outcome is CLAIM_READY."""
    decision = assessment.decision
    if decision.outcome != gate.CLAIM_READY:
        return []
    checks = ["Check the listed windows against your own records. The agent has not seen your contract."]
    notice = vendor.quote("notice")
    if notice is not None:
        checks.append(f'The SLA also asks for notice: "{notice.text}". Confirm you gave it in time.')
    exclusion = vendor.quote("cause_exclusion")
    if model_on:
        checks.append("The agent read the vendor's write-ups for these incidents and found no stated "
                      "outside cause and no free-plan-only audience. Read them yourself as well.")
    else:
        checks.append("The agent did not read the vendor's write-ups in this run. Read them for causes "
                      "the SLA excludes and for who was affected.")
    if exclusion is not None:
        checks.append(f'The SLA excludes some causes: "{exclusion.text}".')
    if _after_fix(assessment):
        checks.append(f"Some of these minutes fall after {vendor.name} posted that a fix was in place and "
                      "it was monitoring. Its status flags still showed a problem then, but expect "
                      "those minutes to be questioned.")
    if not assessment.case.history_complete:
        checks.append("The agent's copy of the vendor's feed does not reach back to the start of this "
                      "period, or the feed could not be read on this run. The totals may be low.")
    if "TIER_GAP" in decision.reasons:
        checks.append("Your availability falls between two rows of the vendor's credit table. "
                      "Ask the vendor which row applies.")
    expired = [c for c in assessment.case.contributions if c.expired]
    if expired:
        checks.append(f"{len(expired)} earlier incident(s) in this period are past their own deadline "
                      "and are left out of this draft.")
    if decision.period_open:
        checks.append("The period is still open. If more downtime is flagged the numbers will change.")
    return checks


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
    if "AUDIENCE_RISK" in reasons:
        asks.append("The vendor's write-up says an incident here affected free-plan customers. "
                    "Confirm from your own records that it reached your plan.")
    if "WRITEUP_UNREAD" in reasons:
        asks.append("Nothing is needed from you yet. The agent will read the vendor's write-up on a "
                    "later run. You can also read it yourself from the incident links below.")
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
        f"We are a customer on the {vendor.plan} plan ({tenant_name}). Under your SLA ({vendor.sla_url}) "
        f"you commit to {vendor.commitment}% availability per {case.period.kind}.",
        f"For {case.period.label} our records show {_minutes(decision.defensible_s)} minutes of "
        f"unavailability for {case.scope}, inside windows your own status page reports. "
        f"The allowance at {vendor.commitment}% is {sla.fmt_minutes(decision.allowance_s)} minutes.",
        f"That is an availability of {sla.fmt_pct(decision.uptime_at_defensible)}%.",
    ]
    if decision.credit_pct is not None:
        lines.append(f"Your published table gives a credit of {decision.credit_pct}% for that level.")
    elif "TIER_GAP" in decision.reasons:
        lines.append("Your published table has no row for that exact level. Please confirm the credit that applies.")
    else:
        lines.append("Your SLA sets the credit by formula. Please confirm the amount.")
    lines += ["", "Windows (UTC), each inside an incident on your status page:"]
    lines += ["  " + line for line in _windows(list(assessment.customer_windows) or case.strict)]
    lines += ["", "Status page incidents relied on:"]
    lines += [f"  {c.incident.name} ({c.incident.shortlink or c.incident.id})" for c in _relied(assessment)]
    if vendor.customer_logs_required:
        lines += ["", "Our log files for these windows are attached."]
    return "\n".join(lines)
