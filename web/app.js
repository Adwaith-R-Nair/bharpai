// Bharpai dashboard. Static: reads files the scheduled run committed, calls nothing else.
// Everything from a vendor feed is untrusted text, so it only ever reaches the page
// through textContent. No innerHTML anywhere in this file.
"use strict";

const OUTCOME_WORDS = {
  CLAIM_READY: "Ready to file",
  EVIDENCE_REQUEST: "Evidence needed",
  REFUSED: "Refused",
};
const state = { summary: null, cases: [], ledger: [], keys: {}, outcome: "", vendor: "", open: "",
  base: "data", buyers: [], buyer: "", heldout: null };

// ---------------------------------------------------------------- small helpers

function h(tag, props, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key === "on") for (const [name, fn] of Object.entries(value)) el.addEventListener(name, fn);
    else el.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

function safeLink(url, label) {
  // Feed links are untrusted. Only plain https links become anchors.
  if (typeof url === "string" && url.startsWith("https://")) {
    return h("a", { href: url, rel: "noopener noreferrer" }, label);
  }
  return document.createTextNode(label);
}

const $ = (id) => document.getElementById(id);
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

function utc(isoText, withDate = true) {
  if (!isoText) return "";
  const d = new Date(isoText);
  const day = d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  const time = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
  return withDate ? `${day}, ${time} UTC` : `${time} UTC`;
}

function ago(isoText) {
  const minutes = Math.round((Date.now() - new Date(isoText).getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${plural(minutes, "minute", "minutes")} ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `${plural(hours, "hour", "hours")} ago`;
  return `${Math.round(hours / 24)} days ago`;
}

const minutesText = (value) => `${value} min`;

// ---------------------------------------------------------------- ledger verification

const hex = (buffer) => Array.from(new Uint8Array(buffer), (b) => b.toString(16).padStart(2, "0")).join("");
const fromHex = (text) => new Uint8Array(text.match(/../g).map((pair) => parseInt(pair, 16)));
const fromB64 = (text) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));

async function verifyLedger(receipts, trusted) {
  // Same rule as `python -m bharpai verify`: hash = sha256(prev + "\n" + payload),
  // signature = Ed25519 over the 32 raw hash bytes, every receipt linked to the one before.
  const encoder = new TextEncoder();
  if (!receipts.length) return { ok: false, at: 0, why: "the ledger holds no receipts" };
  if (!Object.keys(trusted).length) return { ok: false, at: 0, why: "no public key is published to check against" };
  let signatures = true;
  const keys = {};
  for (const [id, publicKey] of Object.entries(trusted)) {
    try {
      keys[id] = await crypto.subtle.importKey("raw", fromB64(publicKey), { name: "Ed25519" }, false, ["verify"]);
    } catch (err) {
      // Only a browser with no Ed25519 at all may skip signatures, and the page says so.
      // A key that will not load for any other reason is a failure, not a pass.
      if (err && err.name === "NotSupportedError") { signatures = false; break; }
      return { ok: false, at: 0, why: `published key ${id} cannot be read` };
    }
  }
  let prev = "0".repeat(64);
  for (let i = 0; i < receipts.length; i += 1) {
    const r = receipts[i];
    if (r.seq !== i + 1) return { ok: false, at: i + 1, why: "the sequence number is wrong" };
    if (r.prev !== prev) return { ok: false, at: i + 1, why: "it does not link to the receipt before it" };
    const digest = hex(await crypto.subtle.digest("SHA-256", encoder.encode(`${r.prev}\n${r.payload}`)));
    if (digest !== r.hash) return { ok: false, at: i + 1, why: "its contents do not match its hash" };
    if (signatures) {
      const key = keys[r.key];
      if (!key) return { ok: false, at: i + 1, why: "it is signed by a key this project does not publish" };
      let good = false;
      try {
        good = await crypto.subtle.verify({ name: "Ed25519" }, key, fromB64(r.sig), fromHex(r.hash));
      } catch (err) {
        good = false;
      }
      if (!good) return { ok: false, at: i + 1, why: "its signature is not valid" };
    }
    prev = r.hash;
  }
  return { ok: true, count: receipts.length, signatures, head: prev };
}

