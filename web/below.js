// The lower page: what the model may do, the runs, the vendors' promises, and vendors the
// scout has read.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).below = "2.0";

// ---------------------------------------------------------------- judge the five proposals code refused

const quiz = { at: 0, picked: "", all: false };

function markTimes(text) {
  // Underline any clock time in the quote, so the reader can see what code looked for.
  return text.split(/(\b\d{1,2}:\d{2}(?::\d{2})?\b)/).map((bit, i) => (i % 2 ? h("u", { text: bit }) : bit));
}

function proposalQuotes(row, reveal) {
  const quotes = row.start_quote === row.end_quote ? [row.start_quote] : [row.start_quote, row.end_quote];
  return quotes.map((quote) => h("blockquote", null, "“", reveal ? markTimes(quote) : quote, "”"));
}

function whatCodeDid(row) {
  const timed = (quote) => /\b\d{1,2}:\d{2}/.test(quote);
  const missing = [!timed(row.start_quote) ? "start" : "", !timed(row.end_quote) ? "end" : ""].filter(Boolean).join(" and ");
  const label = !row.labelled ? "A second model that labelled the test had no such window either."
    : row.kept_from_another_proposal ? "The times were right, and code kept them from another proposal whose quote checks out."
      : "The labels do have this window, so here the check cost a true reading.";
  return `Code refused it: ${VETO_WORDS[row.code] || "it failed a check"}.${missing ? ` The quote for the ${missing} has no clock time in it.` : ""} ${label}`;
}

const proposalTimes = (row) => {
  const [a, b] = [ms(row.start), ms(row.end)];
  const exact = (at) => part(at, { hour: "2-digit", minute: "2-digit", ...(at % MINUTE ? { second: "2-digit" } : {}) });
  return `The model said ${row.vendor_name} ${row.service === "UNKNOWN" ? "" : `${row.service} `}was down from ${exact(a)} to ${exact(b)} UTC on ${dayMonth(a)}.`;
};

function renderQuiz() {
  const host = $("quiz");
  const t = state.heldout;
  if (!t || !t.refused.length) return;
  const n = t.refused.length;
  if (quiz.all) {
    host.replaceChildren(...t.refused.map((row) => h("div", { class: "proposal" }, proposalQuotes(row, true), h("p", { text: proposalTimes(row) }), h("p", { class: "strong", text: whatCodeDid(row) }), h("p", { class: "small" }, "From ", safeLink(row.link, row.incident)))),
      button("Back to one at a time", () => { quiz.all = false; renderQuiz(); }));
    return;
  }
  const row = t.refused[quiz.at];
  const pick = (choice) => { quiz.picked = choice; renderQuiz(); $("quiz-answer").focus(); };
  const next = () => { quiz.at = (quiz.at + 1) % n; quiz.picked = ""; renderQuiz(); $("quiz").querySelector("button").focus(); };
  host.replaceChildren(h("div", { class: "proposal" },
    h("p", { class: "small", text: `Real proposal ${quiz.at + 1} of ${n}, from the test on ${dayMonth(ms(t.refused[0].start)) ? t.first_run_date : ""}` }),
    proposalQuotes(row, quiz.picked), h("p", { text: proposalTimes(row) }),
    quiz.picked ? h("p", { id: "quiz-answer", tabindex: "-1", class: "strong", text: `${quiz.picked === "accept" ? "You would accept it." : "You would reject it."} ${whatCodeDid(row)}` })
      : h("p", { class: "strong", text: "Would you accept it?" }),
    h("div", { class: "actions" }, quiz.picked ? button(quiz.at + 1 < n ? "Next" : "Start again", next) : [button("Accept", () => pick("accept")), button("Reject", () => pick("reject"))],
      button(`Show all ${n}`, () => { quiz.all = true; renderQuiz(); }, { class: "link" }))));
}

