"""Work every decision out again from what a run stored, and compare it with the signed receipt.

`verify` shows that nobody changed a receipt. `replay` goes further: it takes the inputs a
decision names, calls the same function the run called (derive.assess) and checks that the
outcome, the reasons and every number come out the same. No network and no model.

Where each input comes from:

    vendor's incidents   snapshot files, each checked against the hash in its SNAPSHOT receipt
    what the feed held   the FEED receipt of the same run
    SLA terms            this repository's registry, checked against the hash in the decision
    the clause check     the CLAUSE_CHECK receipt of the same run. The page itself is not stored,
                         so this step is taken from the receipt and not repeated
    model readings       stored answers, each checked against its signed hash and then put
                         through the code checks again
    investigator's       stored files, one for each window, outside cause or free plan limit, each
    findings             checked against the hash in its signed INVESTIGATION receipt. The quote and
                         the window are then put through the code checks again. The sentences it kept
                         from the SLA and its other notes change no decision. They are taken as
                         signed, like the clause check, and are not looked at here
    the buyer            the RUN_STARTED receipt, and the buyer's log when it is at hand
    the time             the time on the decision's own receipt
"""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from . import derive, evidence, feeds, findings, ledger, reader
from .clauses import ClauseCheck
from .feeds import Incident, parse_time
from .registry import Vendor
from .store import Store
from .tenant import Subscription

EXACT, DIFFERS, SKIPPED = "exact", "differs", "not replayed"
ABOUT_THE_RECEIPT = ("supersedes", "was")     # where the decision sits in the ledger, not what it says


class CannotReplay(Exception):
    """Nothing is wrong, but this decision cannot be worked out again here. The text says why."""


class Mismatch(Exception):
    """Something the decision rests on is missing or is not what was signed."""


@dataclass(frozen=True)
class Result:
    case: str
    seq: int
    outcome: str
    status: str
    why: tuple[str, ...] = ()


@dataclass(frozen=True)
class Decided:
    """One DECISION receipt still in force."""
    seq: int
    run: str
    ts: str
    body: dict[str, Any]


def whole_runs(receipts: list[ledger.Receipt]) -> list[tuple[int, dict[str, Any]]]:
    """The receipts of every run that finished, in order. What a run that broke off wrote down
    is left out, its snapshots too, because the next run did not build on it."""
    kept: list[tuple[int, dict[str, Any]]] = []
    part: list[tuple[int, dict[str, Any]]] = []
    for receipt in receipts:
        payload = receipt.body()
        if payload["kind"] == "RUN_STARTED":
            part = []
        part.append((receipt.seq, payload))
        if payload["kind"] == "RUN_FINISHED":
            kept, part = kept + part, []
    return kept


def in_force(receipts: list[ledger.Receipt]) -> tuple[str, list[Decided]]:
    """The newest finished run, and the decisions that stood when it ended. A decision is signed
    again only when it changes, so most of these were signed by an earlier run. Receipts of a
    run that broke off are left out, because the next run did not build on them."""
    payloads = whole_runs(receipts)
    finished = [payload["run"] for _seq, payload in payloads if payload["kind"] == "RUN_FINISHED"]
    if not finished:
        raise ledger.LedgerError("no finished run to replay")
    standing: dict[str, Decided] = {}
    for seq, payload in payloads:
        if payload["kind"] == "DECISION":
            standing[payload["body"]["case"]] = Decided(seq, payload["run"], payload["ts"], payload["body"])
        elif payload["kind"] == "CASE_CLOSED":
            standing.pop(payload["body"]["case"], None)
    return finished[-1], [standing[case] for case in sorted(standing)]


