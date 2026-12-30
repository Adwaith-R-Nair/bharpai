"""What code checks in a proposed registry entry. No model here.

The scout (scout.py) asks the model to fill in one vendor's SLA terms, each with a
quote. This module takes that answer apart field by field. A field is kept only if
the quote is on the page word for word, the strict registry loader takes the value,
and the words of the quote carry the meaning the value claims.

Every refusal has a closed code and a sentence. The sentence goes back to the model
as an observation, and to the person who reads the draft.

This module must never import the model client (see tests/test_scout.py).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from . import clauses, registry
from .sla import SlaError, pct

FIELDS = ("commitment", "period", "plan", "credit_model", "tiers", "deadline",
          "customer_logs_required", "exclusions")
NOT_STATED = "NOT STATED ON THE PAGE"
MAX_QUOTE = 300
MAX_TIERS = 12
MAX_EXCLUSIONS = 4

ACCEPTED, REJECTED, UNEXPRESSIBLE, UNQUOTED = "accepted", "rejected", "cannot_express", "not_on_page"

_NUMBER = r"(?<![\d.])(\d+(?:\.\d+)?)\s*%"
_DAYS = r"(?:calendar\s+)?days?\b"
_EVIDENCE = re.compile(r"\b(logs?|monitoring|evidence|trace\s?routes?|traces?|documentation|screenshots?|"
                       r"substantiat\w+|error messages?|request ids?|reports?|reasonable details?)\b", re.I)
_ASKS_EVIDENCE = re.compile(r"\b(log files?|logs|evidence|trace\s?routes?|screenshots?|substantiat\w+)\b", re.I)
_ASKS = re.compile(r"\b(requests?|requesting|claims?|submit\w*|notif\w+|contact\w*|written notice|report\w*|apply for|"
                   r"receiv\w+ .{0,40}?from|writ(?:e|ing) to|open\w* a|redeem\w*|fil(?:e|ed|ing))\b", re.I)
_PAYS = re.compile(r"\b(issu(?:e|es|ed|ing)|pay|pays|paid|payable|appl(?:y|ied|ies)(?! for)|process(?:ed|es)?|refund(?:ed|s)?|"
                   r"respond\w*|credited|resolv\w+)\b", re.I)
_FEE = re.compile(r"\b(?:monthly|quarterly)\s+(?:\w+\s+){0,2}?(?:fees?|bills?|charges?|invoices?|payments?|spend|rate|price|credits?)\b", re.I)
_CUES = {
    "days_after_period_end": re.compile(
        r"\b(?:end|close|last day|conclusion|expiration)\s+of\b[^.;]{0,60}\b(?:month|quarter|period|cycle)|"
        r"\b(?:month|quarter|period|cycle)[ -]end\b|"
        r"\b(?:following|after)\s+(?:the\s+|that\s+|each\s+|such\s+|any\s+)?(?:applicable\s+|relevant\s+|calendar\s+|"
        r"billing\s+|subscription\s+)*(?:month|quarter)\b", re.I),
    "days_after_eligibility": re.compile(r"\b(?:eligible|eligibility|entitled)\b", re.I),
    # The month after, so the sentence has to say that it is another one.
    "billing_month_after_incident": re.compile(r"\b(?:following|after|next|subsequent)\b[^.;]{0,40}\bbilling month\b|"
                                               r"\bbilling month\b[^.;]{0,40}\b(?:following|after|next|subsequent)\b", re.I),
}


@dataclass
class Check:
    """What code says about one field of one answer."""
    name: str
    value: Any
    quotes: tuple[str, ...] = ()
    status: str = ACCEPTED
    problems: list[dict[str, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    reason: str = ""                  # why the schema cannot express it
    round: int = 1

    def refuse(self, code: str, detail: str) -> None:
        self.status = REJECTED
        self.problems.append({"code": code, "detail": detail[:500]})


def clean(value: Any, limit: int = 2000) -> str:
    return clauses.normalise(str(value if value is not None else ""))[:limit]


def on_page(quote: str, page: str) -> int:
    """Where the quote stands on the page as whole words, or -1. "9.9%" inside "99.9%" is not on it."""
    if not quote:
        return -1
    head = r"(?<![\w.])" if re.match(r"\w", quote[0]) else ""
    tail = r"(?!\w)" if re.match(r"\w", quote[-1]) else ""
    found = re.search(head + re.escape(quote) + tail, page)
    return found.start() if found else -1


def nearest(quote: str, page: str) -> str:
    """The page's own words where the quote seems to come from, to help the model copy them."""
    words = quote.split(" ")
    for size in range(len(words), 2, -1):
        for start in (0, len(words) - size):
            place = page.find(" ".join(words[start:start + size]))
            if place >= 0:
                return page[max(0, place - 20):place + len(quote) + 40]
    return ""


