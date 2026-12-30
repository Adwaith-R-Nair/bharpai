// The case drawing: one real clock. The vendor's account stands above it, yours hangs below
// it, and green appears only where the two meet. Sizes are real pixels, laid out again when
// the width changes.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).drawing = "2.0";

const toMs = (windows) => mergeSpans((windows || []).map(([a, b]) => [ms(a), ms(b)]));
const spanMs = (spans) => spans.reduce((sum, [a, b]) => sum + b - a, 0);

function countedIncidents(c) {
  // Same rule as Case.counted in cases.py: an incident past its own last day drops out while
  // another one still flagged is live. If every one has run out, all are kept.
  const live = c.incidents.filter((i) => !i.expired);
  return live.some((i) => i.broad.length) || live.length === c.incidents.length ? live : c.incidents;
}

// The windows the agent counts for this case: the vendor's own status flags.
const flaggedWindows = (c) => countedIncidents(c).flatMap((i) => i.broad);

// Everything the drawing needs, worked out once per case.
function caseSpans(c) {
  const used = countedIncidents(c);
  const flagged = toMs(flaggedWindows(c));
  const read = subtractSpans(toMs(used.flatMap((i) => i.narrative)), flagged);
  const signed = toMs(c.customer_windows);
  const hasLog = c.seconds.customer !== null;
  const missed = toMs(c.unwatched_windows);
  return { flagged, read, major: toMs(used.flatMap((i) => i.strict)), signed, hasLog, missed,
    watched: hasLog ? subtractSpans(flagged, missed) : [],
    all: mergeSpans([...flagged, ...read, ...signed]) };
}

const DRAW_WIDE = { label: 156, lane: 88, axis: 34, head: 48, gap: 52, tight: 18, rowGap: 34, strip: 84 };
const DRAW_PHONE = { label: 0, lane: 56, axis: 30, head: 48, gap: 16, tight: 12, rowGap: 18, strip: 58 };
const PHONE_WIDTH = 640;
const FIRST_PANELS = 3;   // the first screen has room for one row
const PHONE_PANELS = 4;

// flagsOnly leaves out what only the model read, for the first screen. lane is the height of a
// lane when there is less room than usual.
function layoutCase(c, width, options) {
  const { expanded, flagsOnly, lane } = options || {};
  const phone = width < PHONE_WIDTH;
  const whole = caseSpans(c);
  const spans = flagsOnly && whole.flagged.length ? { ...whole, read: [], all: mergeSpans([...whole.flagged, ...whole.signed]) } : whole;
  const refused = c.outcome === "REFUSED" && !(spans.hasLog && c.reasons.some((r) => r.code.startsWith("CUSTOMER_")));
  const single = refused || countsRuns(c);   // no lane of yours: nothing measured in minutes to set against
  const base = phone ? DRAW_PHONE : lane ? { ...DRAW_WIDE, lane } : DRAW_WIDE;
  const size = single ? { ...base, lane: Math.round(base.lane * 0.76), rowGap: 12 } : base;
  const every = panelsFor(spans.all);
  let panels = every;
  const most = flagsOnly ? FIRST_PANELS : phone && !expanded ? PHONE_PANELS : every.length;
  if (every.length > most) {
    const longest = [...every].sort((a, b) => (b.to - b.from) - (a.to - a.from)).slice(0, most);
    panels = every.filter((panel) => longest.includes(panel));
  }
  const gap = panels.length > 5 ? size.tight : size.gap;
  const lines = phone ? panels.length : panels.length <= 6 || (single && panels.length <= 9) ? 1 : panels.length <= 14 || single ? 2 : 3;
  const { rows, scale } = packPanels(panels, width - size.label - 2, gap, lines);
  const lead = phone ? 34 : 0;               // a line for "Vercel says" where there is no label column
  const height = size.head + size.lane + size.axis + (single ? 0 : size.lane);
  let y = size.strip + lead;
  const placed = rows.map((row) => {
    const top = y + size.head;
    y += height + size.rowGap;
    return { top, axis: top + size.lane, yours: top + size.lane + size.axis,
      bottom: single ? top + size.lane + size.axis : top + size.lane * 2 + size.axis,
      panels: row.map((panel) => ({ ...panel, x: panel.x + size.label + 1 })) };
  });
  return { c, phone, size, spans, refused, single, every, panels, rows: placed, scale, width, gap,
    hidden: every.length - panels.length, height: y - size.rowGap + (phone ? 30 : 6) };
}

