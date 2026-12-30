// "My stack": which vendors the visitor pays for, and what they pay. It lives in the part of
// the address after #, which browsers do not send to a server.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).stack = "2.0";

function readAddress(hash) {
  // "#vercel/content-serving/2026-12?stack=vercel,github&bills=vercel:2000"
  let text = String(hash || "").replace(/^#/, "");
  try { text = decodeURIComponent(text); } catch (err) { text = ""; }
  const [place, query] = text.split("?");
  const wanted = new URLSearchParams(query || "");
  const stack = wanted.has("stack") ? wanted.get("stack").split(",").filter((id) => /^[a-z0-9-]{1,40}$/.test(id)) : null;
  const bills = {};
  for (const item of (wanted.get("bills") || "").split(",")) {
    const [id, amount] = item.split(":");
    if (/^[a-z0-9-]{1,40}$/.test(id || "") && readBill(amount)) bills[id] = readBill(amount);
  }
  return { place, stack, bills };
}

function writeAddress(place) {
  const query = [];
  if (state.stack) query.push(`stack=${[...state.stack].join(",")}`);
  const bills = Object.entries(state.bills).filter(([, amount]) => amount);
  if (bills.length) query.push(`bills=${bills.map(([id, amount]) => `${id}:${amount}`).join(",")}`);
  const hash = `${place || ""}${query.length ? `?${query.join("&")}` : ""}`;
  return `${location.pathname}${state.buyer ? `?buyer=${encodeURIComponent(state.buyer)}` : ""}${hash ? `#${hash}` : ""}`;
}

const keepAddress = () => history.replaceState(history.state, "", writeAddress(desk.c && state.chosen ? desk.c.id : ""));

function setStack(ids) {
  // null means every vendor this buyer has.
  const all = state.data.summary.vendors.map((v) => v.id);
  const some = ids === null ? all : all.filter((id) => ids.includes(id));
  state.stack = some.length === all.length ? null : new Set(some);
  stopReplay();
  renderStack();
  renderFilters();
  renderBoard();
  sayBoard();
  const cases = shownCases();
  if (cases.length && !cases.includes(desk.c)) openCase(cases[0].id, "quiet");
  else renderPicker();
  keepAddress();
}

function setBill(vendor, amount) {
  if (amount) state.bills[vendor] = amount; else delete state.bills[vendor];
  keepAddress();
  sayBills();
  renderMoney();
  for (const input of document.querySelectorAll(`[data-bill="${CSS.escape(vendor)}"]`)) {
    if (document.activeElement !== input) input.value = amount ? String(amount) : "";
  }
  if (desk.c && desk.c.vendor === vendor && $("bill") && document.activeElement !== $("bill")) $("bill").value = amount ? String(amount) : "";
}

function sayBills() {
  const line = $("bills-line");
  if (!line) return;
  const { total, periods, without } = mostBack(shownCases(), state.bills, tiersOf);
  const paid = Object.keys(state.bills).length;
  const parts = [];
  if (total) parts.push(h("strong", { text: `Up to ${money(total)} if your logs agree` }), ` and the SLA covers it, across ${plural(periods, "bill", "bills")}. Published percentages times your numbers, nothing more.`);
  else if (paid) parts.push("No published percentage applies to these bills yet.");
  else parts.push("Same currency for all. The numbers stay in this page's address, which is never sent. If you share the link, you share them.");
  if (without.length) parts.push(` ${without.join(" and ")} sets credits by a formula, so it is not in the sum.`);
  line.replaceChildren(...parts);
}

function renderStack() {
  const { vendors } = state.data.summary;
  const on = (id) => !state.stack || state.stack.has(id);
  $("stack").replaceChildren(h("span", { class: "stack-label", id: "stack-label", text: "You pay for" }), ...vendors.map((v) => h("button", { type: "button", class: "chip", "aria-pressed": String(on(v.id)), text: v.name,
    on: { click: () => {
      const now = vendors.map((item) => item.id).filter(on);
      setStack(on(v.id) ? now.filter((id) => id !== v.id) : [...now, v.id]);
      [...$("stack").querySelectorAll(".chip")].find((el) => el.textContent === v.name)?.focus();
    } } })),
  button(state.billsOpen ? "Hide bills" : "Add your bills", () => { state.billsOpen = !state.billsOpen; renderStack(); $("bills").querySelector("input")?.focus(); }, { class: "link", "aria-expanded": String(state.billsOpen), "aria-controls": "bills" }));
  const box = $("bills");
  box.hidden = !state.billsOpen;
  if (box.hidden) return;
  box.replaceChildren(...vendors.filter((v) => on(v.id)).map((v) => h("label", null, `${v.name}, a ${v.period}`,
    h("input", { type: "text", inputmode: "decimal", autocomplete: "off", "data-bill": v.id, value: state.bills[v.id] ? String(state.bills[v.id]) : "",
      on: { input: (event) => setBill(v.id, readBill(event.target.value)) } }))), h("p", { id: "bills-line", "aria-live": "polite" }));
  sayBills();
}

if (typeof module !== "undefined") module.exports = { readAddress };
