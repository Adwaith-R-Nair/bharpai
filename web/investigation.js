// What the investigator did on this case: the question code set, the steps the model chose, and
// what code answered to each one. Recorded steps only. Every word in here came from a model or a
// vendor, so it is only ever set as text. The shape is the return value of _view in
// src/bharpai/investigator.py. What is missing is left out.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).investigation = "3.0";

const shortText = (value, most = 220) => {
  const text = typeof value === "string" ? value : value === null || value === undefined ? "" : JSON.stringify(value);
  return text.length > most ? `${text.slice(0, most).replace(/\s+\S*$/, "")} ...` : text;
};

const ABOUT_WORDS = {
  defines_service: "says what the SLA covers", may_cover: "may cover this", may_exclude: "may leave this out",
  product: "names the product", outside_cause: "blames an outside cause", free_plan_only: "speaks of free plans only",
  limited_audience: "speaks of only some customers",
};

// Why code refused a step. The codes come from tools.py and reader.py.
const STEP_REFUSED = {
  TOOL_NOT_GRANTED: "that tool was not allowed for this question", INCIDENT_NOT_GRANTED: "that incident was outside this question",
  REPEATED_ACTION: "it had already done exactly this", BAD_ARGS: "the request was not in the agreed form",
  NO_SLA_TEXT: "the SLA page was not read in this run", QUOTE_TOO_SHORT: "the quote is too short to check",
  QUOTE_NOT_IN_SOURCE: "those words are not in the text", NOT_A_SENTENCE: "that is not a whole sentence",
  SERVICE_NOT_LISTED: "that product is not in the list", SERVICE_NOT_IN_QUOTE: "the quote does not name that product",
  RESULTS_NOT_READ: "it tried to stop before reading its own results",
};

function stepWords(step) {
  const args = step.args && typeof step.args === "object" ? step.args : {};
  const quote = args.quote || args.start_quote;
  return {
    list_updates: () => ["Listed the vendor's updates"], read_update: () => ["Read one update in full"],
    find_times: () => ["Looked for clock times"], search_sla: () => ["Searched the SLA for ", quoted(shortText(args.words, 60))],
    propose_window: () => ["Proposed a time window: ", quoted(shortText(quote, 150))],
    note_sentence: () => ["Marked a sentence: ", quoted(shortText(quote, 150))], stop: () => ["Stopped"],
  }[step.tool]?.() || [shortText(step.tool) || "Step"];
}

function stepAnswer(step) {
  if (step.ok === false) return `Refused: ${STEP_REFUSED[step.code] || VETO_WORDS[step.code] || shortText(step.result) || "not allowed"}.`;
  if (step.tool === "note_sentence") return `Kept. The words are there. It ${ABOUT_WORDS[step.args && step.args.about] || "is for a person to read"}.`;
  if (step.tool === "propose_window") return "Kept. The words and the times are there.";
  if (step.tool === "stop") return "";
  return upperFirst(shortText(step.result, 120)).replace(/^1 sentences match/, "1 sentence matches").replace(/([^.])$/, "$1.");
}

function stepRows(steps) {
  const list = h("ol", { class: "steps" });
  const row = (step) => h("li", { class: step.ok === false ? "refused" : "" }, h("p", { class: "did" }, stepWords(step)), h("p", { class: "got", text: stepAnswer(step) }),
    step.why ? h("p", { class: "why" }, h("span", { class: "who-tag model", text: "model" }), ` “${shortText(step.why, 200)}”`) : null);
  const paint = (all) => {
    const long = steps.length > 10 && !all;
    const shown = long ? steps.slice(0, 8) : steps;
    list.replaceChildren(...shown.map(row), ...(long ? [h("li", { class: "more" }, button(`Show ${steps.length - 8} more steps`, () => paint(true), { class: "link" }))] : []));
  };
  paint(false);
  return list;
}

function goalTitle(goal, c) {
  // Short words for the page. The agent's full question is kept as it was, one line down.
  const about = c.incidents.find((i) => (goal.incidents || []).includes(i.id));
  const name = about ? `“${about.name}”` : "this incident";
  return { CHECK_SCOPE: `Does ${c.vendor_name}'s SLA cover ${scopeName(c.scope)}?`, PLACE_INCIDENT: `Which product was hit in ${name}?`,
    READ_WRITEUP: `Does the write-up of ${name} hold more downtime?`, CHECK_CAUSE: `How could ${c.vendor_name} refuse this claim?` }[goal.kind] || shortText(goal.question) || "What it looked into";
}

function couldBecome(goal, c) {
  // "EVIDENCE_REQUEST (CUSTOMER_LOGS_REQUIRED)" and so on, as the planner wrote them.
  const found = (Array.isArray(goal.could_become) ? goal.could_become : []).map((text) => /^([A-Z_]+) \(([A-Z_]+)\)$/.exec(text)).filter((m) => m && OUTCOME_WORDS[m[1]]);
  return found.map(([, outcome, code]) => h("li", null, mark(outcome, 16), h("span", null, h("strong", { text: `${OUTCOME_WORDS[outcome]}. ` }), reasonText(code, c))));
}