class Archive:
    """The stored inputs, read back and checked."""

    def __init__(self, data: Path, receipts: list[ledger.Receipt], trusted: dict[str, str],
                 readings: Path, logs: Iterable[Path], buyers: Iterable[tuple[str, str]] = ()) -> None:
        self._store = Store(data)
        self._payloads = whole_runs(receipts)
        self._trusted = trusted
        self._readings = readings / "readings"
        self._shelf = findings.Shelf(readings / "findings", trusted)
        self._logs = {hashlib.sha256(raw).hexdigest(): raw for raw in (path.read_bytes() for path in logs)}
        self._buyers = frozenset(buyers)     # (buyer, vendor) pairs whose current log is one of `logs`
        self._snapshots: dict[tuple[str, str, str], Incident] = {}

    def receipt_of(self, decided: Decided, kind: str, vendor: str | None = None) -> dict[str, Any]:
        """The newest receipt of this kind before the decision, from the same run."""
        for seq, payload in reversed(self._payloads):
            if seq < decided.seq and payload["run"] == decided.run and payload["kind"] == kind \
                    and vendor in (None, payload["body"].get("vendor")):
                return payload["body"]
        raise Mismatch(f"the run has no {kind} receipt for this decision")

    def unread(self, decided: Decided, vendor: str) -> frozenset[str]:
        """The write-ups the run wrote down as not settled. Taken from the run's own receipts and not
        from the decision, so a decision that forgot one shows up."""
        return frozenset(incident for _seq, payload in self._payloads
                         if payload["run"] == decided.run and payload["kind"] == "UNREAD"
                         and payload["body"]["vendor"] == vendor for incident in payload["body"]["incidents"])

    def incidents(self, vendor: str, before: int) -> tuple[Incident, ...]:
        """Every incident held for this vendor when the decision was made, not only the ones it
        counts. An incident left out of a decision would show up here."""
        held: dict[str, str] = {}
        for seq, payload in self._payloads:
            if seq < before and payload["kind"] == "SNAPSHOT" and payload["body"]["vendor"] == vendor:
                held[payload["body"]["incident"]] = payload["body"]["hash"]
        return tuple(self._snapshot(vendor, incident_id, digest) for incident_id, digest in held.items())

    def _snapshot(self, vendor: str, incident_id: str, digest: str) -> Incident:
        key = (vendor, incident_id, digest)
        if key not in self._snapshots:
            try:
                self._snapshots[key] = self._store.read_snapshot(*key)
            except (OSError, ValueError, KeyError, TypeError, feeds.FeedError, ledger.LedgerError) as exc:
                raise Mismatch(f"the snapshot of incident {incident_id} is missing or was changed") from exc
        return self._snapshots[key]

    def reading(self, vendor: Vendor, incident: Incident, ref: dict[str, Any]) -> reader.Reading:
        if ref.get("format") not in (1, reader.STORED_FORMAT):
            raise CannotReplay("rests on a model reading that was not stored")
        path = self._readings / vendor.id / reader.stored_name(incident, ref)
        signed = {(incident.id, incident.content_hash, ref["model"]): (ref["receipt"], ref["answer_sha256"])}
        try:
            stored = reader.load_stored(path, incident, self._trusted, signed)
        except reader.StoredAnswerError as exc:
            raise Mismatch(f"the stored reading of incident {incident.id}: {exc} (looked in {self._readings})") from exc
        if stored.ref != ref:
            raise Mismatch(f"the stored reading of incident {incident.id} is not the one the decision names")
        reading = reader.check(vendor, incident, stored.answer)
        reading.ref = stored.ref
        return reading

    def found(self, vendor: Vendor, incident: Incident, named: list[dict[str, Any]]) -> findings.Found:
        try:
            return findings.join(self._shelf.load(vendor, incident, item["sha256"]) for item in named)
        except findings.FindingError as exc:
            raise Mismatch(f"a finding about incident {incident.id}: {exc} (looked in {self._shelf.root})") from exc

    def log(self, digest: str, buyer: str, vendor: str) -> tuple[evidence.Probe, ...]:
        if digest not in self._logs and (buyer, vendor) in self._buyers:
            raise Mismatch("the buyer's log is not the file this decision was signed with")
        if digest not in self._logs:
            raise CannotReplay("rests on a buyer's log that is not here; name the buyer with --tenant")
        return evidence.parse_log(self._logs[digest].decode("utf-8"))


