"""Build cases and assess them.

A case is one (vendor, scope, period): for example Vercel, content serving,
December 2026. Its downtime totals come from the vendor's own feed. Windows
that the model read from the narrative arrive already checked by code and can
only widen the upper bound.

This module must never import the model client (see tests/test_boundaries.py).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from . import bounds, evidence, gate, sla
from .bounds import Interval
from .clauses import ClauseCheck, normalise
from .feeds import Incident, iso
from .registry import MINUTES, Vendor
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
    own_deadline: datetime | None = None   # set when the SLA gives each incident its own deadline
    expired: bool = False                  # that deadline has passed

    @property
    def flagged_end(self) -> datetime | None:
        """When the vendor's own flags for this incident stop. Windows read by the model do not count."""
        return max((interval[1] for interval in self.broad), default=None)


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
    measured_in: str = MINUTES
    measure_quote: str | None = None

    @property
    def counted(self) -> tuple[Contribution, ...]:
        """The incidents this case may still rest on. Where each incident has its own deadline,
        one that has run out drops from the totals. If every one has run out, all are kept so
        the gate can see what was missed and refuse for the right reason."""
        live = tuple(c for c in self.contributions if not c.expired)
        return live if any(c.broad for c in live) or not any(c.expired for c in self.contributions) \
            else self.contributions

    def _all(self, field: str) -> list[Interval]:
        out: list[Interval] = []
        for contribution in self.counted:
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
NARRATIVE_REACH = timedelta(days=3)   # a write-up cannot move an incident further back than this
PER_INCIDENT = "billing_month_after_incident"


def build(vendor: Vendor, subscription: Subscription, incidents: list[Incident], now: datetime,
          coverage_start: datetime | None, feed_ok: bool,
          narrative: Narrative | None = None,
          known_until: dict[str, datetime] | None = None) -> list[Case]:
    """`known_until` caps an incident we can no longer see in the feed at the moment we last saw it.
    An open incident must not keep growing on the strength of data we no longer have."""
    narrative = narrative or {}
    known_until = known_until or {}
    scope_names = {scope.name for scope in vendor.scopes}
    grouped: dict[tuple[str, bool, str], dict] = {}
    for incident in sorted(incidents, key=lambda item: (item.created_at, item.id)):
        if incident.impact == "maintenance":
            continue
        per_scope: dict[tuple[str, bool], dict] = {}
        extra = narrative.get(incident.id, {})
        seen_until = min(known_until.get(incident.id, now), now)
        flagged_names = bounds.component_names(incident)
        names = list(flagged_names) + [name for name in extra if name not in flagged_names]
        for component in names:
            scope = vendor.scope_of(component)
            scope_name = scope.name if scope else component
            if scope_name not in subscription.uses:
                continue
            if component in flagged_names:
                windows = bounds.windows_for(incident, component, seen_until)
            else:
                # A name only the model's reading supplied. It gets no status windows at all,
                # so a reading can never add a flagged minute, whatever name it lands on.
                windows = bounds.ComponentWindows(component, (), (), False, incident.resolved_at is None)
            # Mapped and unmapped names never share a case, even when spelled the same:
            # coverage comes from the registry and from nothing else.
            entry = per_scope.setdefault((scope_name, scope is not None), {
                "scope": scope, "components": [], "strict": [], "broad": [], "narrative": [],
                "has_timeline": False, "open_ended": False})
            entry["components"].append(component)
            entry["strict"] += windows.strict
            entry["broad"] += windows.broad
            entry["narrative"] += bounds.clip(extra.get(component, []), incident.created_at - NARRATIVE_REACH,
                                              now)
            entry["has_timeline"] |= windows.has_timeline
            entry["open_ended"] |= windows.open_ended
        for (scope_name, mapped), entry in per_scope.items():
            spans = bounds.merge(entry["broad"] + entry["narrative"])
            if not spans:
                continue
            flags = bounds.merge(entry["broad"])
            # The incident's own first flag, before any cut at a month boundary. An incident
            # that runs over midnight on the last day has one start and so one deadline.
            first_flag = flags[0][0] if flags else None
            for period in sla.periods_touching(vendor.period, spans[0][0], spans[-1][1]):
                contribution = Contribution(
                    incident, tuple(entry["components"]),
                    tuple(bounds.merge(bounds.clip(entry["strict"], period.start, period.end))),
                    tuple(bounds.merge(bounds.clip(entry["broad"], period.start, period.end))),
                    tuple(bounds.merge(bounds.clip(entry["narrative"], period.start, period.end))),
                    entry["has_timeline"], entry["open_ended"])
                if not contribution.broad and not contribution.narrative:
                    continue
                if vendor.deadline_rule == PER_INCIDENT and contribution.broad:
                    # Dated from when the incident began or was first flagged, whichever is earlier.
                    # A window the model read cannot move it.
                    began = min(incident.created_at, first_flag) if first_flag else incident.created_at
                    own = sla.deadline(vendor.deadline_rule, vendor.deadline_days, period, None, began)
                    contribution = replace(contribution, own_deadline=own, expired=now >= own)
                bucket = grouped.setdefault((scope_name, mapped, period.label), {
                    "scope": entry["scope"], "period": period, "items": []})
                bucket["items"].append(contribution)
    cases = []
    scope_slugs = {slug(name) for name in scope_names}
    taken: set[str] = set()
    for (scope_name, mapped, label), bucket in sorted(grouped.items(), key=lambda item: (not item[0][1], item[0])):
        scope, period = bucket["scope"], bucket["period"]
        # An unmapped component whose name comes out like a scope's gets its own id, and so do
        # two unmapped names that come out alike. Two cases never share an id.
        name_slug = slug(scope_name) + ("-unmapped" if not mapped and slug(scope_name) in scope_slugs else "")
        case_id = f"{vendor.id}/{name_slug}/{label}"
        if case_id in taken:
            mark = hashlib.sha256(scope_name.encode("utf-8")).hexdigest()[:6]
            case_id = f"{vendor.id}/{name_slug}-{mark}/{label}"
        taken.add(case_id)
        complete = feed_ok and coverage_start is not None and coverage_start <= period.start
        cases.append(Case(
            id=case_id, vendor=vendor.id, scope=scope_name,
            covered=scope.covered if scope else None,
            scope_quote=scope.quote if scope else None,
            period=period, contributions=tuple(bucket["items"]), history_complete=complete,
            measured_in=scope.measured_in if scope else MINUTES,
            measure_quote=scope.measure_quote if scope else None))
    return sorted(cases, key=lambda case: (case.period.start, case.scope), reverse=True)


