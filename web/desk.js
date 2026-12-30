// The case desk: one claim, tested by hand. The drawing on top, what to do on the left,
// how the agent got there on the right, the sources below.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).desk = "2.0";

const isOpen = (c) => c.outcome !== "REFUSED" && c.deadline && ms(c.deadline) > Date.now();

function deadlineEvent(c) {
  const sample = c.sample ? "Sample data, not a real claim: last" : "Last";
  return { uid: `${c.id.replace(/\//g, "-")}@bharpai`, at: ms(c.deadline),
    title: `${sample} day to ask ${c.vendor_name} for a credit (${scopeName(c.scope)}, ${periodName(c)})`,
    note: `${OUTCOME_WORDS[c.outcome]}. ${verdictText(c, Date.now())} This is the earliest date the SLA wording allows. Check it against your contract. The buyer on the page is made up; the vendor data is real.`,
    url: pageLink(c) };
}

const pageLink = (c) => `${location.origin}${location.pathname}${state.buyer ? `?buyer=${state.buyer}` : ""}#${c.id}`;
const saveDeadlines = (cases, name) => saveFile(name, "text/calendar;charset=utf-8", icsFile(cases.map(deadlineEvent), ms(state.data.summary.generated_at)));

function statusLine(c) {
  const now = Date.now();
  const parts = [h("strong", { text: `${OUTCOME_WORDS[c.outcome]}.` })];
  if (isOpen(c)) {
    parts.push(` ${upperFirst(span(now, ms(c.deadline)))} left to ask ${c.vendor_name}. `,
      button("Add to calendar", () => saveDeadlines([c], `bharpai-${c.vendor}-${c.period}.ics`), { class: "link" }));
  } else if (c.outcome !== "REFUSED" && c.deadline) {
    parts.push(` The last day to ask, ${dayFull(ms(c.deadline))}, has passed. The next run will decide again.`);
  }
  return h("p", { class: "desk-status" }, parts);
}

// ---------------------------------------------------------------- typing and pasting a log

function spanFields(c) {
  // The same thing as dragging, for a keyboard.
  const panels = panelsFor(caseSpans(c).all);
  const [a, b] = exampleSpan(c);
  const days = [...new Set(panels.flatMap((p) => [isoOf(p.from).slice(0, 10), isoOf(p.to).slice(0, 10)]))];
  const day = h("select", { id: "span-day" }, days.map((d) => h("option", { value: d, text: weekday(ms(`${d}T00:00:00Z`)), selected: d === isoOf(a).slice(0, 10) })));
  const from = h("input", { id: "span-from", type: "text", inputmode: "numeric", autocomplete: "off", maxlength: "5", size: "5", value: clock(a), required: true, "aria-label": "Down from, 24 hour UTC time such as 20:26" });
  const long = h("input", { id: "span-long", type: "number", min: "1", max: "1440", value: String(Math.round((b - a) / MINUTE)), required: true });
  const add = () => {
    const hm = /^([01]?\d|2[0-3]):?([0-5]\d)$/.exec(from.value.trim());
    const at = hm ? ms(`${day.value}T${hm[1].padStart(2, "0")}:${hm[2]}:00Z`) : NaN;
    const length = Math.round(Number(long.value));
    if (Number.isNaN(at) || !(length > 0 && length <= 1440)) { (Number.isNaN(at) ? from : long).focus(); return; }
    setSpans(c, mergeSpans([...trialOf(c).spans, [at, at + length * MINUTE]]));
  };
  return h("div", { class: "fields" },
    h("label", null, "Down from", from), h("label", null, "on", day), h("label", null, "for", long, "minutes"), button("Add", add));
}

function logBox(c) {
  const input = h("textarea", { rows: "7", spellcheck: "false", "aria-label": "Your checks, one per line",
    placeholder: `2026-12-20T20:21:00Z,${TRIAL_TARGET},fail` });
  input.addEventListener("input", () => setTrial(c, { spans: [], text: input.value.trim() ? input.value : "" }));
  desk.el.log = input;
  return h("details", { class: "paste" }, h("summary", { text: "Or paste a log" }),
    h("p", { class: "small", text: "One check per line: time, target, ok or fail. Time counts only between two failed checks in a row." }), input);
}

function tryPanel(c) {
  desk.el.spans = h("ul", { class: "span-list" });
  return h("section", null, h("h3", { text: "Mark when you were down" }),
    h("p", { text: "Drag across your side of the clock above, or type it here. Times are UTC." }),
    spanFields(c), desk.el.spans, logBox(c));
}

