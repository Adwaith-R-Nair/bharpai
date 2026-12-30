"""The investigator's tools, and the grant that says which of them it may use.

The model never touches a feed, a page or a file. It names one of these tools and
its arguments, and this code decides whether the action is inside the grant, checks
the arguments, runs it and cuts the answer to a fixed size.

A finding is a tool too, so it is checked at the moment it is made:

    propose_window   goes through the reader's own checks (quote, clock time, date, range)
    note_sentence    the words must be in the incident or on the SLA page, word for word

An action that fails is refused with a code. The model is told once and may correct
itself. Nothing here can widen a grant: it is frozen, and code issues it from the goal.

This module must never import the model client (see tests/test_investigator.py). The
two checks that live in reader.py are handed in by the caller.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, NamedTuple

from . import planner
from .feeds import Incident, iso
from .registry import Vendor

MAX_STEPS = 14           # actions in one goal, refused ones included
PAGE_CHARS = 4000        # of one update, in one answer
SNIPPET = 220            # a quote from an incident may be 240 characters at most
SENTENCE = 600           # of the SLA page, in one answer or one note
SHOWN = 5                # sentences in one search answer
MIN_WORDS = 3            # a shorter quote from the SLA says nothing on its own

ABOUT_SLA = ("defines_service", "may_cover", "may_exclude")
ABOUT_INCIDENT = ("product", "outside_cause", "free_plan_only", "limited_audience")

HELP = {
    "list_updates": 'list_updates(incident): the number, time, status and first words of each update.',
    "read_update": 'read_update(incident, n, part): the full text of update n, or of all updates when n is 0. '
                   'part is 1 unless told there is more.',
    "find_times": 'find_times(incident): every clock time in the vendor\'s sentences, with words you can quote.',
    "search_sla": 'search_sla(words): the sentences of the vendor\'s SLA page that hold these words. '
                  'Give one to four words. It matches words, not meaning.',
    "propose_window": 'propose_window(incident, service, start_utc, end_utc, severity, start_quote, end_quote): '
                      'one window. Times like 2026-12-02T16:00:00Z. Each quote must hold its own clock time.',
    "note_sentence": 'note_sentence(source, quote, about, service): keep a sentence for the person. source is '
                     '"sla" or an incident id. quote is copied word for word. about is, for the SLA: '
                     'defines_service, may_cover or may_exclude; for an incident: product (then give service), '
                     'outside_cause, free_plan_only or limited_audience.',
    "stop": 'stop(why): you are done, or nothing more can be found.',
}
GRANTED = {
    planner.READ_WRITEUP: ("list_updates", "read_update", "find_times", "propose_window", "stop"),
    planner.PLACE_INCIDENT: ("list_updates", "read_update", "search_sla", "note_sentence", "stop"),
    planner.CHECK_SCOPE: ("search_sla", "note_sentence", "stop"),
    planner.CHECK_CAUSE: ("list_updates", "read_update", "search_sla", "note_sentence", "stop"),
}
OUTSIDE = ("TOOL_NOT_GRANTED", "INCIDENT_NOT_GRANTED")
READS = ("list_updates", "read_update", "find_times", "search_sla")


class Refused(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


class Checks(NamedTuple):
    """The quote checks in reader.py, handed in so that this module does not import it."""
    window: Callable[[Vendor, Incident, dict[str, Any]], Any]    # reader.check
    parts: Callable[[Incident], list[str]]                       # reader.vendor_parts
    where: Callable[[str, list[str]], list[int]]                 # reader._where


@dataclass(frozen=True)
class Grant:
    case: str
    goal: str
    tools: tuple[str, ...]
    incidents: tuple[str, ...]
    max_steps: int = MAX_STEPS

    def to_body(self) -> dict[str, object]:
        return {"goal": self.goal, "tools": list(self.tools), "incidents": list(self.incidents),
                "max_steps": self.max_steps}


def issue(goal: planner.Goal) -> Grant:
    """The grant follows from the goal. The model has no say in it."""
    return Grant(goal.case, goal.kind, GRANTED[goal.kind], goal.incidents)


@dataclass(frozen=True)
class Step:
    tool: str
    args: dict[str, Any]
    ok: bool
    code: str          # "OK" or the refusal code
    result: str        # what the model is shown
    short: str         # one line for a person
    why: str = ""      # the model's own words, shown as such

    def view(self) -> dict[str, Any]:
        return {"tool": self.tool, "args": self.args, "ok": self.ok, "code": self.code,
                "result": self.short, "why": self.why}


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


def around(text: str, start: int, end: int, limit: int) -> str:
    """At most `limit` characters of the text around a place in it, cut between words."""
    if len(text) <= limit:
        return text
    spare = max(0, limit - (end - start)) // 2
    low, high = max(0, start - spare), min(len(text), end + spare)
    while low > 0 and low < start and not text[low - 1].isspace():
        low += 1
    while high < len(text) and high > end and not text[high].isspace():
        high -= 1
    return text[low:high].strip()


def _is_menu(text: str) -> bool:
    """Page menus and footers come through as long runs of capitalised names. They are not
    sentences, so they are neither found nor quoted."""
    words = re.findall(r"[^\W\d_]+", text)
    return len(words) > 12 and sum(1 for word in words if word[0].islower()) < len(words) * 0.5


def _word_pattern(word: str) -> re.Pattern[str]:
    """Any word that starts like this one. "third-party" also finds "third party"."""
    stem = re.escape(word[:-1] if word.endswith("s") else word).replace(r"\-", r"[\s-]")
    return re.compile(rf"(?<!\w){stem}", re.IGNORECASE)


class Sentences:
    """A text cut into sentences that can be searched: the SLA page, or one update."""

    def __init__(self, text: str) -> None:
        self.text = squash(text)
        self.spans: list[tuple[int, int]] = []
        start = 0
        for match in re.finditer(r"[.!?]\s+(?=[\w\"“<])", self.text):
            self.spans.append((start, match.start() + 1))
            start = match.end()
        if start < len(self.text):
            self.spans.append((start, len(self.text)))
        self.spans = [(a, b) for a, b in self.spans if not _is_menu(self.text[a:b])]

    def search(self, words: list[str]) -> tuple[int, list[str]]:
        """How many sentences hold any of the words, and the best few. A rare word counts for more
        than a common one, and a sentence that defines a word comes first."""
        patterns = [_word_pattern(word) for word in words]
        found = [[bool(p.search(self.text, a, b)) for a, b in self.spans] for p in patterns]
        scores: list[tuple[float, int]] = []
        for index, (a, b) in enumerate(self.spans):
            score = sum(1 / sum(row) for row in found if row[index])
            if not score:
                continue
            for word in words:
                if re.search(rf'["“]\s*{re.escape(word)}s?\s*["”]\s+(?:means|refers|is|are)\b', self.text[a:b], re.I):
                    score += 1
            scores.append((-score, index))
        best = []
        for _score, index in sorted(scores)[:SHOWN]:
            a, b = self.spans[index]
            hit = next(m for m in (p.search(self.text, a, b) for p in patterns) if m)
            best.append(around(self.text[a:b], hit.start() - a, hit.end() - a, SENTENCE))
        return len(scores), best

    def sentence_of(self, quote: str) -> str:
        """The whole sentence around a quote, so the person gets it in context. Empty when the
        quote is on the page but only in a menu."""
        for match in re.finditer(re.escape(quote), self.text):
            inside = [(a, b) for a, b in self.spans if a < match.end() and b > match.start()]
            if inside:
                break
        else:
            return ""
        at, a, b = match.start(), min(match.start(), inside[0][0]), max(match.end(), inside[-1][1])
        return around(self.text[a:b], at - a, at - a + len(quote), max(SENTENCE, len(quote)))


@dataclass
class Toolbox:
    """Runs one goal's actions inside its grant and keeps what passed the checks."""
    vendor: Vendor
    incidents: Mapping[str, Incident]
    sla: Sentences
    grant: Grant
    checks: Checks
    products: tuple[str, ...] = ()                             # the closed list a product note may name
    windows: list[dict[str, Any]] = field(default_factory=list)
    notes: list[dict[str, Any]] = field(default_factory=list)
    done: set[str] = field(default_factory=set)

    def run(self, action: Any) -> Step:
        """One action from the model. Never raises on what the model wrote."""
        if not isinstance(action, dict):
            return Step("?", {}, False, "BAD_SHAPE", "the action is not an object", "not an object")
        tool = clip(str(action.get("tool", "")), 40)
        why = clip(squash(str(action.get("why") or "")), 160)
        args = {key: clip(squash(str(value)), 240) for key, value in sorted(action.items())
                if key not in ("tool", "why") and value not in (None, "")}
        try:
            if tool not in self.grant.tools:
                raise Refused("TOOL_NOT_GRANTED", f"{tool} is not granted. Granted: {', '.join(self.grant.tools)}")
            wanted, args = self._arguments(tool, action)
            key = repr((tool, sorted(wanted.items()))).lower()
            if tool == "search_sla":        # "Service" and "services" give the same answer
                key = repr(sorted(word.rstrip("s") for word in re.findall(r"\w+", wanted["words"].lower())))
            if key in self.done:
                raise Refused("REPEATED_ACTION", "you already did this. The answer is above")
            result, short = getattr(self, "_" + tool)(**wanted)
            if tool != "stop":
                self.done.add(key)
            return Step(tool, args, True, "OK", result, short, why)
        except Refused as refused:
            return Step(tool, args, False, refused.code, refused.detail, clip(refused.detail, 160), why)

    # ------------------------------------------------------------ arguments

    ARGUMENTS = {
        "list_updates": ("incident",), "read_update": ("incident", "n", "part"), "find_times": ("incident",),
        "search_sla": ("words",), "note_sentence": ("source", "quote", "about", "service"), "stop": (),
        "propose_window": ("incident", "service", "start_utc", "end_utc", "severity", "start_quote", "end_quote"),
    }
    OPTIONAL = {"part": 1, "service": "", "severity": "degraded"}

    def _arguments(self, tool: str, action: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        """Only the arguments this tool has, each with the right type. Extra ones are dropped."""
        wanted: dict[str, Any] = {}
        for name in self.ARGUMENTS[tool]:
            value = action.get(name)
            if value in (None, ""):
                if name not in self.OPTIONAL:
                    raise Refused("BAD_ARGS", f"{tool} needs {name}")
                value = self.OPTIONAL[name]
            if name in ("n", "part"):
                if isinstance(value, bool) or not isinstance(value, int):
                    raise Refused("BAD_ARGS", f"{name} must be a whole number")
            elif not isinstance(value, str) or len(value) > 1200:
                raise Refused("BAD_ARGS", f"{name} must be text of at most 1200 characters")
            else:
                value = squash(value)
            wanted[name] = value
        if "incident" in wanted:
            self._granted(wanted["incident"])
        shown = {name: clip(value, 240) if isinstance(value, str) else value
                 for name, value in wanted.items() if value != self.OPTIONAL.get(name)}
        return wanted, shown

    def _granted(self, incident_id: str) -> Incident:
        if incident_id not in self.grant.incidents or incident_id not in self.incidents:
            raise Refused("INCIDENT_NOT_GRANTED",
                          f"incident {clip(incident_id, 40)} is outside this goal. "
                          f"Granted: {', '.join(self.grant.incidents) or 'none'}")
        return self.incidents[incident_id]

    # ------------------------------------------------------------ reading tools

    def _list_updates(self, incident: str) -> tuple[str, str]:
        updates = self._granted(incident).updates[:40]
        lines = [f"U{n} {iso(u.at)} {u.status}, {len(u.body)} characters: {clip(squash(u.body), 90)}"
                 for n, u in enumerate(updates, start=1)]
        return "\n".join(lines) or "no updates", f"{len(updates)} updates"

    def _read_update(self, incident: str, n: int, part: int) -> tuple[str, str]:
        updates = self._granted(incident).updates
        if not 0 <= n <= len(updates):
            raise Refused("BAD_ARGS", f"there is no update {n}. There are {len(updates)}")
        chosen = range(1, len(updates) + 1) if n == 0 else [n]
        body = "\n".join(f"U{i} {iso(updates[i - 1].at)} {updates[i - 1].status}: {squash(updates[i - 1].body)}"
                         for i in chosen)
        pages = max(1, -(-len(body) // PAGE_CHARS))
        if not 1 <= part <= pages:
            raise Refused("BAD_ARGS", f"there are {pages} part(s) to read")
        text = body[(part - 1) * PAGE_CHARS:part * PAGE_CHARS]
        more = f"\n(part {part} of {pages})" if pages > 1 else ""
        return text + more, f"{len(text)} characters read"

    def _find_times(self, incident: str) -> tuple[str, str]:
        found = self._granted(incident)
        lines: list[str] = []
        times = 0
        for number, part in enumerate(self.checks.parts(found)):
            label = "title" if number == 0 else f"U{number}, posted {iso(found.updates[number - 1].at)}"
            group: list[re.Match[str]] = []
            matches = list(planner._CLOCK.finditer(part))
            times += len(matches)
            for match in matches + [None]:
                if group and (match is None or match.end() - group[0].start() > SNIPPET - 60):
                    words = around(part, group[0].start(), group[-1].end(), SNIPPET)
                    lines.append(f"{', '.join(m.group(1) for m in group)} ({label}): {words}")
                    group = []
                if match is not None:
                    group.append(match)
        if not lines:
            return "the vendor's sentences hold no clock time", "no clock time"
        return "\n".join(lines[:30]), f"{times} clock times"

    def _search_sla(self, words: str) -> tuple[str, str]:
        asked = list(dict.fromkeys(re.findall(r"\w[\w&/-]*", words)))[:6]
        if not self.sla.text:
            raise Refused("NO_SLA_TEXT", "the SLA page was not read in this run")
        if not asked:
            raise Refused("BAD_ARGS", "give one to four words")
        total, best = self.sla.search(asked)
        if not total:
            return f"no sentence holds {' or '.join(asked)}. Try the words a contract would use", "no sentence"
        head = f"{total} sentences match" + (f", the best {len(best)} are shown" if total > len(best) else "")
        return head + "\n" + "\n".join(f"- {sentence}" for sentence in best), head

    # ------------------------------------------------------------ findings

    def _propose_window(self, incident: str, **window: str) -> tuple[str, str]:
        found = self._granted(incident)
        for name in ("start_quote", "end_quote"):
            window[name] = self._with_context(found, window[name])
        reading = self.checks.window(self.vendor, found, {
            "windows": [window], "cause": "unstated", "cause_quote": "", "audience": "all", "audience_quote": ""})
        if not reading.accepted:
            veto = reading.vetoes[0]
            raise Refused(veto["code"], veto["detail"])
        kept = {"incident": incident, **reading.accepted[0]}
        same = [w for w in self.windows if all(w[k] == kept[k] for k in ("incident", "service", "start", "end"))]
        if not same:
            self.windows.append(kept)
        text = f"accepted {kept['start']} to {kept['end']} for {kept['service']}"
        return text, text

    def _with_context(self, incident: Incident, quote: str) -> str:
        """A bare "11:34" is in the text but tells a person nothing, and it hides the day the vendor
        wrote beside it from the date check. So a very short quote is replaced by its sentence."""
        parts = self.checks.parts(incident)
        places = self.checks.where(quote, parts)
        if not places or len(quote.split()) >= MIN_WORDS:
            return quote
        whole = Sentences(parts[places[0]]).sentence_of(quote)
        at = whole.find(quote)
        return around(whole, at, at + len(quote), SNIPPET) if at >= 0 else quote

    def _note_sentence(self, source: str, quote: str, about: str, service: str) -> tuple[str, str]:
        if source.lower() == "sla":
            note = self._sla_note(quote, about)
        else:
            note = self._incident_note(source, quote, about, service)
        if any(old["source"] == note["source"] and old["sentence"] == note["sentence"]
               and old["about"] == note["about"] for old in self.notes):
            raise Refused("REPEATED_ACTION", "this sentence is already kept")
        self.notes.append(note)
        return "kept", f"kept: {clip(note['sentence'], 120)}"

    def _sla_note(self, quote: str, about: str) -> dict[str, Any]:
        if about not in ABOUT_SLA:
            raise Refused("BAD_ARGS", f"for the SLA, about is one of {', '.join(ABOUT_SLA)}. "
                                      "For words from an incident, source is the incident's id")
        if len(quote.split()) < MIN_WORDS:
            raise Refused("QUOTE_TOO_SHORT", f"quote at least {MIN_WORDS} words of the sentence")
        if len(quote) > SENTENCE or not self.checks.where(quote, [self.sla.text]):
            raise Refused("QUOTE_NOT_IN_SOURCE", "these words are not on the SLA page, word for word. "
                                                 "Copy a shorter run of words from a search answer")
        sentence = self.sla.sentence_of(quote)
        if not sentence:
            raise Refused("NOT_A_SENTENCE", "these words are only in the page's menus, not in the SLA")
        return {"source": "sla", "about": about, "quote": quote, "sentence": sentence}

    def add_definition(self) -> None:
        """Whatever the agent kept about the scope, a person also needs the sentence that says what
        the covered service is. Code finds that one by itself."""
        _total, best = self.sla.search(["service"])
        if best and not any(best[0] in note["sentence"] or note["sentence"] in best[0] for note in self.notes):
            self.notes.append({"source": "sla", "about": "defines_service", "quote": best[0], "sentence": best[0],
                               "found_by": "code"})

    def _incident_note(self, source: str, quote: str, about: str, service: str) -> dict[str, Any]:
        incident = self._granted(source)
        if about not in ABOUT_INCIDENT:
            raise Refused("BAD_ARGS", f"for an incident, about is one of {', '.join(ABOUT_INCIDENT)}")
        if len(quote) > 240 or not self.checks.where(quote, self.checks.parts(incident)):
            raise Refused("QUOTE_NOT_IN_SOURCE", "these words are not in the incident's own text, word for word, "
                                                 "inside one update, in at most 240 characters")
        text = self.checks.parts(incident)[self.checks.where(quote, self.checks.parts(incident))[0]]
        note = {"source": source, "about": about, "quote": quote,
                "sentence": Sentences(text).sentence_of(quote) or quote}
        if about == "product":
            if service not in self.products:
                raise Refused("SERVICE_NOT_LISTED", f"service must be one of: {', '.join(self.products)}")
            if not planner.names_product(self.vendor, service, quote):
                raise Refused("SERVICE_NOT_IN_QUOTE", f"the quote does not name {service}. Quote words that do, or "
                                                      "leave the product out")
            scope = self.vendor.scope_of(service)
            note |= {"service": service, "scope": scope.name if scope else None,
                     "covered": scope.covered if scope else None}
        return note

    def _stop(self) -> tuple[str, str]:
        return "stopped", "stopped"
