// The receipts, drawn so that "signed" is something you can watch hold and watch fail.
// Between two receipts sits one fingerprint: the end of one and the start of the next.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).receipts = "3.0";

const chain = { at: 0, count: 5, broken: null, result: null, mismatch: "", busy: 0, open: false };

function printBars(hash, cls, x, y, room, flat) {
  // 32 bytes, 32 bars. Two different fingerprints cannot look the same.
  const bytes = fromHex(hash);
  const unit = room / 28;
  const d = Array.from(bytes, (b, i) => {
    const length = (4 + (b / 255) * 24) * unit;
    return flat ? `M${x + i * 5} ${y + room}v${-length}` : `M${x} ${y + i * 4}h${length}`;
  }).join("");
  return s("path", { class: `print ${cls}`, d });
}

function flatPrint(r, broken, past) {
  // On a phone the receipts are stacked, so the fingerprint lies flat between them.
  const words = (hash, cls, y) => s("text", { class: `code ${cls}`, x: 176, y, text: hash.slice(0, 8) });
  const rows = broken ? [printBars(chain.broken.digest, "bad", 2, 0, 26, true), words(chain.broken.digest, "bad", 22), printBars(r.hash, "ink", 2, 34, 26, true), words(r.hash, "", 56)]
    : [printBars(r.hash, past ? "loose" : chain.result && (chain.result.ok || r.seq < chain.result.at) ? "good" : "ink", 2, 0, 30, true), words(r.hash, "", 24)];
  const height = broken ? 62 : 32;
  return h("div", { class: "joint" }, s("svg", { width: 260, height, viewBox: `0 0 260 ${height}`, role: "img", "aria-label": broken ? "Broken link: the two fingerprints differ" : `Fingerprint ${r.hash.slice(0, 8)}` }, rows));
}

function printOf(r, next, phone) {
  // The strip after a receipt. If the receipt was changed, its fingerprint no longer fits.
  const broken = chain.broken && chain.broken.seq === r.seq;
  const past = chain.broken && r.seq > chain.broken.seq;
  if (phone) return flatPrint(r, broken, past);
  const label = (hash, cls, y) => s("text", { class: `code ${cls}`, x: 0, y, text: hash.slice(0, 8) });
  if (broken) {
    return h("div", { class: "joint split" }, s("svg", { width: 72, height: 178, viewBox: "0 0 72 178", role: "img",
      "aria-label": `Broken link. The changed receipt gives ${chain.broken.digest.slice(0, 8)}, but ${r.hash.slice(0, 8)} was signed.` },
      s("g", { class: "now" }, label(chain.broken.digest, "bad", 10), printBars(chain.broken.digest, "bad", 0, 18, 30, false)),
      s("g", { class: "was" }, printBars(r.hash, "ink", 40, 30, 30, false), label(r.hash, "", 172))));
  }
  return h("div", { class: "joint" }, s("svg", { width: 72, height: 178, viewBox: "0 0 72 178", role: "img",
    "aria-label": next ? `Receipt ${r.seq} and receipt ${next.seq} share the fingerprint ${r.hash.slice(0, 8)}` : `Fingerprint ${r.hash.slice(0, 8)}` },
    printBars(r.hash, past ? "loose" : chain.result && (chain.result.ok || r.seq < chain.result.at) ? "good" : "ink", 16, 0, 38, false), label(r.hash, "", 142)));
}

function receiptSubject(r) {
  const b = r.body;
  const names = Object.fromEntries(state.data.summary.vendors.map((v) => [v.id, v.name]));
  if (r.kind === "DECISION") {
    const outcome = chain.broken && chain.broken.seq === r.seq ? chain.broken.outcome : b.outcome;
    return [`${names[b.vendor] || b.vendor}, ${scopeName(b.scope)}`, shortPeriod(b.period), OUTCOME_WORDS[outcome]];
  }
  if (r.kind === "RUN_STARTED") return [`Started by ${TRIGGER_WORDS[b.trigger] || "an unknown trigger"}`];
  if (r.kind === "RUN_FINISHED") return [plural(b.receipts || 0, "receipt", "receipts"), `${((b.duration_ms || 0) / 1000).toFixed(1)} s`];
  if (r.kind === "UNREAD") return [names[b.vendor] || b.vendor, plural(b.incidents.length, "write-up", "write-ups")];
  return [names[b.vendor] || "", b.name || (b.incident ? `Incident ${b.incident}` : "")].filter(Boolean);
}