// ---------------------------------------------------------------- left column

const plainTimes = (text) => text.replace(/\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ/g, (at) => stamp(at));

function windowTable(windows) {
  return h("table", { class: "windows" }, h("thead", null, h("tr", null, ["Date", "From", "To"].map((t) => h("th", { scope: "col", text: t })))),
    h("tbody", null, windows.map(([a, b]) => h("tr", null, h("td", { text: weekday(ms(a)) }), h("td", { text: clock(ms(a)) }),
      h("td", { text: dayMonth(ms(a)) === dayMonth(ms(b)) ? clock(ms(b)) : `${clock(ms(b))}, ${dayMonth(ms(b))}` })))));
}

function evidenceHelp(help) {
  // From the engine: how to get your own record of what happened.
  if (!help || typeof help !== "object") return null;
  const steps = Array.isArray(help.steps) ? help.steps : [];
  return h("div", { class: "help" }, h("h4", { text: help.title || "How to get the evidence" }),
    help.command ? [h("pre", { class: "command", tabindex: "0", text: String(help.command) }), copyButton("Copy the command", String(help.command))] : null,
    steps.length ? h("ol", null, steps.map((step) => h("li", { text: String(step) }))) : null,
    help.paste_format ? h("p", { class: "small", text: `One line looks like this: ${help.paste_format}` }) : null);
}

function bringPanel(c) {
  // The windows are listed in full from the case, not from the agent's shortened list.
  const lines = c.evidence_request.filter((line) => !/^\s+\S+Z to \S+Z$|more windows listed in the case data|^The period is still open|^Earliest reading/.test(line)).map((line) => plainTimes(line.trim()));
  const at = lines.findIndex((line) => line.endsWith(":"));
  const windows = at < 0 ? [] : c.reasons[0].code === "LOG_GAP" ? c.unwatched_windows : countsRuns(c) ? flaggedWindows(c) : caseSpans(c).all.map((pair) => pair.map(isoOf));
  const item = (line) => h("p", { text: line });
  const list = windows.length ? [windowTable(windows), copyButton("Copy the windows", windows.map(([a, b]) => `${a} to ${b}`).join("\n"))] : null;
  return h("section", null, h("h3", { text: "What to bring" }), lines.slice(0, at + 1).map(item),
    windows.length > 7 ? h("details", null, h("summary", { text: `Show the ${windows.length} windows` }), list) : list,
    lines.slice(at + 1).map(item), evidenceHelp(c.evidence_help));
}

// Where the last run found a sentence. An archived copy is never called the live page.
function whereRead(c, quote) {
  if (quote.on_archived_copy) return "Read on an archived copy in the last run";
  return quote.on_live_page ? "Read on the live page in the last run" : "Not found on the live page in the last run";
}

const slaLink = (c, label) => safeLink((c.sla_text && c.sla_text.url) || c.sla_url, label);

const QUOTE_FOR = { NOT_COVERED_SERVICE: "scope_exclusion", DEADLINE_PASSED: "deadline", PLAN_NOT_COVERED: "plan",
  BELOW_THRESHOLD: "commitment", CUSTOMER_EVIDENCE_BELOW_THRESHOLD: "commitment" };

function refusalPanel(c) {
  const code = c.reasons[0].code;
  const quote = c.quotes.find((q) => q.key === QUOTE_FOR[code]) || c.quotes.find((q) => q.key.includes("scope"));
  return h("section", null, h("h3", { text: "Why it said no" }),
    h("p", { text: `${reasonText(code, c)} ${REFUSAL_HELP[code] && REFUSAL_HELP[code] !== reasonText(code, c) ? REFUSAL_HELP[code] : ""}` }),
    quote && code !== "CLAUSE_UNVERIFIED" ? h("figure", { class: "rests" }, h("blockquote", { text: `“${quote.text}”` }),
      h("figcaption", null, `${whereRead(c, quote)}. `, slaLink(c, `Open ${c.vendor_name}'s SLA`)))
      : h("p", null, "The agent holds no sentence from this SLA it can stand on. ", safeLink(c.sla_url, `Try ${c.vendor_name}'s SLA page yourself`)));
}

function otherReasons(c) {
  const rest = c.reasons.slice(1);
  return rest.length ? h("ul", { class: "also" }, rest.map((r) => h("li", { text: reasonText(r.code, c) }))) : null;
}

