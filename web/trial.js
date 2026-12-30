// Trying a log against a case. Dragging, typing and pasting all end up as the same log text,
// and the rule in logcheck.js reads that text. A trial never changes the signed outcome.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).trial = "2.0";

const TRIAL_TARGET = "https://your-app.example/health";
const canTry = (c) => c.outcome !== "REFUSED" && !countsRuns(c) && c.incidents.some((i) => i.broad.length || i.narrative.length);

function readTrial(c, panels, trial) {
  // Dragged stretches are written out as a log first, so there is one rule and one input.
  if (!trial || (!trial.text && !trial.spans.length)) return null;
  const text = trial.text || logFromSpans(panels, trial.spans, TRIAL_TARGET);
  const flagged = flaggedWindows(c);
  const result = checkLog(text, flagged);
  if (result.error) return { error: result.error, text };
  const { probes } = parseLog(text);
  const watched = logSpans(probes, false);
  const windows = toMs(flagged);
  const both = mergeSpans([...windows, ...caseSpans(c).read]);
  const period = [[ms(c.period_start), ms(c.period_end)]];
  return { trial: true, unwatched_all_s: spanSeconds(subtractSpans(both, watched)), dark_s: spanSeconds(subtractSpans(period, watched)), text, checks: result.checks, failing_s: result.failing_s, unwatched_s: result.unwatched_s,
    raw: logSpans(probes, true), meet: toMs(result.failing), watched, missed: subtractSpans(windows, watched) };
}

function exampleSpan(c) {
  // A made-up outage inside the first flagged window, long enough to pass the allowance if it can.
  const spans = caseSpans(c);
  const [from, to] = [...(spans.flagged.length ? spans.flagged : spans.read)].sort((a, b) => (b[1] - b[0]) - (a[1] - a[0]))[0];
  const whole = Math.ceil(from / MINUTE) * MINUTE;
  const length = Math.min(to - whole, Math.max(25 * MINUTE, c.seconds.allowance * 1500));
  const start = whole + Math.min(6 * MINUTE, Math.max(0, to - whole - length));
  const snapped = Math.ceil(start / MINUTE) * MINUTE;
  return [snapped, Math.max(snapped + MINUTE, Math.floor((start + length) / MINUTE) * MINUTE)];
}

function trialWords(c, account) {
  if (!account) return "";
  if (account.error) return `That log was not accepted. ${account.error} A bad log is rejected whole.`;
  if (!account.checks) return "No checks to read yet.";
  const met = account.failing_s;
  const out = [];
  if (c.reasons.some((r) => r.code === "COVERAGE_UNKNOWN")) {
    out.push(`A log is not the first thing missing. Confirm ${c.scope === "Unattributed" ? "this incident" : scopeName(c.scope)} is inside the SLA.`);
  }
  if (!met && account.raw.length) {
    out.push(intersectSpans(account.raw, caseSpans(c).read).length ? "Time the model read cannot carry a claim. Only the vendor's own flags can." : `None of your down time meets a window ${c.vendor_name} flagged.`);
  } else {
    const allowed = `the ${group(c.numbers.allowance_min)} allowed`;
    if (!c.seconds.allowance && met) out.push(`${minutesOf(met)} minutes agree, and this SLA allows none. On minutes alone, that is enough.`);
    else if (met > c.seconds.allowance) out.push(`${minutesOf(met)} minutes agree, past ${allowed}. On minutes alone, that is enough.`);
    else out.push(`${minutesOf(met)} minutes agree. It takes more than ${allowed}.`);
  }
  const inRead = intersectSpans(account.raw, caseSpans(c).read);
  if (met && inRead.length) out.push(`Another ${minutesOf(spanMs(inRead) / 1000)} meet only what the model read, and that cannot carry a claim.`);
  if (account.unwatched_s) out.push(`Your log was not watching for ${minutesOf(account.unwatched_s)} flagged minutes.`);
  return out.join(" ");
}

// ---------------------------------------------------------------- dragging

