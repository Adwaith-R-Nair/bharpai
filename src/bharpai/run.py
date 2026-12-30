"""One unattended run: read the vendors, check the clauses, decide, record.

Everything here is plain code. The model, when one is configured, is reached
only through the `reader` argument, and what it returns has already been
checked by code before it gets here.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Protocol

from . import __version__, bounds, cases, clauses, clerk, evidence, feeds, gate, ledger, netpolicy, sla
from . import registry as registry_mod
from . import tenant as tenant_mod
from .feeds import Incident, iso

FEED_PAGE_SIZE = 50
CHEAP_REFUSALS = ("NOT_COVERED_SERVICE", "CLAUSE_UNVERIFIED", "DEADLINE_PASSED", "PLAN_NOT_COVERED")


class Reader(Protocol):
    """The seam the model sits behind. See reader.py."""

    def read(self, vendor: registry_mod.Vendor, incident: Incident) -> Any: ...
    def stats(self) -> dict[str, Any]: ...


READ_HORIZON_DAYS = 75   # older incidents are past every deadline in the registry
READER_GIVE_UP = 3       # failed model calls in a row before the run stops asking


# ---------------------------------------------------------------- storage


@dataclass
class State:
    incidents: dict[str, dict[str, str]] = field(default_factory=dict)   # vendor -> id -> hash
    coverage_start: dict[str, str] = field(default_factory=dict)         # vendor -> ISO time
    cases: dict[str, dict[str, Any]] = field(default_factory=dict)       # case id -> last decision
    runs: int = 0
    seen: dict[str, dict[str, str]] = field(default_factory=dict)        # vendor -> id -> last seen in feed


class Store:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.ledger_path = root / "ledger.jsonl"
        self.state_path = root / "state.json"
        self.site_dir = root / "site"

    def load_state(self) -> State:
        if not self.state_path.exists():
            return State()
        raw = json.loads(self.state_path.read_text(encoding="utf-8"))
        return State(raw.get("incidents", {}), raw.get("coverage_start", {}),
                     raw.get("cases", {}), int(raw.get("runs", 0)), raw.get("seen", {}))

    def save_state(self, state: State) -> None:
        write_json(self.state_path, {"incidents": state.incidents,
                                     "coverage_start": state.coverage_start,
                                     "cases": state.cases, "runs": state.runs, "seen": state.seen})

    def snapshot_path(self, vendor: str, incident_id: str, content_hash: str) -> Path:
        return self.root / "snapshots" / vendor / f"{incident_id}.{content_hash[:16]}.json"

    def write_snapshot(self, incident: Incident) -> None:
        path = self.snapshot_path(incident.vendor, incident.id, incident.content_hash)
        if not path.exists():
            write_json(path, incident.to_record())

    def read_snapshot(self, vendor: str, incident_id: str, content_hash: str) -> Incident:
        path = self.snapshot_path(vendor, incident_id, content_hash)
        incident = feeds.incident_from_record(json.loads(path.read_text(encoding="utf-8")))
        if incident.content_hash != content_hash:
            raise ledger.LedgerError(f"snapshot {path.name} does not match its hash")
        return incident


def json_text(obj: Any) -> str:
    return json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_json(path: Path, obj: Any) -> None:
    write_text(path, json_text(obj))


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------- the run


@dataclass
class VendorOutcome:
    vendor: registry_mod.Vendor
    clause: clauses.ClauseCheck
    feed_ok: bool
    feed_error: str
    incidents: list[Incident]
    skipped: int
    coverage_start: datetime | None
    assessments: list[cases.Assessment]
    readings: dict[str, Any] = field(default_factory=dict)   # incident id -> checked reading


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


def run(data_dir: Path, tenant_path: Path, *, now: datetime | None = None,
        fetch: Callable[..., netpolicy.Fetched] = netpolicy.fetch,
        reader: Reader | None = None, reader_budget: int = 12,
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
    policy = netpolicy.Policy(registry_mod.allowed_hosts(tuple(vendors.values())))
    store = Store(data_dir)
    book = ledger.Ledger(store.ledger_path, ledger.load_private_key(), trusted_keys)
    state = store.load_state()
    run_id = now.strftime("%Y%m%dT%H%M%SZ")
    stamp = iso(now)
    counts = {"receipts": 0, "decisions": 0, "snapshots": 0, "vetoes": 0, "readings": 0,
              "reading_failures": 0}
    failed_in_a_row = 0
    log_hashes: dict[str, str] = {}

    def record(kind: str, body: dict[str, Any]) -> ledger.Receipt:
        counts["receipts"] += 1
        return book.append(kind, stamp, run_id, body)

    def veto(what: str, code: str, detail: str, **extra: Any) -> None:
        counts["vetoes"] += 1
        record("VETO", {"what": what, "code": code, "detail": detail[:300], **extra})

    registry_text = ledger.canonical(sorted(
        [v.id, v.commitment, v.period, v.deadline_rule, v.deadline_days, [q.text for q in v.quotes]]
        for v in vendors.values())).encode("utf-8")
    record("RUN_STARTED", {
        "version": __version__, "tenant": tenant.name, "sample_evidence": tenant.sample_evidence,
        "tenant_sha256": file_sha256(tenant_path),
        "registry_sha256": hashlib.sha256(registry_text).hexdigest(),
        "trigger": trigger_name(),
        "commit": os.environ.get("GITHUB_SHA", ""),
        "model": bool(reader),
    })

    outcomes: list[VendorOutcome] = []
    for subscription in tenant.subscriptions:
        vendor = vendors[subscription.vendor]

        # 1. Are the SLA sentences we rely on still on the vendor's live page?
        if vendor.unpinned:
            clause = clauses.check(vendor, None, None)
        else:
            try:
                page = fetch(policy, vendor.sla_url)
                clause = clauses.check(vendor, page.body, page.sha256)
            except netpolicy.Denied as denied:
                veto("fetch", denied.code, denied.detail, url=vendor.sla_url)
                clause = clauses.check(vendor, None, None, str(denied))
            except netpolicy.FetchFailed as failed:
                clause = clauses.check(vendor, None, None, str(failed))
        record("CLAUSE_CHECK", {**clause.to_body(), "url": vendor.sla_url})

        # 2. The vendor's own incident feed.
        known_before = set(state.incidents.get(vendor.id, {}))
        feed_ok, feed_error, skipped = True, "", 0
        result: feeds.FeedResult | None = None
        feed_body: dict[str, Any] = {"vendor": vendor.id, "url": vendor.feed_url}
        try:
            fetched = fetch(policy, vendor.feed_url)
            result = feeds.parse_feed(vendor.id, fetched.body)
            feed_body.update(sha256=fetched.sha256, bytes=len(fetched.body))
        except netpolicy.Denied as denied:
            veto("fetch", denied.code, denied.detail, url=vendor.feed_url)
            feed_ok, feed_error = False, str(denied)
        except (netpolicy.FetchFailed, feeds.FeedError) as failed:
            feed_ok, feed_error = False, str(failed)

        held = state.incidents.setdefault(vendor.id, {})
        current: dict[str, Incident] = {}
        new = changed = 0
        coverage: datetime | None = None
        if result is not None:
            skipped = len(result.skipped)
            seen = state.seen.setdefault(vendor.id, {})
            for incident in result.incidents:
                current[incident.id] = incident
                seen[incident.id] = stamp
                prior = held.get(incident.id)
                if prior == incident.content_hash:
                    continue
                store.write_snapshot(incident)
                counts["snapshots"] += 1
                new, changed = new + (prior is None), changed + (prior is not None)
                # A changed hash means the vendor edited an incident we had already read.
                record("SNAPSHOT", {"vendor": vendor.id, "incident": incident.id,
                                    "name": incident.name[:120], "hash": incident.content_hash,
                                    "prior": prior, "resolved": incident.resolved_at is not None})
                held[incident.id] = incident.content_hash
            coverage = _coverage(state, vendor.id, result, known_before)
            if coverage is not None:
                state.coverage_start[vendor.id] = iso(coverage)
        elif vendor.id in state.coverage_start:
            coverage = feeds.parse_time(state.coverage_start[vendor.id], "coverage_start")
        feed_body.update(ok=feed_ok, error=feed_error[:200], incidents=len(current), new=new,
                         changed=changed,
                         skipped=[list(item) for item in (result.skipped[:10] if result else ())])
        record("FEED", feed_body)

        # Incidents that have dropped off the feed's latest page are read back from our snapshots.
        # An incident we can no longer see is frozen at the moment we last saw it. If it was
        # still open then, it does not keep growing while we are not looking.
        incidents = list(current.values())
        known_until: dict[str, datetime] = {}
        last_seen = state.seen.get(vendor.id, {})
        for incident_id, content_hash in held.items():
            if incident_id not in current:
                incident = store.read_snapshot(vendor.id, incident_id, content_hash)
                incidents.append(incident)
                if incident_id in last_seen:
                    known_until[incident_id] = feeds.parse_time(last_seen[incident_id], "seen")
                else:
                    # A record from before last-seen times were kept. It is known up to the last
                    # thing the vendor wrote on it, and never past the present.
                    marks = [incident.created_at] + [u.at for u in incident.updates]
                    if incident.resolved_at:
                        marks.append(incident.resolved_at)
                    known_until[incident_id] = min(max(marks), now)

        # 3. The buyer's own logs, if any. A bad log is rejected whole.
        probes = None
        if subscription.evidence is not None:
            try:
                log_bytes = subscription.evidence.read_bytes()
                probes = evidence.parse_log(log_bytes.decode("utf-8"))
                log_hashes[vendor.id] = hashlib.sha256(log_bytes).hexdigest()
            except (OSError, UnicodeDecodeError, evidence.EvidenceError) as bad:
                veto("evidence", "LOG_REJECTED", str(bad), vendor=vendor.id)

        trustworthy = feed_ok and skipped == 0
        built = cases.build(vendor, subscription, incidents, now, coverage, trustworthy,
                            known_until=known_until)
        assessments = [cases.assess(case, vendor, clause, subscription, now, probes) for case in built]

        # 4. The model reads the vendor's narrative, only where it could still matter.
        narrative: cases.Narrative = {}
        risky: set[str] = set()       # the write-up blames a cause the SLA excludes
        narrowed: set[str] = set()    # the write-up limits the incident to free-plan customers
        unread: set[str] = set()      # the reader should have read this write-up and could not
        readings: dict[str, Any] = {}
        if reader is not None and clause.ok:
            wanted: dict[str, Incident] = {}
            needed: set[str] = set()      # a case still in play rests on this incident
            for assessment in assessments:
                if assessment.decision.reasons[0] in CHEAP_REFUSALS:
                    continue
                for contribution in assessment.case.counted:
                    wanted[contribution.incident.id] = contribution.incident
                    needed.add(contribution.incident.id)
                if assessment.decision.outcome == gate.REFUSED:
                    # Refused for want of minutes. Another incident's write-up may hold some.
                    for incident in incidents:
                        if cases.can_add_minutes(vendor, assessment.case, incident):
                            wanted[incident.id] = incident
                            needed.add(incident.id)
            for incident in incidents:
                # No component data at all: only the written account can place this incident.
                if not incident.components and not incident.has_timeline:
                    wanted[incident.id] = incident
            horizon = now - timedelta(days=READ_HORIZON_DAYS)
            for incident in sorted(wanted.values(), key=lambda item: item.created_at, reverse=True):
                if incident.impact == "maintenance":
                    continue
                if incident.created_at < horizon and incident.id not in needed:
                    # Old and in no live case. One a live case rests on is read however old it is.
                    continue
                if not reader.cached(incident):
                    # A failed call spends budget too, and a model that keeps failing is left alone.
                    spent = counts["readings"] + counts["reading_failures"]
                    if spent >= reader_budget or failed_in_a_row >= READER_GIVE_UP:
                        unread.add(incident.id)
                        continue
                reading = reader.read(vendor, incident)
                if reading is None:
                    counts["reading_failures"] += 1
                    failed_in_a_row += 1
                    unread.add(incident.id)
                    continue
                if reading.unusable or reading.doubt_unchecked:
                    # No checked answer on who was affected or why. The case waits for a person.
                    unread.add(incident.id)
                if reading.fresh:
                    # Only a real call that worked clears the count. A stored answer proves nothing
                    # about whether the model can be reached now.
                    failed_in_a_row = 0
                    counts["readings"] += 1
                    record("READING", reading.receipt)
                    for item in reading.vetoes:
                        veto("reading", item.get("code", "REJECTED"), item.get("detail", ""),
                             vendor=vendor.id, incident=incident.id)
                readings[incident.id] = reading
                if reading.windows:
                    narrative[incident.id] = reading.windows
                if reading.exclusion_risk:
                    risky.add(incident.id)
                if reading.audience_risk:
                    narrowed.add(incident.id)
            built = cases.build(vendor, subscription, incidents, now, coverage, trustworthy, narrative,
                                known_until=known_until)

            def touches(case: cases.Case, ids: set[str]) -> bool:
                # Only incidents whose status flags the case rests on can cast doubt on it.
                # An incident whose own deadline has passed is out of the totals, so it casts none.
                return any(c.incident.id in ids for c in case.counted if c.broad)

            assessments = [
                cases.assess(case, vendor, clause, subscription, now, probes,
                             exclusion_risk=touches(case, risky), audience_risk=touches(case, narrowed),
                             writeup_unread=touches(case, unread),
                             unread_could_add=any(incident.id in unread and
                                                  cases.can_add_minutes(vendor, case, incident)
                                                  for incident in incidents))
                for case in built]

        outcomes.append(VendorOutcome(vendor, clause, feed_ok, feed_error, incidents, skipped,
                                      coverage, assessments, readings))

    # 5. One signed receipt per decision, written only when the decision or its inputs changed.
    views: list[dict[str, Any]] = []
    live_ids: set[str] = set()
    for outcome in outcomes:
        for assessment in outcome.assessments:
            body = assessment.receipt_body(outcome.clause)
            body["sample_evidence"] = tenant.sample_evidence and assessment.facts.customer_s is not None
            if assessment.facts.customer_s is not None:
                # Which log file the buyer's minutes came from. A changed log is a new decision.
                body["log_sha256"] = log_hashes.get(outcome.vendor.id)
            fingerprint = ledger.sha256_hex(ledger.canonical(body))
            case_id = assessment.case.id
            live_ids.add(case_id)
            last = state.cases.get(case_id)
            if last is None or last["fingerprint"] != fingerprint:
                body["supersedes"] = last["seq"] if last else None
                body["was"] = last["outcome"] if last else None
                receipt = record("DECISION", body)
                counts["decisions"] += 1
                state.cases[case_id] = {"fingerprint": fingerprint, "seq": receipt.seq,
                                        "outcome": assessment.decision.outcome,
                                        "first_seq": last["first_seq"] if last else receipt.seq}
            views.append(case_view(assessment, outcome, tenant, state.cases[case_id], reader is not None))
    for case_id in sorted(set(state.cases) - live_ids):
        vendor_id = case_id.split("/", 1)[0]
        if any(o.vendor.id == vendor_id and o.feed_ok for o in outcomes):
            record("CASE_CLOSED", {"case": case_id, "supersedes": state.cases[case_id]["seq"],
                                   "detail": "the vendor feed no longer supports this case"})
            del state.cases[case_id]

    state.runs += 1
    tally = {name: sum(1 for view in views if view["outcome"] == name) for name in gate.OUTCOMES}
    order = {gate.CLAIM_READY: 0, gate.EVIDENCE_REQUEST: 1, gate.REFUSED: 2}
    views.sort(key=lambda view: view["period_start"], reverse=True)
    views.sort(key=lambda view: order[view["outcome"]])
    # The file the page shows is hashed and the hash goes into the run's last signed receipt.
    # A case taken off the page, or a draft or deadline changed on it, no longer matches.
    cases_text = json_text({"generated_at": stamp, "run": run_id, "cases": views})
    record("RUN_FINISHED", {**counts, "receipts": counts["receipts"] + 1, "cases": len(views),
                            "outcomes": tally, "duration_ms": int((time.monotonic() - started) * 1000),
                            "model": reader.stats() if reader else None,
                            "cases_sha256": hashlib.sha256(cases_text.encode("utf-8")).hexdigest()})
    store.save_state(state)
    summary = write_site(store, tenant, outcomes, views, cases_text, run_id, stamp, state, reader, book)
    log(f"run {run_id}: {len(views)} cases {tally}, {counts['receipts']} receipts, "
        f"{counts['snapshots']} snapshots, {counts['readings']} model readings")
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


def headline(assessment: cases.Assessment, vendor: registry_mod.Vendor) -> str:
    decision = assessment.decision
    if decision.reasons[0] == "WRITEUP_UNREAD" and \
            not sla.breaches(assessment.case.period, vendor.commitment, decision.defensible_s):
        return ("What we have counted does not support a claim. A vendor write-up that could add minutes "
                "has not been read yet, so this is not a refusal.")
    return clerk.headline(assessment, vendor)


def case_view(assessment: cases.Assessment, outcome: VendorOutcome, tenant: tenant_mod.Tenant,
              last: dict[str, Any], model_on: bool = False) -> dict[str, Any]:
    case, decision, facts, vendor = assessment.case, assessment.decision, assessment.facts, outcome.vendor
    relied = ["commitment", "period", "deadline"]
    if case.scope_quote:
        relied.append(case.scope_quote)
    if vendor.customer_logs_required:
        relied.append("evidence")
    relied += [key for key in ("formula", "notice", "cause_exclusion") if vendor.quote(key)]
    if decision.credit_pct is not None:
        tier = sla.tier_for(vendor.tiers, decision.uptime_at_defensible)
        if tier is not None:
            relied.append(vendor.tier_quotes[vendor.tiers.index(tier)])
    quotes = [{"key": quote.key, "text": quote.text, "on_live_page": quote.key in outcome.clause.found}
              for quote in vendor.quotes if quote.key in relied]
    sample = tenant.sample_evidence and facts.customer_s is not None
    return {
        "id": case.id, "vendor": vendor.id, "vendor_name": vendor.name, "scope": case.scope,
        "covered": case.covered, "period": case.period.label, "period_kind": case.period.kind,
        "period_start": iso(case.period.start), "period_end": iso(case.period.end),
        "outcome": decision.outcome,
        "reasons": [{"code": code, "text": gate.REASONS[code]} for code in decision.reasons],
        "headline": headline(assessment, vendor),
        "numbers": {
            "strict_min": sla.fmt_minutes(facts.strict_s),
            "broad_min": sla.fmt_minutes(bounds.total_seconds(case.broad)),
            "upper_min": sla.fmt_minutes(facts.upper_s),
            "customer_min": sla.fmt_minutes(facts.customer_s) if facts.customer_s is not None else None,
            "unwatched_min": (sla.fmt_minutes(facts.customer_unwatched_s)
                              if facts.customer_s is not None else None),
            "defensible_min": sla.fmt_minutes(decision.defensible_s),
            "allowance_min": sla.fmt_minutes(decision.allowance_s),
            "commitment_pct": vendor.commitment,
            "uptime_at_upper_pct": sla.fmt_pct(decision.uptime_at_upper),
            "uptime_at_defensible_pct": sla.fmt_pct(decision.uptime_at_defensible),
            "credit_pct": decision.credit_pct,
        },
        "seconds": {"strict": facts.strict_s, "broad": facts.broad_s, "upper": facts.upper_s,
                    "customer": facts.customer_s,
                    "allowance": decision.allowance_s.__floor__(), "period": case.period.seconds},
        "plan": {"required": vendor.plan, "declared": facts.plan_declared},
        "deadline": iso(assessment.deadline) if assessment.deadline else None,
        "eligible_at": iso(assessment.eligible_at) if assessment.eligible_at else None,
        "history_complete": case.history_complete, "period_open": decision.period_open,
        "sla_url": vendor.sla_url, "quotes": quotes,
        "evidence_request": clerk.evidence_request(assessment, vendor),
        "claim_draft": clerk.claim_draft(assessment, vendor, tenant.name, sample),
        "before_filing": clerk.before_filing(assessment, vendor, model_on),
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
            "reading": _reading_view(outcome.readings.get(c.incident.id), c.components),
        } for c in case.contributions],
        "receipt": last["seq"], "first_receipt": last["first_seq"],
    }


def trigger_name() -> str:
    """What started this run, for the signed RUN_STARTED receipt. The scheduler workflow
    says "timer" when its own half-hour timer started the run; anything else is the event
    name GitHub gives, or "local" on a laptop."""
    if os.environ.get("BHARPAI_TRIGGER") == "timer":
        return "timer"
    return os.environ.get("GITHUB_EVENT_NAME", "local")


def write_site(store: Store, tenant: tenant_mod.Tenant, outcomes: list[VendorOutcome],
               views: list[dict[str, Any]], cases_text: str, run_id: str, stamp: str, state: State,
               reader: Reader | None, book: ledger.Ledger) -> dict[str, Any]:
    receipts = ledger.read(store.ledger_path)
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
                         "reading_failures": inner.get("reading_failures", 0)})
    summary = {
        "generated_at": stamp, "run": run_id, "version": __version__,
        "tenant": {"name": tenant.name, "note": tenant.note, "sample_evidence": tenant.sample_evidence},
        "counts": {name: sum(1 for view in views if view["outcome"] == name) for name in gate.OUTCOMES},
        "cases": len(views),
        "vendors": [{
            "id": o.vendor.id, "name": o.vendor.name, "plan": o.vendor.plan, "sla_url": o.vendor.sla_url,
            "status_host": o.vendor.status_host, "commitment_pct": o.vendor.commitment,
            "period": o.vendor.period, "clause": o.clause.to_body(), "feed_ok": o.feed_ok,
            "feed_error": o.feed_error[:200], "incidents_held": len(o.incidents), "skipped": o.skipped,
            "coverage_start": iso(o.coverage_start) if o.coverage_start else None,
        } for o in outcomes],
        "ledger": {"receipts": len(receipts), "head": receipts[-1].hash if receipts else ledger.GENESIS,
                   "key_id": book.key_id, "public_key": book.public_b64},
        "model": reader.stats() if reader else {"enabled": False},
        "runs_total": len(runs), "runs": runs[-72:],
    }
    write_json(store.site_dir / "summary.json", summary)
    write_text(store.site_dir / "cases.json", cases_text)
    return summary
