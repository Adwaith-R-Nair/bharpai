"""The buyer's profile: which vendors they pay, on which plan, and what they use."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path


class TenantError(Exception):
    """The profile file is wrong."""


@dataclass(frozen=True)
class Subscription:
    vendor: str
    plan: str | None             # None: the buyer has not said
    uses: tuple[str, ...]        # scope names, or component names the registry does not map
    evidence: Path | None        # the buyer's own probe or request log, if they gave one
    evidence_for: tuple[str, ...] = ()   # which of `uses` that log speaks for


@dataclass(frozen=True)
class Tenant:
    name: str
    note: str
    sample_evidence: bool        # True: the logs are made-up sample data and are labelled so everywhere
    subscriptions: tuple[Subscription, ...]

    def subscription(self, vendor: str) -> Subscription | None:
        return next((s for s in self.subscriptions if s.vendor == vendor), None)


def load(path: Path) -> Tenant:
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise TenantError(f"cannot read tenant profile {path}: {exc}") from exc
    subscriptions = []
    for item in raw.get("subscription", []):
        vendor = item.get("vendor")
        uses = item.get("uses", [])
        if not isinstance(vendor, str) or not isinstance(uses, list) or not uses:
            raise TenantError("each subscription needs a vendor and a non-empty uses list")
        plan = item.get("plan")
        if plan is not None and not isinstance(plan, str):
            raise TenantError("plan must be text")
        evidence = None
        if "evidence" in item:
            evidence = (path.parent / str(item["evidence"])).resolve()
            if path.parent.resolve() not in evidence.parents:
                raise TenantError("evidence file must sit beside the tenant profile")
        evidence_for = item.get("evidence_for", [])
        if not isinstance(evidence_for, list) or any(name not in uses for name in evidence_for):
            raise TenantError("evidence_for must list names that are also in uses")
        if (evidence is None) != (not evidence_for):
            raise TenantError("give evidence and evidence_for together: a log must say what it measures")
        subscriptions.append(Subscription(vendor, plan, tuple(str(u) for u in uses), evidence,
                                          tuple(str(name) for name in evidence_for)))
    if not subscriptions:
        raise TenantError("tenant profile has no subscriptions")
    vendors = [s.vendor for s in subscriptions]
    if len(vendors) != len(set(vendors)):
        raise TenantError("one subscription per vendor")
    return Tenant(str(raw.get("name", "unnamed")), str(raw.get("note", "")),
                  bool(raw.get("sample_evidence", False)), tuple(subscriptions))
