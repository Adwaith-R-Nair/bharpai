"""One unattended run: read the vendors, check the clauses, decide, record.

Everything here is plain code. The model, when one is configured, is reached
only through the `reader` and `investigate` arguments, and what they return has
already been checked by code before it gets here. The decisions themselves are worked out in
derive.py, from inputs alone, so `replay` can work them out again.
"""

from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import __version__, bounds, cases, clauses, clerk, derive, evidence, feeds, gate, ledger, netpolicy, sla
from . import registry as registry_mod
from . import tenant as tenant_mod
from . import evidence_help, writeups
from .feeds import Incident, iso
from .store import State, Store, file_sha256, json_text, write_json, write_text
from .writeups import Budget, Reader

FEED_PAGE_SIZE = 50
# Called between the readings and the final decision, once for all vendors: (the inputs and the
# SLA text of each vendor, the budget it shares with the reader, notes, the cases the model failed
# on) -> for each vendor, findings by incident and views by case. A finding is shaped like
# reader.Reading. Of that, only `windows`, `exclusion_risk`, `audience_risk` and `ref` are used, so
# whatever it finds can widen an upper bound or cast doubt and nothing else. `ref` goes into the
# DECISION receipt. The SLA text is not part of the inputs, because no decision may rest on it
# except through the clause check. See casework.py.
Investigate = Callable[[list[tuple[derive.Inputs, str]], Budget, Any, dict[str, str]],
                       list[tuple[dict[str, Any], dict[str, Any], frozenset[str]]]]


# ---------------------------------------------------------------- gathering the inputs


class Notes:
    """Writes this run's receipts and keeps its counts."""

    def __init__(self, book: ledger.Ledger, stamp: str, run_id: str) -> None:
        self._book, self._stamp, self._run = book, stamp, run_id
        self.counts = {"receipts": 0, "decisions": 0, "snapshots": 0, "vetoes": 0, "readings": 0,
                       "reading_failures": 0, "investigations": 0, "investigator_calls": 0}

    def record(self, kind: str, body: dict[str, Any]) -> ledger.Receipt:
        self.counts["receipts"] += 1
        return self._book.append(kind, self._stamp, self._run, body)

    def veto(self, what: str, code: str, detail: str, **extra: Any) -> None:
        self.counts["vetoes"] += 1
        self.record("VETO", {"what": what, "code": code, "detail": detail[:300], **extra})


@dataclass
class VendorOutcome:
    inputs: derive.Inputs
    feed_ok: bool
    feed_error: str
    skipped: int
    assessments: list[cases.Assessment]
    sla_text: str = ""                  # the page the clause check used, for the investigator to search
    investigations: dict[str, Any] = field(default_factory=dict)    # case id -> what to show of it

    @property
    def vendor(self) -> registry_mod.Vendor:
        return self.inputs.vendor


def _coverage(state: State, vendor_id: str, result: feeds.FeedResult,
              known_before: set[str]) -> datetime | None:
    """From when do we hold every incident? The page lists only the latest ones, so it reaches
    back as far as its earliest posting and no further. An incident posted late with an old
    start says nothing about what else happened around that old start."""
    if not result.incidents or result.covers_from is None:
        return None
    previous = state.coverage_start.get(vendor_id)
    truncated = len(result.incidents) + len(result.skipped) >= FEED_PAGE_SIZE
    overlap = known_before & {incident.id for incident in result.incidents}
    if previous and (overlap or not truncated):
        return min(feeds.parse_time(previous, "coverage_start"), result.covers_from)
    return result.covers_from


def _blind_until(state: State, vendor_id: str, result: feeds.FeedResult | None, stamp: str) -> datetime | None:
    """Until when could an incident we could never read have happened? It goes on counting after it
    has left the page, until it comes back readable. Our history starts after it."""
    blind = state.blind.setdefault(vendor_id, {})
    blind.update({ident: stamp for ident, _why in (result.skipped if result else ())})
    for incident in result.incidents if result else ():
        blind.pop(incident.id, None)
    return max((feeds.parse_time(seen, "blind") for seen in blind.values()), default=None)


