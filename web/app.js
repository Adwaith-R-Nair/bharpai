// Bharpai's page. Static: it reads files the unattended run committed and calls nothing else.
// This file loads the data, keeps the state and wires the parts together.
"use strict";

const PARTS = ["dom", "words", "geometry", "calendar", "drawing", "trial", "letter", "stage", "first", "desk", "investigation", "trail", "check", "receipts", "board", "stack", "below", "scout", "cinema"];
const VERSION = "3.0";
const state = { data: null, sets: {}, buyers: [], buyer: "", outcome: "", stack: null, bills: {}, billsOpen: false,
  chosen: false, twins: new Set(), tiers: null, heldout: null };

// What started a run. tests/test_scheduler.py reads this list here.
const TRIGGER_WORDS = {
  timer: "the agent's own half-hour timer", schedule: "GitHub's schedule", push: "a code push",
  workflow_dispatch: "a person", local: "a local command",
};

function mixedVersions() {
  // A browser can hold an old copy of one file beside a new copy of another. Then nothing
  // here can be trusted to fit together, so the page says so and shows no case.
  const loaded = globalThis.BHARPAI || {};
  return document.documentElement.dataset.version !== VERSION || typeof checkLog !== "function" || PARTS.some((name) => loaded[name] !== VERSION);
}

function sayBroken(text) {
  // Works on any version of the page: the first of these that exists gets the message.
  for (const id of ["board", "sentence"]) {
    const el = document.getElementById(id);
    if (el) { el.textContent = text; break; }
  }
  // Nothing that needs the data is left standing empty beside the message.
  for (const id of ["first", "desk", "receipts", "model", "hood", "how-read", "board-foot", "board-title"]) {
    const el = document.getElementById(id);
    if (el) el.hidden = true;
  }
}

// ---------------------------------------------------------------- loading

async function loadBuyers() {
  // The folder to read comes from a list this site ships, never straight from the address bar.
  try {
    const listed = await getJson("data/buyers.json");
    state.buyers = listed.buyers.filter((b) => b.path === "data" || /^buyers\/[a-z][a-z0-9-]{0,30}$/.test(b.path));
  } catch (err) {
    state.buyers = [];
  }
}

const buyerFrom = (search) => state.buyers.find((b) => b.id === (new URLSearchParams(search).get("buyer") || ""))?.id || "";

async function loadSet(id) {
  if (state.sets[id]) return state.sets[id];
  const base = state.buyers.find((b) => b.id === id)?.path || "data";
  const [summary, casesReply, keyFile] = await Promise.all([getJson(`${base}/summary.json`), fetch(`${base}/cases.json`, { cache: "no-store" }), getJson(`${base}/keys.json`)]);
  if (!casesReply.ok) throw new Error(`cases.json returned ${casesReply.status}`);
  // Kept byte for byte: the last run signed a hash of exactly this file.
  const casesBytes = await casesReply.arrayBuffer();
  const keys = {};
  for (const key of keyFile.keys) keys[key.id] = key.public;
  const data = { base, summary, casesBytes, cases: JSON.parse(new TextDecoder().decode(casesBytes)).cases, keys, ledger: [], ledgerError: "" };
  state.sets[id] = data;
  return data;
}

async function loadLedger(data) {
  if (data.ledger.length) return;
  try {
    const reply = await fetch(`${data.base}/ledger.jsonl`, { cache: "no-store" });
    if (!reply.ok) throw new Error(`ledger.jsonl returned ${reply.status}`);
    data.ledger = readLedger(await reply.text());
  } catch (err) {
    data.ledgerError = `The ledger could not be read: ${err.message || err}.`;
  }
}

async function findTwins() {
  // Which cases also exist for the sample buyer, with a log? Those get a button.
  const sample = state.buyers.find((b) => b.sample);
  if (!sample) return;
  try {
    const { cases } = await loadSet(sample.id);
    state.twins = new Set(cases.filter((c) => c.seconds.customer !== null).map((c) => c.id));
  } catch (err) {
    state.twins = new Set();
  }
}

// ---------------------------------------------------------------- the open case

function renderPicker() {
  const pick = $("case-pick");
  const cases = shownCases();
  const groups = new Map();
  for (const c of cases) groups.set(c.vendor_name, [...(groups.get(c.vendor_name) || []), c]);
  pick.replaceChildren(...[...groups].map(([name, list]) => h("optgroup", { label: name }, list.map((c) => h("option", { value: c.id, selected: desk.c && c.id === desk.c.id,
    text: `${scopeName(c.scope)}, ${periodShort(c)}: ${OUTCOME_WORDS[c.outcome].toLowerCase()}` })))));
}

function stepCase(by) {
  const cases = shownCases();
  const at = cases.findIndex((c) => desk.c && c.id === desk.c.id);
  if (cases.length) openCase(cases[(at + by + cases.length) % cases.length].id, "step");
}

