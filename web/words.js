// The page's own wording, by code. The data files also carry sentences, but this page builds
// its own from the numbers so that every view says the same thing in the same plain words.
// tests/test_site_words.py fails if the gate or the reader gains a code with no words here.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).words = "2.1";

const OUTCOME_WORDS = {
  CLAIM_READY: "Ready to file",
  EVIDENCE_REQUEST: "Evidence needed",
  REFUSED: "Refused",
};

const REASON_WORDS = {
  CUSTOMER_LOGS_REQUIRED: "The SLA asks for your own logs.",
  COVERAGE_UNKNOWN: "We cannot tell if the SLA covers this part. A person must confirm.",
  LOG_GAP: "The log was not watching for all of it. The missed time could matter.",
  NARRATIVE_ONLY_WINDOW: "The minutes that matter appear only in the write-up. A person must check them.",
  BREACH_ONLY_AT_UPPER_BOUND: "It is only enough if slow or partly broken minutes count. Your logs decide.",
  CUSTOMER_EVIDENCE_CONFIRMS: "The log and the vendor's flags agree, past the allowance.",
  ADMITTED_BREACH: "The vendor's major outage flags alone pass the allowance.",
  EXCLUSION_RISK: "The vendor blames a cause the SLA leaves out.",
  AUDIENCE_RISK: "The write-up says it hit a group that may not include you.",
  WRITEUP_UNREAD: "The write-up was not read, or a doubt in it could not be checked.",
  PLAN_UNKNOWN: "Tell us your plan.",
  PERIOD_OPEN: "The month is not over. Totals can still grow.",
  TIER_GAP: "The vendor's credit table has no row for this uptime.",
  FORMULA_CREDIT: "The credit needs your own traffic figures.",
  NOTICE_REQUIRED: "The SLA has its own notice step. Confirm you met it.",
  SLA_ARCHIVED: "The SLA text is an archived copy. The live page did not load.",
  NOT_COVERED_SERVICE: "The SLA does not cover this part of the product.",
  CLAUSE_UNVERIFIED: "Can't check: we could not read this SLA, so we won't guess.",
  BELOW_THRESHOLD: "Even all of it fits inside the allowance.",
  INCOMPLETE_HISTORY: "We do not hold the whole period, so the total is not known.",
  DEADLINE_PASSED: "The last day to ask has passed.",
  PLAN_NOT_COVERED: "The SLA is for a different plan.",
  CUSTOMER_EVIDENCE_BELOW_THRESHOLD: "The log shows less downtime than the allowance.",
};

// Refusals and requests, short enough to follow a count: "9 not covered by the SLA".
const SHORT_WORDS = {
  NOT_COVERED_SERVICE: "not covered by the SLA", CLAUSE_UNVERIFIED: "where we could not read the SLA",
  BELOW_THRESHOLD: "inside the allowance", INCOMPLETE_HISTORY: "with missing history",
  DEADLINE_PASSED: "past the last day to ask", PLAN_NOT_COVERED: "for another plan",
  CUSTOMER_EVIDENCE_BELOW_THRESHOLD: "where the log shows too little",
  CUSTOMER_LOGS_REQUIRED: "waiting for your logs", COVERAGE_UNKNOWN: "where a person must confirm the SLA covers it",
  BREACH_ONLY_AT_UPPER_BOUND: "where your logs decide if slow minutes count",
  LOG_GAP: "where the log was not watching", SLA_ARCHIVED: "resting on an archived SLA",
};

// Would bringing a log help? Shown under each refusal's drawing.
const REFUSAL_HELP = {
  DEADLINE_PASSED: "A log would not change this.",
  NOT_COVERED_SERVICE: "A log would not change this.",
  CLAUSE_UNVERIFIED: "No log helps until we can read the SLA. The next run tries again.",
  BELOW_THRESHOLD: "Even all of it fits inside the allowance.",
  INCOMPLETE_HISTORY: "We do not hold the whole period.",
  PLAN_NOT_COVERED: "A log would not change this.",
  CUSTOMER_EVIDENCE_BELOW_THRESHOLD: "The log shows less than the allowance.",
};

// Plain words for the reader's veto codes. The codes themselves come from reader.py.
const VETO_WORDS = {
  QUOTE_NOT_IN_SOURCE: "the quoted words are not in the vendor's text",
  TIME_NOT_IN_QUOTE: "the clock time is not written in the quote",
  DATE_NOT_IN_QUOTE: "the quote names a different day",
  OUT_OF_RANGE: "the window falls outside the incident",
  BAD_TIME: "the times could not be read, or the window runs backwards",
  BAD_SHAPE: "the answer was not in the agreed shape",
};

const KIND_WORDS = {
  RUN_STARTED: "Run started", RUN_FINISHED: "Run finished", CLAUSE_CHECK: "SLA page checked",
  FEED: "Status page read", SNAPSHOT: "Incident copy kept", READING: "Write-up read",
  VETO: "Quote rejected", DECISION: "Decision", INVESTIGATION: "Investigated",
  READING_FAILED: "Write-up not read", CASE_CLOSED: "Case closed", UNREAD: "Write-ups still open",
};

function reasonText(code, c) {
  if (code === "CUSTOMER_LOGS_REQUIRED" && c && countsRuns(c)) return `The SLA counts your own ${unitWords(c)}, not minutes. Only your records can show them.`;
  if (code === "PERIOD_OPEN" && c) {
    const kind = c.period_kind === "quarter" ? "quarter" : "month";
    // The decision may be older than the reader's clock.
    return c.period_end && ms(c.period_end) <= Date.now() ? `The ${kind} was not over at the last run. The next run decides on the full ${kind}.` : `The ${kind} is not over. Totals can still grow.`;
  }
  return REASON_WORDS[code] || `This code has no plain wording yet: ${code}.`;
}