function renderModelFacts() {
  const t = state.heldout;
  const lines = [];
  if (t) {
    const f = t.first_run;
    lines.push(h("p", null, `On ${f.incidents} write-ups the prompt had never seen, code kept ${f.accepted} windows, and ${f.matched === f.accepted ? `all ${f.matched}` : f.matched} match a label made by a different model. It missed ${f.labelled - f.matched} of the ${f.labelled} that were labelled. A small test: one run, and a model made the labels. `,
      safeLink(`${REPO}/blob/main/eval/RESULTS.md`, "Method and every miss"), "."));
  }
  const calls = state.data.ledger.filter((r) => r.kind === "READING" || r.kind === "INVESTIGATION").map((r) => r.body);
  const sum = (field) => calls.reduce((total, call) => total + (Number(call[field]) || 0), 0);
  const times = calls.map((call) => Number(call.ms) || 0).sort((a, b) => a - b);
  if (calls.length) {
    lines.push(h("p", { text: `This buyer's ledger holds ${plural(calls.length, "receipt", "receipts")} for model work: ${(times[Math.floor(times.length / 2)] / 1000).toFixed(1)} s each at the median, ${group(sum("tokens_in"))} tokens in, ${group(sum("tokens_out"))} out.` }));
  } else if (state.data.ledger.length) lines.push(h("p", { text: "This buyer's ledger records no model call yet." }));
  $("model-facts").replaceChildren(...lines);
}

async function loadHeldout() {
  // An extra: if anything it needs is missing, the section keeps its text and shows no test.
  try {
    const found = await getJson("heldout.json");
    if (!found || !Array.isArray(found.refused) || !found.refused.length || !found.first_run || !found.raw_proposals) return;
    state.heldout = found;
    renderQuiz();
  } catch (err) {
    state.heldout = null;
  }
}

// ---------------------------------------------------------------- the runs, on one clock

const itself = (run) => run.trigger === "timer" || run.trigger === "schedule";
const nextDue = (summary) => {
  const last = summary.runs[summary.runs.length - 1] || {};
  return ms(last.ts || summary.generated_at) + (last.duration_ms || 0) + 30 * MINUTE;
};

function runWords(run) {
  return `${dayMonth(ms(run.ts))}, ${clock(ms(run.ts))} UTC, started by ${TRIGGER_WORDS[run.trigger] || "an unknown trigger"}. ${(run.duration_ms / 1000).toFixed(1)} s. ${plural(run.receipts, "receipt", "receipts")}. ${plural(run.decisions, "decision", "decisions")} updated.`;
}

function runsHeading(runs) {
  // A row counts only while nothing else started a run in between, up to the last one.
  const since = runs.findLastIndex((run) => !itself(run)) + 1;
  const row = runs.length - since;
  const own = runs.filter(itself);
  if (row > 2) return `${row} runs in a row with nobody at the keyboard`;
  if (!own.length) return `${plural(runs.length, "run", "runs")} so far`;
  const from = ms(own[0].ts);
  return `${plural(own.length, "self-started run", "self-started runs")} since ${clock(from)} UTC${dayMonth(from) === dayMonth(Date.now()) ? "" : ` on ${dayMonth(from)}`}`;
}

function openHood() {
  $("hood-box").open = true;
  renderRuns();
}

function renderHow() {
  // The page says the model picks its own steps only when this run's cases carry such steps.
  const worked = state.data.cases.flatMap((c) => (c.investigation && Array.isArray(c.investigation.goals) ? c.investigation.goals : [])).filter((goal) => Array.isArray(goal.steps) && goal.steps.length);
  for (const el of document.querySelectorAll("[data-with]")) el.hidden = el.dataset.with !== (worked.length ? "investigator" : "reader");
  const steps = worked.flatMap((goal) => goal.steps);
  $("how-now").hidden = !steps.length;
  $("how-now").textContent = steps.length ? `On the cases above: ${plural(worked.length, "question", "questions")}, ${plural(steps.length, "step", "steps")} chosen by the model, ${steps.filter((step) => step.ok === false).length} refused by code.` : "";
}