def _quoted(check: Check, page: str) -> bool:
    """Every quote must be there, short enough to pin, and on the page word for word. A quote that is
    only too long is refused, but the other checks still run, so the model hears every fault at once."""
    readable = True
    if not check.quotes or not all(check.quotes):
        check.refuse("NO_QUOTE", "give the sentence from the page that says this")
        return False
    for quote in check.quotes:
        if len(quote) > MAX_QUOTE:
            check.refuse("QUOTE_TOO_LONG", f"{len(quote)} characters; copy at most {MAX_QUOTE}. Copy only the piece "
                                           "of it that says this, and leave out the rest")
        if on_page(quote, page) < 0:
            near = nearest(quote, page)
            hint = f' The page writes: "{near}"' if near else ""
            check.refuse("QUOTE_NOT_ON_PAGE", f'not on the page word for word: "{quote[:120]}".{hint}')
            readable = False
    return readable


# ---------------------------------------------------------------- the strict loader, one field at a time

def _stub() -> dict[str, Any]:
    """An entry that loads, so that one field can be put in and judged alone."""
    return {"id": "probe", "name": "Probe", "status_host": "status.example", "sla_url": "https://example/sla",
            "plan": "Any", "period": "month", "commitment": "99.9", "credit_model": "formula",
            "deadline_rule": "days_after_period_end", "deadline_days": 30, "customer_logs_required": True,
            "tier": [], "quote": [{"key": "commitment", "text": "99.9%"}, {"key": "deadline", "text": "30 days"}]}


def _loads(check: Check, change: dict[str, Any], quotes: list[dict[str, Any]]) -> None:
    """Put the field through the same loader the live agent uses."""
    entry = {**_stub(), **change}
    keys = {q["key"] for q in quotes}
    entry["quote"] = [q for q in entry["quote"] if q["key"] not in keys] + quotes
    try:
        registry.parse(to_toml(entry), allow_proposed=True)
    except (registry.RegistryError, SlaError) as exc:
        check.refuse("LOADER_REFUSED", str(exc).replace("vendor probe: ", ""))


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    text = json.dumps(str(value).replace("\x7f", ""), ensure_ascii=False)
    return re.sub("[\u2013\u2014]", lambda m: f"\\u{ord(m.group()):04x}", text)   # our files hold no long dashes


def _comment(text: str) -> str:
    text = re.sub(r"[\x00-\x1f\x7f\u0085\u2028\u2029]+", " ", text)
    return "# " + re.sub("[\u2013\u2014]", "-", text)


def to_toml(entry: dict[str, Any], comments: list[str] | None = None) -> str:
    """One vendor as a registry file. Text from the page can only land inside a quoted string or a comment."""
    lines = [_comment(text) for text in comments or []] + ["schema = 1", "", "[[vendor]]"]
    lines += [f"{key} = {_toml_value(value)}" for key, value in entry.items() if key not in ("tier", "quote")]
    for table in ("tier", "quote"):
        for row in entry.get(table, []):
            lines += ["", f"  [[vendor.{table}]]"]
            lines += [f"  {key} = {_toml_value(value)}" for key, value in row.items() if value is not None]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- one check per field

def _part(answer: dict[str, Any], name: str) -> dict[str, Any]:
    part = answer.get(name)
    return part if isinstance(part, dict) else {}


def _percent(text: Any) -> str:
    return clean(text, 20).rstrip("% ")


def check_commitment(answer: dict[str, Any], page: str) -> Check:
    part = _part(answer, "commitment")
    out = Check("commitment", _percent(part.get("percent")), (clean(part.get("quote")),))
    if not _quoted(out, page):
        return out
    written = re.findall(_NUMBER, out.quotes[0])
    if out.value not in written:
        out.refuse("NUMBER_NOT_IN_QUOTE", f"the quote writes {', '.join(written) or 'no percentage'}, not {out.value}%")
        return out
    if not 90 <= Fraction(out.value) <= 100:
        out.refuse("NOT_AN_UPTIME", f"{out.value}% is not a promise of uptime. It may be an error rate or a credit")
        return out
    _loads(out, {"commitment": out.value}, [{"key": "commitment", "text": out.quotes[0]}])
    return out


