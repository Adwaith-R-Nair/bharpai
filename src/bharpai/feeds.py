"""Read vendor status feeds (Atlassian Statuspage public API, version 2).

Everything that enters is validated. A malformed incident is skipped and
reported, it never becomes a silent zero. Feed text is data: nothing in an
incident body is ever treated as an instruction.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

COMPONENT_STATUSES = (
    "operational", "degraded_performance", "partial_outage", "major_outage", "under_maintenance",
)
UPDATE_STATUSES = (
    "investigating", "identified", "monitoring", "resolved", "postmortem",
    "scheduled", "in_progress", "verifying", "completed",
)
IMPACTS = ("none", "minor", "major", "critical", "maintenance")
MAX_BODY_CHARS = 20_000


class FeedError(Exception):
    """One incident, or the whole feed, did not have the shape we require."""


def parse_time(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise FeedError(f"{field}: missing timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise FeedError(f"{field}: unreadable timestamp") from exc
    if parsed.tzinfo is None:
        raise FeedError(f"{field}: timestamp has no time zone")
    if not 2000 <= parsed.year <= 2100:
        # A year at the edge of the calendar overflows when it is moved to UTC or a deadline is added.
        raise FeedError(f"{field}: year out of range")
    # Whole seconds only. A snapshot stores seconds, so a live reading and a
    # re-read snapshot of the same incident must give the same totals.
    return parsed.astimezone(timezone.utc).replace(microsecond=0)


def exact_time(value: str) -> datetime:
    """The same moment as parse_time, with its fraction of a second kept. For ordering and for gaps."""
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class ComponentChange:
    name: str
    old: str
    new: str


@dataclass(frozen=True)
class Update:
    at: datetime
    status: str
    body: str
    changes: tuple[ComponentChange, ...]


@dataclass(frozen=True)
class Incident:
    vendor: str
    id: str
    name: str
    impact: str
    created_at: datetime
    resolved_at: datetime | None
    shortlink: str
    components: tuple[str, ...]
    updates: tuple[Update, ...]  # oldest first
    content_hash: str

    @property
    def has_timeline(self) -> bool:
        return any(update.changes for update in self.updates)

    def to_record(self) -> dict[str, Any]:
        """The validated subset we keep. Its hash is how a vendor edit is noticed."""
        return {
            "vendor": self.vendor, "id": self.id, "name": self.name, "impact": self.impact,
            "created_at": iso(self.created_at),
            "resolved_at": iso(self.resolved_at) if self.resolved_at else None,
            "shortlink": self.shortlink, "components": list(self.components),
            "updates": [
                {"at": iso(u.at), "status": u.status, "body": u.body,
                 "changes": [{"name": c.name, "old": c.old, "new": c.new} for c in u.changes]}
                for u in self.updates
            ],
        }


def _text(value: Any, field: str, limit: int = 400) -> str:
    if not isinstance(value, str):
        raise FeedError(f"{field}: expected text")
    return value[:limit]


def _plain(text: str) -> str:
    """Text that can always be written to a file and a receipt."""
    return text.encode("ascii", "replace").decode("ascii")


def _record_hash(record: dict[str, Any]) -> str:
    text = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical(name: str, components: tuple[str, ...]) -> str:
    """Updates name a component with its group in front ("CDN - SIN1 - Singapore") while
    the incident's own list uses the plain name ("SIN1 - Singapore"). Use the plain name."""
    if name in components:
        return name
    matches = [c for c in components if name.endswith(" - " + c)]
    return max(matches, key=len) if matches else name


def _start_time(raw: dict[str, Any]) -> datetime:
    """Earliest start the feed gives. A backfilled incident carries the time it was
    posted in `started_at` and the time it happened in `created_at`; take the earlier."""
    times = [parse_time(raw[key], key) for key in ("started_at", "created_at") if raw.get(key)]
    if not times:
        raise FeedError("created_at: missing timestamp")
    return min(times)


def _posted_time(raw: dict[str, Any]) -> datetime:
    """When this incident went up on the page, as late as the record allows. Vendors post some
    incidents afterwards with an old start, and which of the two times orders their page differs
    from vendor to vendor. The latest of the start times and the first update is safe for both."""
    first_update = [parse_time(item["created_at"], "created_at") for item in raw["incident_updates"]
                    if item.get("created_at")]
    times = [parse_time(raw[key], key) for key in ("started_at", "created_at") if raw.get(key)]
    return max(times + ([min(first_update)] if first_update else []))