function renderRuns() {
  const { summary } = state.data;
  const { runs } = summary;
  if (!runs.length) return;
  $("runs-title").textContent = runsHeading(runs);
  $("hood-line").textContent = `${runsHeading(runs)}. What each vendor promised. What the model cost.`;
  const host = $("runs");
  const width = host.clientWidth;
  if (width < 200) return;      // folded away, so there is nothing to measure yet
  const phone = width < 700;
  const from = ms(runs[0].ts);
  const due = nextDue(summary);
  const x = (at) => 14 + ((at - from) / (due - from)) * (width - 28);
  const y = 56;
  const peak = Math.max(1, ...runs.map((run) => run.decisions));
  const firstOwn = runs.find(itself);
  const firstOther = runs.find((run) => !itself(run));
  const line = $("run-line");
  const tick = tickStep((width - 28) / (due - from), phone ? 90 : 80) || 1440;
  const marks = runs.map((run, i) => s("g", { class: `run${itself(run) ? " own" : ""}`, role: "button", tabindex: i === runs.length - 1 ? "0" : "-1", "aria-label": runWords(run), "data-seq": run.seq,
    on: { mouseenter: () => { line.textContent = runWords(run); }, focus: () => { line.textContent = runWords(run); },
      click: () => showReceipt(run.seq), keydown: (event) => runKeys(event, run) } },
  s("rect", { class: "hit-area", x: x(ms(run.ts)) - 12, y: y - 14, width: 24, height: 66 }),
  run.decisions ? s("line", { class: "stem", x1: x(ms(run.ts)), x2: x(ms(run.ts)), y1: y + 6, y2: y + 8 + 30 * Math.sqrt(run.decisions / peak) }) : null,
  s("circle", { cx: x(ms(run.ts)), cy: y, r: 6 })));
  const say = (run, text, up) => (run ? s("g", { class: "note" }, s("line", { x1: x(ms(run.ts)), x2: x(ms(run.ts)), y1: up + 5, y2: y - 7 }), s("text", { class: "clock", x: x(ms(run.ts)) + 5, y: up + 8, text })) : null);
  host.replaceChildren(s("svg", { width, height: 128, viewBox: `0 0 ${width} 128` },
    s("line", { class: "axis", x1: 0, x2: width, y1: y, y2: y }),
    ticksIn({ from, to: due }, tick).map((at) => s("text", { class: "clock dim", x: Math.max(20, x(at)), y: 118, "text-anchor": "middle", text: clock(at) })),
    say(firstOther, "started by a person or a code push", 8), say(firstOwn, "started itself", 26),
    marks, s("circle", { class: "due", cx: x(due), cy: y, r: 6 }), s("text", { class: "clock", x: x(due) + 6, y: y - 14, "text-anchor": "end", text: "next due" })));
  line.textContent = runWords(runs[runs.length - 1]);
}

function runKeys(event, run) {
  if (event.key === "Enter" || event.key === " ") { event.preventDefault(); showReceipt(run.seq); return; }
  const by = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
  if (!by) return;
  event.preventDefault();
  const all = [...$("runs").querySelectorAll(".run")];
  const to = all[all.indexOf(event.currentTarget) + by];
  if (!to) return;
  event.currentTarget.setAttribute("tabindex", "-1");
  to.setAttribute("tabindex", "0");
  to.focus();
}

// ---------------------------------------------------------------- what each vendor promised

function wordingState(v) {
  const { clause } = v;
  const total = clause.found.length + clause.missing.length;
  if (clause.ok) return [`All ${total} sentences found on the ${clause.source === "archive" || clause.reason === "ARCHIVED" ? "archived copy" : "live page"}`, ""];
  if (clause.reason === "FETCH_FAILED") return [`Page not read in the last run. Every ${v.name} case is refused`, "fault"];
  if (clause.reason === "QUOTE_MISSING") return [`${clause.missing.length} of ${total} sentences are gone. Every ${v.name} case is refused`, "fault"];
  return [`Can't check. Every ${v.name} case is refused`, "fault"];
}