function readyPanel(c) {
  const quote = c.quotes.find((q) => q.key.startsWith("tier")) || c.quotes.find((q) => q.key === "commitment");
  return h("section", null, h("h3", { text: "What it rests on" }), h("p", { text: "A person reads the letter above and sends it. The agent never sends anything." }),
    quote ? h("figure", { class: "rests" }, h("blockquote", { text: `“${quote.text}”` }), h("figcaption", null, `${whereRead(c, quote)}. `, slaLink(c, `Open ${c.vendor_name}'s SLA`))) : null);
}

// ---------------------------------------------------------------- closed by default

function quotesDetails(c) {
  return h("details", null, h("summary", { text: `SLA sentences this rests on (${c.quotes.length})` }),
    c.quotes.length ? h("ul", { class: "quotes" }, c.quotes.map((q) => h("li", null, h("q", { text: q.text }),
      h("span", { class: q.on_live_page || q.on_archived_copy ? "small" : "small fault", text: whereRead(c, q) }))))
      : h("p", { text: "None. No sentence from this SLA has been read and pinned, so every case for this vendor is refused." }),
    h("p", null, slaLink(c, `Open ${c.vendor_name}'s SLA`)));
}

function readingNotes(i) {
  const r = i.reading;
  if (!r) return [];
  const out = r.windows.map((w) => h("p", { class: "quoted" }, h("q", { text: w.start_quote }), w.end_quote !== w.start_quote ? [" and ", h("q", { text: w.end_quote })] : null,
    h("span", { class: "small", text: ` Read by the model as ${clock(ms(w.start))} to ${clock(ms(w.end))} UTC. The quote was checked by code.` })));
  if (r.cause === "third_party") out.push(h("p", { class: "quoted" }, h("q", { text: r.cause_quote }), h("span", { class: "small", text: " The vendor blames an outside provider. Its SLA leaves those out." })));
  if (r.audience !== "all" && r.audience_quote) {
    out.push(h("p", { class: "quoted" }, h("q", { text: r.audience_quote }),
      h("span", { class: "small", text: r.audience === "free_plan_only" ? " The vendor says this hit free plan projects only." : " The vendor says only some customers were affected." })));
  }
  if (r.vetoed) out.push(h("p", { class: "small", text: `Code threw out ${plural(r.vetoed, "window", "windows")} the model proposed here.` }));
  return out;
}

function incidentsDetails(c) {
  // Incidents past their own deadline drop from the totals while another is still live.
  const someLive = c.incidents.some((i) => !i.expired && i.broad.length);
  const about = (i) => `${stamp(i.start)}${i.end ? "" : ", still open"}. ${i.components.slice(0, 4).join(", ")}${i.components.length > 4 ? ` and ${i.components.length - 4} more` : ""}`
    + `${i.has_timeline ? "" : ". No timeline by component, so the whole span counts only as an upper limit"}`
    + `${i.expired ? `. Past its own last day, ${stamp(i.own_deadline)}${someLive ? ", so left out of the totals" : ""}` : ""}.`;
  return h("details", null, h("summary", { text: `Incidents counted (${c.incidents.length})` }),
    h("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": "Incidents counted" }, h("table", { class: "incidents" },
      h("thead", null, h("tr", null, h("th", { scope: "col", text: "Incident" }), ["Major outage", "Any flag", "Write-up only"].map((t) => h("th", { scope: "col", class: "num", text: t })))),
      h("tbody", null, c.incidents.map((i) => h("tr", null,
        h("td", null, safeLink(i.link, i.name), h("span", { class: "small", text: about(i) }), readingNotes(i)),
        [i.strict_min, i.broad_min, i.narrative_min].map((n) => h("td", { class: "num", text: `${group(n)} min` }))))))));
}

