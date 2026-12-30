// How the agent got here: this case's own signed receipts in order, and the investigator's
// steps when the case carries them.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).trail = "2.0";

function trailFor(c, ledger) {
  // The decision, the checks of its own run, and the newest copy and reading of each incident.
  const decision = ledger[c.receipt - 1];
  if (!decision || decision.kind !== "DECISION") return { rows: [], before: [] };
  const v = c.vendor_name;
  const rows = [];
  const add = (r, who, text) => rows.push({ seq: r.seq, who, text, ts: r.ts, run: r.run });
  const until = ledger.slice(0, decision.seq);
  for (const r of until) {
    if (r.run !== decision.run || r.body.vendor !== c.vendor) continue;
    if (r.kind === "CLAUSE_CHECK") add(r, "code", clauseWords(v, r.body));
    if (r.kind === "FEED") add(r, "code", r.body.ok ? `Read ${v}'s status page. ${plural(r.body.incidents, "incident", "incidents")}, ${r.body.new} new.` : `${v}'s status page could not be read. Used the copies already held.`);
  }
  const unread = [];
  for (const i of c.incidents) {
    const newest = (kind) => until.findLast((r) => r.kind === kind && r.body.incident === i.id && (!r.body.hash || r.body.hash === i.hash));
    const copy = newest("SNAPSHOT");
    const reading = newest("READING");
    const veto = newest("VETO");
    if (copy) add(copy, "code", `Kept a copy of “${i.name}”.`);
    if (reading) add(reading, "model", `Read “${i.name}”. Proposed ${plural(reading.body.proposed || 0, "window", "windows")}. Code kept ${reading.body.accepted || 0}.`);
    else if (i.reading) unread.push(i.name);
    if (veto) add(veto, "code", `Turned down a window from “${i.name}”: ${VETO_WORDS[veto.body.code] || "it failed a check"}.`);
  }
  rows.sort((a, b) => a.seq - b.seq);
  add(decision, "code", `Decided: ${OUTCOME_WORDS[decision.body.outcome].toLowerCase()}. Signed.`);
  const before = until.filter((r) => r.kind === "DECISION" && r.body.case === c.id && r.seq < decision.seq);
  return { rows, before, unread, run: decision.run };
}

function clauseWords(vendor, body) {
  const total = (body.found || []).length + (body.missing || []).length;
  if (body.ok && body.source === "archive") return `${vendor}'s SLA page did not load. All ${total} sentences we rely on are in an archived copy.`;
  if (body.ok) return `Fetched ${vendor}'s SLA page. All ${total} sentences we rely on are there.`;
  if (body.reason === "QUOTE_MISSING") return `Fetched ${vendor}'s SLA page. ${body.missing.length} of ${total} sentences are gone.`;
  if (body.reason === "FETCH_FAILED") return `Could not read ${vendor}'s SLA page this run.`;
  return `Holds no sentence from ${vendor}'s SLA it can stand on.`;
}

const whoTag = (who) => h("span", { class: `who-tag ${who}`, text: who });

function trailRow(row, run) {
  return h("li", null,
    button(String(row.seq), () => showReceipt(row.seq), { class: "seq", "aria-label": `Receipt ${row.seq}. Show it in the chain.` }),
    whoTag(row.who), h("span", { class: "what" }, row.text, row.run !== run ? [" ", h("span", { class: "small nowrap", text: stamp(row.ts) })] : null));
}

function renderTrail(c) {
  const host = $("trail");
  if (!host) return;
  const { ledger } = state.data;
  if (!ledger.length) { host.replaceChildren(h("p", { text: state.data.ledgerError || "Reading the ledger." })); return; }
  const { rows, before, unread, run } = trailFor(c, ledger);
  if (!rows.length) { host.replaceChildren(h("p", { class: "fault", text: "No signed decision for this case was found in the ledger." })); return; }
  const list = h("ol", { class: "trail" });
  const paint = (all) => {
    const long = rows.length > 8 && !all;
    const shown = long ? [...rows.slice(0, 2), null, ...rows.slice(-4)] : rows;
    list.replaceChildren(...shown.map((row) => (row ? trailRow(row, run)
      : h("li", { class: "more" }, button(`Show ${rows.length - 6} more`, () => paint(true), { class: "link" })))));
  };
  paint(false);
  host.replaceChildren(list, ...[
    unread.length ? h("p", { class: "small", text: `${plural(unread.length, "write-up was", "write-ups were")} also read by the model with no reading receipt in this buyer's ledger: ${unread.join("; ")}.` }) : null,
    before.length ? h("details", null, h("summary", { text: `Decided before: ${plural(before.length, "time", "times")}` }),
      h("ol", { class: "trail" }, before.map((r) => trailRow({ seq: r.seq, who: "code", text: `${OUTCOME_WORDS[r.body.outcome]}.`, ts: r.ts, run: r.run }, "")))) : null].filter(Boolean));
}