async function crossCheck(receipts, result) {
  // The chain shows nothing was changed. These checks tie the rest of the page to it:
  // the ledger ends where the run summary says, the case file is the one the last run
  // signed a hash of, and every outcome shown is the one signed.
  const recorded = state.summary.ledger || {};
  if (recorded.receipts !== result.count || recorded.head !== result.head) {
    return `the ledger ends at receipt ${result.count}, but the run summary names receipt ${recorded.receipts}`;
  }
  const last = JSON.parse(receipts[receipts.length - 1].payload);
  if (last.kind !== "RUN_FINISHED") return "the ledger stops in the middle of a run";
  if (!last.body.cases_sha256) return "the last run did not sign the case file";
  const digest = hex(await crypto.subtle.digest("SHA-256", state.casesBytes));
  if (digest !== last.body.cases_sha256) return "the case file on this page is not the one the last run signed";
  const shown = {};
  for (const c of state.cases) shown[c.outcome] = (shown[c.outcome] || 0) + 1;
  for (const [outcome, count] of Object.entries(state.summary.counts || {})) {
    if ((shown[outcome] || 0) !== count) return `the summary counts ${count} ${outcome} cases, but the case file holds ${shown[outcome] || 0}`;
  }
  const signed = {};
  for (const receipt of receipts) {
    if (!receipt.payload.includes('"kind":"DECISION"')) continue;
    const payload = JSON.parse(receipt.payload);
    if (payload.kind === "DECISION") signed[payload.body.case] = { seq: receipt.seq, outcome: payload.body.outcome };
  }
  for (const c of state.cases) {
    const last = signed[c.id];
    if (!last) return `case ${c.id} is on the page but has no signed decision`;
    if (last.outcome !== c.outcome || last.seq !== c.receipt) {
      return `case ${c.id} is shown as ${c.outcome}, but receipt ${last.seq} signed ${last.outcome}`;
    }
  }
  return "";
}

async function runVerification(receipts, note) {
  const status = $("verify-status");
  status.dataset.state = "";
  status.textContent = "Checking the ledger in your browser.";
  const started = performance.now();
  const result = await verifyLedger(receipts, state.keys);
  const mismatch = result.ok ? await crossCheck(receipts, result) : "";
  const ms = Math.round(performance.now() - started);
  if (result.ok && !mismatch) {
    status.dataset.state = "ok";
    const tied = "The case file matches the hash the last run signed, and every outcome matches its receipt.";
    status.textContent = result.signatures
      ? `All ${result.count} receipts link up and carry a valid Ed25519 signature. ${tied} Checked in your browser in ${ms} ms.`
      : `All ${result.count} receipts link up. ${tied} Your browser cannot check Ed25519 signatures, so run the verify command for those.`;
  } else if (result.ok) {
    status.dataset.state = "bad";
    status.textContent = `The receipts link up, but ${mismatch}.`;
  } else {
    status.dataset.state = "bad";
    status.textContent = result.at
      ? `${note || "Ledger broken."} Receipt ${result.at} fails: ${result.why}.`
      : `Ledger not verified: ${result.why}.`;
  }
}

function renderCost() {
  // Every model call leaves a signed READING receipt with its token counts and time.
  const calls = [];
  let bytes = 0;
  for (const receipt of state.ledger) {
    bytes += receipt.payload.length;
    if (!receipt.payload.includes('"kind":"READING"')) continue;
    const payload = JSON.parse(receipt.payload);
    if (payload.kind === "READING") calls.push(payload.body);
  }
  const sum = (field) => calls.reduce((total, call) => total + (call[field] || 0), 0);
  const times = calls.map((call) => call.ms || 0).sort((a, b) => a - b);
  const runs = state.summary.runs;
  const seconds = runs.map((run) => run.duration_ms / 1000).sort((a, b) => a - b);
  const middle = (list) => (list.length ? list[Math.floor(list.length / 2)] : 0);
  const quiet = runs.filter((run) => !run.decisions && !run.snapshots);
  $("model-cost").textContent = (calls.length
    ? `This ledger records ${plural(calls.length, "model call", "model calls")}: ${sum("tokens_in").toLocaleString("en")} tokens in, ${sum("tokens_out").toLocaleString("en")} out, ${(middle(times) / 1000).toFixed(1)} s each at the median. `
    : "This ledger records no model call yet. ")
    + `A run takes ${middle(seconds).toFixed(1)} s at the median${quiet.length ? `, and a run where nothing changed writes ${quiet[quiet.length - 1].receipts} receipts` : ""}. `
    + `The whole ledger is ${Math.round(bytes / 1024)} kB of signed text.`;
}

function tamperDemo() {
  // Works on a copy in memory. The published ledger is not touched.
  const decisions = state.ledger.map((r, i) => [r, i]).filter(([r]) => r.payload.includes('"kind":"DECISION"'));
  if (!decisions.length) return;
  const [target, index] = decisions[Math.floor(decisions.length / 2)];
  const copy = state.ledger.map((r) => ({ ...r }));
  copy[index].payload = target.payload.replace('"outcome":"REFUSED"', '"outcome":"CLAIM_READY"')
    .replace('"outcome":"EVIDENCE_REQUEST"', '"outcome":"CLAIM_READY"');
  if (copy[index].payload === target.payload) copy[index].payload = target.payload.replace("1", "2");
  runVerification(copy, `Changed receipt ${index + 1} in memory to read CLAIM_READY.`);
}

