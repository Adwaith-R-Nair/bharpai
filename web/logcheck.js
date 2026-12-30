// The buyer-log rule, for the in-page preview only. Same rule as src/bharpai/evidence.py:
// downtime is the time between two failed checks in a row, never across a gap longer than
// five minutes, and one log watches one target. A test (tests/test_logcheck.py) runs this
// file against the Python on random logs.
"use strict";

const LOG_GAP_MS = 300 * 1000;
const LOG_MAX_LINES = 20000;

function parseLog(text) {
  const probes = [];
  const lines = text.split(/\r?\n/);
  if (lines.length > LOG_MAX_LINES) return { error: `The preview takes at most ${LOG_MAX_LINES} lines.` };
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i].trim();
    if (!line || line.startsWith("#")) continue;
    const parts = line.split(",").map((part) => part.trim());
    if (parts.length !== 3 || (parts[2] !== "ok" && parts[2] !== "fail")) {
      return { error: `Line ${i + 1}: expected time,target,ok or fail.` };
    }
    // Only full UTC times, written like 2026-12-20T20:21:00Z.
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$/.test(parts[0])) {
      return { error: `Line ${i + 1}: the time must look like 2026-12-20T20:21:00Z.` };
    }
    const at = Date.parse(parts[0]);
    if (Number.isNaN(at)) return { error: `Line ${i + 1}: that time does not exist.` };
    if (probes.length && at < probes[probes.length - 1].at) return { error: `Line ${i + 1}: times go backwards.` };
    if (probes.length && parts[1] !== probes[0].target) {
      return { error: `Line ${i + 1}: a second target. One log watches one target.` };
    }
    probes.push({ at, target: parts[1], ok: parts[2] === "ok" });
  }
  return { probes };
}

function mergeSpans(spans) {
  const sorted = spans.filter(([a, b]) => b > a).sort((x, y) => x[0] - y[0]);
  const out = [];
  for (const [a, b] of sorted) {
    if (out.length && a <= out[out.length - 1][1]) out[out.length - 1][1] = Math.max(out[out.length - 1][1], b);
    else out.push([a, b]);
  }
  return out;
}

// Gaps are judged on the exact time, and only what is accepted is cut to whole seconds.
const wholeSecond = (ms) => Math.floor(ms / 1000) * 1000;

function logSpans(probes, onlyFailed) {
  const spans = [];
  for (let i = 0; i + 1 < probes.length; i += 1) {
    const next = probes[i + 1];
    if (next.at - probes[i].at > LOG_GAP_MS || (onlyFailed && (probes[i].ok || next.ok))) continue;
    spans.push([wholeSecond(probes[i].at), wholeSecond(next.at)]);
  }
  return mergeSpans(spans);
}

function intersectSpans(a, b) {
  const out = [];
  for (const [a0, a1] of mergeSpans(a)) {
    for (const [b0, b1] of mergeSpans(b)) {
      const lo = Math.max(a0, b0);
      const hi = Math.min(a1, b1);
      if (hi > lo) out.push([lo, hi]);
    }
  }
  return mergeSpans(out);
}

function subtractSpans(a, b) {
  const out = [];
  const cover = mergeSpans(b);
  for (const [start, end] of mergeSpans(a)) {
    let cursor = start;
    for (const [lo, hi] of cover) {
      if (hi <= cursor) continue;
      if (lo >= end) break;
      if (lo > cursor) out.push([cursor, lo]);
      cursor = Math.max(cursor, hi);
    }
    if (cursor < end) out.push([cursor, end]);
  }
  return out;
}

const spanSeconds = (spans) => spans.reduce((sum, [a, b]) => sum + Math.floor((b - a) / 1000), 0);

// flagged: [[startIso, endIso], ...], the windows the vendor's own status flags cover.
function checkLog(text, flagged) {
  const parsed = parseLog(text);
  if (parsed.error) return parsed;
  const windows = mergeSpans(flagged.map(([a, b]) => [Date.parse(a), Date.parse(b)]));
  const failing = intersectSpans(logSpans(parsed.probes, true), windows);
  const unwatched = subtractSpans(windows, logSpans(parsed.probes, false));
  return {
    checks: parsed.probes.length, failing_s: spanSeconds(failing), unwatched_s: spanSeconds(unwatched),
    failing: failing.map(([a, b]) => [new Date(a).toISOString().replace(".000Z", "Z"), new Date(b).toISOString().replace(".000Z", "Z")]),
  };
}

if (typeof module !== "undefined") module.exports = { checkLog, parseLog };
