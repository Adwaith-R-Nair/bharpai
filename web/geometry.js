// Where things go on the clock. Pure arithmetic, no page, so tests/test_site_geometry.py
// can run it in Node. Times are milliseconds, sizes are pixels.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).geometry = "2.0";

const PANEL_PAD = 15 * 60000;      // quiet time drawn on each side of an outage
const PANEL_MIN = 34;              // no panel is narrower than this
const TICK_STEPS = [5, 10, 15, 30, 60, 120, 240, 720, 1440];

// Outages closer than twice the padding share a panel. Each panel is one stretch of real time.
function panelsFor(spans) {
  const out = [];
  for (const [a, b] of spans.filter(([x, y]) => y > x).sort((x, y) => x[0] - y[0])) {
    const last = out[out.length - 1];
    if (last && a - PANEL_PAD <= last.to) last.to = Math.max(last.to, b + PANEL_PAD);
    else out.push({ from: a - PANEL_PAD, to: b + PANEL_PAD });
  }
  return out;
}

// Lay panels in rows at one shared scale (pixels per millisecond), as large as fits.
function packPanels(panels, width, gap, maxRows) {
  if (!panels.length) return { rows: [], scale: 0 };
  const rowsAt = (scale) => {
    const rows = [[]];
    let x = 0;
    for (const panel of panels) {
      const w = Math.max(PANEL_MIN, (panel.to - panel.from) * scale);
      if (x > 0 && x + gap + w > width + 0.01) { rows.push([]); x = 0; }
      if (x > 0) x += gap;
      rows[rows.length - 1].push({ ...panel, x, w, squeezed: (panel.to - panel.from) * scale < PANEL_MIN });
      x += w;
    }
    return rows;
  };
  // Never fewer rows than the narrowest panels need, with one to spare so the scale stays readable.
  const least = rowsAt(0).length;
  if (least >= maxRows && least > 1) maxRows = least + 1;
  let high = width / Math.max(...panels.map((panel) => panel.to - panel.from));
  let low = 0;
  if (rowsAt(high).length > maxRows) {
    for (let i = 0; i < 40; i += 1) {
      const mid = (low + high) / 2;
      if (rowsAt(mid).length > maxRows) high = mid; else low = mid;
    }
    high = low;
  }
  return { rows: rowsAt(high), scale: high };
}

const xIn = (panel, at) => panel.x + ((Math.min(Math.max(at, panel.from), panel.to) - panel.from) / (panel.to - panel.from)) * panel.w;
const timeIn = (panel, x) => panel.from + ((Math.min(Math.max(x, panel.x), panel.x + panel.w) - panel.x) / panel.w) * (panel.to - panel.from);

// The nearest panel to a point on one row, so a drag through a cut lands on an edge.
function panelAt(row, x) {
  let best = row[0];
  let distance = Infinity;
  for (const panel of row) {
    const d = x < panel.x ? panel.x - x : Math.max(0, x - panel.x - panel.w);
    if (d < distance) { best = panel; distance = d; }
  }
  return best;
}

function tickStep(pxPerMs, room) {
  return TICK_STEPS.find((step) => step * 60000 * pxPerMs >= room) || 0;
}

function ticksIn(panel, step) {
  const every = step * 60000;
  const out = [];
  if (!every) return out;
  for (let at = Math.ceil(panel.from / every) * every; at <= panel.to; at += every) out.push(at);
  return out;
}

// Walk the counted time from its start until the allowance is used up. The allowance is a
// length of time, so this is the part of the outage the vendor owes nothing for.
function useAllowance(spans, allowanceMs) {
  const used = [];
  let left = allowanceMs;
  let doneAt = null;
  for (const [a, b] of spans) {
    if (left <= 0) break;
    const end = Math.min(b, a + left);
    used.push([a, end]);
    left -= end - a;
    if (left <= 0) doneAt = end;
  }
  if (allowanceMs === 0 && spans.length) doneAt = spans[0][0];
  // Landing exactly on the end of the last outage means nothing is over the allowance.
  const over = spans.reduce((sum, [a, b]) => sum + b - a, 0) > allowanceMs;
  return { used, doneAt: over ? doneAt : null };
}

// Turn dragged stretches into the same kind of log a real probe writes: one check at each
// step, failing inside the stretch. The real rule (logcheck.js) then reads it back.
function logFromSpans(panels, spans, target) {
  const total = panels.reduce((sum, panel) => sum + (panel.to - panel.from) / 60000, 0);
  const step = Math.min(5, Math.max(1, Math.ceil(total / 15000))) * 60000;
  const lines = [];
  for (const panel of panels) {
    for (let at = Math.ceil(panel.from / 60000) * 60000; at <= panel.to; at += step) {
      const failed = spans.some(([a, b]) => at >= a && at <= b);
      lines.push(`${new Date(at).toISOString().replace(".000Z", "Z")},${target},${failed ? "fail" : "ok"}`);
    }
  }
  return lines.join("\n");
}

// ---------------------------------------------------------------- published credit tiers

// Percentages as whole ten-thousandths, so 99.98 is exact and no float decides a tier.
const tenThousandths = (text) => Math.round(Number(text) * 10000);

// The published tier for this much downtime. Same edges as sla.py: null when no row fits.
function tierFor(tiers, periodSeconds, downSeconds) {
  const up = (periodSeconds - Math.min(downSeconds, periodSeconds)) * 1000000;
  const cmp = (text) => up - tenThousandths(text) * periodSeconds;
  return tiers.find((tier) => (tier.lo === null || cmp(tier.lo) > 0 || (cmp(tier.lo) === 0 && tier.lo_inclusive))
    && (tier.hi === null || cmp(tier.hi) < 0 || (cmp(tier.hi) === 0 && tier.hi_inclusive))) || null;
}

if (typeof module !== "undefined") {
  module.exports = { panelsFor, packPanels, xIn, timeIn, panelAt, tickStep, ticksIn, useAllowance, logFromSpans, tierFor };
}