// ---------------------------------------------------------------- top of page

function renderSentence() {
  const { summary } = state;
  const counts = summary.counts;
  const incidents = summary.vendors.reduce((sum, v) => sum + v.incidents_held, 0);
  const pick = (outcome, words) => h("button", {
    type: "button", "data-outcome": outcome, "aria-pressed": String(state.outcome === outcome),
    title: "Show only these cases",
    on: { click: () => { state.outcome = state.outcome === outcome ? "" : outcome; renderSentence(); renderRows(); } },
  }, h("span", { text: words }));
  const sentence = $("sentence");
  sentence.replaceChildren(
    `The last run read ${incidents} incidents from ${plural(summary.vendors.length, "vendor", "vendors")}. It `,
    pick("REFUSED", `refused ${plural(counts.REFUSED, "case", "cases")}`), ", ",
    pick("EVIDENCE_REQUEST", `asked for evidence on ${counts.EVIDENCE_REQUEST}`), " and found ",
    pick("CLAIM_READY", `${counts.CLAIM_READY} ready to file`), ".",
  );
  // What a rule that trusts the status page alone would say, from the same cases.
  const over = (field) => state.cases.filter((c) => c.seconds[field] > c.seconds.allowance).length;
  $("baseline").textContent = `Counting every minute the vendor flagged, ${over("broad")} of these ${state.cases.length} cases are past the SLA's allowance. `
    + `Counting major outages only, ${over("strict")} are. The agent found ${counts.CLAIM_READY} it can defend today.`;
  $("who").textContent = `Buyer profile: ${summary.tenant.name}. ${summary.tenant.note}`;
}

function renderBuyers() {
  const box = $("buyers");
  if (state.buyers.length < 2) { box.hidden = true; return; }
  box.hidden = false;
  box.replaceChildren(h("span", { class: "buyers-label", text: "Show the run for" }),
    ...state.buyers.map((buyer) => h("a", {
      href: buyer.id ? `?buyer=${encodeURIComponent(buyer.id)}` : location.pathname,
      "aria-current": String(buyer.id === state.buyer),
      text: buyer.sample ? `${buyer.name} (logs written by a script)` : `${buyer.name} (no logs)`,
    })));
  const raw = $("raw-ledger");
  if (raw && state.buyer) raw.href = `https://github.com/Adwaith-R-Nair/bharpai/tree/ledger/${encodeURIComponent(state.buyer)}`;
}

function renderProof() {
  const { summary } = state;
  const late = Date.now() - new Date(summary.generated_at).getTime() > 3 * 3600 * 1000;
  const last = summary.runs[summary.runs.length - 1] || {};
  const starters = { schedule: "GitHub's schedule", timer: "the agent's own half-hour timer", push: "a code push",
    workflow_dispatch: "a manual start", local: "a local command" };
  const byWhat = {};
  for (const run of summary.runs) byWhat[run.trigger] = (byWhat[run.trigger] || 0) + 1;
  const mix = Object.entries(byWhat).map(([trigger, n]) => `${n} by ${starters[trigger] || trigger || "an unknown trigger"}`).join(", ");
  $("last-run").textContent = `${ago(summary.generated_at)}, at ${utc(summary.generated_at)}, started by `
    + `${starters[last.trigger] || last.trigger || "an unknown trigger"}. It took ${((last.duration_ms || 0) / 1000).toFixed(1)} s `
    + `and wrote ${plural(last.receipts || 0, "receipt", "receipts")}. `
    + `Of the last ${plural(summary.runs.length, "run", "runs")}: ${mix}.`
    + (late ? " The next run is late." : "");
  const ticks = $("ticks");
  const peak = Math.max(...summary.runs.map((run) => run.receipts), 1);
  ticks.replaceChildren(...summary.runs.map((run) => {
    const tick = h("i", { title: `${utc(run.ts)}, ${run.trigger || "unknown trigger"}: ${run.receipts} receipts, ${run.decisions} decisions changed`,
      class: run.decisions ? "changed" : "" });
    tick.style.height = `${Math.max(14, Math.round(100 * Math.sqrt(run.receipts / peak)))}%`;
    return tick;
  }));
  const model = summary.model || {};
  $("model-status").textContent = model.enabled
    ? `${model.name} has read ${plural(model.readings_total, "incident write-up", "incident write-ups")} and proposed time windows. Code accepted ${model.windows_accepted} and vetoed ${model.windows_vetoed}. In the last run it was called ${plural(model.calls || 0, "time", "times")} and failed ${model.failures || 0}. What it reads can widen an upper bound or hold a claim back. It cannot create a claim.`
    : "This run used no model. Outcomes come from code alone. When a model is on, it reads vendor write-ups. What it reads can widen an upper bound or hold a claim back. It cannot create a claim.";
}