// Pointer work on the lane. `get` returns { lay, spans }, `set(spans, done)` redraws.
function bindLane(host, get, set) {
  let drag = null;
  const local = (event) => {
    const box = host.getBoundingClientRect();
    return { x: event.clientX - box.left, y: event.clientY - box.top };
  };
  const rowAt = (lay, y) => lay.rows.find((row) => y >= row.axis && y <= row.bottom + 4);
  const snap = (at) => Math.round(at / MINUTE) * MINUTE;
  const hit = (lay, row, spans, x) => {
    // Near an edge: resize. Inside: move. Elsewhere: a new stretch.
    for (let i = 0; i < spans.length; i += 1) {
      for (const p of piecesOn(row, [spans[i]])) {
        if (Math.abs(x - p.x) < 9 && p.a === spans[i][0]) return { i, part: "start" };
        if (Math.abs(x - p.x - p.w) < 9 && p.b === spans[i][1]) return { i, part: "end" };
        if (x > p.x && x < p.x + p.w) return { i, part: "move" };
      }
    }
    return null;
  };
  const cursor = (lay, row, x) => {
    const svg = host.querySelector("svg.drawing");
    svg?.querySelector(".cursor")?.remove();
    if (!row || !svg) return;
    const panel = panelAt(row.panels, x);
    if (x < panel.x - 6 || x > panel.x + panel.w + 6) return;
    const at = snap(timeIn(panel, x));
    const cx = xIn(panel, at);
    svg.append(s("g", { class: "cursor" }, s("line", { x1: cx, x2: cx, y1: row.top, y2: row.bottom }),
      s("rect", { x: cx - 22, y: row.axis + 6, width: 44, height: 21 }),
      s("text", { class: "clock", x: cx, y: row.axis + 21, "text-anchor": "middle", text: clock(at) })));
  };
  host.addEventListener("pointerdown", (event) => {
    const { lay, spans } = get();
    if (!lay || event.button) return;
    const { x, y } = local(event);
    const row = rowAt(lay, y);
    if (!row || x < lay.size.label - 8) return;
    const at = snap(timeIn(panelAt(row.panels, x), x));
    const found = hit(lay, row, spans, x);
    drag = found ? { ...found, row, at, before: spans.map((p) => [...p]) }
      : { i: spans.length, part: "new", row, at, before: [...spans.map((p) => [...p]), [at, at]] };
    host.setPointerCapture(event.pointerId);
    host.classList.add("dragging");
    event.preventDefault();
  });
  host.addEventListener("pointermove", (event) => {
    const { lay, spans } = get();
    if (!lay) return;
    const { x, y } = local(event);
    if (!drag) {
      const row = rowAt(lay, y);
      const found = row && x >= lay.size.label ? hit(lay, row, spans, x) : null;
      host.dataset.hover = !row || x < lay.size.label ? "" : !found ? "new" : found.part === "move" ? "move" : "edge";
      cursor(lay, host.dataset.hover ? row : null, x);
      return;
    }
    const row = rowAt(lay, y) || drag.row;
    const at = snap(timeIn(panelAt(row.panels, x), x));
    const next = drag.before.map((p) => [...p]);
    const own = next[drag.i];
    if (drag.part === "start") next[drag.i] = [Math.min(at, own[1] - MINUTE), own[1]];
    else if (drag.part === "end") next[drag.i] = [own[0], Math.max(at, own[0] + MINUTE)];
    else if (drag.part === "move") next[drag.i] = own.map((edge) => edge + at - drag.at);
    else next[drag.i] = [Math.min(drag.at, at), Math.max(drag.at, at)];
    set(next.filter(([a, b]) => b > a), false);
    cursor(get().lay, row, x);
  });
  const finish = () => {
    if (!drag) return;
    drag = null;
    host.classList.remove("dragging");
    set(mergeSpans(get().spans), true);
  };
  host.addEventListener("pointerup", finish);
  host.addEventListener("pointercancel", finish);
  host.addEventListener("pointerleave", () => { if (!drag) cursor(null, null, 0); });
}

// ---------------------------------------------------------------- money, only as arithmetic

// Which published row fits this much downtime. null when we hold no table for this vendor.
function creditFor(c, seconds, tiers) {
  if (!tiers || seconds <= c.seconds.allowance) return null;
  return tierFor(tiers, c.seconds.period, seconds);
}

const uptimeText = (c, seconds) => `${(Math.floor((1 - seconds / c.seconds.period) * 1000000) / 10000).toFixed(4)}%`;
const money = (value) => group(value.toFixed(2).replace(/\.00$/, ""));

function readBill(text) {
  const clean = String(text || "").replace(/[,\s]/g, "");
  return /^\d{1,9}(\.\d{1,2})?$/.test(clean) && Number(clean) > 0 ? Number(clean) : 0;
}

// One line of arithmetic on the visitor's own number, or the reason there is none.
function moneyWords(c, account, bill, tiers) {
  const signed = c.outcome === "CLAIM_READY" && !(account && account.trial);
  const seconds = account && !account.error ? (account.trial ? account.failing_s : c.seconds.customer || 0) : 0;
  const credit = signed ? c.numbers.credit_pct : creditFor(c, seconds, tiers)?.credit_pct ?? null;
  if (!seconds) return `${c.vendor_name}'s published credit for your downtime shows here.`;
  if (credit === null) {
    return seconds <= c.seconds.allowance ? "Inside the allowance, so no credit is owed."
      : `At ${uptimeText(c, seconds)} uptime, ${c.vendor_name}'s published table has no row. The vendor must say what applies.`;
  }
  const row = `${minutesOf(seconds)} minutes down is ${uptimeText(c, seconds)} uptime. ${c.vendor_name}'s table gives ${credit}%.`;
  return bill ? `${row} ${credit}% of ${money(bill)} is ${money(bill * credit / 100)}. That is arithmetic, not an offer.` : `${row} Type your bill to see the sum.`;
}

// The most the visitor's own bills could bring back, one bill per vendor and period.
function mostBack(cases, bills, tiersOf) {
  const best = new Map();
  const without = new Set();
  for (const c of cases) {
    const bill = bills[c.vendor];
    if (c.outcome === "REFUSED" || !bill || countsRuns(c)) continue;
    const tiers = tiersOf(c.vendor);
    if (!tiers) { without.add(c.vendor_name); continue; }
    const pct = c.outcome === "CLAIM_READY" ? c.numbers.credit_pct : creditFor(c, c.seconds.broad, tiers)?.credit_pct;
    if (!pct) continue;
    const key = `${c.vendor} ${c.period}`;
    best.set(key, Math.max(best.get(key) || 0, bill * pct / 100));
  }
  return { total: [...best.values()].reduce((a, b) => a + b, 0), periods: best.size, without: [...without] };
}

if (typeof module !== "undefined") module.exports = { readBill };