function numbersDetails(c) {
  const n = c.numbers;
  const row = (label, value) => [h("dt", { text: label }), h("dd", { text: value })];
  // An SLA that counts runs has no use for minutes of uptime or an allowance in minutes.
  const minutes = !countsRuns(c);
  return h("details", null, h("summary", { text: "Numbers the decision used" }), h("dl", { class: "facts" },
    minutes ? [row("Uptime if every flagged and read minute counts", `${n.uptime_at_upper_pct}%`),
      row("Uptime on what can be defended today", `${n.uptime_at_defensible_pct}%`),
      row("Promise", `${n.commitment_pct}% each ${c.period_kind}, so ${group(n.allowance_min)} minutes allowed`)]
      : row("Promise", `${n.commitment_pct}% of your ${unitWords(c)} each ${c.period_kind}`),
    row("Major outage, any flag, with the write-up", `${group(n.strict_min)}, ${group(n.broad_min)} and ${group(n.upper_min)} minutes`),
    n.customer_min === null ? null : row("Log failing inside flags", `${group(n.customer_min)} minutes${c.sample ? ", from a sample log written by a script" : ""}`),
    row("Published credit", n.credit_pct === null ? "None yet" : `${n.credit_pct}% of the fee for the period`),
    row("Earliest last day to ask", c.deadline ? stamp(c.deadline) : "Not set"),
    row("Plan", `${c.plan.declared || "Not stated"}. The SLA is for ${c.plan.required}`),
    row("Period", c.period_open ? "Still open, totals can grow" : "Closed"),
    row("History held", c.history_complete ? "Every incident in the period" : c.coverage_note ? plainTimes(c.coverage_note) : "Not the whole period"),
    row("Signed outcome and codes", `${c.outcome}: ${c.reasons.map((r) => r.code).join(", ")}`),
    row("Case", c.id)));
}

// ---------------------------------------------------------------- the whole desk

function sampleBand(c) {
  if (c.sample) return h("p", { class: "band", text: "Sample log, written by a script for a made-up buyer. Not a measurement. The vendor data is real." });
  return null;
}

function twinButton(c) {
  // The same case for the buyer who has logs, if this site carries one.
  const sample = state.buyers.find((b) => b.sample);
  if (!sample || state.buyer === sample.id || c.outcome !== "EVIDENCE_REQUEST") return null;
  if (!state.twins.has(c.id)) return null;
  return button("See this case with a sample log", () => switchBuyer(sample.id, c.id, true), { class: "primary" });
}

// What a trial says, kept next to the drawing it was made on.
function tryResult(twin) {
  const { el } = desk;
  el.note = h("p", { class: "small", hidden: true, text: "A trial on this page. It is not signed, and nothing leaves your browser. The agent also checks coverage, plan, last day and the write-ups." });
  return h("div", { class: "try-result" }, el.result, el.note, h("div", { class: "actions" }, twin, el.play, el.back));
}

function tryRow(c, result, left, right) {
  return h("div", { class: "try" }, h("div", null, result, moneyPanel(desk), tryPanel(c), left), h("div", null, desk.el.letter, right));
}

function openDesk(c, options) {
  const same = desk.c && trialKey(desk.c) === trialKey(c);
  if (!same) desk.expanded = false;
  desk.c = c;
  desk.fuse = Boolean(options && options.fuse) && !still();
  const now = Date.now();
  const tries = canTry(c);
  const el = stageParts(desk);
  const twin = twinButton(c);
  $("case-mark").replaceChildren(mark(c.outcome, 40, "big"));
  $("case-title").textContent = `${c.vendor_name}, ${scopeName(c.scope)}`;
  $("case-sub").textContent = `${periodName(c)}, ${c.plan.required} plan, for a made-up buyer`;
  const agent = investigationPanel(c.investigation, c);
  const trail = h("section", null, h("h3", { text: "This case's own receipts" }), h("div", { id: "trail" }));
  const about = c.outcome === "REFUSED" ? refusalPanel(c) : c.outcome === "CLAIM_READY" ? readyPanel(c) : bringPanel(c);
  const columns = (left, right) => h("div", { class: "columns" }, h("div", { class: "left" }, left), h("div", { class: "right" }, right));
  const twinRow = twin ? h("div", { class: "actions" }, twin) : null;
  const parts = !tries ? [twinRow, agent, columns(about, trail)]
    : !agent ? [tryRow(c, tryResult(twin), about, trail)]
      // While it is open if the SLA covers this at all, a log is not the first thing missing.
      : c.covered === null ? [tryResult(twin), agent, tryRow(c, null, about, trail)] : [tryRow(c, tryResult(twin)), agent, columns(about, trail)];
  const body = [
    sampleBand(c), statusLine(c), h("p", { class: "verdict", text: verdictText(c, now) }), otherReasons(c),
    h("div", { class: "draw-wrap" }, el.tag, el.draw), el.all, ...parts,
    h("div", { class: "sources" }, quotesDetails(c), incidentsDetails(c), numbersDetails(c)),
  ];
  $("case-body").replaceChildren(...body.filter(Boolean));
  redraw(desk);
  desk.fuse = false;
  renderTrail(c);
}