// ---------------------------------------------------------------- register

function visibleCases() {
  return state.cases.filter((c) => (!state.outcome || c.outcome === state.outcome)
    && (!state.vendor || c.vendor === state.vendor));
}

function renderRows() {
  const rows = $("rows");
  const list = visibleCases();
  $("empty").hidden = list.length > 0;
  rows.replaceChildren(...list.map((c) => h("li", null,
    h("button", {
      type: "button", class: "row", "data-outcome": c.outcome,
      "aria-current": String(c.id === state.open),
      on: { click: () => openCase(c.id, true) },
    },
    h("span", { class: "pip", title: OUTCOME_WORDS[c.outcome] }),
    h("span", { class: "title", text: `${c.vendor_name}, ${c.scope}` }),
    h("span", { class: "period", text: c.period }),
    h("span", { class: "why", text: `${OUTCOME_WORDS[c.outcome]}: ${c.reasons[0].text}` })))));
}

// ---------------------------------------------------------------- the case file

function gauge(c) {
  const s = c.seconds;
  const broad = s.broad;
  const scale = Math.max(s.upper, s.allowance * 1.6, 60);
  const pct = (seconds) => `${Math.min(100, (100 * seconds) / scale).toFixed(2)}%`;
  const bar = (cls, seconds) => {
    const el = h("div", { class: `bar ${cls}` });
    el.style.width = pct(seconds);
    return el;
  };
  const allow = h("div", { class: "allow", "data-label": `SLA allows ${c.numbers.allowance_min} min` });
  allow.style.left = pct(s.allowance);
  const box = h("div", { class: "gauge", role: "img",
    "aria-label": `The SLA allows ${c.numbers.allowance_min} minutes. The vendor flagged ${c.numbers.strict_min} minutes as a major outage and ${c.numbers.broad_min} minutes as anything but operational.` },
  s.upper > broad ? bar("narrative", s.upper) : null,
  bar("upper", broad), bar("strict", s.strict),
  s.customer !== null ? bar("customer", s.customer) : null, allow);
  const entry = (key, label, value) => h("div", null, h("span", { class: `key ${key}` }),
    h("dt", { text: label }), h("dd", { text: value }));
  const legend = h("dl", { class: "legend" },
    entry("k-allow", `Allowed at ${c.numbers.commitment_pct}% per ${c.period_kind}`, minutesText(c.numbers.allowance_min)),
    entry("k-strict", "Vendor flagged as major outage", minutesText(c.numbers.strict_min)),
    entry("k-upper", "Vendor flagged as anything but operational", minutesText(c.numbers.broad_min)),
    s.upper > broad ? entry("k-narrative", "Adding windows from the vendor's write-up", minutesText(c.numbers.upper_min)) : null,
    s.customer !== null ? entry("k-customer", "Your log shows failing, inside flagged windows", minutesText(c.numbers.customer_min)) : null);
  return h("div", { class: "measure" }, h("div", { class: "gauge-wrap" }, box), legend);
}

function decisionTrail(caseId) {
  const items = [];
  for (const receipt of state.ledger) {
    if (!receipt.payload.includes('"kind":"DECISION"')) continue;
    const payload = JSON.parse(receipt.payload);
    if (payload.body.case !== caseId) continue;
    const { was, outcome } = payload.body;
    const words = !was ? OUTCOME_WORDS[outcome]
      : was === outcome ? `still ${OUTCOME_WORDS[outcome].toLowerCase()}, the details changed`
        : `${OUTCOME_WORDS[was]} became ${OUTCOME_WORDS[outcome]}`;
    items.push(h("li", null,
      h("details", null,
        h("summary", { text: `Receipt ${receipt.seq}, ${utc(payload.ts)}: ${words}` }),
        h("pre", { text: JSON.stringify({ seq: receipt.seq, prev: receipt.prev, hash: receipt.hash, key: receipt.key, sig: receipt.sig, payload }, null, 1) }))));
  }
  return items;
}

function flaggedWindows(c) {
  // The windows the agent counts for this case: the vendor's own status flags.
  const live = c.incidents.filter((i) => !i.expired && i.broad.length);
  const used = live.length ? live : c.incidents;
  return used.flatMap((i) => i.broad);
}