// ---------------------------------------------------------------- the strip above: where in the month

// A deadline is worth drawing only while it matters, or when it is the reason for the refusal.
const deadlineMatters = (c) => Boolean(c.deadline) && (c.outcome !== "REFUSED" || c.reasons[0]?.code === "DEADLINE_PASSED");

function stripScale(c, now, width) {
  const start = ms(c.period_start);
  const last = Math.max(ms(c.period_end), ...(deadlineMatters(c) ? [ms(c.deadline), now] : []));
  const end = last + (last - start) * 0.03;
  return (at) => 1 + ((at - start) / (end - start)) * (width - 2);
}

function drawStrip(lay, now, covered) {
  const { c, width, spans, phone } = lay;
  const x = stripScale(c, now, width);
  const start = ms(c.period_start);
  const end = ms(c.period_end);
  const bar = { y: 24, height: 12 };
  const live = deadlineMatters(c);
  const late = live && now > ms(c.deadline);
  const out = [
    s("rect", { class: "strip-period", x: x(start), width: x(end) - x(start), ...bar }),
    s("line", { class: "strip-line", x1: x(start), x2: width - 1, y1: bar.y + 12, y2: bar.y + 12 }),
    s("text", { class: "clock", x: x(start), y: 52, text: periodName(c) }),
  ];
  if (covered && covered > start) {
    out.push(s("rect", { class: "strip-gap", x: x(start), width: x(Math.min(covered, end)) - x(start), ...bar }));
  }
  for (const [a, b] of spans.all) {
    const read = spans.read.some(([r0, r1]) => r0 < b && r1 > a) && !spans.flagged.some(([r0, r1]) => r0 < b && r1 > a);
    out.push(s("rect", { class: read ? "strip-read" : "strip-flag", x: x(a), width: Math.max(3, x(b) - x(a)), y: bar.y - 4, height: 16 }));
  }
  const today = x(now);
  const dead = live ? x(ms(c.deadline)) : null;
  const deadText = `${late ? "Last day to ask" : "Ask by"} ${dayMonth(ms(c.deadline || c.period_end))}`;
  if (dead !== null) {
    out.push(s("line", { class: late ? "strip-mark" : "strip-mark open", x1: dead, x2: dead, y1: 6, y2: 42 }),
      s("path", { class: "strip-pennant", d: `M${dead} 6h9l-3 4 3 4h-9z` }));
  }
  const seen = now < ms(c.period_end) || live;
  if (seen) out.push(s("line", { class: "strip-mark", x1: today, x2: today, y1: 20, y2: 42 }));
  const textRoom = deadText.length * 6.4;
  if (dead !== null) {
    // The words go on whichever side of the flag is free of the today line.
    const right = dead + 14 + textRoom < width && !(today > dead && today - dead < textRoom + 18);
    out.push(s("text", { class: "clock strong", x: right ? dead + 13 : dead - 6, y: 15, "text-anchor": right ? "start" : "end", text: deadText }));
  }
  const todayRight = today + 44 < width && !(dead !== null && dead > today && dead - today < 60);
  if (seen) out.push(late ? s("text", { class: "clock", x: today, y: 15, "text-anchor": "end", text: "Today" }) : s("text", { class: "clock", x: todayRight ? today + 5 : today - 5, y: 52, "text-anchor": todayRight ? "start" : "end", text: "Today" }));
  if (late) {
    out.push(s("line", { class: "strip-late", x1: dead, x2: today, y1: 48, y2: 48 }),
      today - dead > 150 ? s("text", { class: "clock strong", x: (dead + today) / 2, y: 63, "text-anchor": "middle", text: `${span(ms(c.deadline), now)} too late` }) : null);
  }
  // Lines from each outage to its panel, so the panels read as a close view of the strip.
  if (!phone && lay.rows.length === 1) {
    for (const panel of lay.rows[0].panels) {
      const y1 = bar.y + 12;
      const y2 = lay.rows[0].top - 28;
      const left = x(panel.from + PANEL_PAD);
      const right = Math.max(left + 3, x(panel.to - PANEL_PAD));
      out.unshift(s("path", { class: "zoom", d: `M${left} ${y1}L${panel.x} ${y2}H${panel.x + panel.w}L${right} ${y1}Z` }));
    }
  }
  return s("g", { class: "strip" }, out);
}