def _fetch_text(url: str, policy: netpolicy.Policy, fetch: Callable[..., netpolicy.Fetched],
                notes: Notes) -> tuple[netpolicy.Fetched | None, str]:
    """The page at this address, or why there is none."""
    try:
        return fetch(policy, url), ""
    except netpolicy.Denied as denied:
        notes.veto("fetch", denied.code, denied.detail, url=url)
        return None, str(denied)
    except netpolicy.FetchFailed as failed:
        return None, str(failed)


def _check_clause(vendor: registry_mod.Vendor, policy: netpolicy.Policy, fetch: Callable[..., netpolicy.Fetched],
                  notes: Notes) -> tuple[clauses.ClauseCheck, str]:
    """Are the SLA sentences we rely on still on the vendor's live page? Only when that page does
    not load is the archived copy looked at, and a live page that lost a sentence did load.
    Returns the check and the text it was made on."""
    page, error, source = None, "", clauses.LIVE
    if not vendor.unpinned:
        page, error = _fetch_text(vendor.sla_url, policy, fetch, notes)
        if page is None and vendor.archive_url:
            page, second = _fetch_text(vendor.archive_url, policy, fetch, notes)
            source, error = clauses.ARCHIVE, f"{error}; archived copy: {second}" if second else error
        elif page is not None and page.final_url == vendor.archive_url:
            # The vendor's address sent us to the old copy. That is an archived text, not a live one.
            source, error = clauses.ARCHIVE, "the live address redirects to the archived copy"
    clause = clauses.check(vendor, page.body if page else None, page.sha256 if page else None, error, source,
                           page.final_url if page else "")
    notes.record("CLAUSE_CHECK", {**clause.to_body(), "url": vendor.sla_url})
    return clause, clauses.page_text(page.body) if page else ""


def _last_known(incident: Incident, seen: str | None, now: datetime) -> datetime:
    """Up to when do we know about an incident that is no longer on the feed? The moment we last
    saw it. If it was still open then, it does not keep growing while we are not looking."""
    if seen is not None:
        return feeds.parse_time(seen, "seen")
    # A record from before last-seen times were kept. It is known up to the last
    # thing the vendor wrote on it, and never past the present.
    marks = [incident.created_at] + [u.at for u in incident.updates]
    if incident.resolved_at:
        marks.append(incident.resolved_at)
    return min(max(marks), now)


def _keep(incidents: tuple[Incident, ...], vendor_id: str, state: State, store: Store, stamp: str,
          notes: Notes) -> tuple[int, int]:
    """Store every incident that is new or that the vendor edited. Returns how many of each."""
    held, seen = state.incidents[vendor_id], state.seen.setdefault(vendor_id, {})
    new = changed = 0
    for incident in incidents:
        seen[incident.id] = stamp
        prior = held.get(incident.id)
        if prior == incident.content_hash:
            continue
        store.write_snapshot(incident)
        notes.counts["snapshots"] += 1
        new, changed = new + (prior is None), changed + (prior is not None)
        # A changed hash means the vendor edited an incident we had already read.
        notes.record("SNAPSHOT", {"vendor": vendor_id, "incident": incident.id,
                                  "name": incident.name[:120], "hash": incident.content_hash,
                                  "prior": prior, "resolved": incident.resolved_at is not None})
        held[incident.id] = incident.content_hash
    return new, changed


def _read_log(subscription: tenant_mod.Subscription, notes: Notes) -> tuple[Any, str | None]:
    """The buyer's own log, if any, and its hash. A bad log is rejected whole."""
    if subscription.evidence is None:
        return None, None
    try:
        log_bytes = subscription.evidence.read_bytes()
        return evidence.parse_log(log_bytes.decode("utf-8")), hashlib.sha256(log_bytes).hexdigest()
    except (OSError, UnicodeDecodeError, evidence.EvidenceError) as bad:
        notes.veto("evidence", "LOG_REJECTED", str(bad), vendor=subscription.vendor)
        return None, None


