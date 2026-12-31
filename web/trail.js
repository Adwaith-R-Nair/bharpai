// How the agent got here: this case's own signed receipts in order.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).trail = "3.0";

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
  const looked = until.findLast((r) => r.kind === "INVESTIGATION" && r.body.case === c.id);
  if (looked) {
    const goals = Array.isArray(looked.body.goals) ? looked.body.goals : [];
    const sum = (field) => goals.reduce((total, goal) => total + (Number(goal[field]) || 0), 0);
    add(looked, "model", `Looked into this case. ${plural(sum("steps"), "step", "steps")}. Code refused ${sum("refused") || "none"}.`);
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