function exampleLog(windows) {
  // One check a minute around the first flagged window, failing for up to ten minutes inside it.
  const start = Date.parse(windows[0][0]);
  const end = Math.min(Date.parse(windows[0][1]), start + 10 * 60000);
  const lines = ["# made-up example, written by this page"];
  for (let at = start - 3 * 60000; at <= end + 3 * 60000; at += 60000) {
    const failed = at >= start && at <= end;
    lines.push(`${new Date(at).toISOString().replace(".000Z", "Z")},https://your-app.example/health,${failed ? "fail" : "ok"}`);
  }
  return lines.join("\n");
}

function logPreview(c) {
  const windows = flaggedWindows(c);
  if (!windows.length || typeof checkLog !== "function") return null;
  const input = h("textarea", { id: "log-input", rows: "6", spellcheck: "false",
    "aria-label": "Your checks, one per line", placeholder: "2026-12-20T20:21:00Z,https://your-app.example/health,fail" });
  const out = h("p", { id: "log-result", class: "log-result", "aria-live": "polite" });
  const run = h("button", { type: "button", text: "Check this log" });
  const fill = h("button", { type: "button", text: "Fill in a made-up example" });
  const mins = (seconds) => (seconds / 60).toFixed(1);
  fill.addEventListener("click", () => { input.value = exampleLog(windows); out.textContent = ""; });
  run.addEventListener("click", () => {
    const result = checkLog(input.value, windows);
    out.dataset.state = "";
    if (result.error) {
      out.dataset.state = "bad";
      out.textContent = `That log was not accepted. ${result.error} A bad log is rejected whole.`;
      return;
    }
    if (!result.checks) { out.textContent = "No checks to read yet."; return; }
    const flagged = windows.reduce((sum, [a, b]) => sum + (Date.parse(b) - Date.parse(a)) / 1000, 0);
    const over = result.failing_s > c.seconds.allowance;
    out.textContent = `${plural(result.checks, "check", "checks")} read. ${mins(result.failing_s)} minutes between failed checks fall inside the windows ${c.vendor_name} flagged. `
      + `The allowance for this period is ${c.numbers.allowance_min} minutes, so this log shows ${over ? "more" : "no more"} than the allowance. `
      + (result.unwatched_s ? `It did not watch ${mins(result.unwatched_s)} of the ${mins(flagged)} flagged minutes, and the agent will not refuse on a log that was not looking. ` : "It watched every flagged minute. ")
      + "The agent's other checks still apply when it runs: coverage, plan, deadline and the vendor's write-ups.";
  });
  return [
    h("h4", { text: "Try a log against this case" }),
    h("p", { class: "small", text: "Paste checks of your own, one per line: time, target, ok or fail. The page counts the time between failed checks that falls inside the flagged windows, by the same rule the agent uses. Nothing leaves your browser and nothing here is signed." }),
    input,
    h("div", { class: "actions" }, run, fill),
    out,
  ];
}