// ---------------------------------------------------------------- the lanes

function piecesOn(row, spans) {
  // A stretch of time as rectangles on this row's panels.
  const out = [];
  for (const panel of row.panels) {
    for (const [a, b] of intersectSpans(spans, [[panel.from, panel.to]])) {
      const x = xIn(panel, a);
      out.push({ panel, a, b, x, w: Math.max(2, xIn(panel, b) - x) });
    }
  }
  return out;
}

function drawVendorLane(lay, row, over, forgiven) {
  const { spans, refused, size } = lay;
  const { top } = row;
  const out = [];
  // White words cannot be read on the hatch, so none are put there.
  const hatch = piecesOn(row, forgiven);
  const onHatch = (from, to) => hatch.some((p) => p.x < to && p.x + p.w > from);
  for (const p of piecesOn(row, spans.flagged)) {
    out.push(s("rect", { class: refused ? "flag struck" : "flag", x: p.x, y: top, width: p.w, height: size.lane }));
    const label = fromTo(p.a, p.b);
    if (p.w > 150 && !refused && !onHatch(p.x + p.w - 90, p.x + p.w) && !over.some(([a, b]) => a < p.b && b > p.a)) {
      out.push(s("text", { class: "clock on-flag", x: p.x + p.w - 10, y: top + size.lane - 12, "text-anchor": "end", text: label }));
    }
  }
  for (const p of piecesOn(row, spans.major)) {
    out.push(s("rect", { class: "major", x: p.x, y: top - 3, width: p.w, height: 7 }));
    if (p.w > 90 && !onHatch(p.x, p.x + 84)) out.push(s("text", { class: "clock on-flag", x: p.x + 8, y: top + 22, text: "major outage" }));
  }
  for (const p of piecesOn(row, spans.read)) {
    out.push(s("rect", { class: "read", x: p.x + 1, y: top + 1, width: Math.max(2, p.w - 2), height: size.lane - 1 }));
    if (p.w > 190) {
      out.push(s("text", { class: "clock read-words", x: p.x + 12, y: top + size.lane / 2 - 3, text: "Not flagged. A model read this" }),
        s("text", { class: "clock read-words", x: p.x + 12, y: top + size.lane / 2 + 15, text: "in the vendor's write-up." }));
    } else if (p.w > 70) {
      out.push(s("text", { class: "clock read-words", x: p.x + 8, y: top + size.lane / 2 + 5, text: "write-up" }));
    }
  }
  return out;
}

function drawAxis(lay, row, over) {
  const y = row.axis + 1;
  const step = tickStep(lay.scale, 62);
  const out = [];
  for (const panel of row.panels) {
    out.push(s("line", { class: "axis", x1: panel.x, x2: panel.x + panel.w, y1: y, y2: y }));
    for (const at of ticksIn(panel, step)) {
      const x = xIn(panel, at);
      const room = Math.min(x - panel.x, panel.x + panel.w - x);
      const inside = over.some(([a, b]) => at > a && at < b);
      out.push(s("line", { class: inside ? "tick on" : "tick", x1: x, x2: x, y1: y, y2: y + 6 }));
      const cut = over.some((edge) => edge.some((e) => e >= panel.from && e <= panel.to && Math.abs(xIn(panel, e) - x) < 20));
      if (room > 14 && !cut) out.push(s("text", { class: inside ? "clock on-flag" : "clock dim", x, y: y + 21, "text-anchor": "middle", text: at % DAY ? clock(at) : dayMonth(at) }));
    }
  }
  row.panels.slice(1).forEach((panel, i) => {
    const before = row.panels[i];
    const mid = (before.x + before.w + panel.x) / 2;
    out.push(s("path", { class: "cut", d: `M${mid - 5} ${y + 5}l4 -10M${mid + 1} ${y + 5}l4 -10` }));
    if (panel.x - before.x - before.w > 44) {
      out.push(s("text", { class: "clock dim", x: mid, y: y + 21, "text-anchor": "middle", text: span(before.to - PANEL_PAD, panel.from + PANEL_PAD) }));
    }
  });
  return out;
}

