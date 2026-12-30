"""Append-only, hash-chained, signed receipts.

One receipt is one line of JSON:

    {"seq": 3, "prev": "<hex>", "hash": "<hex>", "sig": "<b64>", "key": "<id>", "payload": "<json text>"}

`payload` is stored as text and is the exact byte string that was hashed, so a
verifier in any language never has to re-serialise anything:

    hash = sha256(prev + "\n" + payload)
    sig  = Ed25519 signature over the 32 raw hash bytes

This module must never import the model client (see tests/test_boundaries.py).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

GENESIS = "0" * 64
SIGNING_KEY_ENV = "LEDGER_SIGNING_KEY"


class LedgerError(Exception):
    """The ledger is missing something it needs, or failed verification."""


def canonical(obj: Any) -> str:
    """Stable JSON text. Floats are refused so two machines cannot disagree."""
    _refuse_floats(obj)
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def plain(obj: Any) -> Any:
    """The same value as it reads back from a receipt: tuples become lists, and so on."""
    return json.loads(canonical(obj))


def _refuse_floats(obj: Any) -> None:
    if isinstance(obj, float):
        raise LedgerError("floats are not allowed in receipts; use integers or strings")
    if isinstance(obj, dict):
        for key, value in obj.items():
            if not isinstance(key, str):
                raise LedgerError("receipt keys must be strings")
            _refuse_floats(value)
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            _refuse_floats(value)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def chain_hash(prev: str, payload: str) -> str:
    return sha256_hex(prev + "\n" + payload)


# ---------------------------------------------------------------- keys


def generate_seed_b64() -> str:
    """A new private seed, base64. Printed nowhere by this module."""
    key = Ed25519PrivateKey.generate()
    raw = key.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()
    )
    return base64.b64encode(raw).decode("ascii")


def load_private_key(seed_b64: str | None = None) -> Ed25519PrivateKey:
    seed_b64 = seed_b64 if seed_b64 is not None else os.environ.get(SIGNING_KEY_ENV, "")
    if not seed_b64.strip():
        raise LedgerError(f"{SIGNING_KEY_ENV} is not set; refusing to write unsigned receipts")
    try:
        raw = base64.b64decode(seed_b64.strip(), validate=True)
    except ValueError as exc:
        raise LedgerError(f"{SIGNING_KEY_ENV} is not valid base64") from exc
    if len(raw) != 32:
        raise LedgerError(f"{SIGNING_KEY_ENV} must decode to 32 bytes")
    return Ed25519PrivateKey.from_private_bytes(raw)


def public_b64(key: Ed25519PrivateKey | Ed25519PublicKey) -> str:
    pub = key.public_key() if isinstance(key, Ed25519PrivateKey) else key
    raw = pub.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode("ascii")


def key_id(pub_b64: str) -> str:
    return hashlib.sha256(base64.b64decode(pub_b64)).hexdigest()[:16]


# ---------------------------------------------------------------- receipts


@dataclass(frozen=True)
class Receipt:
    seq: int
    prev: str
    hash: str
    sig: str
    key: str
    payload: str

    def body(self) -> dict[str, Any]:
        loaded = json.loads(self.payload)
        if not isinstance(loaded, dict):
            raise LedgerError(f"receipt {self.seq}: payload is not an object")
        return loaded

    def line(self) -> str:
        return json.dumps(
            {"seq": self.seq, "prev": self.prev, "hash": self.hash, "sig": self.sig,
             "key": self.key, "payload": self.payload},
            separators=(",", ":"), ensure_ascii=False,
        )


def parse_line(line: str, lineno: int) -> Receipt:
    try:
        raw = json.loads(line)
    except json.JSONDecodeError as exc:
        raise LedgerError(f"line {lineno}: not JSON") from exc
    if not isinstance(raw, dict):
        raise LedgerError(f"line {lineno}: not an object")
    want = {"seq": int, "prev": str, "hash": str, "sig": str, "key": str, "payload": str}
    if set(raw) != set(want):
        raise LedgerError(f"line {lineno}: unexpected fields {sorted(set(raw) ^ set(want))}")
    for name, kind in want.items():
        if not isinstance(raw[name], kind) or isinstance(raw[name], bool):
            raise LedgerError(f"line {lineno}: field {name} has the wrong type")
    return Receipt(**raw)


def read(path: Path) -> list[Receipt]:
    if not path.exists():
        return []
    receipts = []
    with path.open(encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, start=1):
            if line.strip():
                receipts.append(parse_line(line, lineno))
    return receipts


class Ledger:
    """Appends receipts to one JSONL file. Opening it verifies the whole chain."""

    def __init__(self, path: Path, private_key: Ed25519PrivateKey,
                 trusted: dict[str, str] | None = None) -> None:
        """`trusted` lists older public keys whose receipts may already be in the file."""
        self.path = path
        self._key = private_key
        self.public_b64 = public_b64(private_key)
        self.key_id = key_id(self.public_b64)
        existing = read(path)
        if existing:
            # Never extend a chain we cannot vouch for. Every receipt already in the file must
            # carry a good signature from our key or from a key we were told to trust.
            verify_receipts(existing, {**(trusted or {}), self.key_id: self.public_b64})
        self._seq = existing[-1].seq if existing else 0
        self._prev = existing[-1].hash if existing else GENESIS

    def append(self, kind: str, ts: str, run: str, body: dict[str, Any]) -> Receipt:
        payload = canonical({"kind": kind, "ts": ts, "run": run, "body": body})
        digest = chain_hash(self._prev, payload)
        sig = base64.b64encode(self._key.sign(bytes.fromhex(digest))).decode("ascii")
        receipt = Receipt(self._seq + 1, self._prev, digest, sig, self.key_id, payload)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(receipt.line() + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self._seq, self._prev = receipt.seq, receipt.hash
        return receipt


# ---------------------------------------------------------------- verification


@dataclass(frozen=True)
class VerifyReport:
    count: int
    head: str
    keys: tuple[str, ...]


def check_receipt(receipt: Receipt, trusted: dict[str, str]) -> None:
    """One receipt on its own: its text matches its hash, and a trusted key signed that hash."""
    if chain_hash(receipt.prev, receipt.payload) != receipt.hash:
        raise LedgerError(f"receipt {receipt.seq}: payload does not match its hash")
    pub = trusted.get(receipt.key)
    if pub is None:
        raise LedgerError(f"receipt {receipt.seq}: signed by unknown key {receipt.key}")
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(pub)).verify(
            base64.b64decode(receipt.sig), bytes.fromhex(receipt.hash)
        )
    except (InvalidSignature, ValueError) as exc:
        raise LedgerError(f"receipt {receipt.seq}: bad signature") from exc


def verify_receipts(receipts: list[Receipt], trusted: dict[str, str]) -> VerifyReport:
    """Raise LedgerError at the first broken link. `trusted` maps key id to public key (base64).

    This shows that every receipt present is signed by a trusted key and that none was changed,
    reordered or taken out of the middle. It cannot show that the newest receipts were not cut
    off the end: for that, compare `head` with a copy kept elsewhere (see verify_file)."""
    if not receipts:
        # Nothing was checked, so nothing can be called verified.
        raise LedgerError("no receipts to verify")
    prev = GENESIS
    seen_keys: list[str] = []
    for index, receipt in enumerate(receipts, start=1):
        if receipt.seq != index:
            raise LedgerError(f"receipt {index}: sequence says {receipt.seq}")
        if receipt.prev != prev:
            raise LedgerError(f"receipt {index}: does not link to the receipt before it")
        check_receipt(receipt, trusted)
        if receipt.key not in seen_keys:
            seen_keys.append(receipt.key)
        receipt.body()  # payload must parse
        prev = receipt.hash
    return VerifyReport(len(receipts), prev, tuple(seen_keys))


def signed_state(receipts: list[Receipt]) -> str | None:
    """The hash of state.json in the newest RUN_FINISHED receipt. None when that run was from
    before the hash was recorded, or when no run has finished. A run that broke off in the
    middle never wrote its state, so the last finished one is the one that counts."""
    for receipt in reversed(receipts):
        payload = receipt.body()
        if payload.get("kind") == "RUN_FINISHED":
            return payload["body"].get("state_sha256")
    return None


def load_trusted(path: Path) -> dict[str, str]:
    """Read the committed public key file: {"keys": [{"id": ..., "alg": "ed25519", "public": ...}]}."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        keys = raw["keys"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise LedgerError(f"cannot read trusted keys from {path}") from exc
    trusted: dict[str, str] = {}
    for entry in keys:
        if entry.get("alg") != "ed25519" or key_id(entry["public"]) != entry["id"]:
            raise LedgerError(f"trusted key entry is malformed: {entry.get('id')}")
        trusted[entry["id"]] = entry["public"]
    if not trusted:
        raise LedgerError("no trusted keys listed")
    return trusted


