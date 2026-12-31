// The claim letter, written in the browser while a visitor tries a log. The sentences are the
// ones in src/bharpai/clerk.py (claim_draft and before_filing) and the order of the checks is
// the one in src/bharpai/gate.py. tests/test_site_letter.py runs both on the same cases and
// compares them word for word, so when clerk.py changes, change the same line here.
// Nothing here can sign, change or send anything.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).letter = "3.0";

// Values that came from the visitor's log are wrapped in these two marks, so the page can
// highlight them. plainLetter takes them out again.
const LIVE = ["\u0001", "\u0002"];
const live = (value) => `${LIVE[0]}${value}${LIVE[1]}`;
const plainLetter = (lines) => lines.join("\n").replaceAll(LIVE[0], "").replaceAll(LIVE[1], "");

const letterMinutes = (seconds) => (Math.floor(seconds / 6) / 10).toFixed(1);

function letterUptime(periodSeconds, downSeconds) {
  // fmt_pct in sla.py: four decimals, rounded down, in whole numbers only.
  const whole = Math.floor(((periodSeconds - Math.min(downSeconds, periodSeconds)) * 1000000) / periodSeconds);
  return `${Math.floor(whole / 10000)}.${String(whole % 10000).padStart(4, "0")}`;
}

const letterWindows = (spans, limit = 12) => {
  const lines = spans.slice(0, limit).map(([a, b]) => live(`${isoOf(a)} to ${isoOf(b)}`));
  if (spans.length > limit) lines.push(`and ${spans.length - limit} more windows listed in the case data`);
  return lines;
};

const quoteOf = (c, key) => (c.quotes || []).find((q) => q.key === key) || null;

// Does this SLA ask for the buyer's own logs? The case file says so with the sentence that asks,
// or with the reason it gave.
const needsLogs = (c) => Boolean(quoteOf(c, "evidence")) || c.reasons.some((r) => r.code === "CUSTOMER_LOGS_REQUIRED");

// What the last signed decision held against this case. The gate shows only its first reason,
// so a doubt can wait behind "bring your logs" and stop the claim once the logs are there.
function doubtsOf(c, decision) {
  const body = decision && decision.body ? decision.body : {};
  return { exclusion: body.exclusion_risk === true, audience: body.audience_risk === true, unread: body.writeup_unread === true,
    couldAdd: body.writeup_unread === true || body.unread_could_add === true, archived: Boolean(c.sla_text && c.sla_text.source === "archive") };
}

// The first reason the gate would give if this log were the buyer's evidence.
function trialReason(c, account, doubts) {
  if (c.outcome === "REFUSED" && !c.reasons.some((r) => r.code.startsWith("CUSTOMER_"))) return c.reasons[0].code;
  if (c.covered === null) return "COVERAGE_UNKNOWN";
  if (!c.plan.declared) return "PLAN_UNKNOWN";
  if (countsRuns(c)) return "CUSTOMER_LOGS_REQUIRED";
  const over = (seconds) => seconds > c.seconds.allowance;
  const spans = caseSpans(c);
  const period = [[ms(c.period_start), ms(c.period_end)]];
  const met = Math.min(account.failing_s, c.seconds.broad);
  const reach = Math.max(spanSeconds(intersectSpans(account.raw, mergeSpans([...spans.flagged, ...spans.read]))), met);
  if (over(met)) {
    if (doubts.exclusion) return "EXCLUSION_RISK";
    if (doubts.audience) return "AUDIENCE_RISK";
    if (doubts.unread) return "WRITEUP_UNREAD";
    if (doubts.archived) return "SLA_ARCHIVED";
    return "CUSTOMER_EVIDENCE_CONFIRMS";
  }
  if (over(Math.min(met + account.unwatched_s, c.seconds.broad))) return "LOG_GAP";
  if (over(reach)) return "NARRATIVE_ONLY_WINDOW";
  const all = spanSeconds(mergeSpans([...spans.flagged, ...spans.read]));
  if (over(Math.min(reach + account.unwatched_all_s, all))) return "LOG_GAP";
  if (doubts.couldAdd && over(Math.max(spanSeconds(intersectSpans(account.raw, period)), reach) + account.dark_s)) return "WRITEUP_UNREAD";
  return "CUSTOMER_EVIDENCE_BELOW_THRESHOLD";
}

function letterCredit(c, seconds, tiers) {
  // The same three endings as claim_draft: a percentage, a hole in the table, or a formula.
  if (quoteOf(c, "formula")) return { kind: "formula" };
  if (!tiers) return { kind: "unknown" };
  const tier = tierFor(tiers, c.seconds.period, seconds);
  return tier ? { kind: "tier", pct: tier.credit_pct } : { kind: "gap" };
}

