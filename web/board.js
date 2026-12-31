// The board: every case on one real calendar, a row per vendor and product.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).board = "3.0";

const board = { rows: [], from: 0, to: 1, frame: 0, focus: "" };

const shownCases = () => state.data.cases.filter((c) => !state.stack || state.stack.has(c.vendor));

function boardRows(cases) {
  const rows = [];
  for (const v of state.data.summary.vendors) {
    for (const c of cases.filter((item) => item.vendor === v.id)) {
      let row = rows.find((r) => r.vendor === v.id && r.scope === c.scope);
      if (!row) { row = { vendor: v.id, name: v.name, scope: c.scope, cases: [], since: ms(v.coverage_start || ""), first: !rows.some((r) => r.vendor === v.id) }; rows.push(row); }
      row.cases.push(c);
    }
  }
  for (const row of rows) row.cases.sort((a, b) => ms(a.period_start) - ms(b.period_start));
  return rows;
}

const boardX = (at, width) => ((at - board.from) / (board.to - board.from)) * width;

function boardTicks(windows, x0, width, y, height, cls) {
  return windows.map(([a, b]) => {
    const left = boardX(a, width);
    return s("rect", { class: cls, x: Math.max(x0, left), y, width: Math.max(3, boardX(b, width) - left), height });
  });
}

function boardBox(c, width, rowHeight) {
  // The mark, a month wide. Above the clock: the vendor's flags at their true times.
  const x = boardX(ms(c.period_start), width) + 5;
  const w = boardX(ms(c.period_end), width) - 5 - x;
  const y = 2.5;
  const height = rowHeight - 5;
  const half = height / 2;
  const spans = caseSpans(c);
  const out = [];
  if (c.outcome === "CLAIM_READY") out.push(s("rect", { class: "b-both settle", x, y, width: w, height }));
  if (c.outcome === "EVIDENCE_REQUEST") {
    out.push(s("rect", { class: "b-top settle", x, y, width: w, height: half }),
      s("rect", { class: "b-yours settle", x: x + 0.75, y: y + half + 1.5, width: w - 1.5, height: half - 2.25 }));
  }
  if (c.outcome === "REFUSED") out.push(s("rect", { class: "b-out settle", x: x + 0.5, y: y + 0.5, width: w - 1, height: height - 1 }));
  out.push(boardTicks(spans.flagged, x, width, y, half, "b-tick"), boardTicks(spans.major, x, width, y - 2, half + 2, "b-tick"));
  if (spans.signed.length) out.push(boardTicks(spans.signed, x, width, y + half, half, "b-tick"));
  if (c.outcome === "REFUSED") out.push(s("line", { class: "b-strike settle", x1: x - 4, x2: x + w + 4, y1: y + half, y2: y + half }));
  return s("g", { class: `box ${c.outcome}${state.outcome && state.outcome !== c.outcome ? " dim" : ""}`, "data-case": c.id }, out);
}

const boxWords = (c) => `${c.vendor_name}, ${scopeName(c.scope)}, ${periodName(c)}. ${c.seconds.broad ? `Vendor flagged ${group(c.numbers.broad_min)} min` : "Vendor flagged nothing"}. `
  + `${countsRuns(c) ? "This SLA counts your runs, not minutes" : `The SLA allows ${group(c.numbers.allowance_min)}`}. ${OUTCOME_WORDS[c.outcome]}. ${reasonText(c.reasons[0]?.code, c)}`;

function boxButton(c, row, r, width) {
  const el = h("button", { type: "button", class: "hit", tabindex: "-1", "data-case": c.id, "data-row": r, "aria-label": boxWords(c), "aria-current": String(desk.c && desk.c.id === c.id),
    on: { click: () => { board.focus = c.id; openCase(c.id, "board"); }, mouseenter: () => sayBoard(boxWords(c)), focus: () => { board.focus = c.id; sayBoard(boxWords(c)); },
      mouseleave: () => sayBoard(), blur: () => sayBoard() } });
  // Widths come from time, so they are set here and not in the stylesheet.
  el.style.left = `${(boardX(ms(c.period_start), width) / width) * 100}%`;
  el.style.width = `${((ms(c.period_end) - ms(c.period_start)) / (board.to - board.from)) * 100}%`;
  return el;
}

function rowHeight(count, phone) {
  if (phone) return 26;
  return Math.max(window.innerHeight < 760 ? 22 : 24, Math.min(40, Math.floor((window.innerHeight - 330) / count)));
}