_CLOCK_TIME = re.compile(r"\d:\d\d")


def named(words: tuple[str, ...], text: str) -> bool:
    return any(re.search(rf"(?<![A-Za-z]){re.escape(word)}(?![A-Za-z])", text, re.IGNORECASE)
               for word in words)


def can_add_minutes(vendor: Vendor, case: Case, incident: Incident) -> bool:
    """Could a reading of this write-up add a window to this case? Plain code can rule most out:
    a window needs a clock time in the vendor's words, near this period, for a service in this
    scope. Where it cannot rule one out the answer is yes."""
    own = next((c for c in case.contributions if c.incident.id == incident.id), None)
    text = normalise(" ".join([incident.name] + [update.body for update in incident.updates]))
    if incident.impact == "maintenance" or (own and own.expired) or not _CLOCK_TIME.search(text):
        return False
    times = [incident.created_at] + [update.at for update in incident.updates]
    if incident.resolved_at:
        times.append(incident.resolved_at)
    if max(times) + NARRATIVE_REACH <= case.period.start or incident.created_at - NARRATIVE_REACH >= case.period.end:
        return False
    if own or case.scope == bounds.UNATTRIBUTED:
        # A window on a service the text does not name is filed as unattributed, whatever it is.
        return True

    def in_scope(component: str) -> bool:
        scope = vendor.scope_of(component)
        return (scope.name if scope else component) == case.scope
    return any(in_scope(name) for name in incident.components) or any(
        in_scope(name) and named(vendor.aliases_of(name), text) for name in vendor.service_names)


@dataclass(frozen=True)
class Assessment:
    case: Case
    facts: gate.CaseFacts
    decision: gate.Decision
    eligible_at: datetime | None
    deadline: datetime | None
    customer_windows: tuple[Interval, ...]
    unwatched: tuple[Interval, ...] = ()     # the windows a LOG_GAP is about, else the flagged ones not watched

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
            "clause_reason": clause.reason, "clause_source": clause.source, "clause_url": clause.text_url,
            "measured_in": facts.measured_in, "exclusion_risk": facts.exclusion_risk,
            **({"audience_risk": True} if facts.audience_risk else {}),
            **({"writeup_unread": True} if facts.writeup_unread else {}),
            **({"unread_could_add": True} if facts.unread_could_add else {}),
            "eligible_at": iso(self.eligible_at) if self.eligible_at else None,
            "deadline": iso(self.deadline) if self.deadline else None,
            "incidents": [{"id": c.incident.id, "hash": c.incident.content_hash,
                           "strict_s": bounds.total_seconds(list(c.strict)),
                           "broad_s": bounds.total_seconds(list(c.broad)),
                           "narrative_s": bounds.total_seconds(list(c.narrative)),
                           **({"expired": True} if c.expired else {})}
                          for c in case.contributions],
            **({"customer_unwatched_s": facts.customer_unwatched_s,
                "customer_unwatched_upper_s": facts.customer_unwatched_upper_s,
                "customer_dark_s": facts.customer_dark_s,
                "customer_anywhere_s": facts.customer_anywhere_s,
                "customer_windows": [[iso(a), iso(b)] for a, b in self.customer_windows]}
               if facts.customer_s is not None else {}),
            **self.decision.to_body(),
            # An SLA that counts something else has no allowance in minutes and no uptime from them.
            **({} if facts.measured_in == MINUTES else
               {"allowance_min": None, "uptime_at_defensible_pct": None, "uptime_at_upper_pct": None}),
        }


