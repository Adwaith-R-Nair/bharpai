"""Clause check: are the sentences we rely on still on the vendor's SLA page?

A vendor whose page cannot be read, or whose page no longer contains a pinned
quote, is quarantined. Code decides this by plain string matching.

When the live page does not load, the registry may name one archived copy of it. If
every pinned quote is on that copy the check says ARCHIVED. The gate then lets a case
ask a person for evidence or refuse, and never lets it become a claim.

This module must never import the model client (see tests/test_boundaries.py).
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any

from .registry import Vendor

LIVE, ARCHIVE = "live", "archive"

# A comment is not on the page either: an old sentence is often left in one.
_DROP = re.compile(r"<!--.*?(?:-->|\Z)|<(script|style|noscript|svg|template)\b.*?</\1\s*>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


def page_text(body: bytes) -> str:
    """Visible text of an HTML page, whitespace collapsed. Good enough for exact quote matching."""
    raw = body.decode("utf-8", errors="replace")
    raw = _DROP.sub(" ", raw)
    raw = _TAG.sub(" ", raw)
    raw = html.unescape(raw).replace("\xa0", " ")
    return _SPACE.sub(" ", raw).strip()


def normalise(text: str) -> str:
    return _SPACE.sub(" ", text.replace("\xa0", " ")).strip()


@dataclass(frozen=True)
class ClauseCheck:
    vendor: str
    ok: bool
    reason: str                    # "OK", "ARCHIVED", "UNPINNED", "FETCH_FAILED", "QUOTE_MISSING"
    page_sha256: str | None        # of the text that was used, live or archived
    found: tuple[str, ...]
    missing: tuple[str, ...]
    detail: str
    source: str | None = None      # LIVE or ARCHIVE: which text was used. None: neither
    text_url: str | None = None    # the address that text came from

    @property
    def archived(self) -> bool:
        return self.source == ARCHIVE

    def to_body(self) -> dict[str, object]:
        return {"vendor": self.vendor, "ok": self.ok, "reason": self.reason,
                "page_sha256": self.page_sha256, "found": list(self.found),
                "missing": list(self.missing), "detail": self.detail,
                "source": self.source, "text_url": self.text_url}

    @classmethod
    def from_body(cls, body: dict[str, Any]) -> "ClauseCheck":
        return cls(body["vendor"], body["ok"], body["reason"], body["page_sha256"], tuple(body["found"]),
                   tuple(body["missing"]), body["detail"], body.get("source"), body.get("text_url"))


def check(vendor: Vendor, body: bytes | None, page_sha256: str | None, error: str = "",
          source: str = LIVE, read_at: str = "") -> ClauseCheck:
    """`error` says why the live page did not load, also when `body` is the archived copy.
    `read_at` is where the text really came from, after any redirect."""
    if vendor.unpinned or not vendor.quotes:
        return ClauseCheck(vendor.id, False, "UNPINNED", page_sha256, (), (),
                           "no sentence from the SLA has been read and pinned")
    if body is None:
        return ClauseCheck(vendor.id, False, "FETCH_FAILED", None, (),
                           tuple(q.key for q in vendor.quotes), error[:200])
    text = page_text(body)
    found = tuple(q.key for q in vendor.quotes if normalise(q.text) in text)
    missing = tuple(q.key for q in vendor.quotes if q.key not in found)
    used = {"source": source, "text_url": read_at or (vendor.archive_url if source == ARCHIVE else vendor.sla_url)}
    where = "archived copy" if source == ARCHIVE else "live page"
    if missing:
        return ClauseCheck(vendor.id, False, "QUOTE_MISSING", page_sha256, found, missing,
                           f"the {where} does not contain a pinned sentence", **used)
    if source == ARCHIVE:
        return ClauseCheck(vendor.id, True, "ARCHIVED", page_sha256, found, (),
                           f"the live page did not load: {error}"[:200], **used)
    return ClauseCheck(vendor.id, True, "OK", page_sha256, found, (), "", **used)
