"""Sends the investigator to the open cases, signs what it did, and hands back what it found.

    order     a case ready to file first, then the open case with the nearest deadline. A case
              refused for want of minutes comes last, and only when a write-up may hold more. A
              question the model failed on goes behind the others, and so does its case, until it
              works, so one bad question cannot starve the rest
    budget    the run's one budget. The reader has gone first; this spends what is left
    signing   one INVESTIGATION receipt per case in which a model call was made. A case that was
              only played back from stored replies gets none, unless it holds a finding that no
              good receipt names, for instance after a run that broke off

The decisions see findings by incident and not by case, from findings.py. investigator.py does
the asking. Nothing here decides anything.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import derive, gate, investigator, ledger, llm, planner
from .cases import Assessment
from .feeds import iso
from .findings import Shelf, digest, join, records
from .writeups import Budget

FAR = datetime.max.replace(tzinfo=timezone.utc)
TOO_FEW_MINUTES = ("BELOW_THRESHOLD", "INCOMPLETE_HISTORY", "CUSTOMER_EVIDENCE_BELOW_THRESHOLD")


def queue(jobs: list[tuple[derive.Inputs, str]], stalled: dict[str, str]) -> list[tuple[int, Assessment]]:
    """The cases worth looking into, in order. They are judged as they stand without any finding,
    so that a finding cannot take its own case off the list."""
    open_cases = [(place, found) for place, (inputs, _text) in enumerate(jobs) if inputs.clause.ok
                  for found in derive.assess(inputs) if _worth_it(inputs, found)]
    return sorted(open_cases, key=lambda item: (
        stalled.get(item[1].case.id, ""), item[1].decision.outcome == gate.REFUSED, item[1].decision.outcome != gate.CLAIM_READY,
        item[1].deadline or FAR, item[1].case.id))


def _worth_it(inputs: derive.Inputs, found: Assessment) -> bool:
    """An open case, or one refused only because the minutes were too few while the vendor's words
    hold clock times nobody has used. A refusal over scope, plan, wording or date is final."""
    if found.decision.outcome != gate.REFUSED:
        return True
    if found.decision.reasons[0] not in TOO_FEW_MINUTES:
        return False
    goals = planner.plan(inputs.vendor, found.case, found.facts,
                         known=planner.known_names(inputs.vendor, inputs.incidents),
                         read={key: reading.accepted for key, reading in inputs.readings.items()})
    return any(goal.kind == planner.READ_WRITEUP and goal.needs_model for goal in goals)


def shown(view: dict[str, Any]) -> dict[str, Any] | None:
    """The view for the case file, or None when no question was worked on: a list of questions that
    wait for budget, for the buyer or for a kind that is switched off must not look like work."""
    worked = any(goal["replies"] or goal["stop"] == "SETTLED_BY_CODE" for goal in view["goals"])
    return view if worked else None


class Casework:
    """What `run` calls between the readings and the decisions."""

    def __init__(self, data_dir: Path, trusted: dict[str, str],
                 generate: Callable[..., llm.Reply] = investigator._ask_once, ledgers: tuple[Path, ...] = ()) -> None:
        """`ledgers`: other buyers' data directories whose receipts may name what is stored here."""
        self._shelf = Shelf(data_dir / "findings", trusted)
        signed: set[str] = set()
        self._named: dict[tuple[str, str], set[str]] = {}      # (incident, its version) -> findings signed for it
        for folder in dict.fromkeys((data_dir, *ledgers)):
            for receipt in ledger.read(folder / "ledger.jsonl"):
                payload = receipt.body()
                if payload["kind"] != "INVESTIGATION":
                    continue
                ledger.check_receipt(receipt, trusted)
                self._learn(payload["body"])
                signed |= {goal["turns_sha256"] for goal in payload["body"].get("goals", []) if "turns_sha256" in goal}
        self._transcripts = investigator.Transcripts(data_dir / "investigations", signed)
        self._generate = generate

    def _learn(self, body: dict[str, Any]) -> None:
        if body.get("prompt_version") == investigator.PROMPT_VERSION:
            for incident_id, sha256 in body.get("findings", []):
                version = body.get("versions", {}).get(incident_id, "")
                self._named.setdefault((incident_id, version), set()).add(sha256)

    def __call__(self, jobs: list[tuple[derive.Inputs, str]], budget: Budget, notes: Any,
                 stalled: dict[str, str]) -> list[tuple[dict[str, Any], dict[str, Any], frozenset[str]]]:
        """`jobs` holds, for each vendor, its inputs and the SLA text of this run. `notes` writes
        receipts and keeps the counts. `stalled` is kept from run to run: case -> when the model
        failed on it. Returns, for each vendor, findings by incident, views by case, and the incidents
        with a finding that was signed for and is gone: what it said must not be forgotten in silence."""
        views: list[dict[str, Any]] = [{} for _ in jobs]
        order = queue(jobs, stalled)
        here = {found.case.id for _place, found in order}
        for key in [key for key in stalled if key.split("#", 1)[0] not in here]:
            del stalled[key]
        for place, found in order:
            inputs, text = jobs[place]
            views[place][found.case.id] = shown(self._look_into(inputs, text, found, budget, notes, stalled))
        out = []
        for (inputs, _text), seen in zip(jobs, views):
            standing, lost = self._standing(inputs, notes)
            out.append((standing, seen, lost))
        return out

    def _look_into(self, inputs: derive.Inputs, sla_text: str, found: Assessment, budget: Budget, notes: Any,
                   stalled: dict[str, str]) -> dict[str, Any]:
        vendor, case = inputs.vendor, found.case
        held = {incident.id: incident for incident in inputs.incidents}
        done = investigator.investigate(
            vendor, case, found.facts, inputs.incidents, sla_text, budget, self._transcripts,  # type: ignore[arg-type]
            read={key: reading.accepted for key, reading in inputs.readings.items()}, generate=self._generate,
            failed=stalled)
        kept = records(held, investigator.PROMPT_VERSION, done.findings.windows, done.findings.notes)
        new = {sha256: record for sha256, record in kept.items()
               if not self._shelf.holds(vendor, held[record["incident"]], sha256)}
        if done.receipt is not None or new:
            played_back = {"case": case.id, "vendor": vendor.id, "prompt_version": investigator.PROMPT_VERSION,
                           "calls": 0}
            body = {
                **(done.receipt or played_back),
                "findings": sorted([record["incident"], sha256] for sha256, record in kept.items()),
                "versions": {record["incident"]: record["incident_hash"] for record in kept.values()},
                "notes_sha256": digest(list(done.findings.notes))}
            receipt = notes.record("INVESTIGATION", body)
            self._learn(body)
            notes.counts["investigations"] += 1
            for record in new.values():
                self._shelf.keep(held[record["incident"]], record, receipt)
        notes.counts["investigator_calls"] += done.calls
        for key in done.answered:
            stalled.pop(key, None)
        for key in done.failed:
            stalled[key] = stalled[case.id] = iso(inputs.now)
        if not any(key.startswith(case.id + "#") for key in stalled):
            stalled.pop(case.id, None)
        return done.view

    def _standing(self, inputs: derive.Inputs, notes: Any) -> tuple[dict[str, Any], frozenset[str]]:
        """Everything found about this vendor's incidents as they read now, in this run or before."""
        out: dict[str, Any] = {}
        lost = set()
        for incident in inputs.incidents if inputs.clause.ok else ():
            good, bad = self._shelf.about(inputs.vendor, incident, investigator.PROMPT_VERSION)
            for why in bad:
                notes.veto("stored_finding", "STORED_FINDING_REFUSED", why,
                           vendor=inputs.vendor.id, incident=incident.id)
            missing = self._named.get((incident.id, incident.content_hash), set()) - \
                {item["sha256"] for found in good for item in [found.ref]}
            if missing:
                lost.add(incident.id)
                notes.veto("stored_finding", "STORED_FINDING_MISSING", f"{len(missing)} signed finding(s) not on disk",
                           vendor=inputs.vendor.id, incident=incident.id)
            if good:
                out[incident.id] = join(good)
        return out, frozenset(lost)