def check_period(answer: dict[str, Any], page: str) -> Check:
    part = _part(answer, "period")
    out = Check("period", clean(part.get("value"), 20), (clean(part.get("quote")),))
    if not _quoted(out, page):
        return out
    if out.value == "other":
        return _unexpressible(out, "the measuring period is not a month or a quarter")
    if out.value not in ("month", "quarter"):
        out.refuse("BAD_SHAPE", "period must be month, quarter or other")
    elif not re.search(rf"\b{out.value}(?:s|ly)?\b", _FEE.sub(" ", out.quotes[0]), re.I):
        out.refuse("WORDS_DO_NOT_SAY_IT", f"the quote does not say that uptime is measured over a {out.value}. "
                                          "A monthly fee is not a monthly measurement")
    return out


# Words that name no plan by themselves. "Services" says nothing about which customers are covered.
_EMPTY_NAMES = set("a an all any the our your this customer customers service services product products platform "
                   "software website agreement sla level plan plans tier subscription subscriptions paid".split())


def _names_something(value: str, vendor: str) -> bool:
    words = set(re.findall(r"[a-z0-9+.]+", value.lower()))
    return bool(words - _EMPTY_NAMES - set(re.findall(r"[a-z0-9+.]+", vendor.lower())))


def check_plan(answer: dict[str, Any], page: str, vendor: str = "") -> Check:
    part = _part(answer, "plan")
    value, quote = clean(part.get("name"), 80), clean(part.get("quote"))
    if not value and not quote:
        return Check("plan", NOT_STATED, (), UNQUOTED, notes=["the model found no plan named; a person must fill this in"])
    out = Check("plan", value, (quote,))
    if _quoted(out, page) and (not value or on_page(value.lower(), quote.lower()) < 0):
        out.refuse("WORDS_DO_NOT_SAY_IT", f'the quote does not name "{value}"')
    if out.status != REJECTED and not _names_something(value, vendor):
        out.refuse("NOT_A_PLAN_NAME", f'"{value}" is not the name of a plan, edition or single service. Look for one '
                                      "in the title and the first lines, or leave name and quote empty")
    return out


def check_credit_model(answer: dict[str, Any], page: str) -> Check:
    part = _part(answer, "credit_model")
    out = Check("credit_model", clean(part.get("value"), 20), (clean(part.get("quote")),))
    if not _quoted(out, page):
        return out
    if out.value == "other":
        return _unexpressible(out, clean(part.get("why_other"), 200) or "the credit is not a table or a formula")
    if out.value == "formula" and not re.search(r"=.*ratio|ratio.*=", out.quotes[0], re.I):
        out.refuse("WORDS_DO_NOT_SAY_IT", "formula means a written formula with an affected-customer ratio in it. "
                                          "If the credit is a percentage read from a table, use tiers. For anything else use other")
    elif out.value not in registry.CREDIT_MODELS:
        out.refuse("BAD_SHAPE", "credit_model must be tiers, formula or other")
    return out


_BEFORE = (   # words just before a number, the edge they set, and whether the number itself is included
    (r"(?:less than or equal to|equal to or less than|at most|\u2264|<=)\s*$", "hi", True),
    (r"(?:greater than or equal to|equal to or greater than|equal to or above|at least|\u2265|>=)\s*$", "lo", True),
    (r"(?:less than|lower than|below|under|<)\s*$", "hi", False),
    (r"(?:greater than|higher than|more than|above|over|>)\s*$", "lo", False),
)


def edge_words(quote: str, number: str) -> tuple[str, bool] | None:
    """What the words before a number in a table row say about that edge."""
    for match in re.finditer(_NUMBER, quote):
        if pct(match.group(1)) != pct(number):
            continue
        for pattern, edge, inclusive in _BEFORE:
            if re.search(pattern, quote[:match.start()], re.I):
                return edge, inclusive
    return None


def _tier(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("credit_pct"), (int, float)):
        return None
    credit = raw["credit_pct"]
    if isinstance(credit, bool) or credit != int(credit):
        return None
    return {"lo": _percent(raw.get("lo")) or None, "hi": _percent(raw.get("hi")) or None,
            "lo_inclusive": raw.get("lo_inclusive") is True, "hi_inclusive": raw.get("hi_inclusive") is True,
            "credit_pct": int(credit), "quote": clean(raw.get("quote"))}