function renderPromises() {
  const { summary, cases } = state.data;
  const newest = (v) => cases.filter((c) => c.vendor === v.id).sort((a, b) => ms(b.period_start) - ms(a.period_start))[0];
  const rows = summary.vendors.map((v) => ({ v, c: newest(v) }));
  const top = Math.max(1, ...rows.map(({ c }) => (c ? c.seconds.allowance : 0)));
  $("promises").replaceChildren(h("thead", null, h("tr", null, ["Vendor", "Promise", "Downtime allowed", "SLA wording", "Status page"].map((t) => h("th", { scope: "col", text: t })))),
    h("tbody", null, rows.map(({ v, c }) => {
      const [words, tone] = wordingState(v);
      const bar = s("svg", { class: "allow-bar", width: 160, height: 14, "aria-hidden": "true" }, c ? s("rect", { x: 0, y: 1, height: 12, width: Math.max(2, (c.seconds.allowance / top) * 160) }) : null);
      return h("tr", null, h("th", { scope: "row" }, button(v.name, () => { setStack([v.id]); goTo($("board-section")); }, { class: "link", title: `Show only ${v.name} on the board` })),
        h("td", { "data-label": "Promise", text: `${v.commitment_pct}% each ${v.period}` }),
        h("td", { "data-label": "Downtime allowed" }, bar, h("span", { class: "nowrap", text: c ? `${group(c.numbers.allowance_min)} min a ${v.period}` : "No case yet" })),
        h("td", { "data-label": "SLA wording", class: tone }, `${words}. `, safeLink(v.sla_url, "SLA")),
        h("td", { "data-label": "Status page", class: v.feed_ok ? "" : "fault", text: v.feed_ok ? `${v.incidents_held} incidents held` : "Not read in the last run" }));
    })));
}

// ---------------------------------------------------------------- vendors the scout has read (web/scout.json, optional)

function scoutField(f) {
  const ok = f.accepted === true;
  return h("li", { class: ok ? "ok" : "no" }, s("svg", { class: "tickbox", width: 14, height: 14, "aria-hidden": "true" }, s("rect", { x: 1, y: 1, width: 12, height: 12 }), ok ? null : s("line", { x1: 0, x2: 14, y1: 7, y2: 7 })),
    h("strong", { text: upperFirst(String(f.name || "field").replace(/_/g, " ")) }), h("span", { text: ` ${shortText(f.value)}` }), f.quote ? h("q", { text: shortText(f.quote) }) : null,
    h("span", { class: "small", text: `${ok ? "Accepted by code" : "Rejected by code"}${f.reason && !ok ? `: ${f.reason}` : ""}${f.round > 1 ? `, on try ${f.round}` : ""}.` }));
}

function scoutVendor(v) {
  const fields = Array.isArray(v.fields) ? v.fields : [];
  const objections = Array.isArray(v.objections) ? v.objections : [];
  const good = fields.filter((f) => f.accepted === true).length;
  const cannot = v.cannot ? shortText(v.cannot) : "";
  const strip = s("svg", { class: "field-strip", width: Math.max(1, fields.length * 14), height: 16, "aria-hidden": "true" }, fields.map((f, i) => (f.accepted === true ? s("rect", { class: "ok", x: i * 14, y: 1, width: 11, height: 14 })
    : [s("rect", { class: "no", x: i * 14 + 0.75, y: 1.75, width: 9.5, height: 12.5 }), s("line", { class: "no", x1: i * 14 - 1, x2: i * 14 + 12, y1: 8, y2: 8 })])));
  return h("details", { class: "scout-vendor" }, h("summary", null, h("strong", { text: v.name || "Vendor" }), strip,
    h("span", { text: cannot ? "Cannot express yet" : `${good} of ${fields.length} facts tied to a sentence` }),
    h("span", { class: "small", text: cannot ? "Not added" : /wait/i.test(v.status || "") || !v.status ? "Waiting for a person" : String(v.status).replace(/_/g, " ") })),
  cannot ? h("p", { text: `Cannot express yet: ${cannot}` }) : null,
  h("ul", { class: "scout-fields" }, fields.map(scoutField)),
  objections.length ? [h("h4", { text: "Objections a person should settle" }), objections.map((o) => h("figure", { class: "rests" }, h("blockquote", { text: `“${shortText(o.quote)}”` }), h("figcaption", { text: shortText(o.about) })))] : null,
  h("p", null, safeLink(v.sla_url, `Open ${v.name || "the"} SLA`)));
}

async function loadScout() {
  // The section exists only when the scout has published something.
  const section = $("scout");
  try {
    const found = await getJson("scout.json");
    if (!found || !Array.isArray(found.vendors) || !found.vendors.length) return;
    $("scout-note").textContent = found.page_note || "An agent read these vendors' SLA pages. Code kept a fact only if its sentence is on the page. A person decides if the vendor is added.";
    $("scout-list").replaceChildren(...found.vendors.map(scoutVendor));
    section.hidden = false;
  } catch (err) {
    section.hidden = true;
  }
}
