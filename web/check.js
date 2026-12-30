// Checking the ledger in the visitor's own browser. Same rule as `python -m bharpai verify`.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).check = "2.1";

const hex = (buffer) => Array.from(new Uint8Array(buffer), (b) => b.toString(16).padStart(2, "0")).join("");
const fromHex = (text) => new Uint8Array((text.match(/../g) || []).map((pair) => parseInt(pair, 16)));
const fromB64 = (text) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
const digestOf = async (r) => hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(`${r.prev}\n${r.payload}`)));

async function verifyLedger(receipts, trusted) {
  // hash = sha256(prev + "\n" + payload), signature = Ed25519 over the 32 raw hash bytes,
  // every receipt linked to the one before.
  const fail = (at, why) => ({ ok: false, at, why });
  if (!globalThis.crypto || !crypto.subtle) return fail(0, "this browser offers no cryptography on this address");
  if (!receipts.length) return fail(0, "the ledger holds no receipts");
  if (!Object.keys(trusted).length) return fail(0, "no public key is published to check against");
  let signatures = true;
  const keys = {};
  for (const [id, publicKey] of Object.entries(trusted)) {
    try {
      keys[id] = await crypto.subtle.importKey("raw", fromB64(publicKey), { name: "Ed25519" }, false, ["verify"]);
    } catch (err) {
      // Only a browser with no Ed25519 at all may skip signatures, and the page says so.
      // A key that will not load for any other reason is a failure, not a pass.
      if (err && err.name === "NotSupportedError") { signatures = false; break; }
      return fail(0, `published key ${id} cannot be read`);
    }
  }
  let prev = "0".repeat(64);
  for (let i = 0; i < receipts.length; i += 1) {
    const r = receipts[i];
    if (r.seq !== i + 1) return fail(i + 1, "the sequence number is wrong");
    if (r.prev !== prev) return fail(i + 1, "it does not link to the receipt before it");
    if (await digestOf(r) !== r.hash) return fail(i + 1, "its contents do not match its hash");
    if (signatures) {
      const key = keys[r.key];
      if (!key) return fail(i + 1, "it is signed by a key this project does not publish");
      let good = false;
      try {
        good = await crypto.subtle.verify({ name: "Ed25519" }, key, fromB64(r.sig), fromHex(r.hash));
      } catch (err) {
        good = false;
      }
      if (!good) return fail(i + 1, "its signature is not valid");
    }
    prev = r.hash;
  }
  return { ok: true, count: receipts.length, signatures, head: prev };
}

async function crossCheck(data, result) {
  // The chain shows nothing was changed. These checks tie the rest of the page to it: the
  // ledger ends where the run summary says, the case file is the one the last run signed a
  // hash of, and every outcome shown is the one signed. "" means all of it holds.
  const recorded = data.summary.ledger || {};
  if (recorded.receipts !== result.count || recorded.head !== result.head) {
    return `the ledger ends at receipt ${result.count}, but the run summary names receipt ${recorded.receipts}`;
  }
  const last = data.ledger[data.ledger.length - 1];
  if (last.kind !== "RUN_FINISHED") return "the ledger stops in the middle of a run";
  if (!last.body.cases_sha256) return "the last run did not sign the case file";
  if (hex(await crypto.subtle.digest("SHA-256", data.casesBytes)) !== last.body.cases_sha256) {
    return "the case file on this page is not the one the last run signed";
  }
  const shown = {};
  for (const c of data.cases) shown[c.outcome] = (shown[c.outcome] || 0) + 1;
  for (const [outcome, count] of Object.entries(data.summary.counts || {})) {
    if ((shown[outcome] || 0) !== count) return `the summary counts ${count} ${outcome} cases, but the case file holds ${shown[outcome] || 0}`;
  }
  const signed = {};
  for (const r of data.ledger) if (r.kind === "DECISION") signed[r.body.case] = { seq: r.seq, outcome: r.body.outcome };
  for (const c of data.cases) {
    const own = signed[c.id];
    if (!own) return `case ${c.id} is on the page but has no signed decision`;
    if (own.outcome !== c.outcome || own.seq !== c.receipt) {
      return `case ${c.id} is shown as ${c.outcome}, but receipt ${own.seq} signed ${own.outcome}`;
    }
  }
  return "";
}

function readLedger(text) {
  // Payloads are read once for display. Checking always works on the untouched text.
  return text.split("\n").filter(Boolean).map((line) => {
    const r = JSON.parse(line);
    const payload = JSON.parse(r.payload);
    return { ...r, kind: payload.kind, body: payload.body || {}, run: payload.run, ts: payload.ts };
  });
}