function renderBoard() {
  const host = $("board");
  const cases = shownCases();
  if (!cases.length) {
    host.replaceChildren(h("p", { class: "none", text: state.data.cases.length ? "Pick at least one vendor you pay for." : "The last run found no case for this buyer." }));
    return;
  }
  board.from = Math.min(...cases.map((c) => ms(c.period_start)));
  board.to = Math.max(...cases.map((c) => ms(c.period_end)));
  board.rows = boardRows(cases);
  const phone = host.clientWidth < 700;
  const tall = rowHeight(board.rows.length, phone);
  const width = host.clientWidth - (phone ? 0 : 232);
  host.style.setProperty("--row", `${tall}px`);
  const months = [];
  for (let at = board.from; at < board.to; at = Date.UTC(new Date(at).getUTCFullYear(), new Date(at).getUTCMonth() + 1, 1)) months.push(at);
  const now = Date.now();
  const head = h("div", { class: "months", "aria-hidden": "true" }, months.map((at) => {
    const el = h("span", { text: phone || months.length > 8 ? monthName(at).slice(0, 3) : monthName(at) });
    el.style.left = `${(boardX(at, width) / width) * 100}%`;
    return el;
  }));
  if (now > board.from && now < board.to && width > 500) {
    const el = h("span", { class: "today", text: "Today" });
    el.style.right = `${(1 - boardX(now, width) / width) * 100}%`;
    head.append(el);
  }
  const rows = board.rows.map((row, r) => {
    const svg = s("svg", { width, height: tall, viewBox: `0 0 ${width} ${tall}`, "aria-hidden": "true" });
    // The dots mean "no history". They stop where the first case starts, even if its period began before the feed did.
    const gap = row.since > board.from ? Math.min(boardX(Math.min(row.since, board.to), width), ...row.cases.map((c) => boardX(ms(c.period_start), width))) : 0;
    if (gap > 6) svg.append(s("rect", { class: "b-gap", x: 0, y: tall / 2 - 4, width: gap - 4, height: 8 }));
    svg.append(...row.cases.map((c) => boardBox(c, width, tall)));
    if (now > board.from && now < board.to) svg.append(s("line", { class: "b-today", x1: boardX(now, width), x2: boardX(now, width), y1: 0, y2: tall }));
    const words = row.first && gap > 190 ? h("span", { class: "gap-words", text: "Not in the feed we hold" }) : null;
    return h("div", { class: `row${row.first ? " first" : ""}` }, h("div", { class: "row-name" }, h("strong", { text: row.first || phone ? row.name : "" }), h("span", { text: scopeName(row.scope) })),
      h("div", { class: "row-time" }, svg, words, row.cases.map((c) => boxButton(c, row, r, width))));
  });
  host.replaceChildren(s("svg", { class: "defs", width: 0, height: 0, "aria-hidden": "true" }, s("defs", null,
    s("pattern", { id: "board-dots", width: 8, height: 8, patternUnits: "userSpaceOnUse" }, s("circle", { class: "b-dot", cx: 3, cy: 4, r: 1 })))), head, ...rows);
  const stop = host.querySelector(`.hit[data-case="${CSS.escape(board.focus || (desk.c ? desk.c.id : ""))}"]`) || host.querySelector(".hit");
  if (stop) stop.tabIndex = 0;
}

function boardKeys(event) {
  const from = event.target.closest(".hit");
  if (!from || !/^Arrow|^Home$|^End$/.test(event.key)) return;
  event.preventDefault();
  const hits = [...$("board").querySelectorAll(".hit")];
  const row = Number(from.dataset.row);
  const mine = hits.filter((el) => Number(el.dataset.row) === row);
  const middle = (el) => { const b = el.getBoundingClientRect(); return b.left + b.width / 2; };
  const near = (r) => hits.filter((el) => Number(el.dataset.row) === r).sort((a, b) => Math.abs(middle(a) - middle(from)) - Math.abs(middle(b) - middle(from)))[0];
  const to = { ArrowLeft: mine[mine.indexOf(from) - 1], ArrowRight: mine[mine.indexOf(from) + 1], ArrowUp: near(row - 1), ArrowDown: near(row + 1), Home: mine[0], End: mine[mine.length - 1] }[event.key];
  if (!to) return;
  from.tabIndex = -1;
  to.tabIndex = 0;
  to.focus();
}

// ---------------------------------------------------------------- the line under the board

