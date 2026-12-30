"""Sends the investigator to the open cases, signs what it did, and hands back what it found.

    order     a case ready to file first, then the open case with the nearest deadline. A refused
              case is not looked into. A case whose last try ended because the model failed goes
              behind the others until it works, so one bad question cannot starve them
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

from . import derive, gate, investigator, llm
from .cases import Assessment
from .feeds import iso
from .findings import Shelf, digest, join, records
from .writeups import Budget

FAR = datetime.max.replace(tzinfo=timezone.utc)
UNFINISHED = ("OUT_OF_BUDGET", "MODEL_FAILED")


def queue(jobs: list[tuple[derive.Inputs, str]], stalled: dict[str, str]) -> list[tuple[int, Assessment]]:
    """The cases worth looking into, in order. They are judged as they stand without any finding,
    so that a finding cannot take its own case off the list."""
    open_cases = [(place, found) for place, (inputs, _text) in enumerate(jobs) if inputs.clause.ok
                  for found in derive.assess(inputs) if found.decision.outcome != gate.REFUSED]
    return sorted(open_cases, key=lambda item: (
        stalled.get(item[1].case.id, ""), item[1].decision.outcome != gate.CLAIM_READY,
        item[1].deadline or FAR, item[1].case.id))


def shown(view: dict[str, Any]) -> dict[str, Any] | None:
    """The view for the case file, or None when no question was worked on: a list of questions that
    wait for budget, for the buyer or for a kind that is switched off must not look like work."""
    worked = any(goal["replies"] or goal["stop"] == "SETTLED_BY_CODE" for goal in view["goals"])
    return view if worked else None


class Casework:
    """What `run` calls between the readings and the decisions."""

    def __init__(self, data_dir: Path, trusted: dict[str, str],
                 generate: Callable[..., llm.Reply] = investigator._ask_once) -> None:
        self._shelf = Shelf(data_dir / "findings", trusted)
        self._transcripts = investigator.Transcripts(data_dir / "investigations")
        self._generate = generate

    def __call__(self, jobs: list[tuple[derive.Inputs, str]], budget: Budget, notes: Any,
                 stalled: dict[str, str]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        """`jobs` holds, for each vendor, its inputs and the SLA text of this run. `notes` writes
        receipts and keeps the counts. `stalled` is kept from run to run: case -> when the model
        failed on it. Returns, for each vendor, findings by incident and views by case."""
        views: list[dict[str, Any]] = [{} for _ in jobs]
        order = queue(jobs, stalled)
        for gone in set(stalled) - {found.case.id for _place, found in order}:
            del stalled[gone]
        for place, found in order:
            inputs, text = jobs[place]
            views[place][found.case.id] = shown(self._look_into(inputs, text, found, budget, notes, stalled))
        return [(self._standing(inputs, notes), seen) for (inputs, _text), seen in zip(jobs, views)]

    def _look_into(self, inputs: derive.Inputs, sla_text: str, found: Assessment, budget: Budget, notes: Any,
                   stalled: dict[str, str]) -> dict[str, Any]:
        vendor, case = inputs.vendor, found.case
        held = {incident.id: incident for incident in inputs.incidents}
        done = investigator.investigate(
            vendor, case, found.facts, inputs.incidents, sla_text, budget, self._transcripts,  # type: ignore[arg-type]
            read={key: reading.accepted for key, reading in inputs.readings.items()}, generate=self._generate)
        kept = records(held, investigator.PROMPT_VERSION, done.findings.windows, done.findings.notes)
        new = {sha256: record for sha256, record in kept.items()
               if not self._shelf.holds(vendor, held[record["incident"]], sha256)}
        if done.receipt is not None or new:
            played_back = {"case": case.id, "vendor": vendor.id, "prompt_version": investigator.PROMPT_VERSION,
                           "calls": 0}
            receipt = notes.record("INVESTIGATION", {
                **(done.receipt or played_back),
                "findings": sorted([record["incident"], sha256] for sha256, record in kept.items()),
                "notes_sha256": digest(list(done.findings.notes))})
            notes.counts["investigations"] += 1
            for record in new.values():
                self._shelf.keep(held[record["incident"]], record, receipt)
        notes.counts["investigator_calls"] += done.calls
        stops = {goal["stop"] for goal in done.view["goals"]}
        if done.calls and "MODEL_FAILED" in stops:
            stalled[case.id] = iso(inputs.now)
        elif done.calls or not stops & set(UNFINISHED):
            stalled.pop(case.id, None)
        return done.view

    def _standing(self, inputs: derive.Inputs, notes: Any) -> dict[str, Any]:
        """Everything found about this vendor's incidents as they read now, in this run or before."""
        out = {}
        for incident in inputs.incidents if inputs.clause.ok else ():
            good, bad = self._shelf.about(inputs.vendor, incident, investigator.PROMPT_VERSION)
            for why in bad:
                notes.veto("stored_finding", "STORED_FINDING_REFUSED", why,
                           vendor=inputs.vendor.id, incident=incident.id)
            if good:
                out[incident.id] = join(good)
        return out
