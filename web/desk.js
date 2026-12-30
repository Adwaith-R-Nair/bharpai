// The case desk: one claim, tested by hand. The drawing on top, what to do on the left,
// how the agent got there on the right, the sources below.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).desk = "2.0";

const desk = { c: null, lay: null, trial: { spans: [], text: "" }, account: null, expanded: false, fuse: false, timer: 0 };

const tiersOf = (vendor) => {
  // Only while the vendor's own page still shows the rows: the last run looked for each one.
  const table = state.tiers && state.tiers.vendors[vendor];
  const seen = state.data.summary.vendors.find((v) => v.id === vendor);
  if (!table || !seen || !seen.clause.ok) return null;
  return table.tiers.every((tier) => seen.clause.found.includes(tier.quote)) ? table.tiers : null;
};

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

// ---------------------------------------------------------------- the drawing and its controls

function redraw(options) {
  const host = $("drawing");
  if (!host || !desk.c) return;
  const width = Math.floor(host.clientWidth);
  if (width < 200) return;
  const vendor = state.data.summary.vendors.find((v) => v.id === desk.c.vendor) || {};
  const lay = layoutCase(desk.c, width, desk.expanded);
  desk.lay = lay;
  desk.account = readTrial(desk.c, lay.every, desk.trial);
  const drawn = desk.account && !desk.account.error ? desk.account : null;
  host.replaceChildren(drawCase(lay, drawn, {
    covered: desk.c.history_complete ? 0 : ms(vendor.coverage_start || ""), invite: canTry(desk.c), fuse: desk.fuse }));
  host.classList.toggle("can-try", canTry(desk.c));
  host.dataset.trial = drawn ? "on" : "";
  $("trial-back").hidden = !desk.account;
  $("trial-tag").hidden = !drawn;
  $("show-all").hidden = !lay.hidden;
  $("show-all").textContent = `Show all ${lay.every.length} outages`;
  if (!options || !options.quiet) sayResult();
}

function sayResult() {
  // Spoken and shown a moment after the last change, so a drag does not chatter.
  clearTimeout(desk.timer);
  desk.timer = setTimeout(() => {
    const out = $("trial-result");
    const text = trialWords(desk.c, desk.account);
    if (out.textContent !== text) out.textContent = text;
    out.dataset.state = desk.account && desk.account.error ? "bad" : desk.account && desk.account.failing_s > desk.c.seconds.allowance ? "good" : "";
    $("trial-note").hidden = !desk.account;
    const box = $("log-input");
    if (box && document.activeElement !== box) box.value = desk.account ? desk.account.text : "";
    renderMoney();
    renderSpanList();
  }, 250);
}

function setSpans(spans) {
  desk.trial = { spans, text: "" };
  redraw();
}

function clearTrial() {
  desk.trial = { spans: [], text: "" };
  desk.fuse = false;
  redraw();
}

function playExample() {
  // The same drag a visitor would make, played once. The time marked is made up.
  const [a, b] = exampleSpan(desk.c);
  if (still()) { setSpans([[a, b]]); return; }
  const started = performance.now();
  const c = desk.c;
  const step = (now) => {
    if (desk.c !== c) return;
    const t = Math.min(1, (now - started) / 900);
    const eased = 1 - (1 - t) ** 3;
    setSpans([[a, Math.max(a + MINUTE, Math.round((a + (b - a) * eased) / MINUTE) * MINUTE)]]);
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function renderSpanList() {
  const list = $("span-list");
  if (!list) return;
  list.replaceChildren(...desk.trial.spans.map(([a, b], i) => h("li", null,
    `${weekday(a)}, ${clock(a)} to ${clock(b)}, ${plural(Math.round((b - a) / MINUTE), "minute", "minutes")} `,
    button("Remove", () => setSpans(desk.trial.spans.filter((_, n) => n !== i)), { class: "link", "aria-label": `Remove ${clock(a)} to ${clock(b)}` }))));
}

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
    setSpans(mergeSpans([...desk.trial.spans, [at, at + length * MINUTE]]));
  };
  return h("div", { class: "fields" },
    h("label", null, "Down from", from), h("label", null, "on", day), h("label", null, "for", long, "minutes"), button("Add", add));
}

function logBox(c) {
  const input = h("textarea", { id: "log-input", rows: "7", spellcheck: "false", "aria-label": "Your checks, one per line",
    placeholder: `2026-12-20T20:21:00Z,${TRIAL_TARGET},fail` });
  input.addEventListener("input", () => { desk.trial = { spans: [], text: input.value.trim() ? input.value : "" }; redraw(); });
  return h("details", { class: "paste" }, h("summary", { text: "Or paste a log" }),
    h("p", { class: "small", text: "One check per line: time, target, ok or fail. Time counts only between two failed checks in a row." }), input);
}