// how: "board" also scrolls and moves focus, "step" only updates, "quiet" leaves the address alone.
function openCase(id, how, options) {
  const c = state.data.cases.find((item) => item.id === id);
  if (!c) return false;
  stopReplay();
  openDesk(c, options);
  renderPicker();
  for (const el of $("board").querySelectorAll(".hit")) el.setAttribute("aria-current", String(el.dataset.case === id));
  if (!chain.broken) { chain.at = c.receipt - 1; if (state.data.ledger.length) renderChain(); }
  if (how === "board" || how === "step") {
    state.chosen = true;
    history[how === "board" ? "pushState" : "replaceState"]({ case: id }, "", writeAddress(id));
  }
  if (how === "board") {
    goTo($("desk"));
    $("case-title").focus({ preventScroll: true });
  }
  return true;
}

// ---------------------------------------------------------------- the buyer

function renderBuyers() {
  const { tenant } = state.data.summary;
  const box = $("buyers");
  const name = (b) => (b.sample ? "Sample buyer, logs made by a script" : "Buyer with no logs");
  box.replaceChildren(h("span", { class: "buyers-label", text: state.buyers.length > 1 ? "Two made-up buyers" : "A made-up buyer" }),
    ...(state.buyers.length > 1 ? state.buyers.map((b) => h("button", { type: "button", class: "chip", "aria-pressed": String(b.id === state.buyer), text: name(b), title: tenant.note,
      on: { click: async () => { await switchBuyer(b.id); [...$("buyers").querySelectorAll(".chip")].find((el) => el.getAttribute("aria-pressed") === "true")?.focus(); } } }))
      : [h("span", { text: tenant.name })]));
  $("raw-ledger").href = `${REPO}/tree/ledger/${state.buyer ? encodeURIComponent(state.buyer) : "data"}`;
}

async function switchBuyer(id, caseId, fuse) {
  let data;
  try {
    data = await loadSet(id);
  } catch (err) {
    $("board-line").textContent = `That buyer's files did not load: ${err.message || err}.`;
    return;
  }
  stopReplay();
  const keep = caseId || (desk.c && data.cases.some((c) => c.id === desk.c.id) ? desk.c.id : "");
  state.buyer = id;
  state.data = data;
  state.outcome = "";
  chain.broken = null;
  chain.result = null;
  $("alarm").hidden = true;
  await loadLedger(data);
  if (state.data !== data) return;
  if (state.stack && !data.summary.vendors.some((v) => state.stack.has(v.id))) state.stack = null;
  paintAll(keep, { fuse });
  if (caseId) state.chosen = true;
  history.pushState({ case: desk.c && desk.c.id }, "", writeAddress(state.chosen && desk.c ? desk.c.id : ""));
  checkNow();
}

function paintAll(wanted, options) {
  renderStatus();
  renderBuyers();
  renderStack();
  renderFilters();
  renderBoard();
  sayBoard();
  const cases = shownCases();
  const open = state.data.cases.find((c) => c.id === wanted) || firstCase(cases, Date.now()) || state.data.cases[0];
  renderFirst();
  if (open) openCase(open.id, "quiet", options);
  $("desk").hidden = !open;
  renderRuns();
  renderPromises();
  renderModelFacts();
  renderHow();
  const worked = workedCase(cases);
  $("watch-agent").hidden = !worked;
  $("watch-agent").onclick = () => openWorked(worked);
  $("all-deadlines").hidden = !cases.some(isOpen);
}

function checkNow() {
  const { data } = state;
  if (data.ledgerError) {
    $("alarm").hidden = false;
    $("alarm").textContent = `Do not trust the cases on this page yet. ${data.ledgerError}`;
    for (const id of ["check-links", "check-signatures", "check-file"]) { $(id).textContent = "Not checked"; $(id).dataset.state = "bad"; }
    $("chain").replaceChildren();
    return Promise.resolve();
  }
  return runCheck().catch((err) => { $("alarm").hidden = false; $("alarm").textContent = `The ledger check stopped: ${err.message || err}. Do not trust the cases on this page yet.`; });
}

// ---------------------------------------------------------------- alive after load

function renderStatus() {
  const { summary } = state.data;
  const el = $("run-status");
  const late = Date.now() - ms(summary.generated_at) > 3 * 3600 * 1000;
  const due = nextDue(summary);
  el.classList.toggle("late", late);
  el.textContent = late ? `Last run ${ago(summary.generated_at)}. The next run is late.`
    : `Last run ${ago(summary.generated_at)}. ${Date.now() < due ? `Next due about ${clock(due)} UTC.` : "Next run due any minute."}`;
}

async function lookForRun() {
  if (document.hidden) return;
  try {
    const fresh = await getJson(`${state.data.base}/summary.json`);
    if (fresh.run === state.data.summary.run) return;
    const bar = $("new-run");
    if (!bar.hidden) return;
    bar.replaceChildren(`A new run landed at ${clock(ms(fresh.generated_at))} UTC. `, button("Show it", () => location.reload(), { class: "link" }));
    bar.hidden = false;
  } catch (err) {
    // A failed look is not news. The status line already says how old this run is.
  }
}