def check_tiers(answer: dict[str, Any], page: str, commitment: str | None) -> Check:
    rows = answer.get("tiers")
    tiers = [_tier(raw) for raw in rows[:MAX_TIERS]] if isinstance(rows, list) else []
    out = Check("tiers", tiers, tuple(t["quote"] for t in tiers if t))
    if not tiers:
        out.refuse("NO_TIERS", "the credit model is tiers, so list every row of the table")
        return out
    if None in tiers:
        out.value = []
        out.refuse("BAD_SHAPE", "every row needs a whole number as its credit")
        return out
    if not _quoted(out, page):
        return out
    entry_tiers = [{**t, "quote": f"tier_{n}"} for n, t in enumerate(tiers, start=1)]
    _loads(out, {"credit_model": "tiers", "tier": entry_tiers},
           [{"key": f"tier_{n}", "text": t["quote"]} for n, t in enumerate(tiers, start=1)])
    if out.status == REJECTED:
        return out
    for tier in tiers:
        for edge in ("lo", "hi"):
            said = edge_words(tier["quote"], tier[edge]) if tier[edge] else None
            if said and said != (edge, tier[f"{edge}_inclusive"]):
                out.refuse("EDGE_WORDS_DISAGREE", f'in "{tier["quote"]}" the words before {tier[edge]}% make it the '
                           f'{said[0]} edge, {"included" if said[1] else "not included"}')
    _ordered(out, tiers, commitment)
    _whole_table(out, tiers, page)
    return out


def _ordered(out: Check, tiers: list[dict[str, Any]], commitment: str | None) -> None:
    """Rows from high uptime to low: no overlap, and the credit goes up as uptime goes down."""
    if any(t["hi"] is None for t in tiers):
        out.refuse("TIER_NO_TOP", "every row needs the higher uptime it stops at in hi")
        return
    for tier in tiers:
        if tier["lo"] and pct(tier["lo"]) > pct(tier["hi"]):
            out.refuse("TIER_BACKWARDS", f'{tier["lo"]} is above {tier["hi"]}; lo is the lower uptime')
    rows = sorted(tiers, key=lambda t: pct(t["hi"]), reverse=True)
    if commitment:
        top = rows[0]
        if pct(top["hi"]) < pct(commitment):
            out.notes.append(f'the table pays nothing between {top["hi"]}% and the promised {commitment}%. '
                             "Check that both are about the same service")
        if pct(top["hi"]) > pct(commitment) or (pct(top["hi"]) == pct(commitment) and top["hi_inclusive"]):
            out.refuse("TIER_ABOVE_COMMITMENT", f'a row pays a credit at {top["hi"]}% but the commitment is {commitment}%')
    for above, below in zip(rows, rows[1:]):
        lo, hi = pct(above["lo"]) if above["lo"] else Fraction(0), pct(below["hi"])
        if hi > lo or (hi == lo and above["lo_inclusive"] and below["hi_inclusive"]):
            out.refuse("TIERS_OVERLAP", f'"{above["quote"]}" and "{below["quote"]}" cover the same uptime')
        elif hi < lo or not (above["lo_inclusive"] or below["hi_inclusive"]):
            out.notes.append(f'the table has a gap between {below["hi"]}% and {above["lo"]}%')
        if below["credit_pct"] <= above["credit_pct"]:
            out.refuse("CREDIT_NOT_RISING", f'"{below["quote"]}" pays no more than "{above["quote"]}"')


def _whole_table(out: Check, tiers: list[dict[str, Any]], page: str) -> None:
    """The rows must sit together on the page. A percentage left between two of them is a skipped row."""
    spans = sorted((on_page(t["quote"], page), on_page(t["quote"], page) + len(t["quote"])) for t in tiers)
    for (_a, end), (start, _b) in zip(spans, spans[1:]):
        if start > end and re.search(_NUMBER, page[end:start]):
            out.refuse("ROW_SKIPPED", f'between two of your rows the page writes: "{page[end:start][:160]}"')
    before, after = page[max(0, spans[0][0] - 45):spans[0][0]], page[spans[-1][1]:spans[-1][1] + 45]
    for text in (before, after):
        if len(re.findall(_NUMBER, text)) >= 2:
            out.notes.append(f'more percentages stand next to these rows: "{text.strip()}"')


