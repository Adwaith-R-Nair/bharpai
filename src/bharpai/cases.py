"""Build cases and assess them.

A case is one (vendor, scope, period): for example Vercel, content serving,
December 2026. Its downtime totals come from the vendor's own feed. Windows
that the model read from the narrative arrive already checked by code and can
only widen the upper bound.

This module must never import the model client (see tests/test_boundaries.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from . import bounds, evidence, gate, sla
from .bounds import Interval
from .clauses import ClauseCheck
from .feeds import Incident, iso
from .registry import Vendor
from .tenant import Subscription


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


@dataclass(frozen=True)
class Contribution:
    incident: Incident
    components: tuple[str, ...]
    strict: tuple[Interval, ...]
    broad: tuple[Interval, ...]
    narrative: tuple[Interval, ...]
    has_timeline: bool
    open_ended: bool

    @property
    def end(self) -> datetime | None:
        ends = [interval[1] for interval in self.broad + self.narrative]
        return max(ends) if ends else None


@dataclass(frozen=True)
class Case:
    id: str
    vendor: str
    scope: str
    covered: bool | None
    scope_quote: str | None
    period: sla.Period
    contributions: tuple[Contribution, ...]
    history_complete: bool

    def _all(self, field: str) -> list[Interval]:
        out: list[Interval] = []
        for contribution in self.contributions:
            out.extend(getattr(contribution, field))
        return bounds.merge(out)

    @property
    def strict(self) -> list[Interval]:
        return self._all("strict")

    @property
    def broad(self) -> list[Interval]:
        return self._all("broad")

    @property
    def upper(self) -> list[Interval]:
        return bounds.merge(self._all("broad") + self._all("narrative"))


# incident id -> component name -> accepted narrative windows (already quote-checked by code)
Narrative = dict[str, dict[str, list[Interval]]]


def build(vendor: Vendor, subscription: Subscription, incidents: list[Incident], now: datetime,
          coverage_start: datetime | None, feed_ok: bool,
          narrative: Narrative | None = None) -> list[Case]:
    narrative = narrative or {}
    grouped: dict[tuple[str, str], dict] = {}
    for incident in sorted(incidents, key=lambda item: item.created_at):
        if incident.impact == "maintenance":
            continue
        per_scope: dict[str, dict] = {}
        extra = narrative.get(incident.id, {})
        names = list(bounds.component_names(incident))
        names += [name for name in extra if name not in names]
        for component in names:
            scope = vendor.scope_of(component)
            scope_name = scope.name if scope else component
            if scope_name not in subscription.uses:
                continue
            windows = bounds.windows_for(incident, component, now)
            entry = per_scope.setdefault(scope_name, {
                "scope": scope, "components": [], "strict": [], "broad": [], "narrative": [],
                "has_timeline": False, "open_ended": False})
            entry["components"].append(component)
            entry["strict"] += windows.strict
            entry["broad"] += windows.broad
            entry["narrative"] += extra.get(component, [])
            entry["has_timeline"] |= windows.has_timeline
            entry["open_ended"] |= windows.open_ended
        for scope_name, entry in per_scope.items():
            spans = bounds.merge(entry["broad"] + entry["narrative"])
            if not spans:
                continue
            for period in sla.periods_touching(vendor.period, spans[0][0], spans[-1][1]):
                contribution = Contribution(
                    incident, tuple(entry["components"]),
                    tuple(bounds.merge(bounds.clip(entry["strict"], period.start, period.end))),
                    tuple(bounds.merge(bounds.clip(entry["broad"], period.start, period.end))),
                    tuple(bounds.merge(bounds.clip(entry["narrative"], period.start, period.end))),
                    entry["has_timeline"], entry["open_ended"])
                if not contribution.broad and not contribution.narrative:
                    continue
                bucket = grouped.setdefault((scope_name, period.label), {
                    "scope": entry["scope"], "period": period, "items": []})
                bucket["items"].append(contribution)
    cases = []
    for (scope_name, label), bucket in grouped.items():
        scope, period = bucket["scope"], bucket["period"]
        complete = feed_ok and coverage_start is not None and coverage_start <= period.start
        cases.append(Case(
            id=f"{vendor.id}/{slug(scope_name)}/{label}", vendor=vendor.id, scope=scope_name,
            covered=scope.covered if scope else None,
            scope_quote=scope.quote if scope else None,
            period=period, contributions=tuple(bucket["items"]), history_complete=complete))
    return sorted(cases, key=lambda case: (case.period.start, case.scope), reverse=True)


@dataclass(frozen=True)
class Assessment:
    case: Case
    facts: gate.CaseFacts
    decision: gate.Decision
    eligible_at: datetime | None
    deadline: datetime | None
    customer_windows: tuple[Interval, ...]
    unwatched: tuple[Interval, ...] = ()     # flagged windows the buyer's log did not watch

    def receipt_body(self, clause: ClauseCheck) -> dict[str, object]:
        """What the DECISION receipt records. Everything needed to recompute the outcome."""
        case, facts = self.case, self.facts
        return {
            "case": case.id, "vendor": case.vendor, "scope": case.scope, "period": case.period.label,
            "covered": case.covered, "plan_required": facts.plan_required,
            "plan_declared": facts.plan_declared, "commitment_pct": facts.commitment,
            "strict_s": facts.strict_s, "broad_s": facts.broad_s, "upper_s": facts.upper_s,
            "customer_s": facts.customer_s, "customer_upper_s": facts.customer_upper_s,
            "history_complete": facts.history_complete, "clause_ok": facts.clause_ok,
            "clause_reason": clause.reason, "exclusion_risk": facts.exclusion_risk,
            "eligible_at": iso(self.eligible_at) if self.eligible_at else None,
            "deadline": iso(self.deadline) if self.deadline else None,
            "incidents": [{"id": c.incident.id, "hash": c.incident.content_hash,
                           "strict_s": bounds.total_seconds(list(c.strict)),
                           "broad_s": bounds.total_seconds(list(c.broad)),
                           "narrative_s": bounds.total_seconds(list(c.narrative))}
                          for c in case.contributions],
            **({"customer_unwatched_s": facts.customer_unwatched_s} if facts.customer_s is not None else {}),
            **self.decision.to_body(),
        }


def assess(case: Case, vendor: Vendor, clause: ClauseCheck, subscription: Subscription,
           now: datetime, probes: tuple[evidence.Probe, ...] | None = None,
           exclusion_risk: bool = False) -> Assessment:
    upper = case.upper
    strict_s = bounds.total_seconds(case.strict)
    upper_s = bounds.total_seconds(upper)
    allowance = sla.allowance_seconds(case.period, vendor.commitment)
    eligible_at = bounds.crossing_time(upper, allowance)
    ends = [c.end for c in case.contributions if c.end is not None]
    deadline = sla.deadline(vendor.deadline_rule, vendor.deadline_days, case.period,
                            eligible_at, max(ends) if ends else None)
    broad_s = bounds.total_seconds(case.broad)
    customer_s: int | None = None
    customer_upper_s: int | None = None
    customer_windows: tuple[Interval, ...] = ()
    unwatched: tuple[Interval, ...] = ()
    if probes is not None:
        in_period = bounds.clip(evidence.failure_intervals(probes), case.period.start, case.period.end)
        # Entitlement counts failures inside the vendor's status flags only.
        customer_windows = tuple(evidence.intersect(in_period, case.broad))
        customer_s = bounds.total_seconds(list(customer_windows))
        customer_upper_s = bounds.total_seconds(evidence.intersect(in_period, upper))
        unwatched = tuple(evidence.subtract(case.broad, evidence.watched_intervals(probes)))
    facts = gate.CaseFacts(
        covered=case.covered, clause_ok=clause.ok, commitment=vendor.commitment, period=case.period,
        credit_model=vendor.credit_model, tiers=vendor.tiers,
        logs_required=vendor.customer_logs_required, plan_required=vendor.plan,
        plan_declared=subscription.plan, strict_s=strict_s, broad_s=broad_s, upper_s=upper_s,
        customer_s=customer_s, customer_upper_s=customer_upper_s,
        history_complete=case.history_complete, deadline=deadline, now=now,
        exclusion_risk=exclusion_risk,
        customer_unwatched_s=bounds.total_seconds(list(unwatched)))
    return Assessment(case, facts, gate.decide(facts), eligible_at, deadline, customer_windows, unwatched)
