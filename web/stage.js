// A stage is one live case drawing with what hangs under it: the result, the money line and the
// letter. The first screen has one and the desk has one. A trial belongs to the case, not to a
// stage, so what a visitor marks in one place is there in the other.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).stage = "2.0";

const makeStage = (name, options) => ({ name, options: options || {}, c: null, lay: null, account: null, expanded: false, fuse: false, timer: 0, el: {} });
const desk = makeStage("desk");
const first = makeStage("first", { flagsOnly: true });
const stages = [first, desk];

const NO_TRIAL = { spans: [], text: "" };
const trials = new Map();
const trialKey = (c) => `${state.buyer} ${c.id}`;
const trialOf = (c) => trials.get(trialKey(c)) || NO_TRIAL;

function setTrial(c, trial) {
  trials.set(trialKey(c), trial);
  for (const stage of stages) if (stage.c && trialKey(stage.c) === trialKey(c)) redraw(stage);
}
const setSpans = (c, spans) => setTrial(c, { spans, text: "" });

const tiersOf = (vendor) => {
  // Only while the vendor's own page still shows the rows: the last run looked for each one.
  const table = state.tiers && state.tiers.vendors[vendor];
  const seen = state.data.summary.vendors.find((v) => v.id === vendor);
  if (!table || !seen || !seen.clause.ok) return null;
  return table.tiers.every((tier) => seen.clause.found.includes(tier.quote)) ? table.tiers : null;
};

const letterFacts = (c) => ({ tiers: tiersOf(c.vendor), tenant: state.data.summary.tenant.name,
  modelOn: Boolean(state.data.summary.model && state.data.summary.model.enabled), doubts: doubtsOf(c, state.data.ledger[c.receipt - 1]) });

function redraw(stage) {
  const { c, el } = stage;
  if (!c || !el.draw) return;
  const width = Math.floor(el.draw.clientWidth);
  if (width < 200) return;
  const vendor = state.data.summary.vendors.find((v) => v.id === c.vendor) || {};
  stage.lay = layoutCase(c, width, { expanded: stage.expanded, flagsOnly: stage.options.flagsOnly, lane: stage.options.lane?.() });
  // Read against every panel of the case, so both stages always give the same answer.
  stage.account = readTrial(c, panelsFor(caseSpans(c).all), trialOf(c));
  const { account, lay } = stage;
  const drawn = account && !account.error ? account : null;
  el.draw.replaceChildren(drawCase(lay, drawn, {
    covered: c.history_complete ? 0 : ms(vendor.coverage_start || ""), invite: canTry(c), fuse: stage.fuse }));
  el.draw.classList.toggle("can-try", canTry(c));
  el.tag.hidden = !drawn || Boolean(stage.options.flagsOnly);
  el.back.hidden = !account;
  el.all.hidden = !lay.hidden || Boolean(stage.options.flagsOnly);
  el.all.textContent = `Show all ${lay.every.length} outages`;
  renderLetter(stage);
  sayResult(stage);
}

function sayResult(stage) {
  // Spoken and shown a moment after the last change, so a drag does not chatter.
  clearTimeout(stage.timer);
  stage.timer = setTimeout(() => {
    const { c, account, el } = stage;
    const text = trialWords(c, account) || (stage.options.flagsOnly ? restingWords(c) : "");
    if (el.result.textContent !== text) el.result.textContent = text;
    el.result.dataset.state = !account ? "" : account.error ? "bad" : account.failing_s > c.seconds.allowance ? "good" : "";
    if (el.note) el.note.hidden = !account;
    if (el.log && document.activeElement !== el.log) el.log.value = account ? account.text : "";
    renderMoney(stage);
    renderSpanList(stage);
  }, 220);
}

// What the first screen says before anyone has tried anything.
function restingWords(c) {
  if (c.outcome === "CLAIM_READY") return `${upperFirst(logOwner(c))} and ${c.vendor_name}'s flags agree on ${group(c.numbers.defensible_min)} minutes. The SLA allows ${group(c.numbers.allowance_min)}.`;
  if (canTry(c) && !c.seconds.allowance) return "Were you down too? Any minute where both sides agree counts.";
  return canTry(c) ? `Were you down too? It takes more than ${group(c.numbers.allowance_min)} minutes where both sides agree.` : reasonText(c.reasons[0]?.code, c);
}

