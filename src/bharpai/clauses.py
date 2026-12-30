"""Clause check: are the sentences we rely on still on the vendor's live SLA page?

A vendor whose page cannot be read, or whose page no longer contains a pinned
quote, is quarantined. Code decides this by plain string matching.

This module must never import the model client (see tests/test_boundaries.py).
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from .registry import Vendor

_DROP = re.compile(r"<(script|style|noscript|svg|template)\b.*?</\1\s*>", re.S | re.I)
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
    reason: str                    # "OK", "UNPINNED", "FETCH_FAILED", "QUOTE_MISSING"
    page_sha256: str | None
    found: tuple[str, ...]
    missing: tuple[str, ...]
    detail: str

    def to_body(self) -> dict[str, object]:
        return {"vendor": self.vendor, "ok": self.ok, "reason": self.reason,
                "page_sha256": self.page_sha256, "found": list(self.found),
                "missing": list(self.missing), "detail": self.detail}


def check(vendor: Vendor, body: bytes | None, page_sha256: str | None, error: str = "") -> ClauseCheck:
    if vendor.unpinned or not vendor.quotes:
        return ClauseCheck(vendor.id, False, "UNPINNED", page_sha256, (), (),
                           "no sentence from the SLA has been read and pinned")
    if body is None:
        return ClauseCheck(vendor.id, False, "FETCH_FAILED", None, (),
                           tuple(q.key for q in vendor.quotes), error[:200])
    text = page_text(body)
    found = tuple(q.key for q in vendor.quotes if normalise(q.text) in text)
    missing = tuple(q.key for q in vendor.quotes if q.key not in found)
    if missing:
        return ClauseCheck(vendor.id, False, "QUOTE_MISSING", page_sha256, found, missing,
                           "the live page no longer contains a pinned sentence")
    return ClauseCheck(vendor.id, True, "OK", page_sha256, found, (), "")