// ---------------------------------------------------------------- the investigator, when a case has one

const TOOL_WORDS = {
  list_updates: "Listed the vendor's updates", read_update: "Read one update", find_times: "Looked for clock times",
  search_sla: "Searched the SLA", propose_window: "Proposed a time window", note_sentence: "Marked a sentence for a person", stop: "Stopped",
};
const shortText = (value) => {
  const text = typeof value === "string" ? value : value === null || value === undefined ? "" : JSON.stringify(value);
  return text.length > 220 ? `${text.slice(0, 220)} ...` : text;
};

const ABOUT_WORDS = {
  defines_service: "Says what the SLA covers", may_cover: "May cover this", may_exclude: "May leave this out",
  product: "Names the product", outside_cause: "Blames an outside cause", free_plan_only: "Speaks of a free plan only",
  limited_audience: "Speaks of only some customers",
};

function investigationSteps(steps) {
  // A quote says it best. Without one, the plain values, but not codes such as "may_cover".
  const args = (step) => {
    const given = step.args && typeof step.args === "object" ? step.args : { value: step.args };
    if (given.quote || given.start_quote) return `“${shortText(given.quote || given.start_quote)}”`;
    return Object.values(given).map(shortText).filter((text) => text && !text.includes("_")).join(", ");
  };
  const why = (step) => VETO_WORDS[step.refused] || VETO_WORDS[step.code] || shortText(step.result) || (typeof step.refused === "string" ? step.refused : "it was not allowed");
  return h("ol", { class: "steps" }, steps.map((step) => {
    const refused = Boolean(step.refused) || step.ok === false;
    return h("li", { class: refused ? "refused" : "" }, h("strong", { text: TOOL_WORDS[step.tool] || String(step.tool || "Step") }),
      args(step) ? h("span", { text: `: ${args(step)}` }) : null,
      h("span", { class: "small", text: refused ? `Code refused this step: ${why(step)}.` : shortText(step.result) }));
  }));
}

// Takes one goal: { goal: { kind, question, why }, steps, notes, stop, calls }, or several:
// { goals: [{ question, why, steps, stop_text, replies }], notes }. What is missing is left out.
// Every word in it came from a model or a vendor, so it is only ever set as text.
function investigationPanel(found, c) {
  if (!found || typeof found !== "object") return null;
  const goals = Array.isArray(found.goals) ? found.goals : [{ ...(found.goal || {}), steps: found.steps, stop: found.stop, replies: found.calls }];
  const notes = Array.isArray(found.notes) ? found.notes : [];
  const one = (goal) => {
    const steps = Array.isArray(goal.steps) ? goal.steps : [];
    const stop = shortText(goal.stop_text || goal.stop);
    return [goal.why ? h("p", { class: "small", text: `Why it looked: ${shortText(goal.why)}` }) : null, steps.length ? investigationSteps(steps) : null,
      h("p", { class: "small", text: [stop ? `How it ended: ${stop.replace(/\.$/, "")}.` : "", goal.replies ? `${plural(goal.replies, "model reply", "model replies")}.` : "",
        steps.length ? "The model chose these steps. Code checked each one." : ""].filter(Boolean).join(" ") })];
  };
  const title = (goal) => goal.question || "What the investigator looked into";
  const source = (note) => (note.source === "sla" ? safeLink(note.url || c.sla_url, `${c.vendor_name}'s SLA`)
    : safeLink(note.url || c.incidents.find((i) => i.id === note.source)?.url, c.incidents.find((i) => i.id === note.source)?.name || note.source || "Source"));
  return h("section", { class: "investigation" }, h("h4", { text: goals.length > 1 ? "What it went and looked into" : title(goals[0] || {}) }),
    goals.length > 1 ? goals.map((goal, i) => h("details", { open: i === 0 }, h("summary", { text: title(goal) }), one(goal))) : one(goals[0] || {}),
    notes.length ? [h("h4", { text: "Sentences a person should read" }), notes.map((note) => h("figure", { class: "rests" }, h("blockquote", { text: `“${note.sentence || note.quote || ""}”` }),
      h("figcaption", null, note.about ? `${ABOUT_WORDS[note.about] || note.about}. ` : "", source(note))))] : null,
    h("p", { class: "small", text: "None of this can create a claim." }));
}