def verify_file(path: Path, trusted: dict[str, str], expect_head: str | None = None,
                expect_count: int | None = None, whole_runs: bool = False) -> VerifyReport:
    """Verify a ledger file. An empty or missing ledger is a failure, not a pass.

    `expect_head` and `expect_count` are the head hash and length recorded somewhere else, for
    example in the site summary or a git commit. With them, a ledger cut short is caught too."""
    receipts = read(path)
    if not receipts:
        raise LedgerError(f"{path} holds no receipts")
    report = verify_receipts(receipts, trusted)
    if whole_runs and receipts[-1].body().get("kind") != "RUN_FINISHED":
        raise LedgerError("the ledger stops in the middle of a run")
    if expect_count is not None and report.count < expect_count:
        raise LedgerError(f"the ledger holds {report.count} receipts; {expect_count} were recorded elsewhere")
    if expect_head is not None:
        # The recorded head must be in this chain at the recorded place. A longer ledger is fine
        # when it grew from that head, and not when it is a different history of the same length or more.
        if expect_count is None:
            if report.head != expect_head:
                raise LedgerError("the ledger's last receipt is not the one recorded elsewhere")
        elif expect_count < 1 or receipts[expect_count - 1].hash != expect_head:
            raise LedgerError(f"receipt {expect_count} is not the one recorded elsewhere")
    return report