function tryPanel(c) {
  return h("section", null, h("h3", { text: "Mark when you were down" }),
    h("p", { text: "Drag across your side of the clock above, or type it here. Times are UTC." }),
    spanFields(c), h("ul", { id: "span-list", class: "span-list" }), logBox(c));
}

// ---------------------------------------------------------------- money

function moneyPanel(c) {
  if (c.outcome === "REFUSED" || countsRuns(c)) return null;
  const formula = c.quotes.find((q) => q.key === "formula");
  if (formula) {
    return h("div", { class: "money" }, h("p", null, h("strong", { text: "No sum here. " }),
      `${c.vendor_name} sets the credit by a formula: “${formula.text}”. The missing figure is the share of your own customers who were affected.`));
  }
  if (!tiersOf(c.vendor)) return null;
  const input = h("input", { id: "bill", type: "text", inputmode: "decimal", autocomplete: "off", value: state.bills[c.vendor] ? String(state.bills[c.vendor]) : "", placeholder: "for example 2000" });
  input.addEventListener("input", () => setBill(c.vendor, readBill(input.value)));
  return h("div", { class: "money" },
    h("label", { for: "bill", text: `Your ${c.vendor_name} bill for that ${c.period_kind}` }), input,
    h("p", { id: "money-line" }), h("p", { class: "small", text: "Arithmetic on your number, in this browser. It is not an offer from anyone." }));
}

function renderMoney() {
  const line = $("money-line");
  if (!line) return;
  const account = desk.account || signedAccount(caseSpans(desk.c));
  line.textContent = moneyWords(desk.c, account, state.bills[desk.c.vendor] || 0, tiersOf(desk.c.vendor));
}

// ---------------------------------------------------------------- left column

const plainTimes = (text) => text.replace(/\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ/g, (at) => stamp(at));

function windowTable(windows) {
  return h("table", { class: "windows" }, h("thead", null, h("tr", null, ["Date", "From", "To"].map((t) => h("th", { scope: "col", text: t })))),
    h("tbody", null, windows.map(([a, b]) => h("tr", null, h("td", { text: weekday(ms(a)) }), h("td", { text: clock(ms(a)) }),
      h("td", { text: dayMonth(ms(a)) === dayMonth(ms(b)) ? clock(ms(b)) : `${clock(ms(b))}, ${dayMonth(ms(b))}` })))));
}

function evidenceHelp(help) {
  // Optional, from the engine: how to get this vendor's own record of your runs.
  if (!help || typeof help !== "object") return null;
  const steps = Array.isArray(help.steps) ? help.steps : [];
  return h("div", { class: "help" }, h("h4", { text: help.title || "How to get the evidence" }),
    steps.length ? h("ol", null, steps.map((step) => h("li", { text: String(step) }))) : null,
    help.command ? [h("pre", { text: String(help.command) }), copyButton("Copy the command", String(help.command))] : null,
    help.paste_format ? h("p", { class: "small", text: `Then paste lines like this: ${help.paste_format}` }) : null);
}

function bringPanel(c) {
  const found = c.evidence_request.map((line) => [line, line.match(/^\s+(\S+Z) to (\S+Z)$/)]);
  const windows = found.filter(([, m]) => m).map(([, m]) => [m[1], m[2]]);
  const lines = found.filter(([line, m]) => !m && !/^(The period is still open|Earliest reading)/.test(line)).map(([line]) => plainTimes(line.trim()));
  const at = lines.findIndex((line) => line.endsWith(":"));
  const item = (line) => h("p", { text: line });
  return h("section", null, h("h3", { text: "What to bring" }), evidenceHelp(c.evidence_help),
    lines.slice(0, at + 1).map(item),
    windows.length ? [windowTable(windows), copyButton("Copy the windows", windows.map(([a, b]) => `${a} to ${b}`).join("\n"))] : null,
    lines.slice(at + 1).map(item));
}

function draftPanel(c) {
  return h("section", null, h("h3", { text: "Draft claim" }), h("p", { text: "A person reads it and sends it. The agent never sends anything." }),
    h("pre", { class: "draft", tabindex: "0", text: c.claim_draft }), copyButton("Copy the draft", c.claim_draft),
    c.before_filing.length ? [h("h3", { text: "Before you file" }),
      h("ul", { class: "ticks" }, c.before_filing.map((line) => h("li", null, h("label", null, h("input", { type: "checkbox" }), h("span", { text: line })))))] : null);
}