def _gather(vendor: registry_mod.Vendor, subscription: tenant_mod.Subscription, tenant: tenant_mod.Tenant,
            policy: netpolicy.Policy, fetch: Callable[..., netpolicy.Fetched], state: State, store: Store,
            now: datetime, notes: Notes) -> VendorOutcome:
    clause, sla_text = _check_clause(vendor, policy, fetch, notes)
    known_before = set(state.incidents.setdefault(vendor.id, {}))
    feed_error = ""
    result: feeds.FeedResult | None = None
    body: dict[str, Any] = {"vendor": vendor.id, "url": vendor.feed_url}
    try:
        fetched = fetch(policy, vendor.feed_url)
        result = feeds.parse_feed(vendor.id, fetched.body)
        body.update(sha256=fetched.sha256, bytes=len(fetched.body))
    except netpolicy.Denied as denied:
        notes.veto("fetch", denied.code, denied.detail, url=vendor.feed_url)
        feed_error = str(denied)
    except (netpolicy.FetchFailed, feeds.FeedError) as failed:
        feed_error = str(failed)

    new = changed = 0
    coverage: datetime | None = None
    if result is not None:
        new, changed = _keep(result.incidents, vendor.id, state, store, iso(now), notes)
        coverage = _coverage(state, vendor.id, result, known_before)
        if coverage is not None:
            state.coverage_start[vendor.id] = iso(coverage)
        blind = _blind_until(state, vendor.id, result, iso(now))
    else:
        if vendor.id in state.coverage_start:
            coverage = feeds.parse_time(state.coverage_start[vendor.id], "coverage_start")
        blind = _blind_until(state, vendor.id, None, iso(now))
    if coverage is not None and blind is not None:
        coverage = max(coverage, blind)
    skipped = result.skipped if result else ()
    current = {incident.id: incident for incident in result.incidents} if result else {}

    probes, log_sha256 = _read_log(subscription, notes)

    # Incidents that have dropped off the feed's latest page are read back from our snapshots.
    incidents = list(current.values())
    known_until: dict[str, datetime] = {}
    for incident_id, content_hash in state.incidents[vendor.id].items():
        if incident_id not in current:
            incident = store.read_snapshot(vendor.id, incident_id, content_hash)
            incidents.append(incident)
            known_until[incident_id] = _last_known(incident, state.seen.get(vendor.id, {}).get(incident_id), now)
    inputs = derive.Inputs(
        now=now, vendor=vendor, subscription=subscription, clause=clause, incidents=tuple(incidents),
        known_until=known_until, coverage_start=coverage, trustworthy=result is not None and not skipped,
        probes=probes, log_sha256=log_sha256, sample_evidence=tenant.sample_evidence)
    # With the incident hashes in the SNAPSHOT receipts, this is what `replay` needs to know about
    # the feed: whether it was read whole, how far back it reaches, and what has dropped off it.
    body.update(ok=result is not None, error=feed_error[:200], incidents=len(current), new=new,
                changed=changed, skipped=[list(item) for item in skipped[:10]],
                coverage_start=iso(coverage) if coverage else None, frozen=derive.frozen(inputs))
    notes.record("FEED", body)
    return VendorOutcome(inputs, result is not None, feed_error, len(skipped), [], sla_text)


# ---------------------------------------------------------------- the run


def _settle(outcomes: list[VendorOutcome], state: State, notes: Notes) -> None:
    """One signed receipt per decision, written only when the decision or its inputs changed."""
    live_ids: set[str] = set()
    for outcome in outcomes:
        for assessment in outcome.assessments:
            body = derive.decision_body(assessment, outcome.inputs)
            fingerprint = ledger.sha256_hex(ledger.canonical(body))
            case_id = assessment.case.id
            live_ids.add(case_id)
            last = state.cases.get(case_id)
            if last is not None and last["fingerprint"] == fingerprint:
                continue
            body["inputs_sha256"] = derive.inputs_sha256(assessment, outcome.inputs)
            body["supersedes"] = last["seq"] if last else None
            body["was"] = last["outcome"] if last else None
            receipt = notes.record("DECISION", body)
            notes.counts["decisions"] += 1
            state.cases[case_id] = {"fingerprint": fingerprint, "seq": receipt.seq,
                                    "outcome": assessment.decision.outcome,
                                    "first_seq": last["first_seq"] if last else receipt.seq}
    readable = {outcome.vendor.id: outcome.feed_ok for outcome in outcomes}
    for case_id in sorted(set(state.cases) - live_ids):
        # A feed that is down closes nothing. A vendor the buyer took off the list does.
        if readable.get(case_id.split("/", 1)[0], True):
            why = "the vendor feed no longer supports this case" if case_id.split("/", 1)[0] in readable \
                else "the buyer no longer lists this vendor"
            notes.record("CASE_CLOSED", {"case": case_id, "supersedes": state.cases[case_id]["seq"], "detail": why})
            del state.cases[case_id]