function boardSummary() {
  const cases = shownCases();
  const of = (outcome) => cases.filter((c) => c.outcome === outcome);
  if (state.outcome === "CLAIM_READY" && !of("CLAIM_READY").length) {
    const sample = state.buyers.find((b) => b.sample && b.id !== state.buyer);
    return ["None would hold up yet, and saying so is the job. This made-up buyer has no logs to bring. ",
      sample ? button("See a sample buyer who has logs", () => switchBuyer(sample.id), { class: "link" }) : null];
  }
  if (state.outcome) {
    const some = of(state.outcome);
    const says = { REFUSED: "refused, each with a reason", EVIDENCE_REQUEST: "could still become a claim", CLAIM_READY: "ready for a person to read and send" }[state.outcome];
    return [some.length ? `${some.length} ${says}: ${tallyReasons(some)}.` : "None for the vendors you picked."];
  }
  // Minutes the vendor flagged against minutes its SLA allows, the sum a status bot would do.
  const over = cases.filter((c) => !countsRuns(c) && c.seconds.broad > c.seconds.allowance).length;
  const ready = of("CLAIM_READY").length;
  const open = of("EVIDENCE_REQUEST").length;
  return [`On the vendors' own flags, ${over} of these ${cases.length} look claimable. After the contracts are checked, `,
    `${ready || "none"} ${ready === 1 ? "is" : "are"} ready, ${open} could be with more evidence, and ${of("REFUSED").length} are refused. `, "Pick one to see why."];
}

function sayBoard(text) {
  const line = $("board-line");
  if (board.frame) return;
  if (text) line.textContent = text;
  else line.replaceChildren(...boardSummary().filter(Boolean));
}

function renderFilters() {
  const cases = shownCases();
  const words = { REFUSED: "refused", EVIDENCE_REQUEST: state.data.summary.tenant.sample_evidence ? "need more evidence" : "need your evidence", CLAIM_READY: "ready to file" };
  $("filters").replaceChildren(...["REFUSED", "EVIDENCE_REQUEST", "CLAIM_READY"].map((outcome) => {
    const n = cases.filter((c) => c.outcome === outcome).length;
    const text = words[outcome];
    return h("button", { type: "button", class: "filter", "data-outcome": outcome, "aria-pressed": String(state.outcome === outcome), "aria-label": `${n} ${text}`,
      on: { click: () => { stopReplay(); state.outcome = state.outcome === outcome ? "" : outcome; renderFilters(); renderBoard(); sayBoard(); $("filters").querySelector(`[data-outcome=${outcome}]`).focus(); } } },
    mark(outcome, 22), h("span", { class: "n", "data-n": n, "aria-hidden": "true", text: String(n) }), h("span", { "aria-hidden": "true", text }));
  }));
}

// ---------------------------------------------------------------- the replay, once per load, when the board is first seen

function replayWhenSeen() {
  const watch = new IntersectionObserver((seen) => {
    if (!seen.some((entry) => entry.isIntersecting)) return;
    watch.disconnect();
    replay();
  }, { threshold: 0.45 });
  watch.observe($("board"));
}

function stopReplay() {
  if (!board.frame) return;
  cancelAnimationFrame(board.frame);
  board.frame = 0;
  const host = $("board");
  host.classList.remove("replaying", "judging");
  host.style.removeProperty("--sweep");
  for (const el of host.querySelectorAll(".settled")) el.classList.remove("settled");
  for (const el of $("filters").querySelectorAll(".n")) el.textContent = el.dataset.n;
  sayBoard();
}

function replay() {
  // Retells the last run with its final data: first every flagged outage, then the verdicts.
  stopReplay();
  const host = $("board");
  const boxes = [...host.querySelectorAll(".box")];
  if (still() || document.hidden || !boxes.length) return;
  const byId = Object.fromEntries(state.data.cases.map((c) => [c.id, c]));
  const at = boxes.map((el) => { const c = byId[el.dataset.case]; return { el, c, x: ((ms(c.period_start) + ms(c.period_end)) / 2 - board.from) / (board.to - board.from) }; });
  const line = $("board-line");
  const started = performance.now();
  host.classList.add("replaying");
  line.textContent = `Playing the run of ${clock(ms(state.data.summary.generated_at))} UTC. Every outage the vendors flagged.`;
  const step = (now) => {
    const t = now - started;
    const judging = Math.min(1, Math.max(0, (t - 800) / 1500));
    host.style.setProperty("--sweep", String(t < 800 ? Math.min(1, t / 700) : judging));
    if (t >= 800 && !host.classList.contains("judging")) {
      host.classList.add("judging");
      line.textContent = `Playing the run of ${clock(ms(state.data.summary.generated_at))} UTC. Now each one meets its contract.`;
    }
    const counts = {};
    for (const item of at) {
      if (t >= 800 && item.x <= judging) { item.el.classList.add("settled"); counts[item.c.outcome] = (counts[item.c.outcome] || 0) + 1; }
    }
    for (const el of $("filters").querySelectorAll(".filter")) el.querySelector(".n").textContent = String(counts[el.dataset.outcome] || 0);
    if (t < 2500) board.frame = requestAnimationFrame(step);
    else stopReplay();
  };
  board.frame = requestAnimationFrame(step);
}