const scopeName = (scope) => (scope === "Unattributed" ? "No product named" : scope);
const logOwner = (c) => (c.sample ? "the sample log" : "your log");
const upperFirst = (text) => text.charAt(0).toUpperCase() + text.slice(1);
// Some SLAs count something other than minutes. Then no minutes, ours or yours, can settle it.
const countsRuns = (c) => Boolean(c.measured_in) && c.measured_in !== "minutes";
const unitWords = (c) => ({ executions: "runs", transactions: "storage transactions" }[c.measured_in] || "own records");
const countsText = (c) => `${c.vendor_name} counts your ${{ executions: "runs that gave no output within five minutes", transactions: "storage transactions that failed" }[c.measured_in] || "own records"}, not minutes.`;

// What the vendor's own account comes to, in one sentence.
function flaggedText(c) {
  const n = c.numbers;
  if (c.seconds.broad > 0) {
    return `${c.vendor_name} flagged ${group(n.broad_min)} minutes${c.scope === "Unattributed" ? " without naming the product" : ""}.`;
  }
  return `${c.vendor_name}'s status page flagged no minutes here. Its write-up describes ${group(n.upper_min)}.`;
}

const allowText = (c) => (c.seconds.allowance > 0 ? `Its SLA allows ${group(c.numbers.allowance_min)}.` : "Its SLA allows none.");

// The verdict: two or three short sentences built from the case's numbers.
function verdictText(c, now) {
  const v = c.vendor_name;
  const flagged = flaggedText(c);
  const allow = allowText(c);
  const code = c.reasons.length ? c.reasons[0].code : "";
  const write = {
    CUSTOMER_LOGS_REQUIRED: () => (countsRuns(c)
      ? `${flagged} But minutes cannot settle this one. ${countsText(c)} These windows only show where to look.`
      : `${flagged} ${allow} It also asks for your own logs, and there are none yet.`),
    COVERAGE_UNKNOWN: () => `${flagged} ${allow} But we cannot tell if the SLA covers ${c.scope === "Unattributed" ? "it" : scopeName(c.scope)}. A person must confirm that first.`,
    LOG_GAP: () => `${flagged} ${upperFirst(logOwner(c))} was not watching for ${group(c.numbers.unwatched_min || "some")} minutes that matter here. The agent will not call that uptime.`,
    CUSTOMER_EVIDENCE_CONFIRMS: () => `${upperFirst(logOwner(c))} and ${v}'s flags agree on ${group(c.numbers.defensible_min)} minutes. ${allow} A person reads the draft and sends it.`,
    ADMITTED_BREACH: () => `${v}'s major outage flags alone come to ${group(c.numbers.strict_min)} minutes. ${allow} A person reads the draft and sends it.`,
    NOT_COVERED_SERVICE: () => `${flagged} But its SLA does not cover ${scopeName(c.scope)}, so there is nothing to claim.`,
    CLAUSE_UNVERIFIED: () => `Can't check: we could not read this SLA, so we won't guess. ${flagged} The signed outcome is a refusal until the SLA can be read.`,
    BELOW_THRESHOLD: () => `${flagged} ${allow} Even all of it fits inside, so there is nothing to claim.`,
    INCOMPLETE_HISTORY: () => `${flagged} We do not hold the whole period, so we cannot say if the promise was kept.`,
    DEADLINE_PASSED: () => `${flagged} ${allow} But the last day to ask was ${dayFull(ms(c.deadline))}, ${span(ms(c.deadline), now)} ago.`,
    PLAN_NOT_COVERED: () => `${flagged} But the SLA is for the ${c.plan.required} plan, and this buyer is on ${c.plan.declared}.`,
    CUSTOMER_EVIDENCE_BELOW_THRESHOLD: () => `${upperFirst(logOwner(c))} shows ${group(c.numbers.customer_min)} minutes inside ${v}'s flags. ${allow} That is not enough.`,
    SLA_ARCHIVED: () => `${flagged} We read an archived copy of the SLA, because the live page did not load.${countsRuns(c) ? ` ${countsText(c)}` : ` ${allow}`}`,
  }[code];
  return write ? write() : `${flagged} ${allow} ${reasonText(code, c)}`;
}

// The words that replace the allowance on a refused drawing.
function refusalTag(c) {
  const code = c.reasons.length ? c.reasons[0].code : "";
  return {
    DEADLINE_PASSED: () => "No claim: the last day to ask has passed",
    NOT_COVERED_SERVICE: () => `This SLA does not cover ${scopeName(c.scope)}`,
    CLAUSE_UNVERIFIED: () => "Can't check: SLA not read",
    INCOMPLETE_HISTORY: () => "Part of this period is missing",
    PLAN_NOT_COVERED: () => `This SLA is for the ${c.plan.required} plan`,
  }[code]?.() || "";
}

// "9 not covered by the SLA, 8 past the last day to ask"
function tallyReasons(cases) {
  const counts = new Map();
  for (const c of cases) {
    const code = c.reasons.length ? c.reasons[0].code : "";
    const words = SHORT_WORDS[code] || "for another reason";
    counts.set(words, (counts.get(words) || 0) + 1);
  }
  return [...counts].sort((a, b) => b[1] - a[1]).map(([words, n]) => `${n} ${words}`).join(", ");
}

if (typeof module !== "undefined") module.exports = { REASON_WORDS, VETO_WORDS, SHORT_WORDS, REFUSAL_HELP };
