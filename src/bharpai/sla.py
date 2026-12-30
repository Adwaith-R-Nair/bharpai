"""SLA arithmetic: periods, allowances, uptime, credit tiers, deadlines.

Exact integers and fractions only. No floats, no model.
This module must never import the model client (see tests/test_boundaries.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from fractions import Fraction

PERIODS = ("month", "quarter")
DEADLINE_RULES = (
    "days_after_period_end",         # N days after the measurement period ends
    "days_after_eligibility",        # N days after downtime first passes the allowance
    "billing_month_after_incident",  # end of the billing month after the incident's billing month
)


class SlaError(Exception):
    """The SLA terms or the request are not something we can compute."""


def pct(text: str) -> Fraction:
    """Parse a percentage written as text, such as "99.99", into an exact fraction."""
    try:
        value = Fraction(text)
    except (ValueError, ZeroDivisionError) as exc:
        raise SlaError(f"not a percentage: {text!r}") from exc
    if not 0 <= value <= 100:
        raise SlaError(f"percentage out of range: {text!r}")
    return value


@dataclass(frozen=True)
class Period:
    kind: str
    label: str          # "2026-12" or "2026-Q4"
    start: datetime     # inclusive, UTC
    end: datetime       # exclusive, UTC

    @property
    def seconds(self) -> int:
        return int((self.end - self.start).total_seconds())


def _utc(year: int, month: int) -> datetime:
    return datetime(year, month, 1, tzinfo=timezone.utc)


def _next_month(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def period_of(kind: str, moment: datetime) -> Period:
    if moment.tzinfo is None:
        raise SlaError("moment must carry a time zone")
    moment = moment.astimezone(timezone.utc)
    if kind == "month":
        ny, nm = _next_month(moment.year, moment.month)
        return Period(kind, f"{moment.year:04d}-{moment.month:02d}",
                      _utc(moment.year, moment.month), _utc(ny, nm))
    if kind == "quarter":
        quarter = (moment.month - 1) // 3 + 1
        first = 3 * (quarter - 1) + 1
        ey, em = (moment.year + 1, 1) if quarter == 4 else (moment.year, first + 3)
        return Period(kind, f"{moment.year:04d}-Q{quarter}", _utc(moment.year, first), _utc(ey, em))
    raise SlaError(f"unknown period kind: {kind!r}")


def period_from_label(kind: str, label: str) -> Period:
    try:
        if kind == "month":
            year, month = label.split("-")
            return period_of(kind, _utc(int(year), int(month)))
        if kind == "quarter":
            year, quarter = label.split("-Q")
            return period_of(kind, _utc(int(year), 3 * (int(quarter) - 1) + 1))
    except (ValueError, TypeError) as exc:
        raise SlaError(f"bad period label: {label!r}") from exc
    raise SlaError(f"unknown period kind: {kind!r}")


def periods_touching(kind: str, start: datetime, end: datetime) -> list[Period]:
    out = [period_of(kind, start)]
    while out[-1].end < end:
        out.append(period_of(kind, out[-1].end))
    return out


@dataclass(frozen=True)
class Tier:
    """Credit owed when uptime lies in a published range. Bounds are percentages as text."""
    lo: str | None            # None: no lower limit
    hi: str | None            # None: no upper limit
    lo_inclusive: bool
    hi_inclusive: bool
    credit_pct: int

    def contains(self, uptime: Fraction) -> bool:
        if self.lo is not None:
            low = pct(self.lo)
            if uptime < low or (uptime == low and not self.lo_inclusive):
                return False
        if self.hi is not None:
            high = pct(self.hi)
            if uptime > high or (uptime == high and not self.hi_inclusive):
                return False
        return True


def allowance_seconds(period: Period, commitment: str) -> Fraction:
    """Downtime the vendor may have in the period and still meet its commitment."""
    return Fraction(period.seconds) * (100 - pct(commitment)) / 100


def uptime_pct(period: Period, down_seconds: int) -> Fraction:
    if down_seconds < 0:
        raise SlaError("downtime cannot be negative")
    down = min(down_seconds, period.seconds)
    return Fraction(period.seconds - down, period.seconds) * 100


def breaches(period: Period, commitment: str, down_seconds: int) -> bool:
    return uptime_pct(period, down_seconds) < pct(commitment)


def tier_for(tiers: tuple[Tier, ...], uptime: Fraction) -> Tier | None:
    """The published tier this uptime falls in, or None when the table has a gap there."""
    matches = [tier for tier in tiers if tier.contains(uptime)]
    if len(matches) > 1:
        raise SlaError("tiers overlap; the registry entry is wrong")
    return matches[0] if matches else None


def fmt_pct(value: Fraction, places: int = 4) -> str:
    """Round a percentage DOWN to `places` decimals, as text. Never rounds up into compliance."""
    scale = 10 ** places
    whole = (value * scale).numerator // (value * scale).denominator
    return f"{whole // scale}.{whole % scale:0{places}d}"


def fmt_minutes(seconds: Fraction | int) -> str:
    tenths = (Fraction(seconds) * 10 / 60)
    whole = tenths.numerator // tenths.denominator
    return f"{whole // 10}.{whole % 10}"


def add_month(moment: datetime) -> datetime:
    """The same day and time one month later, or the last day of that month if it is shorter."""
    year, month = _next_month(moment.year, moment.month)
    after_y, after_m = _next_month(year, month)
    last_day = (_utc(after_y, after_m) - timedelta(days=1)).day
    return moment.replace(year=year, month=month, day=min(moment.day, last_day))


def deadline(rule: str, days: int, period: Period, eligible_at: datetime | None,
             incident_start: datetime | None) -> datetime | None:
    """Last moment to ask for the credit, in UTC, under a closed set of rules.
    None means the rule needs a fact we do not have, which the gate treats as no deadline yet.

    billing_month_after_incident: the SLA gives until the end of the billing month after the
    one the incident fell in. We do not know the buyer's billing day, so we take the earliest
    date that wording allows: one month after the incident began. Each incident has its own date.
    """
    if rule == "days_after_period_end":
        return period.end + timedelta(days=days)
    if rule == "days_after_eligibility":
        return eligible_at + timedelta(days=days) if eligible_at else None
    if rule == "billing_month_after_incident":
        return add_month(incident_start) if incident_start else None
    raise SlaError(f"unknown deadline rule: {rule!r}")
