"""The vendor registry: SLA terms tied to quotes, and the hosts the agent may reach."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from fnmatch import fnmatchcase
from importlib import resources
from urllib.parse import urlsplit

from ..sla import DEADLINE_RULES, PERIODS, Tier, pct

CREDIT_MODELS = ("tiers", "formula")
ARCHIVE_HOST = "web.archive.org"
# What the SLA adds up for a service. The status page only ever gives minutes, so for anything
# else its flags show where to look and the buyer's own records are the only measure.
MINUTES = "minutes"
MEASURES = (MINUTES, "executions", "transactions")


class RegistryError(Exception):
    """The registry file is wrong. Nothing runs on a registry we cannot trust."""


@dataclass(frozen=True)
class Quote:
    key: str
    text: str
    must_contain: tuple[str, ...]


@dataclass(frozen=True)
class Scope:
    name: str
    covered: bool
    components: tuple[str, ...]
    patterns: tuple[str, ...]
    quote: str | None
    aliases: tuple[str, ...] = ()   # other words the vendor uses for this scope's product
    measured_in: str = MINUTES
    measure_quote: str | None = None   # the sentence that says so

    def matches(self, component: str) -> bool:
        return component in self.components or any(fnmatchcase(component, p) for p in self.patterns)


@dataclass(frozen=True)
class Vendor:
    id: str
    name: str
    status_host: str
    sla_url: str
    plan: str
    period: str
    commitment: str
    credit_model: str
    deadline_rule: str
    deadline_days: int
    customer_logs_required: bool
    unpinned: bool
    tiers: tuple[Tier, ...]
    tier_quotes: tuple[str, ...]
    quotes: tuple[Quote, ...]
    scopes: tuple[Scope, ...]
    archive_url: str | None = None   # one stored copy of the SLA page, for when the live page does not load

    @property
    def feed_url(self) -> str:
        return f"https://{self.status_host}/api/v2/incidents.json"

    def incident_url(self, incident_id: str) -> str:
        return f"https://{self.status_host}/api/v2/incidents/{incident_id}.json"

    @property
    def hosts(self) -> frozenset[str]:
        return frozenset({self.status_host, (urlsplit(self.sla_url).hostname or "").lower()})

    def quote(self, key: str) -> Quote | None:
        return next((q for q in self.quotes if q.key == key), None)

    @property
    def service_names(self) -> tuple[str, ...]:
        """Every component the registry names outright. The closed list the model may pick from."""
        names: list[str] = []
        for scope in self.scopes:
            names += [name for name in scope.components if name not in names]
        return tuple(names)

    def aliases_of(self, service: str) -> tuple[str, ...]:
        """The service name plus the other words the registry allows for it."""
        for scope in self.scopes:
            if service in scope.components:
                return (service,) + scope.aliases
        return (service,)

    def scope_of(self, component: str) -> Scope | None:
        return next((scope for scope in self.scopes if scope.matches(component)), None)


def _need(table: dict, key: str, kind: type, where: str):  # type: ignore[type-arg]
    value = table.get(key)
    if not isinstance(value, kind) or isinstance(value, bool) != (kind is bool):
        raise RegistryError(f"{where}: {key} must be {kind.__name__}")
    return value


def _archive_url(raw: dict, sla_url: str, where: str) -> str | None:  # type: ignore[type-arg]
    """One dated copy of this vendor's own SLA page, and nothing else on the archive."""
    if "archive_url" not in raw:
        return None
    url = _need(raw, "archive_url", str, where)
    if not re.fullmatch(rf"https://{re.escape(ARCHIVE_HOST)}/web/\d{{14}}/{re.escape(sla_url)}", url):
        raise RegistryError(f"{where}: archive_url must be a dated copy of sla_url on {ARCHIVE_HOST}")
    return url