function drawDates(row) {
  return row.panels.map((panel) => {
    const at = panel.from + PANEL_PAD;
    return s("text", { class: "clock strong", x: panel.x, y: row.top - 32, text: panel.w < 76 ? dayMonth(at) : weekday(at) });
  });
}

function drawAllowance(lay, counted) {
  // Hatch the part of the outage the SLA forgives, and mark the minute it runs out.
  const { c, refused, rows, size } = lay;
  const code = c.reasons.length ? c.reasons[0].code : "";
  const tag = refused ? refusalTag(c) : "";
  const first = rows[0].panels[0];
  if (tag) {
    return [s("text", { class: `callout${code === "CLAUSE_UNVERIFIED" ? " fault" : ""}`, x: first.x, y: rows[0].top - 11, text: tag })];
  }
  if (countsRuns(c)) return [s("text", { class: "callout", x: first.x, y: rows[0].top - 11, text: lay.phone ? `${c.vendor_name} counts your runs, not minutes` : `${countsText(c).replace(", not minutes.", ".")} These windows only show where to look.` })];
  if (!counted.length) return [s("text", { class: "callout", x: first.x, y: rows[0].top - 11, text: `${group(c.numbers.allowance_min)} min allowed. The status page flagged nothing.` })];
  const { used, doneAt } = useAllowance(counted, c.seconds.allowance * 1000);
  const out = [];
  for (const row of rows) {
    for (const p of piecesOn(row, used)) {
      out.push(s("rect", { class: refused ? "allowed struck" : "allowed", x: p.x, y: row.top, width: p.w, height: size.lane }));
    }
  }
  const allowance = group(c.numbers.allowance_min);
  if (doneAt === null) {
    out.push(s("text", { class: "callout", x: first.x, y: rows[0].top - 11, text: `${allowance} min allowed. All of it fits inside.` }));
    return out;
  }
  const shown = rows.some((row) => row.panels.some((p) => doneAt >= p.from && doneAt <= p.to));
  if (!shown) {   // the phone view starts with the longest outages, so that minute may be folded away
    const text = c.seconds.allowance ? `${allowance} min allowed, used up on ${dayMonth(doneAt)}` : "This SLA allows no downtime";
    out.push(s("text", { class: "callout", x: first.x, y: rows[0].top - 11, text }));
  }
  for (const row of rows) {
    const panel = row.panels.find((p) => doneAt >= p.from && doneAt <= p.to);
    if (!panel) continue;
    const x = xIn(panel, doneAt);
    const text = c.seconds.allowance ? `${allowance} min allowed, used up at ${clock(doneAt)}` : "This SLA allows no downtime";
    const room = text.length * 6.6 + 12;
    const right = x + room < lay.width;
    out.push(s("line", { class: "limit", x1: x, x2: x, y1: row.top - 22, y2: row.axis }),
      s("text", { class: "callout", x: right ? x + 7 : x - 7, y: row.top - 11, "text-anchor": right ? "start" : "end", text }));
    break;
  }
  return out;
}

// Your lane: what the log shows, in yellow. `account` is the signed log or the trial.
function drawYourLane(lay, row, account) {
  const { size } = lay;
  const y = row.yours;
  const out = [];
  for (const panel of row.panels) {
    out.push(s("rect", { class: account ? "lane given" : "lane", x: panel.x + 0.75, y: y + 0.75, width: panel.w - 1.5, height: size.lane - 1.5 }));
  }
  if (!account) return out;
  for (const p of piecesOn(row, account.watched)) {
    out.push(s("line", { class: "watch", x1: p.x, x2: p.x + p.w, y1: y + size.lane - 2, y2: y + size.lane - 2 }));
  }
  for (const p of piecesOn(row, account.missed)) {
    if (p.w > 90) out.push(s("text", { class: "clock dim", x: p.x + p.w / 2, y: y + size.lane - 8, "text-anchor": "middle", text: "log not watching" }));
  }
  for (const p of piecesOn(row, account.raw)) {
    out.push(s("rect", { class: "down", x: p.x + 0.75, y: y + 0.75, width: Math.max(1.5, p.w - 1.5), height: size.lane - 1.5 }));
    if (p.w > 84 && !intersectSpans([[p.a, p.b]], account.meet).length) {
      out.push(s("text", { class: "clock", x: p.x + 8, y: y + size.lane / 2, text: "Meets no flag," }), s("text", { class: "clock", x: p.x + 8, y: y + size.lane / 2 + 17, text: "stays yours" }));
    }
  }
  return out;
}

