// The first screen: one real case, drawn live. Which one is a rule, not a choice of ours.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).first = "3.0";

function firstCase(cases, now) {
  // A case that waits only for the buyer's own logs: open, past the allowance, counted in minutes.
  // Of those, the one with the fewest outages to look at, then the nearest last day.
  const only = cases.filter((c) => c.outcome === "EVIDENCE_REQUEST" && !countsRuns(c) && c.seconds.broad > c.seconds.allowance
    && c.deadline && ms(c.deadline) > now && c.reasons.every((r) => r.code === "CUSTOMER_LOGS_REQUIRED" || r.code === "PERIOD_OPEN"));
  const outages = (c) => panelsFor(caseSpans(c).flagged).length;
  return only.sort((a, b) => outages(a) - outages(b) || ms(a.deadline) - ms(b.deadline))[0] || cases[0] || null;
}

function firstFacts(c) {
  // "On 20 Dec Vercel flagged 190.1 minutes. Its SLA allows 4.4. It also wants to see your own logs."
  const flagged = caseSpans(c).flagged;
  const days = [...new Set(flagged.flat().map(dayMonth))];
  const when = days.length === 1 ? ` on ${part(flagged[0][0], { day: "numeric", month: "long" })}` : days.length ? ` in ${periodName(c).replace(/ \d{4}$/, "")}` : "";
  if (!flagged.length || c.outcome === "REFUSED") return verdictText(c, Date.now());
  const rest = c.reasons[0].code === "CUSTOMER_LOGS_REQUIRED" && !countsRuns(c) ? " It also asks for your own logs." : c.outcome === "CLAIM_READY" ? ` ${upperFirst(logOwner(c))} agrees with ${group(c.numbers.defensible_min)} of them.` : "";
  const outages = panelsFor(flagged).length;
  const drawn = outages > FIRST_PANELS ? ` Drawn: the ${FIRST_PANELS} longest of ${outages}.` : "";
  return `${c.vendor_name} flagged ${group(c.numbers.broad_min)} minutes${when}. ${countsRuns(c) ? countsText(c) : allowText(c)}${rest}${drawn}`;
}

function renderFirst() {
  const host = $("first");
  const c = firstCase(shownCases(), Date.now());
  first.c = c;
  host.hidden = !c;
  if (!c) return;
  first.options.lane = () => Math.max(70, Math.min(100, Math.round((window.innerHeight - 548) / 2.5)));
  const el = stageParts(first);
  const total = state.data.cases.length;
  const worked = workedCase(state.data.cases);
  host.replaceChildren(
    h("div", { class: "live-head" }, h("h2", { text: `${c.vendor_name}, ${scopeName(c.scope)}` }), h("p", { class: "live-facts", text: firstFacts(c) }),
      h("p", { class: "made-up", text: c.sample ? "Real outage. Made-up buyer, scripted log." : "Real outage. Made-up buyer." })),
    h("div", { class: "draw-wrap" }, el.tag, el.draw),
    h("div", { class: "live-under" }, h("div", null, el.result, h("div", { class: "actions" }, el.play,
      button(`See all ${total} cases`, () => { goTo($("board-section")); $("board").querySelector(".hit[tabindex='0']")?.focus({ preventScroll: true }); }), worked ? button("Watch the agent work", () => openWorked(worked), { class: "link" }) : null, el.back)), moneyPanel(first)),
    ...(el.letter ? [el.letter] : []));
  if (el.play) el.play.className = "primary";
  redraw(first);
}