def check_deadline(answer: dict[str, Any], page: str) -> Check:
    part = _part(answer, "deadline")
    rule, days = clean(part.get("rule"), 40), part.get("days")
    days = int(days) if isinstance(days, (int, float)) and not isinstance(days, bool) and days == int(days) else -1
    if rule == "none_stated":
        return Check("deadline", {"rule": rule, "days": 0}, (), UNEXPRESSIBLE,
                     reason="the model found no claim deadline on the page",
                     notes=["code cannot check that a sentence is absent"])
    if rule == "billing_month_after_incident":
        days = 0
    out = Check("deadline", {"rule": rule, "days": days}, (clean(part.get("quote")),))
    if not _quoted(out, page):
        return out
    if rule == "other":
        out.value = {"rule": rule, "days": 0}
        return _unexpressible(out, clean(part.get("why_other"), 200) or "the deadline rule is not one the agent knows")
    if rule not in _CUES:
        out.refuse("BAD_SHAPE", "unknown deadline rule")
        return out
    if rule != "billing_month_after_incident" and not re.search(rf"(?<![\d.]){days}\)?\s+{_DAYS}", out.quotes[0]):
        out.refuse("NUMBER_NOT_IN_QUOTE", f"the quote does not give {days} calendar days. If the page gives no number "
                                          "of calendar days, the rule is other: that is right for months, billing "
                                          "cycles, business days and hours")
        return out
    if rule != "billing_month_after_incident" and not _asks_by(out, page, rule, days):
        return out
    if rule == "billing_month_after_incident" and not _CUES[rule].search(out.quotes[0]):
        out.refuse("WORDS_DO_NOT_SAY_IT", f"the quote does not say the clock starts as {rule} means. If it starts "
                                          "at the incident or the outage, the rule is other")
        return out
    _loads(out, {"deadline_rule": rule, "deadline_days": days}, [{"key": "deadline", "text": out.quotes[0]}])
    return out


def _asks_by(out: Check, page: str, rule: str, days: int) -> bool:
    """The number, what starts the clock and who has to act must belong together. "To be eligible,
    ask within 30 days of the outage" holds the word eligible, and the clock starts at the outage."""
    quote = out.quotes[0]
    start = max(0, on_page(quote, page))
    wrong = ""
    for number in re.finditer(rf"(?<![\d.]){days}\)?\s+{_DAYS}", quote):
        after = re.split(r"[.;]|,\s+(?:and|but|or)\b", quote[number.end():])[0]
        if not _CUES[rule].search(after):
            wrong = wrong or (f"after the {days} days the quote does not say the clock starts as {rule} means. If it "
                              "starts at the incident or the outage, the rule is other")
            continue
        # The words before the number, from the page itself, back to the start of the sentence.
        before = re.split(r"[.;:]\s", page[max(0, start - 300):start + number.start()])[-1]
        acts = [(m.start(), "asks") for m in _ASKS.finditer(before)] + [(m.start(), "pays") for m in _PAYS.finditer(before)]
        if acts and max(acts)[1] == "pays":
            wrong = f"these {days} days are the vendor's own time to act, not the customer's time to ask"
            continue
        if not acts and not _ASKS.search(after):
            wrong = f"the page does not say that the customer has to ask within these {days} days"
            continue
        return True
    out.refuse("WORDS_DO_NOT_SAY_IT", wrong)
    return False


def check_logs(answer: dict[str, Any], page: str) -> Check:
    part = _part(answer, "customer_logs_required")
    value, quote = part.get("value"), clean(part.get("quote"))
    if not isinstance(value, bool):
        out = Check("customer_logs_required", None, (quote,))
        out.refuse("BAD_SHAPE", "value must be true or false")
        return out
    if value:
        out = Check("customer_logs_required", True, (quote,))
        if _quoted(out, page) and not _EVIDENCE.search(quote):
            out.refuse("WORDS_DO_NOT_SAY_IT", "the quote does not ask for logs, monitoring data or other evidence")
        return out
    out = Check("customer_logs_required", False, (), UNQUOTED, notes=["code cannot check that a sentence is absent"])
    for match in _ASKS_EVIDENCE.finditer(page):
        # Near a word about the claim. A menu that lists a product called Logs is not a demand.
        around = page[max(0, match.start() - 150):match.end() + 150]
        if re.search(r"\b(claims?|credits?|requests?)\b", around, re.I) and re.search(r"\b(must|include|provide|submit)", around, re.I):
            out.refuse("PAGE_MENTIONS_EVIDENCE", f'you say no evidence is asked for, but the page writes: "{around}"')
            break
    return out


def check_exclusions(answer: dict[str, Any], page: str) -> Check:
    rows = answer.get("exclusions")
    quotes = tuple(clean(row) for row in rows[:MAX_EXCLUSIONS]) if isinstance(rows, list) else ()
    if not quotes:
        return Check("exclusions", [], (), UNQUOTED, notes=["the model found no exclusions"])
    out = Check("exclusions", list(quotes), quotes)
    _quoted(out, page)
    return out