function playExample(stage) {
  // The same drag a visitor would make, played once. The time marked is made up.
  const { c } = stage;
  const [a, b] = exampleSpan(c);
  if (still()) { setSpans(c, [[a, b]]); return; }
  const started = performance.now();
  const step = (now) => {
    if (stage.c !== c) return;
    const t = Math.min(1, (now - started) / 1100);
    const eased = 1 - (1 - t) ** 3;
    setSpans(c, [[a, Math.max(a + MINUTE, Math.round((a + (b - a) * eased) / MINUTE) * MINUTE)]]);
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function renderSpanList(stage) {
  const { c, el } = stage;
  if (!el.spans) return;
  const { spans } = trialOf(c);
  el.spans.replaceChildren(...spans.map(([a, b], i) => h("li", null,
    `${weekday(a)}, ${clock(a)} to ${clock(b)}, ${plural(Math.round((b - a) / MINUTE), "minute", "minutes")} `,
    button("Remove", () => setSpans(c, spans.filter((_, n) => n !== i)), { class: "link", "aria-label": `Remove ${clock(a)} to ${clock(b)}` }))));
}

// ---------------------------------------------------------------- money

function moneyPanel(stage) {
  const { c, el, name } = stage;
  el.moneyLine = null;
  if (c.outcome === "REFUSED" || countsRuns(c)) return null;
  const formula = c.quotes.find((q) => q.key === "formula");
  if (formula) {
    return h("div", { class: "money" }, h("p", null, h("strong", { text: "No sum here. " }),
      `${c.vendor_name} sets the credit by a formula: “${formula.text}”. The missing figure is the share of your own customers who were affected.`));
  }
  if (!tiersOf(c.vendor)) return null;
  const input = h("input", { id: `${name}-bill`, type: "text", inputmode: "decimal", autocomplete: "off", "data-bill": c.vendor,
    value: state.bills[c.vendor] ? String(state.bills[c.vendor]) : "", placeholder: "such as 2000" });
  input.addEventListener("input", () => setBill(c.vendor, readBill(input.value)));
  el.moneyLine = h("p", { class: "money-line" });
  return h("div", { class: "money" }, h("label", { for: `${name}-bill`, text: `Your ${c.vendor_name} bill for that ${c.period_kind}` }), input, el.moneyLine);
}

function renderMoney(stage) {
  const { c, el, account } = stage;
  if (!c || !el.moneyLine) return;
  el.moneyLine.textContent = moneyWords(c, account || signedAccount(caseSpans(c)), state.bills[c.vendor] || 0, tiersOf(c.vendor));
}

// ---------------------------------------------------------------- the letter

function letterLine(line) {
  // Marked stretches are what the visitor's own log put there.
  const bits = line.trim().split(/([\u0001\u0002])/);
  let on = false;
  const out = [];
  for (const bit of bits) {
    if (bit === LIVE[0] || bit === LIVE[1]) {
      if (bit === LIVE[1] && on === "empty") out.push(h("span", { class: "blank-value" }));
      on = bit === LIVE[0] ? "empty" : false;
    } else if (bit) { out.push(on ? h("mark", { text: bit }) : bit); if (on) on = "full"; }
  }
  return h("p", { class: /^\s/.test(line) ? "in" : line ? "" : "gap" }, out);
}

const openChecks = (checks) => h("ul", { class: "ticks" }, checks.map((line) => h("li", null, h("label", null, h("input", { type: "checkbox" }), h("span", { text: line })))));

function renderLetter(stage) {
  const { c, el, account } = stage;
  if (!el.letter) return;
  const found = trialLetter(c, account, letterFacts(c));
  const signed = !account && c.outcome === "CLAIM_READY";
  const lines = signed ? c.claim_draft.split("\n") : found && found.lines;
  const checks = signed ? c.before_filing : found && found.checks;
  const title = h("p", { class: "letter-title", text: "Claim letter" });
  const blank = !lines && !account && blankLetter(c, letterFacts(c));
  if (blank) {
    el.letter.className = "letter blank";
    el.letter.replaceChildren(h("div", { class: "letter-head" }, title, h("p", { class: "letter-stamp", text: "Empty until your log agrees" })),
      h("div", { class: "paper", "aria-hidden": "true" }, blank.map(letterLine)));
    return;
  }
  if (!lines) {
    const empty = found ? found.missing : account && account.error ? "No letter. That log was not accepted."
      : c.covered === null ? letterMissing(c, null, "COVERAGE_UNKNOWN") : "Mark when you were down and the letter writes itself here.";
    el.letter.className = "letter blank";
    el.letter.replaceChildren(title, h("p", { class: "letter-empty", text: empty }));
    return;
  }
  const stampText = signed ? "Signed draft. Nothing has been sent." : "Trial, not signed. Nothing has been sent.";
  const paper = h("div", { class: "paper", tabindex: "0", role: "region", "aria-label": `Claim letter. ${stampText}` }, lines.map(letterLine));
  const copy = copyButton("Copy the text", `${signed ? "" : "TRIAL on a web page, not signed by the agent.\n"}${plainLetter(lines)}`);
  const left = plural(checks.length, "check", "checks");
  const old = el.letter.querySelector(".paper");
  const top = old ? old.scrollTop : 0;
  el.letter.className = `letter ${signed ? "signed" : "trial"}`;
  el.letter.replaceChildren(h("div", { class: "letter-head" }, title, h("p", { class: "letter-stamp", text: stampText })), paper,
    stage.options.flagsOnly
      ? h("p", { class: "letter-foot" }, button(`${left} still open before a person could send it`, () => { openCase(c.id, "board"); }, { class: "link" }))
      : h("div", { class: "letter-checks" }, h("h4", { text: `${left} still open before a person could send it` }), openChecks(checks), copy));
  paper.scrollTop = top;
}

// ---------------------------------------------------------------- the parts both stages share

function stageParts(stage) {
  const { c, el, name } = stage;
  const tries = canTry(c);
  el.draw = h("div", { id: `${name}-drawing`, class: "draw" });
  el.tag = h("p", { class: "trial-tag", hidden: true, text: "Trial, not signed" });
  el.all = button("", () => { stage.expanded = true; redraw(stage); }, { hidden: true });
  el.result = h("p", { class: "result", "aria-live": "polite" });
  el.back = button(c.seconds.customer !== null ? "Back to the signed result" : "Clear", () => { stage.fuse = false; setTrial(c, NO_TRIAL); }, { hidden: true });
  el.play = tries ? button("Play an example", () => playExample(stage)) : null;
  el.letter = tries ? h("section", { class: "letter blank" }) : null;
  el.note = null;
  el.log = null;
  el.spans = null;
  if (tries) bindLane(el.draw, () => ({ lay: stage.lay, spans: trialOf(c).spans }), (spans) => setSpans(c, spans));
  return el;
}