def run(data_dir: Path, tenant_path: Path, *, now: datetime | None = None,
        fetch: Callable[..., netpolicy.Fetched] = netpolicy.fetch,
        reader: Reader | None = None, reader_budget: int = 12, investigate: Investigate | None = None,
        call_gap_s: float = 0.0,
        registry: tuple[registry_mod.Vendor, ...] | None = None,
        trusted_keys: dict[str, str] | None = None,
        log: Callable[[str], None] = print) -> dict[str, Any]:
    started = time.monotonic()
    now = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    vendors = {vendor.id: vendor for vendor in (registry or registry_mod.load())}
    tenant = tenant_mod.load(tenant_path)
    for subscription in tenant.subscriptions:
        if subscription.vendor not in vendors:
            raise tenant_mod.TenantError(f"vendor {subscription.vendor!r} is not in the registry")
    known = tuple(vendors.values())
    policy = netpolicy.Policy(registry_mod.allowed_hosts(known), registry_mod.allowed_urls(known))
    store = Store(data_dir)
    book = ledger.Ledger(store.ledger_path, ledger.load_private_key(), trusted_keys)
    state = store.load_state(ledger.signed_state(ledger.read(store.ledger_path)))
    run_id, stamp = now.strftime("%Y%m%dT%H%M%SZ"), iso(now)
    notes = Notes(book, stamp, run_id)

    registry_text = ledger.canonical(sorted(
        [v.id, v.commitment, v.period, v.deadline_rule, v.deadline_days, [q.text for q in v.quotes]]
        for v in vendors.values())).encode("utf-8")
    notes.record("RUN_STARTED", {
        "version": __version__, "tenant": tenant.name, "sample_evidence": tenant.sample_evidence,
        "tenant_sha256": file_sha256(tenant_path),
        "registry_sha256": hashlib.sha256(registry_text).hexdigest(),
        "trigger": trigger_name(),
        "commit": os.environ.get("GITHUB_SHA", ""),
        "model": bool(reader),
        "subscriptions": [{"vendor": s.vendor, "plan": s.plan, "uses": list(s.uses),
                           "evidence_for": list(s.evidence_for)} for s in tenant.subscriptions],
    })

    # 1. Gather, for every vendor: the clause check, the incident feed, the buyer's log.
    outcomes = [_gather(vendors[subscription.vendor], subscription, tenant, policy, fetch, state, store, now, notes)
                for subscription in tenant.subscriptions]
    # 2. The model reads the write-ups, only where one could still matter.
    # A third of the calls is kept for the investigator, so a long queue of write-ups cannot starve it.
    budget = Budget(reader_budget - (reader_budget // 3 if investigate is not None else 0), call_gap_s)
    if reader is not None:
        read = writeups.read_all(reader, [outcome.inputs for outcome in outcomes], budget,
                                 writeups.Failures(state.reading_failures), notes.counts, notes.record, notes.veto)
        for outcome, inputs in zip(outcomes, read):
            outcome.inputs = inputs
    # Then it looks into the cases still open, with the calls that are left.
    budget.limit = reader_budget
    if investigate is not None:
        found = investigate([(outcome.inputs, outcome.sla_text) for outcome in outcomes], budget, notes, state.stalled)
        for outcome, (findings, seen, lost) in zip(outcomes, found):
            outcome.inputs = replace(outcome.inputs, findings=findings, unread=outcome.inputs.unread | lost)
            outcome.investigations = seen
    for outcome in outcomes:
        if outcome.inputs.unread:
            # Signed apart from the decisions, so that one that leaves an open write-up out is found.
            notes.record("UNREAD", {"vendor": outcome.vendor.id, "incidents": sorted(outcome.inputs.unread)})
    # 3. Decide, from the inputs alone, and sign what changed.
    for outcome in outcomes:
        outcome.assessments = derive.assess(outcome.inputs)
    _settle(outcomes, state, notes)

    views = [case_view(assessment, outcome, tenant, state.cases[assessment.case.id], reader is not None)
             for outcome in outcomes for assessment in outcome.assessments]
    order = {gate.CLAIM_READY: 0, gate.EVIDENCE_REQUEST: 1, gate.REFUSED: 2}
    views.sort(key=lambda view: view["period_start"], reverse=True)
    views.sort(key=lambda view: order[view["outcome"]])
    tally = {name: sum(1 for view in views if view["outcome"] == name) for name in gate.OUTCOMES}
    state.runs += 1
    counts = notes.counts
    # The file the page shows is hashed and the hash goes into the run's last signed receipt.
    # A case taken off the page, or a draft or deadline changed on it, no longer matches.
    cases_text = json_text({"generated_at": stamp, "run": run_id, "cases": views})
    summary = summary_of(tenant, outcomes, views, run_id, stamp, reader)
    notes.record("RUN_FINISHED", {**counts, "receipts": counts["receipts"] + 1, "cases": len(views),
                                  "outcomes": tally, "duration_ms": int((time.monotonic() - started) * 1000),
                                  "model": reader.stats() if reader else None,
                                  "cases_sha256": hashlib.sha256(cases_text.encode("utf-8")).hexdigest(),
                                  "summary_sha256": summary_sha256(summary),
                                  "state_sha256": store.prepare_state(state)})
    store.commit_state()
    write_site(store, summary, cases_text, book)
    log(f"run {run_id}: {len(views)} cases {tally}, {counts['receipts']} receipts, "
        f"{counts['snapshots']} snapshots, {counts['readings']} model readings, "
        f"{counts['investigator_calls']} investigator calls")
    return summary


# ---------------------------------------------------------------- what the dashboard reads


def _pairs(intervals: list[bounds.Interval] | tuple[bounds.Interval, ...]) -> list[list[str]]:
    return [[iso(start), iso(end)] for start, end in intervals]


def _reading_view(reading: Any, components: tuple[str, ...]) -> dict[str, Any] | None:
    """What the model read in the vendor's write-up for this incident, after the code checks."""
    if reading is None:
        return None
    return {"windows": [w for w in reading.accepted if w["service"] in components],
            "cause": reading.cause, "cause_quote": reading.cause_quote,
            "audience": reading.audience, "audience_quote": reading.audience_quote,
            "vetoed": len(reading.vetoes)}


def case_view(assessment: cases.Assessment, outcome: VendorOutcome, tenant: tenant_mod.Tenant,
              last: dict[str, Any], model_on: bool = False) -> dict[str, Any]:
    case, decision, facts, vendor = assessment.case, assessment.decision, assessment.facts, outcome.vendor
    relied = ["commitment", "period", "deadline"]
    if case.scope_quote:
        relied.append(case.scope_quote)
    if case.measure_quote:
        relied.append(case.measure_quote)
    if vendor.customer_logs_required:
        relied.append("evidence")
    relied += [key for key in ("formula", "notice", "cause_exclusion") if vendor.quote(key)]
    if decision.credit_pct is not None:
        tier = sla.tier_for(vendor.tiers, decision.uptime_at_defensible)
        if tier is not None:
            relied.append(vendor.tier_quotes[vendor.tiers.index(tier)])
    clause, coverage_start = outcome.inputs.clause, outcome.inputs.coverage_start
    quotes = [{"key": quote.key, "text": quote.text,
               "on_live_page": not clause.archived and quote.key in clause.found,
               "on_archived_copy": clause.archived and quote.key in clause.found}
              for quote in vendor.quotes if quote.key in relied]
    sample = tenant.sample_evidence and facts.customer_s is not None
    minutes = clerk.counts_minutes(assessment)
    readings, here = outcome.inputs.readings, [c.incident.id for c in case.counted]
    blamed = tuple(dict.fromkeys(readings[i].cause_quote for i in here
                                 if i in readings and readings[i].cause in ("third_party", "customer")
                                 and readings[i].cause_quote))
    # Read, but not settled: asking again would give the same answer, so a person has to look.
    for_a_person = any(i in readings for i in derive.unread_here(case, outcome.inputs))
    return {
        "id": case.id, "vendor": vendor.id, "vendor_name": vendor.name, "scope": case.scope,
        "covered": case.covered, "period": case.period.label, "period_kind": case.period.kind,
        "period_start": iso(case.period.start), "period_end": iso(case.period.end),
        "outcome": decision.outcome,
        "reasons": [{"code": code, "text": clerk.reason_text(code, assessment)} for code in decision.reasons],
        "headline": clerk.headline(assessment, vendor),
        "measured_in": case.measured_in,
        "numbers": {
            "strict_min": sla.fmt_minutes(facts.strict_s),
            "broad_min": sla.fmt_minutes(bounds.total_seconds(case.broad)),
            "upper_min": sla.fmt_minutes(facts.upper_s),
            "customer_min": sla.fmt_minutes(facts.customer_s) if facts.customer_s is not None else None,
            "unwatched_min": (sla.fmt_minutes(bounds.total_seconds(list(assessment.unwatched)))
                              if facts.customer_s is not None else None),
            "defensible_min": sla.fmt_minutes(decision.defensible_s),
            # Where the SLA counts something else, no number of minutes is allowed or used up.
            "allowance_min": sla.fmt_minutes(decision.allowance_s) if minutes else None,
            "commitment_pct": vendor.commitment,
            "uptime_at_upper_pct": sla.fmt_pct(decision.uptime_at_upper) if minutes else None,
            "uptime_at_defensible_pct": sla.fmt_pct(decision.uptime_at_defensible) if minutes else None,
            "credit_pct": decision.credit_pct,
        },
        "seconds": {"strict": facts.strict_s, "broad": facts.broad_s, "upper": facts.upper_s,
                    "customer": facts.customer_s,
                    "allowance": decision.allowance_s.__floor__() if minutes else None, "period": case.period.seconds},
        "plan": {"required": vendor.plan, "declared": facts.plan_declared},
        "deadline": iso(assessment.deadline) if assessment.deadline else None,
        "eligible_at": iso(assessment.eligible_at) if assessment.eligible_at else None,
        "history_complete": case.history_complete, "period_open": decision.period_open,
        "coverage_start": iso(coverage_start) if coverage_start else None,
        "coverage_note": clerk.coverage_note(assessment, vendor, coverage_start),
        "sla_url": vendor.sla_url, "quotes": quotes,
        "sla_text": {"source": clause.source, "url": clause.text_url, "sha256": clause.page_sha256},
        "evidence_request": clerk.evidence_request(assessment, vendor, clause, coverage_start, for_a_person),
        "evidence_help": evidence_help.build(assessment, vendor),
        "claim_draft": clerk.claim_draft(assessment, vendor, tenant.name, sample),
        "before_filing": clerk.before_filing(assessment, vendor, model_on, blamed),
        "sample": sample,
        "customer_windows": _pairs(assessment.customer_windows),
        "unwatched_windows": _pairs(assessment.unwatched),
        "incidents": [{
            "id": c.incident.id, "name": c.incident.name, "link": c.incident.shortlink,
            "impact": c.incident.impact, "start": iso(c.incident.created_at),
            "end": iso(c.incident.resolved_at) if c.incident.resolved_at else None,
            "components": list(c.components), "has_timeline": c.has_timeline,
            "strict_min": sla.fmt_minutes(bounds.total_seconds(list(c.strict))),
            "broad_min": sla.fmt_minutes(bounds.total_seconds(list(c.broad))),
            "narrative_min": sla.fmt_minutes(bounds.total_seconds(list(c.narrative))),
            "strict": _pairs(c.strict), "broad": _pairs(c.broad), "narrative": _pairs(c.narrative),
            "hash": c.incident.content_hash,
            "own_deadline": iso(c.own_deadline) if c.own_deadline else None, "expired": c.expired,
            "reading": _reading_view(outcome.inputs.readings.get(c.incident.id), c.components),
        } for c in case.contributions],
        # What the investigator did for this case, or None when it did nothing for it.
        "investigation": outcome.investigations.get(case.id),
        "receipt": last["seq"], "first_receipt": last["first_seq"],
    }


def trigger_name() -> str:
    """What started this run, for the signed RUN_STARTED receipt. The scheduler workflow
    says "timer" when its own half-hour timer started the run; anything else is the event
    name GitHub gives, or "local" on a laptop."""
    if os.environ.get("BHARPAI_TRIGGER") == "timer":
        return "timer"
    return os.environ.get("GITHUB_EVENT_NAME", "local")


# The part of the summary that is worked out from the ledger itself once the last receipt is in.
FROM_LEDGER = ("ledger", "runs", "runs_total")


def summary_sha256(summary: dict[str, Any]) -> str:
    """The hash the last receipt signs: everything in the summary that the ledger does not already say."""
    return ledger.sha256_hex(ledger.canonical({key: value for key, value in ledger.plain(summary).items()
                                               if key not in FROM_LEDGER}))


def runs_in(receipts: list[ledger.Receipt]) -> list[dict[str, Any]]:
    """One line for each finished run, for the page."""
    runs = []
    starts: dict[str, dict[str, Any]] = {}
    for receipt in receipts:
        body = receipt.body()
        if body["kind"] == "RUN_STARTED":
            starts[body["run"]] = body["body"]
        elif body["kind"] == "RUN_FINISHED":
            inner = body["body"]
            runs.append({"run": body["run"], "ts": body["ts"], "seq": receipt.seq,
                         "trigger": starts.get(body["run"], {}).get("trigger", ""),
                         "receipts": inner["receipts"], "decisions": inner["decisions"],
                         "cases": inner["cases"], "duration_ms": inner["duration_ms"],
                         "snapshots": inner.get("snapshots", 0), "vetoes": inner.get("vetoes", 0),
                         "readings": inner.get("readings", 0),
                         "reading_failures": inner.get("reading_failures", 0),
                         "investigator_calls": inner.get("investigator_calls", 0)})
    return runs


def summary_of(tenant: tenant_mod.Tenant, outcomes: list[VendorOutcome], views: list[dict[str, Any]],
               run_id: str, stamp: str, reader: Reader | None) -> dict[str, Any]:
    return {
        "generated_at": stamp, "run": run_id, "version": __version__,
        "tenant": {"name": tenant.name, "note": tenant.note, "sample_evidence": tenant.sample_evidence},
        "counts": {name: sum(1 for view in views if view["outcome"] == name) for name in gate.OUTCOMES},
        "cases": len(views),
        "vendors": [{
            "id": o.vendor.id, "name": o.vendor.name, "plan": o.vendor.plan, "sla_url": o.vendor.sla_url,
            "status_host": o.vendor.status_host, "commitment_pct": o.vendor.commitment,
            "period": o.vendor.period, "clause": o.inputs.clause.to_body(), "feed_ok": o.feed_ok,
            "feed_error": o.feed_error[:200], "incidents_held": len(o.inputs.incidents), "skipped": o.skipped,
            "coverage_start": iso(o.inputs.coverage_start) if o.inputs.coverage_start else None,
        } for o in outcomes],
        "model": reader.stats() if reader else {"enabled": False},
    }


def write_site(store: Store, summary: dict[str, Any], cases_text: str, book: ledger.Ledger) -> None:
    receipts = ledger.read(store.ledger_path)
    runs = runs_in(receipts)
    summary |= {
        "ledger": {"receipts": len(receipts), "head": receipts[-1].hash if receipts else ledger.GENESIS,
                   "key_id": book.key_id, "public_key": book.public_b64},
        "runs_total": len(runs), "runs": runs[-72:],
    }
    write_json(store.site_dir / "summary.json", summary)
    write_text(store.site_dir / "cases.json", cases_text)