def assess(case: Case, vendor: Vendor, clause: ClauseCheck, subscription: Subscription,
           now: datetime, probes: tuple[evidence.Probe, ...] | None = None,
           exclusion_risk: bool = False, audience_risk: bool = False,
           writeup_unread: bool = False, unread_could_add: bool = False) -> Assessment:
    """Turn a case into facts and a decision.

    Deadline, eligibility, coverage and the buyer's confirmed minutes are all
    worked out from the vendor's status flags. Windows the model read are used
    for `upper_s` and `customer_upper_s` and for nothing else, so the model
    cannot move a deadline, change coverage or add a confirmed minute.
    """
    upper = case.upper
    strict_s = bounds.total_seconds(case.strict)
    upper_s = bounds.total_seconds(upper)
    allowance = sla.allowance_seconds(case.period, vendor.commitment)
    counts_minutes = case.measured_in == MINUTES
    eligible_at = bounds.crossing_time(case.broad, allowance) if counts_minutes else None
    if vendor.deadline_rule == PER_INCIDENT:
        # The date to act by is the first one still ahead. If none is ahead, the last one that passed.
        dates = [c.own_deadline for c in case.contributions if c.own_deadline is not None]
        ahead = [date for date in dates if now < date]
        deadline = min(ahead) if ahead else max(dates, default=None)
    else:
        deadline = sla.deadline(vendor.deadline_rule, vendor.deadline_days, case.period, eligible_at, None)
    broad_s = bounds.total_seconds(case.broad)
    customer_s: int | None = None
    customer_upper_s: int | None = None
    customer_anywhere_s: int | None = None
    customer_windows: tuple[Interval, ...] = ()
    unwatched: tuple[Interval, ...] = ()
    unwatched_upper: tuple[Interval, ...] = ()
    dark_s = 0
    if probes is not None and counts_minutes and case.scope in subscription.evidence_for:
        in_period = bounds.clip(evidence.failure_intervals(probes), case.period.start, case.period.end)
        # Entitlement counts failures inside the vendor's status flags only.
        customer_windows = tuple(evidence.intersect(in_period, case.broad))
        customer_s = bounds.total_seconds(list(customer_windows))
        customer_anywhere_s = bounds.total_seconds(in_period)
        customer_upper_s = bounds.total_seconds(evidence.intersect(in_period, upper))
        watched = evidence.watched_intervals(probes)
        unwatched = tuple(evidence.subtract(case.broad, watched))
        unwatched_upper = tuple(evidence.subtract(upper, watched))
        dark_s = bounds.total_seconds(evidence.subtract([(case.period.start, case.period.end)], watched))
    facts = gate.CaseFacts(
        covered=case.covered, clause_ok=clause.ok, commitment=vendor.commitment, period=case.period,
        credit_model=vendor.credit_model, tiers=vendor.tiers,
        logs_required=vendor.customer_logs_required, plan_required=vendor.plan,
        plan_declared=subscription.plan, strict_s=strict_s, broad_s=broad_s, upper_s=upper_s,
        customer_s=customer_s, customer_upper_s=customer_upper_s,
        history_complete=case.history_complete, deadline=deadline, now=now,
        exclusion_risk=exclusion_risk,
        customer_unwatched_s=bounds.total_seconds(list(unwatched)),
        customer_unwatched_upper_s=bounds.total_seconds(list(unwatched_upper)), customer_dark_s=dark_s,
        audience_risk=audience_risk, writeup_unread=writeup_unread,
        unread_could_add=unread_could_add, customer_anywhere_s=customer_anywhere_s,
        notice_required=vendor.quote("notice") is not None,
        clause_archived=clause.archived, measured_in=case.measured_in)
    decision = gate.decide(facts)
    if decision.reasons[0] == "LOG_GAP" and not sla.breaches(
            case.period, vendor.commitment, min(decision.defensible_s + facts.customer_unwatched_s, broad_s)):
        unwatched = unwatched_upper      # the time that matters is time the vendor only wrote about
    return Assessment(case, facts, decision, eligible_at, deadline, customer_windows, unwatched)
