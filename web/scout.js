// Vendors the scout has read (web/scout.json, optional): what a model drafted from each SLA page,
// what code kept or refused, and what is left for a person. The numbers are its first run, misses included.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).scout = "3.0";

const TERM_WORDS = { commitment: "Uptime promised", period: "Counted over", plan: "Plan", credit_model: "How the credit is set", deadline: "Last day to ask",
  customer_logs_required: "Asks for your logs", exclusions: "What it leaves out", tiers: "Credit table" };
const termName = (f) => TERM_WORDS[f.name] || upperFirst(String(f.name || "term").replace(/_/g, " "));

// Older files have only `accepted`.
const termState = (f) => f.state || (f.accepted === true ? "accepted" : "rejected");

function termVerdict(f) {
  const tries = f.round > 1 ? ` on try ${f.round}` : "";
  const reason = f.reason ? `: ${shortText(f.reason, 200).replace(/\.$/, "")}` : "";
  return { accepted: f.round > 1 ? `Kept by code${tries}.` : "", rejected: `Rejected by code${tries}${reason}.`, cannot_express: `Our registry has no word for this rule${reason}.`,
    not_on_page: "Not stated on the page. A person must confirm." }[termState(f)] ?? "Not checked.";
}

const MARK_WORDS = { accepted: "Kept by code", rejected: "Rejected by code", cannot_express: "Our registry has no word for it", not_on_page: "Not stated on the page" };

function termMark(f, size) {
  const state = termState(f);
  const inner = size - 2;
  return s("svg", { class: `term-mark ${state}`, width: size, height: size, role: "img", "aria-label": MARK_WORDS[state] || state }, s("rect", { x: 1, y: 1, width: inner, height: inner }),
    state === "rejected" ? s("line", { x1: 0, x2: size, y1: size / 2, y2: size / 2 }) : null);
}

function termRow(f) {
  // A rule the registry cannot hold has no value worth showing. The page's own sentence says it.
  // What the SLA leaves out is the sentence itself, so it is not said twice.
  const plain = shortText(f.value, 90).replace(/^1 (row|day)s\b/, "1 $1") + (f.name === "commitment" ? "%" : "");
  const value = f.name === "exclusions" || termState(f) === "cannot_express" || termState(f) === "not_on_page" ? "" : plain;
  const verdict = termVerdict(f);
  return h("li", null, termMark(f, 16), h("div", null, h("strong", { text: termName(f) }), value ? ` ${value}` : null,
    f.quote ? quoted(shortText(f.quote, 170)) : null, verdict ? h("span", { class: `small${termState(f) === "rejected" ? " fault" : ""}`, text: verdict }) : null));
}

// Is this vendor already one the live agent reads? The data says, not a list here.
const liveVendor = (v) => state.data.summary.vendors.find((live) => live.name === v.name) || null;

function liveWords(v, live) {
  // Only the terms the run's own file carries are compared here. tests/test_site_scout.py compares the rest.
  const draft = Object.fromEntries((v.fields || []).map((f) => [f.name, String(f.value)]));
  const differs = [["commitment", live.commitment_pct, "uptime promised"], ["period", live.period, "period"], ["plan", live.plan, "plan name"]]
    .filter(([name, value]) => name in draft && draft[name] !== String(value)).map(([, , words]) => words);
  return `Live. Its terms were pinned separately, and the draft agrees on all${differs.length ? ` but the ${differs.join(" and the ")}` : ""}.`;
}

function scoutKind(v) {
  if (liveVendor(v)) return "live";
  return { PROPOSED: "drafted", INCOMPLETE: "refused", CANNOT_EXPRESS: "wordless" }[v.outcome] || "failed";
}

const SCOUT_GROUPS = [
  ["drafted", "Drafted. Waiting for a person."], ["live", "Already live"], ["refused", "No draft. Code still refused a term."],
  ["wordless", "No draft. The SLA has a rule our registry has no word for."], ["failed", "Not read"]];

function scoutLine(v, kind) {
  const names = (wanted) => (v.fields || []).filter((f) => termState(f) === wanted).map((f) => termName(f).toLowerCase()).join(", ");
  if (kind === "drafted") return v.objections.length ? `${plural(v.objections.length, "objection", "objections")} to settle` : "No objections";
  if (kind === "live") return "Pinned by hand";
  return upperFirst(names(kind === "refused" ? "rejected" : "cannot_express")) || upperFirst(shortText(v.status, 60));
}