def parse_incident(vendor: str, raw: Any) -> Incident:
    if not isinstance(raw, dict):
        raise FeedError("incident is not an object")
    incident_id = _text(raw.get("id"), "id", 64)
    if not incident_id.isalnum():
        raise FeedError("id: unexpected characters")
    impact = raw.get("impact")
    if impact not in IMPACTS:
        raise FeedError(f"impact: unknown value {str(impact)[:20]!r}")
    components_raw = raw.get("components") or []
    if not isinstance(components_raw, list):
        raise FeedError("components: expected a list")
    components = tuple(_text(c.get("name"), "component name", 200) for c in components_raw
                       if isinstance(c, dict))
    updates: list[Update] = []
    order: list[tuple[datetime, int]] = []
    raw_updates = raw.get("incident_updates")
    if not isinstance(raw_updates, list):
        raise FeedError("incident_updates: expected a list")
    for position, item in enumerate(raw_updates):
        if not isinstance(item, dict):
            raise FeedError(f"update {position}: not an object")
        status = item.get("status")
        if status not in UPDATE_STATUSES:
            raise FeedError(f"update {position}: unknown status {str(status)[:20]!r}")
        changes: list[ComponentChange] = []
        for change in item.get("affected_components") or []:
            if not isinstance(change, dict):
                raise FeedError(f"update {position}: component change is not an object")
            old, new = change.get("old_status"), change.get("new_status")
            if old not in COMPONENT_STATUSES or new not in COMPONENT_STATUSES:
                raise FeedError(f"update {position}: unknown component status")
            name = _canonical(_text(change.get("name"), "component name", 200), components)
            changes.append(ComponentChange(name, old, new))
        posted = item.get("display_at") or item.get("created_at")
        updates.append(Update(
            at=parse_time(posted, f"update {position}"),
            status=status,
            body=_text(item.get("body") or "", "body", MAX_BODY_CHARS),
            changes=tuple(changes),
        ))
        order.append((exact_time(posted), -position))
    # Oldest first, by the time as the vendor wrote it. Two updates inside one second keep
    # their true order after the times are cut to whole seconds. The feed lists newest first,
    # so on an exact tie the later position is the older update.
    updates = [update for _key, update in sorted(zip(order, updates), key=lambda pair: pair[0])]
    resolved_raw = raw.get("resolved_at")
    draft = Incident(
        vendor=vendor, id=incident_id, name=_text(raw.get("name"), "name"), impact=impact,
        created_at=_start_time(raw),
        resolved_at=parse_time(resolved_raw, "resolved_at") if resolved_raw else None,
        shortlink=_text(raw.get("shortlink") or "", "shortlink", 200),
        components=components, updates=tuple(updates), content_hash="",
    )
    if draft.resolved_at and draft.resolved_at < draft.created_at:
        # A backfilled record: posted after the fact, its feed times carry no duration.
        # Keep it with a zero span. Only its written account can say when it happened.
        draft = Incident(**{**draft.__dict__, "created_at": draft.resolved_at})
    return Incident(**{**draft.__dict__, "content_hash": _record_hash(draft.to_record())})


@dataclass(frozen=True)
class FeedResult:
    vendor: str
    page_name: str
    incidents: tuple[Incident, ...]
    skipped: tuple[tuple[str, str], ...]  # (incident id or "?", reason)
    covers_from: datetime | None = None   # every incident that began after this is on the page


def parse_feed(vendor: str, body: bytes) -> FeedResult:
    try:
        raw = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise FeedError("feed is not JSON") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("incidents"), list):
        raise FeedError("feed has no incident list")
    incidents: list[Incident] = []
    skipped: list[tuple[str, str]] = []
    posted: list[datetime] = []
    for item in raw["incidents"]:
        try:
            incident = parse_incident(vendor, item)
            posted.append(_posted_time(item))
            incidents.append(incident)
        except (FeedError, ValueError, OverflowError, TypeError, AttributeError) as exc:
            # One item we cannot read must not stop the run for every vendor. It is skipped, and a
            # feed with a skipped item is not trusted to be whole.
            ident = str(item.get("id"))[:64] if isinstance(item, dict) else "?"
            skipped.append((_plain(ident), _plain(str(exc))[:200] if isinstance(exc, FeedError)
                            else f"unreadable: {type(exc).__name__}"))
    page = raw.get("page") if isinstance(raw.get("page"), dict) else {}
    return FeedResult(vendor, _plain(str(page.get("name", "")))[:100], tuple(incidents), tuple(skipped),
                      min(posted, default=None))


def parse_single(vendor: str, body: bytes) -> Incident:
    """Parse /api/v2/incidents/<id>.json, which wraps one incident."""
    try:
        raw = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise FeedError("incident is not JSON") from exc
    if not isinstance(raw, dict) or "incident" not in raw:
        raise FeedError("no incident in reply")
    return parse_incident(vendor, raw["incident"])


def incident_from_record(record: dict[str, Any]) -> Incident:
    """Rebuild an Incident from a stored record (see Incident.to_record)."""
    updates = tuple(
        Update(parse_time(u["at"], "at"), u["status"], u["body"],
               tuple(ComponentChange(c["name"], c["old"], c["new"]) for c in u["changes"]))
        for u in record["updates"]
    )
    return Incident(
        vendor=record["vendor"], id=record["id"], name=record["name"], impact=record["impact"],
        created_at=parse_time(record["created_at"], "created_at"),
        resolved_at=parse_time(record["resolved_at"], "resolved_at") if record["resolved_at"] else None,
        shortlink=record["shortlink"], components=tuple(record["components"]), updates=updates,
        content_hash=_record_hash(record),
    )