function askGroups(asks) {
  // One line of the list is `"incident name": what to do`, and lines that start with two spaces
  // are quotes under the line before them. The same incident can come twice in a row.
  const groups = [];
  for (const line of asks.map(String)) {
    const last = groups[groups.length - 1];
    if (/^\s/.test(line)) { if (last) last.lines.push({ quote: line.trim().replace(/^"|"$/g, "") }); continue; }
    const named = /^"(.+?)": (.+)$/s.exec(line);
    const name = named ? named[1] : "";
    const text = upperFirst(named ? named[2] : line);
    if (last && name && last.name === name) last.lines.push({ text });
    else groups.push({ name, lines: [{ text }] });
  }
  return groups;
}

function askList(asks) {
  const groups = askGroups(asks);
  const host = h("div", { class: "asks" });
  const one = (group) => h("div", { class: "ask" }, group.name ? h("h5", { text: group.name }) : null,
    group.lines.map((line) => (line.quote ? h("blockquote", { text: inMarks(shortText(line.quote, 320)) }) : h("p", { text: line.text }))));
  const paint = (all) => {
    const long = groups.length > 3 && !all;
    host.replaceChildren(...(long ? groups.slice(0, 2) : groups).map(one),
      ...(long ? [button(`Show ${groups.length - 2} more`, () => paint(true), { class: "link" })] : []));
  };
  paint(false);
  return host;
}

const goalsOf = (c) => (c.investigation && Array.isArray(c.investigation.goals) ? c.investigation.goals : []).filter((goal) => goal && typeof goal === "object");
const stepsOf = (goal) => (Array.isArray(goal.steps) ? goal.steps : []);
const refusedIn = (goal) => stepsOf(goal).filter((step) => step.ok === false).length;

// The case that shows the agent at work: still open, with the most steps that went through.
function workedCase(cases) {
  const went = (c) => goalsOf(c).reduce((sum, goal) => sum + stepsOf(goal).length - refusedIn(goal), 0);
  const found = cases.filter((c) => c.outcome !== "REFUSED" && went(c)).sort((a, b) => went(b) - went(a))[0];
  return found || null;
}

function openWorked(c) {
  openCase(c.id, "board");
  const found = document.querySelector(".agent");
  if (found) goTo(found);
}

function goalSteps(goal) {
  const no = refusedIn(goal);
  return [stepRows(stepsOf(goal)), h("p", { class: "small", text: [`Code ran ${stepsOf(goal).length - no} of these ${stepsOf(goal).length} steps and refused ${no || "none"}.`,
    shortText(goal.stop_text), goal.played_back ? "The pages had not changed, so the last run used the recorded answers again." : ""].filter(Boolean).join(" ") })];
}

function investigationPanel(found, c) {
  if (!found || typeof found !== "object") return null;
  const goals = goalsOf(c);
  const worked = goals.filter((goal) => stepsOf(goal).length);
  const settled = goals.filter((goal) => goal.stop === "SETTLED_BY_CODE" && !worked.includes(goal));
  const waiting = goals.filter((goal) => (goal.stop === "OUT_OF_BUDGET" || goal.stop === "MODEL_FAILED") && !worked.includes(goal)).length;
  const asks = Array.isArray(found.asks) ? found.asks : [];
  if (!worked.length && !settled.length && !waiting && !asks.length) return null;
  const main = worked[0] || goals.find((goal) => goal.kind !== "ASK_BUYER") || goals[0];
  const could = main ? couldBecome(main, c) : [];
  // Open a question the agent finished, with the most refusals: it shows the agent being corrected and going on.
  // One it got stuck on stays in the list, closed.
  const ended = (goal) => (goal.stop === "DONE" ? 1 : 0);
  const shown = [...worked].sort((a, b) => ended(b) - ended(a) || refusedIn(b) - refusedIn(a))[0];
  const total = worked.reduce((sum, goal) => sum + stepsOf(goal).length, 0);
  const no = worked.reduce((sum, goal) => sum + refusedIn(goal), 0);
  const waits = waiting ? h("p", { text: `${plural(waiting, `${worked.length ? "more " : ""}question waits`, `${worked.length ? "more " : ""}questions wait`)} for the next runs. Each run may only call the model so many times.` }) : null;
  const settledPart = settled.length > 3 || (settled.length && !worked.length) ? h("p", { text: `${plural(settled.length, "question was", "questions were")} settled by plain code, with no model.` })
    : settled.map((goal) => h("p", null, h("strong", { text: `${goalTitle(goal, c)} ` }), `Settled by plain code, with no model. ${shortText(goal.settled)}`));
  return h("section", { class: "agent", "aria-labelledby": "agent-title" },
    h("h3", { id: "agent-title", text: "What the agent went and checked" }),
    worked.length ? h("p", { class: "agent-sum", text: `${plural(worked.length, "question", "questions")}. ${plural(total, "step", "steps")} chosen by the model. Code refused ${no || "none"}.` }) : null,
    h("div", { class: "agent-grid" },
      h("div", { class: "agent-next" },
        asks.length ? [h("h4", { text: "What you should do next" }), askList(asks)] : null,
        could.length ? [h("h4", { text: "What the answer could change" }), h("ul", { class: "could" }, could)] : null,
        h("p", { class: "small", text: "Nothing the model finds can create a claim." })),
      h("div", { class: "agent-steps" }, h("h4", { text: "How it got there" }),
        worked.map((goal) => (worked.length > 1
          ? h("details", { open: goal === shown }, h("summary", { text: goalTitle(goal, c) }), goalSteps(goal)) : [h("p", { class: "goal", text: goalTitle(goal, c) }), goalSteps(goal)])),
        h("div", { class: "agent-rest" }, settledPart, waits))));
}