def inputs_of(decided: Decided, archive: Archive, registry: dict[str, Vendor]) -> derive.Inputs:
    """Gather again what the run gathered. Every step reads the signed ledger or a checked file."""
    body = decided.body
    if "inputs_sha256" not in body:
        raise CannotReplay("too old: signed before decisions named their inputs")
    if body["rules"] != derive.RULES:
        raise CannotReplay(f"too old: made under rules {body['rules']}, and this version uses rules {derive.RULES}")
    vendor = registry.get(body["vendor"])
    if vendor is None or derive.vendor_sha256(vendor) != body["registry_entry_sha256"]:
        raise CannotReplay(f"too old: the registry entry for {body['vendor']} has changed since")
    started = archive.receipt_of(decided, "RUN_STARTED")
    clause = archive.receipt_of(decided, "CLAUSE_CHECK", vendor.id)
    feed = archive.receipt_of(decided, "FEED", vendor.id)
    buyer = next(item for item in started["subscriptions"] if item["vendor"] == vendor.id)
    incidents = archive.incidents(vendor.id, decided.seq)
    by_id = {incident.id: incident for incident in incidents}
    readings, found = {}, {}
    for ref in body["readings"]:
        if ref["by"] == "investigator":
            found[ref["incident"]] = archive.found(vendor, by_id[ref["incident"]], ref["found"])
            continue
        named = {key: value for key, value in ref.items() if key not in ("incident", "by")}
        readings[ref["incident"]] = archive.reading(vendor, by_id[ref["incident"]], named)
    log_sha256 = body.get("log_sha256")
    return derive.Inputs(
        now=parse_time(decided.ts, "ts"), vendor=vendor,
        subscription=Subscription(vendor.id, buyer["plan"], tuple(buyer["uses"]), None, tuple(buyer["evidence_for"])),
        clause=ClauseCheck.from_body(clause),
        incidents=incidents,
        known_until={incident_id: parse_time(seen, "seen") for incident_id, seen in feed["frozen"]},
        coverage_start=parse_time(feed["coverage_start"], "coverage_start") if feed["coverage_start"] else None,
        trustworthy=feed["ok"] and not feed["skipped"],
        probes=archive.log(log_sha256, started["tenant"], vendor.id) if log_sha256 else None, log_sha256=log_sha256,
        sample_evidence=started["sample_evidence"], readings=readings, findings=found, unread=archive.unread(decided, vendor.id))


def compare(signed: dict[str, Any], again: dict[str, Any]) -> tuple[str, ...]:
    return tuple(f"{name}: signed {signed.get(name)!r}, worked out again {again.get(name)!r}"
                 for name in sorted((set(signed) | set(again)) - set(ABOUT_THE_RECEIPT))
                 if name not in signed or name not in again or signed[name] != again[name])


def replay_one(decided: Decided, archive: Archive, registry: dict[str, Vendor]) -> Result:
    body = decided.body

    def result(status: str, *why: str) -> Result:
        return Result(body["case"], decided.seq, body["outcome"], status, why)
    try:
        inputs = inputs_of(decided, archive, registry)
    except CannotReplay as reason:
        return result(SKIPPED, str(reason))
    except Mismatch as problem:
        return result(DIFFERS, str(problem))
    found = next((item for item in derive.assess(inputs) if item.case.id == body["case"]), None)
    if found is None:
        return result(DIFFERS, "the stored inputs give no such case")
    # Through JSON text and back, so that both sides are plain JSON values.
    again = {**derive.decision_body(found, inputs), "inputs_sha256": derive.inputs_sha256(found, inputs)}
    differences = compare(body, ledger.plain(again))
    return result(DIFFERS, *differences) if differences else result(EXACT)


def replay(data: Path, registry: tuple[Vendor, ...], trusted: dict[str, str], readings: Path | None = None,
           logs: Iterable[Path] = (), buyers: Iterable[tuple[str, str]] = ()) -> tuple[str, list[Result]]:
    """The newest finished run and one result for each decision in force. The ledger is verified first."""
    receipts = ledger.read(data / "ledger.jsonl")
    ledger.verify_receipts(receipts, trusted)
    archive = Archive(data, receipts, trusted, readings or data, logs, buyers)
    run_id, standing = in_force(receipts)
    vendors = {vendor.id: vendor for vendor in registry}
    return run_id, [replay_one(decided, archive, vendors) for decided in standing]


def report(run_id: str, results: list[Result]) -> str:
    tally = Counter(result.status for result in results)
    lines = [f"run {run_id}: {len(results)} decisions in force",
             f"  {tally[EXACT]} replayed exactly: outcome, reasons and every number as signed",
             f"  {tally[DIFFERS]} differ",
             f"  {tally[SKIPPED]} not replayed"]
    for why, count in Counter(result.why[0] for result in results if result.status == SKIPPED).most_common():
        lines.append(f"    {count}: {why}")
    for result in results:
        if result.status == DIFFERS:
            lines.append(f"DIFFERS {result.case} (receipt {result.seq}, {result.outcome})")
            lines += [f"    {why}" for why in result.why]
    return "\n".join(lines)