function personPanel(v, kind) {
  const objections = v.objections;
  const open = (v.fields || []).filter((f) => termState(f) === "not_on_page");
  const steps = kind === "drafted" ? h("p", { text: "To switch it on, a person reads the page, settles these points, matches the vendor's components to the SLA and takes the draft mark off. Until then the live agent refuses the draft." })
    : kind === "live" ? h("p", { text: liveWords(v, liveVendor(v)) })
      : h("p", { text: kind === "wordless" ? "The scout stops here. It does not bend the rule to fit. Someone must teach the registry this rule first." : "The scout stops here. A term that code refuses never reaches a draft." });
  return h("div", { class: "scout-person" }, h("h4", { text: kind === "drafted" ? "Left for a person" : kind === "live" ? "Where it stands" : "Why there is no draft" }), steps,
    objections.map((o) => h("figure", { class: "rests" }, h("figcaption", { text: shortText(String(o.about || "").replace(/^([a-z_]+):/, (all, name) => `${TERM_WORDS[name] || upperFirst(name)}.`), 240) }), h("blockquote", { text: inMarks(shortText(o.quote, 260)) }))),
    kind === "drafted" && open.length ? h("p", { text: `Also to confirm: ${open.map((f) => termName(f).toLowerCase()).join(", ")}.` }) : null,
    h("p", { class: "small", text: v.refused ? `Code sent back ${plural(v.refused, "answer", "answers")} over ${plural(v.rounds, "round", "rounds")}.` : "Code sent nothing back." }),
    h("p", null, safeLink(v.sla_url, `Open ${v.name}'s SLA`)));
}

function scoutVendor(v, kind, open) {
  const fields = Array.isArray(v.fields) ? v.fields : [];
  const kept = fields.filter((f) => termState(f) === "accepted").length;
  return h("details", { class: "scout-vendor", open }, h("summary", null, h("strong", { text: v.name || "Vendor" }),
    h("span", { class: "term-strip" }, fields.map((f) => termMark(f, 14))), h("span", { text: `${kept} of ${fields.length} terms passed the checks` }), h("span", { text: scoutLine(v, kind) })),
  h("div", { class: "scout-open" }, h("ul", { class: "terms" }, fields.map(termRow)), personPanel(v, kind)));
}

function renderScout(found) {
  const vendors = found.vendors.map((v) => ({ ...v, objections: Array.isArray(v.objections) ? v.objections : [] }));
  const t = found.totals || {};
  const drafts = vendors.filter((v) => v.outcome === "PROPOSED").length;
  $("scout-lead").replaceChildren(...[`${plural(t.vendors || vendors.length, "new SLA page", "new SLA pages")}.`, `${plural(drafts, "draft", "drafts")}.`, "A person decides."].flatMap((words) => [h("span", { text: words }), " "]));
  $("scout-legend").replaceChildren(...Object.keys(MARK_WORDS).map((state) => h("li", null, termMark({ state }, 14), h("span", { text: MARK_WORDS[state] }))));
  $("scout-note").textContent = found.page_note || "";
  // The one that opens by itself: of the drafts, the one with the most left to settle.
  const first = vendors.filter((v) => scoutKind(v) === "drafted").sort((a, b) => b.objections.length - a.objections.length)[0];
  $("scout-list").replaceChildren(...SCOUT_GROUPS.flatMap(([kind, title]) => {
    const own = vendors.filter((v) => scoutKind(v) === kind);
    return own.length ? [h("section", { class: "scout-group" }, h("h3", null, h("span", { class: "count", text: String(own.length) }), title), own.map((v) => scoutVendor(v, kind, v === first)))] : [];
  }));
}

async function loadScout() {
  // The section exists only when the scout has published something.
  const section = $("scout");
  try {
    const found = await getJson("scout.json");
    if (!found || !Array.isArray(found.vendors) || !found.vendors.length) return;
    renderScout(found);
    section.hidden = false;
  } catch (err) {
    section.hidden = true;
  }
}