function onResize() {
  let width = window.innerWidth;
  let height = window.innerHeight;
  let timer = 0;
  window.addEventListener("resize", () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      // A phone's address bar changes the height on every scroll. Only the width moves things there.
      if (window.innerWidth === width && (Math.abs(window.innerHeight - height) < 120)) return;
      width = window.innerWidth;
      height = window.innerHeight;
      stopReplay();
      renderBoard();
      stages.forEach(redraw);
      renderChain();
      renderRuns();
    }, 120);
  });
}

function useAddress(stack, bills) {
  const known = state.data.summary.vendors.map((v) => v.id);
  const mine = (stack || []).filter((id) => known.includes(id));
  state.stack = mine.length && mine.length < known.length ? new Set(mine) : null;
  state.bills = bills;
  state.billsOpen = state.billsOpen || Object.keys(bills).length > 0;
}

function onBack() {
  window.addEventListener("popstate", async () => {
    const id = buyerFrom(location.search);
    const { place, stack, bills } = readAddress(location.hash);
    const other = id !== state.buyer;
    // A link to a part of this page is not a change of case.
    if (!other && place && $(place)) return;
    if (other) {
      let data;
      try { data = await loadSet(id); } catch (err) { sayBroken(`That buyer's files did not load: ${err.message || err}.`); return; }
      state.buyer = id;
      state.data = data;
      state.outcome = "";
      chain.broken = null;
      await loadLedger(data);
    }
    useAddress(stack, bills);
    stopReplay();
    paintAll(place || (desk.c && shownCases().includes(desk.c) ? desk.c.id : ""));
    if (other) checkNow();
    if (!place) {
      const box = $("board").querySelector(".hit[tabindex='0']");
      goTo($("board-section"));
      box?.focus({ preventScroll: true });
    }
  });
}

function goToPart(place) {
  // Older links still work: the parts they name may have moved into another one.
  const id = { "reader-test": "model", top: "" }[place] ?? place;
  const el = id && /^[a-z-]+$/.test(id) ? $(id) : null;
  if (!el) return;
  if (el.closest("#hood")) openHood();
  goTo(el);
}

async function start() {
  if (mixedVersions()) { sayBroken("Your browser holds parts of two versions of this page. Reload it to see the cases."); return; }
  await loadBuyers();
  state.buyer = buyerFrom(location.search);
  const { place, stack, bills } = readAddress(location.hash);
  try {
    state.data = await loadSet(state.buyer);
  } catch (err) {
    sayBroken("The run files did not load. Serve this folder over HTTP with the data folder beside it.");
    $("run-status").textContent = String(err.message || err);
    return;
  }
  useAddress(stack, bills);
  state.chosen = state.data.cases.some((c) => c.id === place);
  try { state.tiers = await getJson("tiers.json"); } catch (err) { state.tiers = null; }
  await document.fonts?.ready;
  paintAll(place);
  replayWhenSeen();
  if (state.chosen) goTo($("desk"));
  else goToPart(place);
  bindReceipts();
  $("board").addEventListener("keydown", boardKeys);
  $("replay").addEventListener("click", replay);
  $("hood-box").addEventListener("toggle", renderRuns);
  window.addEventListener("hashchange", () => goToPart(readAddress(location.hash).place));
  $("replay").hidden = still();
  $("case-pick").addEventListener("change", (event) => openCase(event.target.value, "step"));
  $("case-prev").addEventListener("click", () => stepCase(-1));
  $("case-next").addEventListener("click", () => stepCase(1));
  $("all-deadlines").addEventListener("click", () => saveDeadlines(shownCases().filter(isOpen), "bharpai-deadlines.ics"));
  let moved = false;
  for (const kind of ["wheel", "touchstart", "pointerdown", "keydown"]) window.addEventListener(kind, () => { moved = true; }, { once: true, passive: true });
  onResize();
  onBack();
  setInterval(renderStatus, 30000);
  setInterval(lookForRun, 60000);
  await loadLedger(state.data);
  startFilm();
  // The signed decision can hold doubts that a trial letter must respect.
  stages.forEach(redraw);
  renderTrail(desk.c);
  renderModelFacts();
  if (desk.c) chain.at = desk.c.receipt - 1;
  await checkNow();
  await Promise.all([loadHeldout().then(renderModelFacts), loadScout(), findTwins()]);
  if (desk.c && state.twins.has(desk.c.id) && trialOf(desk.c) === NO_TRIAL) openCase(desk.c.id, "quiet");
  // Parts that came in late have pushed the page down, so go once more to where the link pointed.
  if (place && !state.chosen && !moved) goToPart(place);
}

start().catch((err) => sayBroken(`The page stopped: ${err.message || err}. Reload to try again.`));