def _unexpressible(out: Check, reason: str) -> Check:
    if out.status != REJECTED:       # a bad quote is still a refusal, whatever the answer says
        out.status, out.reason = UNEXPRESSIBLE, reason
    return out


def check_answer(answer: dict[str, Any], page: str, only: tuple[str, ...] = FIELDS,
                 commitment: str | None = None, vendor: str = "") -> dict[str, Check]:
    """Check the named fields. `commitment` is one already accepted in an earlier round."""
    done: dict[str, Check] = {}
    if "commitment" in only:
        done["commitment"] = check_commitment(answer, page)
        commitment = done["commitment"].value if done["commitment"].status == ACCEPTED else None
    simple = {"period": check_period, "plan": lambda a, p: check_plan(a, p, vendor), "credit_model": check_credit_model,
              "deadline": check_deadline, "customer_logs_required": check_logs, "exclusions": check_exclusions}
    for name, look in simple.items():
        if name in only:
            done[name] = look(answer, page)
    if "plan" in only and commitment and done["plan"].quotes:
        others = [n for n in re.findall(_NUMBER, done["plan"].quotes[0]) if 90 <= Fraction(n) <= 100 and pct(n) != pct(commitment)]
        if others:
            done["plan"].refuse("PLAN_OF_OTHER_TERMS", f"this sentence is about {others[0]}%, and the commitment you gave is "
                                                       f"{commitment}%. Name the plan that has {commitment}%, or leave it empty")
    if "tiers" in only:
        done["tiers"] = check_tiers(answer, page, commitment)
        if "commitment" in done and any(p["code"] == "TIER_ABOVE_COMMITMENT" for p in done["tiers"].problems):
            # Either of the two can be the wrong one, so both are asked again.
            done["commitment"].refuse("TIER_ABOVE_COMMITMENT", "the table pays a credit above this commitment")
    return done


# ---------------------------------------------------------------- the draft

def entry_of(vendor: dict[str, str], checks: dict[str, Check]) -> dict[str, Any]:
    """The registry entry these fields make. Only call it when every field has a usable value."""
    quotes = [{"key": "commitment", "text": checks["commitment"].quotes[0], "must_contain": [checks["commitment"].value]}]
    for name, key in (("period", "period"), ("plan", "plan"), ("deadline", "deadline"),
                      ("customer_logs_required", "evidence")):
        if checks[name].quotes:
            quotes.append({"key": key, "text": checks[name].quotes[0]})
    if checks["credit_model"].value == "formula":
        quotes.append({"key": "formula", "text": checks["credit_model"].quotes[0]})
    for number, text in enumerate(checks["exclusions"].quotes, start=1):
        quotes.append({"key": f"exclusion_{number}", "text": text})
    tiers = checks["tiers"].value if "tiers" in checks else []
    for number, tier in enumerate(tiers, start=1):
        quotes.append({"key": f"tier_{number}", "text": tier["quote"]})
    return {**vendor, "proposed": True, "plan": checks["plan"].value, "period": checks["period"].value,
            "commitment": checks["commitment"].value, "credit_model": checks["credit_model"].value,
            "deadline_rule": checks["deadline"].value["rule"], "deadline_days": checks["deadline"].value["days"],
            "customer_logs_required": checks["customer_logs_required"].value,
            "tier": [{**t, "quote": f"tier_{n}"} for n, t in enumerate(tiers, start=1)], "quote": quotes}


def final_check(entry: dict[str, Any], body: bytes, page_sha256: str) -> tuple[bool, str]:
    """The whole entry through the live agent's own loader and its own clause check."""
    try:
        vendor = registry.parse(to_toml(entry), allow_proposed=True)[0]
    except (registry.RegistryError, SlaError) as exc:
        return False, str(exc)
    result = clauses.check(vendor, body, page_sha256)
    return result.ok, result.detail or result.reason


def other_percentages(checks: dict[str, Check], page: str) -> list[str]:
    """Uptime-like percentages on the page that no accepted field uses. A hint that other terms exist."""
    used = " ".join(quote for check in checks.values() for quote in check.quotes)
    known = {pct(number) for number in re.findall(_NUMBER, used) if Fraction(number) <= 100}
    seen: list[str] = []
    for number in re.findall(_NUMBER, page):
        if 90 <= Fraction(number) < 100 and pct(number) not in known and number not in seen:
            seen.append(number)
    return seen
