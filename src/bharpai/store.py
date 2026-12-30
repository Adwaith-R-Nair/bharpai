"""What a run keeps on disk beside the ledger: snapshots, its state file and the site files."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from . import feeds, ledger
from .feeds import Incident


@dataclass
class State:
    incidents: dict[str, dict[str, str]] = field(default_factory=dict)   # vendor -> id -> hash
    coverage_start: dict[str, str] = field(default_factory=dict)         # vendor -> ISO time
    cases: dict[str, dict[str, Any]] = field(default_factory=dict)       # case id -> last decision
    runs: int = 0
    seen: dict[str, dict[str, str]] = field(default_factory=dict)        # vendor -> id -> last seen in feed
    # vendor -> id -> {"hash", "count", "last"}: write-ups the reader asked about and got no answer
    reading_failures: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    # vendor -> id -> last seen: incidents that were on the feed and could not be read
    blind: dict[str, dict[str, str]] = field(default_factory=dict)
    stalled: dict[str, str] = field(default_factory=dict)   # case id -> when the model last failed on it

    @classmethod
    def from_json(cls, text: str) -> "State":
        """A field an older run did not write starts empty. A field we do not know is dropped."""
        raw = json.loads(text)
        return cls(**{item.name: raw[item.name] for item in fields(cls) if item.name in raw})


class Store:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.ledger_path = root / "ledger.jsonl"
        self.state_path = root / "state.json"
        self._next_state = root / "state.json.next"
        self.site_dir = root / "site"

    def load_state(self, signed: str | None = None) -> State:
        """`signed` is the hash the last finished run signed for this file, or None for a run
        from before that was done. A state file that does not match it is never used."""
        if signed is not None and self._next_state.exists() and file_sha256(self._next_state) == signed:
            # The last run signed its receipt and stopped before it could put the file in place.
            os.replace(self._next_state, self.state_path)
        self.check_state(signed)
        if not self.state_path.exists():
            return State()
        return State.from_json(self.state_path.read_text(encoding="utf-8"))

    def check_state(self, signed: str | None) -> None:
        if signed is None:
            return
        if not self.state_path.exists():
            raise ledger.LedgerError("state.json is missing, and the last run signed a hash of it. "
                                     "Put back the file that run wrote")
        if file_sha256(self.state_path) != signed:
            raise ledger.LedgerError("state.json is not the file the last run signed. "
                                     "Put back the file that run wrote")

    def prepare_state(self, state: State) -> str:
        """Write the new state beside the old one and return its hash, for the last receipt."""
        write_json(self._next_state, asdict(state))
        return file_sha256(self._next_state)

    def commit_state(self) -> None:
        """Put the prepared state in place, once the receipt that names its hash is on disk."""
        os.replace(self._next_state, self.state_path)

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