function drawMeeting(lay, row, account, fuse) {
  if (!account) return [];
  const { size } = lay;
  return piecesOn(row, account.meet).map((p) => s("rect", {
    class: `both${fuse ? " fuse" : ""}`, x: p.x, y: row.top, width: p.w, height: size.lane * 2 + size.axis }));
}

function drawVerdictLabel(lay, account) {
  // The one number that decides the case, next to the green block it measures.
  if (!account) return [];
  const met = lay.rows.flatMap((row) => piecesOn(row, account.meet).map((p) => ({ ...p, row })));
  const all = met.length ? met : lay.rows.flatMap((row) => piecesOn(row, account.raw).map((p) => ({ ...p, row })));
  if (!all.length) return [];
  const best = all.reduce((a, b) => (b.w > a.w ? b : a));
  const { row, panel } = best;
  const yours = piecesOn(row, account.raw).filter((p) => p.panel === panel);
  const left = Math.min(best.x, ...yours.map((p) => p.x));
  const right = Math.max(best.x + best.w, ...yours.map((p) => p.x + p.w));
  const big = met.length ? `${minutesOf(spanMs(account.meet) / 1000)} min` : `${minutesOf(spanMs(account.raw) / 1000)} min`;
  const small = met.length ? "both sides agree" : lay.spans.read.length ? "no flag to meet here" : "outside every flag";
  const room = 140;
  let x = right + 14;
  let anchor = "start";
  let on = "";
  if (met.length && best.w > room + 20) { x = best.x + 14; on = " on"; } else if (right + room > lay.width) { x = left - 14; anchor = "end"; }
  if (anchor === "end" && x < room) return [];
  const y = row.yours + lay.size.lane / 2 - (lay.phone ? 6 : 8);
  const when = met.length === 1 && !lay.phone && lay.size.lane > 76 ? s("text", { class: `clock agree${on}`, x, y: y + 38, "text-anchor": anchor, text: fromTo(best.a, best.b) }) : null;
  return [when, s("text", { class: `sum${met.length ? " agree" : ""}${on}`, x, y: y + 2, "text-anchor": anchor, text: big }),
    s("text", { class: `clock${met.length ? " agree" : ""}${on}`, x, y: y + 21, "text-anchor": anchor, text: small })];
}

function drawLabels(lay, account) {
  const { c, spans, phone, rows, size, single } = lay;
  const row = rows[0];
  const flagged = spans.flagged.length ? `${group(c.numbers.broad_min)} min` : "0 min";
  const readMs = spanMs(spans.read);
  const yours = !account ? "No log yet" : `${minutesOf(spanMs(account.raw) / 1000)} min`;
  const who = c.sample && account && !account.trial ? "Sample log says" : "You say";
  const failing = account && account.trial ? "down, on trial" : lay.phone ? "failing" : "failing, inside flags";
  if (phone) {
    const bottom = rows[rows.length - 1].bottom + 22;
    return [
      s("text", { class: "who", x: 0, y: size.strip + 24 }, `${c.vendor_name} says `, s("tspan", { class: "sum-small", text: `${flagged} flagged` })),
      single ? null : s("text", { class: "who", x: 0, y: bottom }, `${who} `, s("tspan", { class: "sum-small", text: account ? `${yours} ${failing}` : "nothing yet" })),
    ];
  }
  const block = (y, title, number, note, extra) => [
    s("text", { class: "who", x: 0, y: y + 17, text: title }),
    s("text", { class: "sum", x: 0, y: y + 45, text: number }),
    s("text", { class: "clock dim", x: 0, y: y + 63, text: note }),
    extra ? s("text", { class: "clock dim", x: 0, y: y + 80, text: extra }) : null];
  return [
    block(row.top, `${c.vendor_name} says`, flagged, "flagged by its status page", readMs ? `+${minutesOf(readMs / 1000)} read by the model` : ""),
    s("text", { class: "clock dim", x: 0, y: Math.max(row.axis + 22, row.top + (readMs ? 97 : 80)), text: "Clock, UTC" }),
    single ? null : block(row.yours, who, yours, account ? failing : "")];
}