// Where the last run found a sentence. An archived copy is never called the live page.
function whereRead(c, quote) {
  const { clause } = state.data.summary.vendors.find((v) => v.id === c.vendor) || {};
  const place = clause && (clause.source === "archive" || clause.reason === "ARCHIVED") ? "an archived copy" : "the live page";
  return quote.on_live_page ? `Read on ${place} in the last run` : `Not found on ${place} in the last run`;
}

const slaLink = (c, label) => {
  const { clause } = state.data.summary.vendors.find((v) => v.id === c.vendor) || {};
  return safeLink((clause && clause.text_url) || c.sla_url, label);
};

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

// ---------------------------------------------------------------- closed by default

function quotesDetails(c) {
  return h("details", null, h("summary", { text: `SLA sentences this rests on (${c.quotes.length})` }),
    c.quotes.length ? h("ul", { class: "quotes" }, c.quotes.map((q) => h("li", null, h("q", { text: q.text }),
      h("span", { class: q.on_live_page ? "small" : "small fault", text: whereRead(c, q) }))))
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
  return h("details", null, h("summary", { text: "Numbers the decision used" }), h("dl", { class: "facts" },
    row("Uptime if every flagged and read minute counts", `${n.uptime_at_upper_pct}%`),
    row("Uptime on what can be defended today", `${n.uptime_at_defensible_pct}%`),
    row("Promise", `${n.commitment_pct}% each ${c.period_kind}, so ${group(n.allowance_min)} minutes allowed`),
    row("Major outage, any flag, with the write-up", `${group(n.strict_min)}, ${group(n.broad_min)} and ${group(n.upper_min)} minutes`),
    n.customer_min === null ? null : row("Log failing inside flags", `${group(n.customer_min)} minutes${c.sample ? ", from a sample log written by a script" : ""}`),
    row("Published credit", n.credit_pct === null ? "None yet" : `${n.credit_pct}% of the fee for the period`),
    row("Earliest last day to ask", c.deadline ? stamp(c.deadline) : "Not set"),
    row("Plan", `${c.plan.declared || "Not stated"}. The SLA is for ${c.plan.required}`),
    row("Period", c.period_open ? "Still open, totals can grow" : "Closed"),
    row("History held", c.history_complete ? "Every incident in the period" : "Not the whole period"),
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

function openDesk(c, options) {
  const same = desk.c && desk.c.id === c.id && desk.c.sample === c.sample;
  if (!same) { desk.trial = { spans: [], text: "" }; desk.expanded = false; }
  desk.c = c;
  desk.fuse = Boolean(options && options.fuse) && !still();
  const now = Date.now();
  const tries = canTry(c);
  $("case-mark").replaceChildren(mark(c.outcome, 40, "big"));
  $("case-title").textContent = `${c.vendor_name}, ${scopeName(c.scope)}`;
  $("case-sub").textContent = `${periodName(c)}, ${c.plan.required} plan, for a made-up buyer`;
  const body = [
    sampleBand(c), statusLine(c), h("p", { class: "verdict", text: verdictText(c, now) }), otherReasons(c),
    h("div", { class: "draw-wrap" },
      h("p", { id: "trial-tag", class: "trial-tag", hidden: true, text: "Trial, not signed" }),
      h("div", { id: "drawing", class: "draw" })),
    button("", () => { desk.expanded = true; redraw(); }, { id: "show-all", hidden: true }),
    h("div", { class: `under${tries ? "" : " bare"}` },
      h("div", null,
        h("p", { id: "trial-result", class: "result", "aria-live": "polite" }),
        h("p", { id: "trial-note", class: "small", hidden: true, text: "This is a trial on this page. It is not signed, and nothing leaves your browser. The agent also checks coverage, plan, last day and the write-ups." }),
        h("div", { class: "actions" }, twinButton(c), tries ? button("Play a made-up example", playExample) : null,
          button(c.seconds.customer !== null ? "Back to the signed result" : "Clear the trial", clearTrial, { id: "trial-back", hidden: true }))),
      moneyPanel(c)),
    h("div", { class: "columns" },
      h("div", { class: "left" },
        c.outcome === "REFUSED" ? refusalPanel(c) : c.outcome === "CLAIM_READY" ? draftPanel(c) : bringPanel(c),
        tries ? tryPanel(c) : null),
      h("div", { class: "right" }, h("h3", { text: "How the agent got here" }), h("div", { id: "trail" }), investigationPanel(c.investigation, c))),
    h("div", { class: "sources" }, quotesDetails(c), incidentsDetails(c), numbersDetails(c)),
  ];
  $("case-body").replaceChildren(...body.filter(Boolean));
  if (tries) bindLane($("drawing"), () => ({ lay: desk.lay, spans: desk.trial.spans }), (spans) => setSpans(spans));
  redraw({ quiet: false });
  desk.fuse = false;
  renderTrail(c);
}