def _check_measure(scope: Scope, keys: list[str], deadline_rule: str, where: str) -> None:
    if scope.measured_in not in MEASURES:
        raise RegistryError(f"{where}: unknown measure {scope.measured_in!r}")
    if scope.measure_quote is not None and scope.measure_quote not in keys:
        raise RegistryError(f"{where}: scope points at missing quote {scope.measure_quote!r}")
    if scope.measured_in != MINUTES:
        if scope.measure_quote is None:
            raise RegistryError(f"{where}: {scope.name} is not measured in minutes, so it needs a measure_quote")
        if deadline_rule == "days_after_eligibility":
            # That deadline runs from the minute the allowance was used up. There is no such minute here.
            raise RegistryError(f"{where}: {scope.name} is not measured in minutes, so its deadline "
                                "cannot run from the minute of eligibility")


def _vendor(raw: dict) -> Vendor:  # type: ignore[type-arg]
    where = f"vendor {raw.get('id', '?')}"
    vendor_id = _need(raw, "id", str, where)
    if not vendor_id.isalnum() or not vendor_id.islower():
        raise RegistryError(f"{where}: id must be lower-case letters and digits")
    period = _need(raw, "period", str, where)
    if period not in PERIODS:
        raise RegistryError(f"{where}: unknown period {period!r}")
    credit_model = _need(raw, "credit_model", str, where)
    if credit_model not in CREDIT_MODELS:
        raise RegistryError(f"{where}: unknown credit model {credit_model!r}")
    rule = _need(raw, "deadline_rule", str, where)
    if rule not in DEADLINE_RULES:
        raise RegistryError(f"{where}: unknown deadline rule {rule!r}")
    commitment = _need(raw, "commitment", str, where)
    pct(commitment)
    sla_url = _need(raw, "sla_url", str, where)
    if urlsplit(sla_url).scheme != "https":
        raise RegistryError(f"{where}: sla_url must be https")
    quotes = tuple(
        Quote(_need(q, "key", str, where), _need(q, "text", str, where),
              tuple(q.get("must_contain", ())))
        for q in raw.get("quote", [])
    )
    keys = [q.key for q in quotes]
    if len(keys) != len(set(keys)):
        raise RegistryError(f"{where}: duplicate quote key")
    for quote in quotes:
        for needle in quote.must_contain:
            if needle not in quote.text:
                raise RegistryError(f"{where}: quote {quote.key} does not contain {needle!r}")
    tiers, tier_quotes = [], []
    for tier in raw.get("tier", []):
        for bound in ("lo", "hi"):
            if bound in tier:
                pct(tier[bound])
        tiers.append(Tier(tier.get("lo"), tier.get("hi"), bool(tier.get("lo_inclusive", False)),
                          bool(tier.get("hi_inclusive", False)), _need(tier, "credit_pct", int, where)))
        tier_quote = _need(tier, "quote", str, where)
        if tier_quote not in keys:
            raise RegistryError(f"{where}: tier points at missing quote {tier_quote!r}")
        tier_text = next(q.text for q in quotes if q.key == tier_quote)
        # A tier quote is one row of the vendor's table: the availability levels, then the
        # credit. So the credit must be the last percentage in the row and each bound one of
        # the percentages before it. A credit cannot pass as a bound, or a bound as a credit.
        written = [pct(number) for number in re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*%", tier_text)]
        if not written or written[-1] != pct(tier["credit_pct"]):
            raise RegistryError(f"{where}: tier credit {tier['credit_pct']}% is not the last percentage in its quote")
        for bound in ("lo", "hi"):
            if bound in tier and pct(tier[bound]) not in written[:-1]:
                raise RegistryError(f"{where}: tier bound {tier[bound]} is not in its quote")
        tier_quotes.append(tier_quote)
    scopes = tuple(
        Scope(_need(s, "name", str, where), _need(s, "covered", bool, where),
              tuple(s.get("components", ())), tuple(s.get("patterns", ())), s.get("quote"),
              tuple(s.get("aliases", ())), s.get("measured_in", MINUTES), s.get("measure_quote"))
        for s in raw.get("scope", [])
    )
    for scope in scopes:
        if scope.quote is not None and scope.quote not in keys:
            raise RegistryError(f"{where}: scope points at missing quote {scope.quote!r}")
        _check_measure(scope, keys, rule, where)
    unpinned = bool(raw.get("unpinned", False))
    if not unpinned:
        for required in ("commitment", "deadline"):
            if required not in keys:
                raise RegistryError(f"{where}: needs a {required!r} quote or unpinned = true")
        commitment_quote = next(q for q in quotes if q.key == "commitment")
        written = [pct(number) for number in re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*%", commitment_quote.text)]
        if pct(commitment) not in written:         # a whole number: "99.9" is not what "99.99%" says
            raise RegistryError(f"{where}: commitment {commitment} is not in its quote")
        if credit_model == "tiers" and not tiers:
            raise RegistryError(f"{where}: tiers model needs tiers")
        deadline_text = next(q.text for q in quotes if q.key == "deadline")
        days = _need(raw, "deadline_days", int, where)
        if rule == "billing_month_after_incident":
            if days != 0 or "billing month" not in deadline_text:
                raise RegistryError(f"{where}: the billing month rule needs deadline_days = 0 "
                                    "and a quote that says billing month")
        elif not re.search(rf"(?<![\d.]){days}\)?\s+(?:calendar\s+|business\s+)?days?\b", deadline_text):
            # The number has to be a number of days. "90 minutes" does not pin a 90 day deadline.
            raise RegistryError(f"{where}: deadline of {days} days is not in its quote")
    return Vendor(
        id=vendor_id, name=_need(raw, "name", str, where),
        status_host=_need(raw, "status_host", str, where).lower(), sla_url=sla_url,
        plan=_need(raw, "plan", str, where), period=period, commitment=commitment,
        credit_model=credit_model, deadline_rule=rule,
        deadline_days=_need(raw, "deadline_days", int, where),
        customer_logs_required=_need(raw, "customer_logs_required", bool, where),
        unpinned=unpinned, tiers=tuple(tiers), tier_quotes=tuple(tier_quotes),
        quotes=quotes, scopes=scopes, archive_url=_archive_url(raw, sla_url, where),
    )


def parse(text: str, allow_proposed: bool = False) -> tuple[Vendor, ...]:
    """Read a registry file. An entry the scout drafted is marked `proposed = true` and is
    refused here, so pasting a draft into vendors.toml is not enough: a person takes the mark out."""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise RegistryError(f"registry is not valid TOML: {exc}") from exc
    if raw.get("schema") != 1:
        raise RegistryError("registry schema must be 1")
    if not allow_proposed:
        for item in raw.get("vendor", []):
            if item.get("proposed", False) is not False:
                raise RegistryError(f"vendor {item.get('id', '?')}: still marked proposed; "
                                    "a person must review it and remove the mark")
    vendors = tuple(_vendor(item) for item in raw.get("vendor", []))
    ids = [vendor.id for vendor in vendors]
    if not vendors or len(ids) != len(set(ids)):
        raise RegistryError("registry needs at least one vendor and unique ids")
    return vendors


def load() -> tuple[Vendor, ...]:
    text = resources.files(__package__).joinpath("vendors.toml").read_text(encoding="utf-8")
    return parse(text)


def allowed_hosts(vendors: tuple[Vendor, ...]) -> frozenset[str]:
    hosts: set[str] = set()
    for vendor in vendors:
        hosts |= vendor.hosts
    return frozenset(hosts)


def allowed_urls(vendors: tuple[Vendor, ...]) -> frozenset[str]:
    """Single addresses on hosts the agent may not otherwise reach."""
    return frozenset(vendor.archive_url for vendor in vendors if vendor.archive_url)