// ---------------------------------------------------------------- all of it

function drawingLabel(lay, account) {
  const { c, spans } = lay;
  const list = (windows) => windows.slice(0, 6).map(([a, b]) => `${clock(a)} to ${clock(b)} on ${dayMonth(a)}`).join(", ")
    + (windows.length > 6 ? ` and ${windows.length - 6} more` : "");
  const out = [spans.flagged.length ? `${c.vendor_name} flagged ${list(spans.flagged)}, ${group(c.numbers.broad_min)} minutes.` : `${c.vendor_name} flagged no minutes.`];
  if (spans.read.length) out.push(`A model read ${list(spans.read)} in the write-up.`);
  out.push(countsRuns(c) ? countsText(c) : `The SLA allows ${group(c.numbers.allowance_min)} minutes.`);
  if (!account) out.push("No log given.");
  else out.push(`${account.trial ? "Your trial" : upperFirst(logOwner(c))} meets the flags for ${minutesOf(spanMs(account.meet) / 1000)} minutes.`);
  out.push(`${OUTCOME_WORDS[c.outcome]}.`);
  return out.join(" ");
}

// The signed log of a case that has one, in the shape the lanes draw.
function signedAccount(spans) {
  return spans.hasLog ? { trial: false, raw: spans.signed, meet: spans.signed, watched: spans.watched, missed: spans.missed } : null;
}

function drawCase(lay, trial, options) {
  const { c, spans, refused, single, rows, width } = lay;
  const now = Date.now();
  const account = trial || signedAccount(spans);
  const over = account ? account.meet : [];
  const counted = over.length ? over : mergeSpans(spans.flagged);
  const forgiven = countsRuns(c) ? [] : useAllowance(counted, c.seconds.allowance * 1000).used;
  const parts = [s("defs", null,
    s("pattern", { id: "hatch", width: 6, height: 6, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" },
      s("line", { class: "hatch", x1: 0, x2: 0, y1: 0, y2: 6 })),
    s("pattern", { id: "hatch-out", width: 6, height: 6, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" },
      s("line", { class: "hatch-out", x1: 0, x2: 0, y1: 0, y2: 6 })),
    s("pattern", { id: "dots", width: 6, height: 6, patternUnits: "userSpaceOnUse" }, s("circle", { class: "dot", cx: 2, cy: 2, r: 1 })))];
  parts.push(drawStrip(lay, now, options.covered));
  for (const row of rows) {
    parts.push(drawDates(row));
    if (!single) parts.push(drawYourLane(lay, row, account));
    parts.push(drawVendorLane(lay, row, over, forgiven), drawMeeting(lay, row, account, options.fuse), drawAxis(lay, row, over));
    if (refused) {
      const y = row.top + lay.size.lane / 2;
      const last = row.panels[row.panels.length - 1];
      parts.push(s("line", { class: "strike", x1: row.panels[0].x - 8, x2: Math.min(width, last.x + last.w + 8), y1: y, y2: y }));
    }
  }
  parts.push(drawAllowance(lay, counted), drawVerdictLabel(lay, account), drawLabels(lay, account));
  if (!account && !single && options.invite) {
    const wide = rows.flatMap((row) => row.panels.map((panel) => ({ panel, row }))).reduce((a, b) => (b.panel.w > a.panel.w ? b : a));
    const words = wide.panel.w > 300 ? "Drag here to mark when you were down" : wide.panel.w > 90 ? "Drag here" : "";
    parts.push(s("text", { class: "invite", x: wide.panel.x + wide.panel.w / 2, y: wide.row.yours + lay.size.lane / 2 + 6, "text-anchor": "middle", text: words }));
  }
  return s("svg", { class: "drawing", width, height: lay.height, viewBox: `0 0 ${width} ${lay.height}`, role: "img",
    "aria-label": drawingLabel(lay, account) }, parts);
}
