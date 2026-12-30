"""What the investigator found, kept on disk under a signature and checked again on every use.

Only a finding that can change a decision is kept here: a time window, a stated outside cause,
or a limit to free plans. Each is one small file that holds the vendor's words it rests on and
the signed INVESTIGATION receipt that names its hash. Before it is used, by a run or by
`replay`, plain code checks four things:

    the hash        what the file says has the hash that its name and its receipt give
    the signature   a key we trust signed that receipt
    the incident    it is about this version of this incident
    the quote       the words are in the vendor's text, and a window passes every check in reader.py

What was found in a text stays found for as long as the vendor does not edit that text. So a
doubt does not go away because a later run had no calls left, and which case turned it up does
not matter. The other notes, such as sentences of the SLA, change no decision and are not kept
here. They are in the case file, and the receipt holds their hash.
"""

from __future__ import annotations

import glob
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from . import ledger, reader
from .bounds import Interval, merge
from .feeds import Incident
from .registry import Vendor
from .store import write_json

FORMAT = 1
WINDOW, CAUSE, AUDIENCE = "window", "outside_cause", "free_plan_only"


class FindingError(Exception):
    """A stored finding is not the one that was signed, or does not pass the checks."""


@dataclass(frozen=True)
class Found:
    """Shaped like reader.Reading. Of the model's work this is all that a decision can see."""
    windows: dict[str, list[Interval]] = field(default_factory=dict)
    exclusion_risk: bool = False
    audience_risk: bool = False
    ref: dict[str, Any] = field(default_factory=dict)      # goes into the DECISION receipt


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def records(held: dict[str, Incident], prompt: str, windows: Iterable[dict[str, Any]],
            notes: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The findings of one case that can change a decision, each under its own hash."""
    kept = [(window["incident"], WINDOW, {key: value for key, value in window.items()
                                          if key not in ("incident", "service")}) for window in windows]
    kept += [(note["source"], note["about"], {"quote": note["quote"]}) for note in notes
             if note["about"] in (CAUSE, AUDIENCE)]
    made = [{"vendor": held[incident].vendor, "incident": incident, "incident_hash": held[incident].content_hash,
             "prompt": prompt, "kind": kind, "says": says} for incident, kind, says in kept]
    return {digest(record): record for record in made}


def check(vendor: Vendor, incident: Incident, record: dict[str, Any]) -> Found:
    """Plain code. Puts one finding through the checks again, against the vendor's own text."""
    says = record.get("says")
    if record.get("kind") == WINDOW and isinstance(says, dict):
        again = reader.check(vendor, incident, {
            "windows": [{**says, "service": says.get("proposed_service"), "start_utc": says.get("start"),
                         "end_utc": says.get("end")}],
            "cause": "unstated", "cause_quote": "", "audience": "all", "audience_quote": ""})
        # The service a window counts for is worked out here, not read from the file.
        if [{key: value for key, value in window.items() if key != "service"} for window in again.accepted] != [says]:
            raise FindingError("the stored window does not pass the checks")
        return Found(windows=again.windows)
    if record.get("kind") in (CAUSE, AUDIENCE) and isinstance(says, dict):
        quote = says.get("quote")
        if not isinstance(quote, str) or len(quote) > reader.MAX_QUOTE \
                or not reader._in_text(quote, reader.vendor_parts(incident)):
            raise FindingError("the stored quote is not in the vendor's text")
        # The same rule as the reader: an outside cause is a doubt where the SLA excludes one.
        return Found(exclusion_risk=record["kind"] == CAUSE and vendor.quote("cause_exclusion") is not None,
                     audience_risk=record["kind"] == AUDIENCE)
    raise FindingError("the stored finding is of no kind we know")


def join(pieces: Iterable[Found]) -> Found:
    """Everything found about one incident, whichever cases it came from and in any order."""
    pieces = list(pieces)
    windows: dict[str, list[Interval]] = {}
    for piece in pieces:
        for service, spans in piece.windows.items():
            windows[service] = merge(windows.get(service, []) + spans)
    return Found(windows, any(piece.exclusion_risk for piece in pieces), any(piece.audience_risk for piece in pieces),
                 {"found": sorted((piece.ref for piece in pieces), key=lambda ref: ref["sha256"])})


class Shelf:
    """The stored findings, by the hash of what each one says. `trusted` maps key ids to public keys."""

    def __init__(self, root: Path, trusted: dict[str, str]) -> None:
        self.root = root
        self._trusted = trusted

    def _path(self, incident: Incident, sha256: str) -> Path:
        return self.root / incident.vendor / f"{incident.id}.{incident.content_hash[:16]}.{sha256[:16]}.json"

    def keep(self, incident: Incident, record: dict[str, Any], receipt: ledger.Receipt) -> None:
        write_json(self._path(incident, digest(record)), {"format": FORMAT, "record": record,
                                                          "receipt": json.loads(receipt.line())})

    def load(self, vendor: Vendor, incident: Incident, sha256: str) -> Found:
        """The finding with this hash, once every check has passed."""
        record, says, signed = self._read(self._path(incident, sha256), incident)
        if says != sha256:
            raise FindingError("the stored finding does not match its hash")
        found = check(vendor, incident, record)
        return Found(found.windows, found.exclusion_risk, found.audience_risk,
                     {"sha256": sha256, "receipt": signed})

    def holds(self, vendor: Vendor, incident: Incident, sha256: str) -> bool:
        try:
            self.load(vendor, incident, sha256)
            return True
        except FindingError:
            return False

    def about(self, vendor: Vendor, incident: Incident, prompt: str) -> tuple[list[Found], list[str]]:
        """Every finding about this version of the incident, and why each bad file was refused."""
        good, bad = [], []
        name = glob.escape(f"{incident.id}.{incident.content_hash[:16]}.") + "*.json"
        for path in sorted((self.root / incident.vendor).glob(name)):
            try:
                record, sha256, _receipt = self._read(path, incident)
                if record.get("prompt") == prompt:
                    if path != self._path(incident, sha256):
                        raise FindingError("the stored finding does not match its hash")
                    good.append(self.load(vendor, incident, sha256))
            except FindingError as exc:
                bad.append(str(exc))
        return good, bad

    def _read(self, path: Path, incident: Incident) -> tuple[dict[str, Any], str, str]:
        """One file: what it says, the hash of that, and the hash of the receipt that signed it."""
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            record, sha256 = stored["record"], digest(stored["record"])
            about = (record["vendor"], record["incident"], record["incident_hash"])
            known = stored["format"] == FORMAT
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise FindingError("the stored finding is missing or cannot be read") from exc
        if not known:
            raise FindingError("the stored finding is in a format we do not know")
        if about != (incident.vendor, incident.id, incident.content_hash):
            raise FindingError("the stored finding is about another incident")
        try:
            receipt = ledger.parse_line(json.dumps(stored.get("receipt")), 1)
            ledger.check_receipt(receipt, self._trusted)
            payload = receipt.body()
        except (ledger.LedgerError, ValueError) as exc:
            raise FindingError("no good signed receipt beside the stored finding") from exc
        body = payload.get("body", {})
        if payload.get("kind") != "INVESTIGATION" or [incident.id, sha256] not in body.get("findings", []):
            raise FindingError("the receipt beside the stored finding does not name it")
        return record, sha256, receipt.hash