function claimDraft(c, account, credit, tenant) {
  // With no log yet every live value is left empty, and the page draws a blank there.
  const met = account ? Math.min(account.failing_s, c.seconds.broad) : 0;
  const mine = (text) => live(account ? text : "");
  const relied = countedIncidents(c).filter((i) => i.broad.length && (!account || intersectSpans(toMs(i.broad), account.meet).length));
  return [
    "DRAFT. Nothing has been sent. A person must review and send this.",
    "",
    `To: ${c.vendor_name} support`,
    `Subject: Service credit request, ${c.scope}, ${c.period}`,
    "",
    `We are a customer on the ${c.plan.required} plan (${tenant}). Under your SLA (${c.sla_url}) you commit to ${c.numbers.commitment_pct}% availability per ${c.period_kind}.`,
    `For ${c.period} our records show ${mine(`${letterMinutes(met)} minutes`)} of unavailability for ${c.scope}, inside windows your own status page reports. The allowance at ${c.numbers.commitment_pct}% is ${c.numbers.allowance_min} minutes.`,
    `That is an availability of ${mine(`${letterUptime(c.seconds.period, met)}%`)}.`,
    credit.kind === "tier" ? `Your published table gives a credit of ${mine(`${credit.pct}%`)} for that level.`
      : credit.kind === "gap" ? "Your published table has no row for that exact level. Please confirm the credit that applies."
        : "Your SLA sets the credit by formula. Please confirm the amount.",
    "",
    "Windows (UTC), each inside an incident on your status page:",
    ...(account ? letterWindows(account.meet) : [mine("")]).map((line) => `  ${line}`),
    "",
    "Status page incidents relied on:",
    ...relied.map((i) => `  ${i.name} (${i.link || i.id})`),
    ...(needsLogs(c) ? ["", "Our log files for these windows are attached."] : []),
  ];
}

// The agent can also see if a minute falls after the vendor posted a fix. The case file does not
// carry when each update was posted, so this page says that check is left.
const AFTER_FIX = "This page cannot see if some of these minutes fall after the vendor posted a fix. The agent checks that. Look at the incident page.";

function beforeFiling(c, credit, modelOn) {
  const checks = ["Check the listed windows against your own records. The agent has not seen your contract."];
  const notice = quoteOf(c, "notice");
  if (notice) checks.push(`The SLA also asks for notice: "${notice.text}". Confirm you gave it in time.`);
  checks.push(modelOn ? "The agent read the vendor's write-ups for these incidents and found no stated outside cause and no free-plan-only audience. Read them yourself as well."
    : "The agent did not read the vendor's write-ups in this run. Read them for causes the SLA excludes and for who was affected.");
  const exclusion = quoteOf(c, "cause_exclusion");
  if (exclusion) checks.push(`The SLA excludes some causes: "${exclusion.text}".`);
  checks.push(AFTER_FIX);
  if (!c.history_complete) checks.push("The agent's copy of the vendor's feed does not reach back to the start of this period, or the feed could not be read on this run. The totals may be low.");
  if (credit.kind === "gap") checks.push("Your availability falls between two rows of the vendor's credit table. Ask the vendor which row applies.");
  const expired = c.incidents.filter((i) => i.expired).length;
  if (expired) checks.push(`${expired} earlier incident(s) in this period are past their own deadline and are left out of this draft.`);
  if (c.period_open) checks.push("The period is still open. If more downtime is flagged the numbers will change.");
  return checks;
}

// Why there is no letter, in one line that says what is missing.
function letterMissing(c, account, reason) {
  const need = `${group(c.numbers.allowance_min)} minutes`;
  return {
    COVERAGE_UNKNOWN: () => `No letter yet. First a person must confirm that ${c.vendor_name}'s SLA covers ${c.scope === "Unattributed" ? "this incident" : scopeName(c.scope)}.`,
    PLAN_UNKNOWN: () => `No letter yet. First confirm that you are on the ${c.plan.required} plan.`,
    EXCLUSION_RISK: () => `No letter yet. The minutes are enough, but ${c.vendor_name} blames a cause its SLA leaves out. A person must check that first.`,
    AUDIENCE_RISK: () => `No letter yet. The minutes are enough, but ${c.vendor_name} says this hit free plans. Check that it reached you.`,
    WRITEUP_UNREAD: () => `No letter yet. ${c.vendor_name}'s write-up has not been read, and it could change the answer.`,
    SLA_ARCHIVED: () => `No letter yet. The SLA text is an archived copy. Check it against ${c.vendor_name}'s live page first.`,
    LOG_GAP: () => `No letter yet. This log was not watching for ${minutesOf(account.unwatched_s || account.unwatched_all_s)} minutes that matter here.`,
    NARRATIVE_ONLY_WINDOW: () => "No letter yet. The missing minutes are only in the write-up, where a model read them. A person must check them first.",
    CUSTOMER_EVIDENCE_BELOW_THRESHOLD: () => `No letter. It needs ${c.seconds.allowance ? `more than ${need}` : "some minutes"} inside ${c.vendor_name}'s flags. This log shows ${minutesOf(account.failing_s)}.`,
  }[reason]?.() || `No letter. ${reasonText(reason, c)}`;
}

// { lines, checks } when the log is enough, { missing } when it is not.
function trialLetter(c, account, facts) {
  if (!account || account.error || !account.checks) return null;
  const reason = trialReason(c, account, facts.doubts);
  if (reason !== "CUSTOMER_EVIDENCE_CONFIRMS") return { reason, missing: letterMissing(c, account, reason) };
  const credit = letterCredit(c, Math.min(account.failing_s, c.seconds.broad), facts.tiers);
  if (credit.kind === "unknown") return { reason, missing: `No letter. ${c.vendor_name}'s credit table could not be checked on this page.` };
  return { reason, lines: claimDraft(c, account, credit, facts.tenant), checks: beforeFiling(c, credit, facts.modelOn) };
}

// The same letter with blanks where a log would speak, for before anyone has tried one. null
// when a person must settle something first, because then no log could fill it.
function blankLetter(c, facts) {
  if (c.outcome !== "EVIDENCE_REQUEST" || c.covered !== true || countsRuns(c)) return null;
  const credit = letterCredit(c, 0, facts.tiers);
  if (credit.kind === "unknown") return null;
  return claimDraft(c, null, credit.kind === "formula" ? credit : { kind: "tier", pct: "" }, facts.tenant);
}