function receiptCard(r) {
  const changed = chain.broken && chain.broken.seq === r.seq;
  const own = desk.c && desk.c.receipt === r.seq;
  const lines = receiptSubject(r);
  return h("button", { type: "button", class: `receipt${changed ? " changed" : ""}${own ? " own" : ""}`, "aria-expanded": String(chain.open === r.seq),
    on: { click: () => { chain.open = chain.open === r.seq ? false : r.seq; renderChain(); } } },
  h("span", { class: "no", text: group(r.seq) }), h("span", { class: "kind", text: KIND_WORDS[r.kind] || "Receipt" }),
  lines.map((line, i) => h("span", { class: r.kind === "DECISION" && i === lines.length - 1 ? "says" : "", text: line })),
  h("span", { class: "small", text: `${dayMonth(ms(r.ts))}, ${clock(ms(r.ts))} UTC` }),
  own ? h("span", { class: "small own-note", text: "The case open above" }) : null);
}

function renderChain() {
  const { ledger } = state.data;
  if (!ledger.length) return;
  const phone = $("chain").clientWidth < 700;
  chain.count = phone ? 3 : Math.max(3, Math.min(5, Math.floor(($("chain").clientWidth + 72) / 262)));
  const first = Math.max(0, Math.min(ledger.length - chain.count, chain.at - Math.floor(chain.count / 2)));
  const shown = ledger.slice(first, first + chain.count);
  const parts = [];
  shown.forEach((r, i) => {
    parts.push(receiptCard(r));
    if (i < shown.length - 1 || !phone) parts.push(printOf(r, ledger[first + i + 1], phone));
  });
  $("chain").replaceChildren(...parts);
  const raw = $("raw-receipt");
  const open = shown.find((r) => r.seq === chain.open);
  raw.hidden = !open;
  if (open) {
    const { seq, prev, hash, key, sig, payload } = open;
    const text = chain.broken && chain.broken.seq === seq ? chain.broken.payload : payload;
    raw.textContent = JSON.stringify({ seq, prev, hash, key, sig, payload: JSON.parse(text) }, null, 1);
  }
  drawOverview(first, shown.length, 1);
  const own = desk.c && ledger[desk.c.receipt - 1];
  $("tamper").textContent = chain.broken ? "Put it back" : own ? `Change receipt ${group(own.seq)}` : "Change a receipt";
}

// The whole ledger as one line, a bar per receipt. `t` is how far the check has swept.
function drawOverview(first, shown, t) {
  const canvas = $("overview");
  const { ledger } = state.data;
  const width = canvas.clientWidth;
  if (!width || !ledger.length) return;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(48 * ratio);
  const g = canvas.getContext("2d");
  const css = getComputedStyle(document.documentElement);
  const colour = (name) => css.getPropertyValue(name).trim();
  g.scale(ratio, ratio);
  const each = width / ledger.length;
  const bad = chain.broken ? chain.broken.seq : chain.result && !chain.result.ok ? chain.result.at || 1 : Infinity;
  const passed = chain.result ? t * ledger.length : 0;
  for (let i = 0; i < ledger.length; i += 1) {
    const tall = ledger[i].kind === "DECISION" ? 30 : ledger[i].kind === "READING" || ledger[i].kind === "VETO" ? 22 : 14;
    g.fillStyle = i + 1 === bad ? colour("--fault") : i + 1 > bad ? colour("--hair") : i < passed ? colour("--both") : colour("--ink-3");
    g.fillRect(i * each, 34 - tall, Math.max(each > 3 ? each - 1 : each * 0.7, 0.8), tall);
  }
  g.fillStyle = colour("--ink");
  const from = first * each;
  const to = Math.max(from + 8, (first + shown) * each);
  g.fillRect(from, 40, to - from, 3);
  g.fillRect(from, 36, 2, 6);
  g.fillRect(to - 2, 36, 2, 6);
}