function openCase(id, userAction) {
  const c = state.cases.find((item) => item.id === id);
  if (!c) return;
  state.open = id;
  const file = $("file");
  const n = c.numbers;
  const parts = [
    h("div", { class: "file-top" },
      h("div", null,
        h("h3", { text: `${c.vendor_name}: ${c.scope}` }),
        h("p", { class: "sub", text: `${c.period}, ${c.plan.required} plan, case ${c.id}` })),
      h("div", { class: "stamp", "data-outcome": c.outcome, text: OUTCOME_WORDS[c.outcome] })),
    c.sample ? h("p", { class: "sample-flag", text: "Sample data: the customer log in this case is made-up test input." }) : null,
    h("p", { class: "headline", text: c.headline }),
    gauge(c),

    h("h4", { text: "Why" }),
    h("ul", null, c.reasons.map((r) => h("li", null, r.text, h("span", { class: "code", text: r.code })))),
  ];

  if (c.evidence_request.length) {
    parts.push(h("h4", { text: "What to bring" }),
      h("ul", null, c.evidence_request.map((line) => h("li", { class: line.startsWith("  ") ? "window" : "", text: line.trim() }))));
  }
  if (c.claim_draft) {
    parts.push(h("h4", { text: "Draft claim, for a person to review and send" }), h("pre", { text: c.claim_draft }));
  }
  if (c.before_filing && c.before_filing.length) {
    parts.push(h("h4", { text: "Before you file" }),
      h("ul", null, c.before_filing.map((line) => h("li", { text: line }))));
  }

  const preview = logPreview(c);
  if (preview) parts.push(...preview);

  parts.push(h("h4", { text: "SLA sentences this rests on" }),
    c.quotes.length ? c.quotes.map((q) => h("blockquote", null,
      h("p", { text: `"${q.text}"` }),
      h("footer", { class: q.on_live_page ? "" : "missing" },
        q.on_live_page ? "Found word for word on the live page in the last run. " : "Not found on the live page in the last run. ",
        safeLink(c.sla_url, "Open the SLA"))))
      : h("p", { text: "No sentence from this vendor's SLA has been read and pinned, so nothing here rests on it and every case is refused." }));

  parts.push(h("h4", { text: "Facts the gate used" }),
    h("dl", { class: "facts" },
      h("dt", { text: "Availability if every admitted minute counts" }), h("dd", { text: `${n.uptime_at_upper_pct}%` }),
      h("dt", { text: "Availability on what can be defended today" }), h("dd", { text: `${n.uptime_at_defensible_pct}%` }),
      h("dt", { text: "Published credit" }), h("dd", { text: n.credit_pct === null ? "None yet" : `${n.credit_pct}% of the fee for the period` }),
      h("dt", { text: "Earliest deadline to notify" }), h("dd", { text: c.deadline ? utc(c.deadline) : "Not set" }),
      h("dt", { text: "Plan you declared" }), h("dd", { text: c.plan.declared || "Not stated" }),
      h("dt", { text: "Period" }), h("dd", { text: c.period_open ? "Still open, totals can grow" : "Closed" }),
      h("dt", { text: "History held" }), h("dd", { text: c.history_complete ? "Every incident in the period" : "Not the whole period yet" })));

  // Incidents past their own deadline drop from the totals while another is still live.
  // When every one has run out they are all shown, so the refusal can say what was missed.
  const someLive = c.incidents.some((i) => !i.expired && i.broad.length);
  parts.push(h("h4", { text: `Status page incidents counted (${c.incidents.length})` }),
    h("table", null,
      h("thead", null, h("tr", null, h("th", { text: "Incident" }), h("th", { class: "num", text: "Major outage" }), h("th", { class: "num", text: "Not operational" }))),
      h("tbody", null, c.incidents.map((i) => h("tr", null,
        h("td", null, safeLink(i.link, i.name),
          h("span", { class: "small", text: `${utc(i.start)}${i.end ? "" : ", still open"}. ${i.components.slice(0, 4).join(", ")}${i.components.length > 4 ? ` and ${i.components.length - 4} more` : ""}${i.has_timeline ? "" : ". No component timeline, whole span counted as upper bound only"}${i.expired ? `. Past its own deadline of ${utc(i.own_deadline)}${someLive ? ", so left out of the totals" : ""}` : ""}` })),
        h("td", { class: "num", text: minutesText(i.strict_min) }),
        h("td", { class: "num", text: minutesText(i.broad_min) }))))));

  const read = c.incidents.filter((i) => i.reading);
  if (read.length) {
    const blocks = [];
    for (const i of read) {
      const r = i.reading;
      for (const w of r.windows) {
        blocks.push(h("blockquote", null,
          h("p", { text: w.start_quote === w.end_quote ? `"${w.start_quote}"` : `"${w.start_quote}" ... "${w.end_quote}"` }),
          h("footer", null, `${w.service}, ${utc(w.start)} to ${utc(w.end, false)}, ${w.severity}. From `, safeLink(i.link, i.name))));
      }
      if (r.cause === "third_party") {
        blocks.push(h("blockquote", null, h("p", { text: `"${r.cause_quote}"` }),
          h("footer", { class: "missing" }, "The vendor blames an outside provider. Its SLA excludes those. From ", safeLink(i.link, i.name))));
      }
      if (r.audience !== "all" && r.windows.length) {
        blocks.push(h("blockquote", null, h("p", { text: `"${r.audience_quote}"` }),
          h("footer", null, r.audience === "free_plan_only" ? "The vendor says this hit free plan projects only." : "The vendor says only some customers were affected.")));
      }
    }
    const vetoed = read.reduce((sum, i) => sum + i.reading.vetoed, 0);
    parts.push(h("h4", { text: "What the vendor's write-ups add" }),
      h("p", { class: "note", text: `A model read ${plural(read.length, "write-up", "write-ups")} for this case and proposed time windows. Code kept only those whose quoted words are in the vendor's text and contain the clock times used${vetoed ? `, and threw out ${vetoed}` : ""}. These windows widen the upper bound. A stated outside cause or a free-plan-only audience holds a claim back. Nothing here can create a claim.` }),
      blocks.length ? blocks : h("p", { class: "note", text: "The write-ups state no window with clock times beyond what the status flags already show." }));
  }

  const trail = decisionTrail(c.id);
  parts.push(h("h4", { text: "Signed receipts for this case" }),
    trail.length ? h("ol", { class: "trail" }, trail) : h("p", { text: "The ledger has not loaded." }));

  file.replaceChildren(...parts.flat().filter((part) => part !== null && part !== false));
  file.classList.remove("opened");
  void file.offsetWidth;
  file.classList.add("opened");
  file.scrollTop = 0;
  renderRows();
  if (userAction) {
    history.replaceState(null, "", `#${encodeURIComponent(id)}`);
    if (window.matchMedia("(max-width: 60rem)").matches) file.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

// ---------------------------------------------------------------- the reader test

// Plain words for the reader's veto codes. The codes themselves come from reader.py.
const VETO_WORDS = {
  QUOTE_NOT_IN_SOURCE: "the quoted words are not in the vendor's text",
  TIME_NOT_IN_QUOTE: "the clock time is not written in the quote",
  DATE_NOT_IN_QUOTE: "the quote names a different day",
  OUT_OF_RANGE: "the window falls outside the incident",
  BAD_TIME: "the times could not be read, or the window runs backwards",
  BAD_SHAPE: "the answer was not in the agreed shape",
};

// The stored answers of the held-out test, not this buyer's run. It is here so the checks
// can be seen at work on real model output even when the public run has no model key.
function openHeldout(userAction) {
  const t = state.heldout;
  if (!t) return;
  state.open = "";
  const f = t.first_run;
  const file = $("file");
  const parts = [
    h("div", { class: "file-top" },
      h("div", null,
        h("h3", { text: "What code refused in the reader test" }),
        h("p", { class: "sub", text: `First run on ${f.incidents} incidents the prompt had never seen, ${t.first_run_date}. ${t.model}, prompt ${t.prompt_version}` }))),
    h("p", { class: "headline", text: `The model read ${f.incidents} vendor write-ups and proposed time windows. Code kept ${f.accepted} distinct windows and refused ${plural(t.refused.length, "proposal", "proposals")}. All ${f.matched} kept windows match a label made by a different model family, which labelled ${f.labelled} in all. The two agree exactly on ${f.exact_incidents} of the ${f.incidents} incidents.` }),
    h("p", { class: "note", text: "This is the stored test, not the run for the buyer above. Nothing on this panel is typed by hand: a script builds it from the model's stored answers, and a test fails if the two drift apart." }),

    h("h4", { text: `The ${plural(t.refused.length, "proposal", "proposals")} code refused` }),
    t.refused.map((r) => h("blockquote", null,
      h("p", { text: r.start_quote === r.end_quote ? `"${r.start_quote}"` : `"${r.start_quote}" ... "${r.end_quote}"` }),
      h("footer", null, `${r.vendor_name}, `, safeLink(r.link, r.incident), `. The model proposed ${r.service}, ${r.start} to ${r.end}.`),
      h("footer", { class: "missing" }, `Refused: ${VETO_WORDS[r.code] || "it failed a check"}.`, h("span", { class: "code", text: r.code })),
      h("footer", null, !r.labelled ? "The labeller has no such window."
        : r.kept_from_another_proposal ? "The labeller has these times. They were kept from another proposal whose quote checks out."
        : "The labeller has this window, so this check cost a true reading."))),

    h("h4", { text: "Why these checks" }),
    h("p", { class: "note", text: "A time with seconds in it, or a quote with no clock time in it, means the model took the time from the feed's own timestamps and not from a sentence the vendor wrote. Code reads those timestamps itself. A proposal it cannot tie to the vendor's words adds nothing it can check, so it is dropped." }),
    h("p", { class: "note", text: `Before the checks, ${t.raw_proposals.match_a_label} of the model's ${t.raw_proposals.windows} distinct proposals matched a label. After them, ${f.matched} of ${f.accepted} did.` }),

    h("h4", { text: "Check it yourself" }),
    h("p", { class: "note" }, "The stored answers, the labels and the scoring script are in the repository under eval. Re-scoring needs no key and no network. It is a small test: one run, and the labeller is a model. Method, every miss and the limits are in ",
      safeLink("https://github.com/Adwaith-R-Nair/bharpai/blob/main/eval/RESULTS.md", "eval/RESULTS.md"), "."),
  ];
  file.replaceChildren(...parts.flat().filter((part) => part !== null && part !== false));
  file.classList.remove("opened");
  void file.offsetWidth;
  file.classList.add("opened");
  file.scrollTop = 0;
  renderRows();
  if (userAction) {
    // The button sits above the case list, so the panel may be off screen on any width.
    history.replaceState(null, "", "#reader-test");
    file.scrollIntoView({ behavior: "smooth", block: "start" });
    file.focus({ preventScroll: true });
  }
}

async function loadHeldout() {
  // A browser can hold an older copy of the page beside a newer copy of this script, or the
  // other way round. This panel is an extra: if anything it needs is missing, it stays hidden
  // and the cases and the ledger check carry on without it.
  if (!$("heldout-open") || !$("heldout-actions")) return;
  let found;
  try {
    found = await getJson("heldout.json");
  } catch (err) {
    return;
  }
  if (!found || !Array.isArray(found.refused) || !found.first_run || !found.raw_proposals) return;
  state.heldout = found;
  const n = state.heldout.refused.length;
  $("heldout-open").textContent = `Show the ${plural(n, "proposal", "proposals")} code refused in the reader test`;
  $("heldout-open").addEventListener("click", () => openHeldout(true));
  $("heldout-actions").hidden = false;
  if (location.hash === "#reader-test") openHeldout(false);
}

// ---------------------------------------------------------------- vendors

function renderVendors() {
  $("vendor-list").replaceChildren(...state.summary.vendors.map((v) => {
    const clause = v.clause;
    const total = clause.found.length + clause.missing.length;
    let line = `All ${total} pinned sentences are on the live SLA page.`;
    if (clause.reason === "UNPINNED") line = "No SLA sentence pinned yet. Every case is refused until one is.";
    if (clause.reason === "FETCH_FAILED") line = "The SLA page could not be read in the last run. Every case is refused.";
    if (clause.reason === "QUOTE_MISSING") line = `${clause.missing.length} of ${total} pinned sentences are gone from the live page. Quarantined.`;
    return h("div", { class: "vendor" },
      h("h3", { text: v.name }),
      h("p", { class: `state${clause.ok ? "" : " bad"}`, text: line }),
      h("p", null, `${v.plan} plan, ${v.commitment_pct}% per ${v.period}. `, safeLink(v.sla_url, "SLA page")),
      h("p", { text: v.feed_ok ? `Feed read from ${v.status_host}. ${v.incidents_held} incidents held${v.coverage_start && !v.coverage_start.startsWith("1970") ? `, complete since ${utc(v.coverage_start)}` : ""}.`
        : `Feed could not be read: ${v.feed_error}` }));
  }));
  const select = $("vendor-filter");
  for (const v of state.summary.vendors) select.append(h("option", { value: v.id, text: v.name }));
  select.addEventListener("change", () => { state.vendor = select.value; renderRows(); });
}

// ---------------------------------------------------------------- start

async function getJson(path) {
  const reply = await fetch(path, { cache: "no-store" });
  if (!reply.ok) throw new Error(`${path} returned ${reply.status}`);
  return reply.json();
}

async function pickBuyer() {
  // The folder to read comes from a list this site ships, never straight from the address bar.
  try {
    const listed = await getJson("data/buyers.json");
    state.buyers = listed.buyers.filter((b) => b.path === "data" || /^buyers\/[a-z][a-z0-9-]{0,30}$/.test(b.path));
  } catch (err) {
    state.buyers = [];
  }
  const asked = new URLSearchParams(location.search).get("buyer") || "";
  const found = state.buyers.find((b) => b.id === asked);
  state.buyer = found ? found.id : "";
  state.base = found ? found.path : "data";
}

async function start() {
  await pickBuyer();
  try {
    const [summary, casesReply, keys] = await Promise.all([
      getJson(`${state.base}/summary.json`), fetch(`${state.base}/cases.json`, { cache: "no-store" }),
      getJson(`${state.base}/keys.json`)]);
    if (!casesReply.ok) throw new Error(`cases.json returned ${casesReply.status}`);
    // Kept byte for byte: the last run signed a hash of exactly this file.
    state.casesBytes = await casesReply.arrayBuffer();
    state.summary = summary;
    state.cases = JSON.parse(new TextDecoder().decode(state.casesBytes)).cases;
    for (const key of keys.keys) state.keys[key.id] = key.public;
  } catch (err) {
    $("sentence").textContent = "The run data could not be loaded. Serve this folder over HTTP and check that the data folder is beside it.";
    $("verify-status").textContent = String(err.message || err);
    return;
  }
  renderBuyers();
  renderSentence();
  renderProof();
  renderVendors();
  renderRows();
  const wanted = decodeURIComponent(location.hash.slice(1));
  const first = state.cases.find((c) => c.id === wanted) || state.cases[0];
  if (first) openCase(first.id, false);
  const heldout = loadHeldout().catch(() => {});

  try {
    const reply = await fetch(`${state.base}/ledger.jsonl`, { cache: "no-store" });
    if (!reply.ok) throw new Error(`ledger.jsonl returned ${reply.status}`);
    const text = await reply.text();
    state.ledger = text.split("\n").filter(Boolean).map((line) => JSON.parse(line));
    await heldout;
    if (state.open) openCase(state.open, false);
    renderCost();
    await runVerification(state.ledger);
  } catch (err) {
    $("verify-status").dataset.state = "bad";
    $("verify-status").textContent = `The ledger could not be read: ${err.message || err}`;
  }
  $("verify-again").addEventListener("click", () => runVerification(state.ledger));
  $("tamper").addEventListener("click", tamperDemo);
}

start();