function sweep() {
  if (still()) { renderChain(); return; }
  const mine = chain.busy += 1;
  const started = performance.now();
  renderChain();
  const first = Math.max(0, Math.min(state.data.ledger.length - chain.count, chain.at - Math.floor(chain.count / 2)));
  const step = (now) => {
    if (mine !== chain.busy) return;
    const t = Math.min(1, (now - started) / 600);
    drawOverview(first, chain.count, t);
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

// ---------------------------------------------------------------- results

function sayCheck(data) {
  const { result, mismatch } = chain;
  const total = data.ledger.length;
  const passed = result.ok ? total : Math.max(0, (result.at || 1) - 1);
  const line = (id, text, tone) => { $(id).textContent = text; $(id).dataset.state = tone; };
  line("check-links", `${group(passed)} of ${group(total)} join up`, result.ok ? "good" : "bad");
  line("check-signatures", result.ok && !result.signatures ? "This browser cannot check them. Use the command in the README."
    : `${group(passed)} of ${group(total)} are valid`, result.ok ? (result.signatures ? "good" : "") : "bad");
  line("check-file", !result.ok ? "Not checked, because the chain does not hold" : mismatch ? `Does not match: ${mismatch}` : "Matches the one the last run signed", !result.ok ? "" : mismatch ? "bad" : "good");
  const note = $("check-note");
  if (chain.broken) {
    note.textContent = `Receipt ${group(chain.broken.seq)} now says ${OUTCOME_WORDS[chain.broken.outcome].toLowerCase()}. Its fingerprint no longer matches the one that was signed. The check stops here. The published ledger was not touched.`;
  } else {
    note.textContent = result.ok ? "" : `${result.at ? `Receipt ${group(result.at)} fails: ` : "Not checked: "}${result.why}.`;
  }
  $("receipts-intro").textContent = result.ok && !chain.broken ? `Each one carries the fingerprint of the one before. Your browser checked all ${group(total)} just now.`
    : "Each one carries the fingerprint of the one before.";
  // The alarm at the top is for the real ledger only, never for the visitor's own experiment.
  if (!chain.broken) {
    const trouble = !result.ok ? `the signed ledger did not pass the check (${result.why})` : mismatch;
    $("alarm").hidden = !trouble;
    $("alarm").textContent = trouble ? `Do not trust the cases on this page: ${trouble}.` : "";
  }
}

async function runCheck(receipts) {
  const { data } = state;
  const result = await verifyLedger(receipts || data.ledger, data.keys);
  const mismatch = result.ok ? await crossCheck(data, result) : "";
  if (state.data !== data) return;
  chain.result = result;
  chain.mismatch = mismatch;
  sayCheck(data);
  sweep();
}

async function tamper() {
  // Works on a copy in memory. The published ledger is not touched.
  if (chain.broken) { chain.broken = null; await runCheck(); return; }
  const { ledger } = state.data;
  const target = (desk.c && ledger[desk.c.receipt - 1]) || ledger.find((r) => r.kind === "DECISION");
  if (!target || !target.body.outcome) return;
  const outcome = target.body.outcome === "CLAIM_READY" ? "REFUSED" : "CLAIM_READY";
  const payload = target.payload.replace(`"outcome":"${target.body.outcome}"`, `"outcome":"${outcome}"`);
  if (payload === target.payload) return;
  const copy = ledger.map((r) => (r.seq === target.seq ? { ...r, payload } : r));
  chain.broken = { seq: target.seq, outcome, payload, digest: await digestOf(copy[target.seq - 1]) };
  chain.at = target.seq - 1;
  await runCheck(copy);
}

function showReceipt(seq, quiet) {
  chain.at = seq - 1;
  if (!quiet) chain.open = seq;
  renderChain();
  if (!quiet) goTo($("receipts"));
}

function bindReceipts() {
  $("tamper").addEventListener("click", tamper);
  $("check-again").addEventListener("click", () => { chain.broken = null; runCheck(); });
  const line = $("overview");
  const move = (to) => {
    chain.at = Math.max(0, Math.min(state.data.ledger.length - 1, to));
    renderChain();
    line.setAttribute("aria-valuenow", String(chain.at + 1));
  };
  line.addEventListener("click", (event) => move(Math.floor((event.offsetX / line.clientWidth) * state.data.ledger.length)));
  line.addEventListener("keydown", (event) => {
    const by = { ArrowLeft: -1, ArrowRight: 1, PageUp: -20, PageDown: 20, Home: -Infinity, End: Infinity }[event.key];
    if (by === undefined) return;
    event.preventDefault();
    move(by === Infinity ? state.data.ledger.length - 1 : by === -Infinity ? 0 : chain.at + by);
  });
}
