// Small helpers the other files share. Everything from a vendor feed is untrusted text, so
// it only reaches the page through textContent. Nothing in this folder writes markup from a string.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).dom = "3.0";

const SVG_NS = "http://www.w3.org/2000/svg";
const REPO = "https://github.com/Adwaith-R-Nair/bharpai";
const MINUTE = 60000;
const DAY = 24 * 60 * MINUTE;

function fillNode(el, props, children) {
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") el.setAttribute("class", value);
    else if (key === "text") el.textContent = value;
    else if (key === "on") for (const [name, fn] of Object.entries(value)) el.addEventListener(name, fn);
    else el.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of children.flat(3)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

const h = (tag, props, ...children) => fillNode(document.createElement(tag), props, children);

// A vendor's sentence can carry its own quotation marks at either end. Ours are then left out, so none shows twice.
const ownMarks = (text) => /^\s*["\u201c\u201d]|["\u201c\u201d]\s*$/.test(String(text));
const inMarks = (text) => (ownMarks(text) ? String(text) : `\u201c${text}\u201d`);
const quoted = (text) => h("q", { class: ownMarks(text) ? "own-marks" : null, text });
const s = (tag, props, ...children) => fillNode(document.createElementNS(SVG_NS, tag), props, children);
const $ = (id) => document.getElementById(id);
const button = (text, onClick, props) => h("button", { type: "button", text, on: { click: onClick }, ...props });

function safeLink(url, label) {
  // Feed links are untrusted. Only plain https links become anchors.
  if (typeof url === "string" && url.startsWith("https://")) {
    return h("a", { href: url, rel: "noopener noreferrer" }, label);
  }
  return document.createTextNode(label);
}

// ---------------------------------------------------------------- numbers and times

const plural = (n, one, many) => `${group(n)} ${n === 1 ? one : many}`;
const ms = (isoText) => Date.parse(isoText);
const isoOf = (at) => new Date(at).toISOString().replace(".000Z", "Z");

function group(value) {
  // Commas in the whole part, digits after the point kept as they were given.
  const [whole, rest] = String(value).split(".");
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + (rest === undefined ? "" : `.${rest}`);
}

// Minutes from seconds, one decimal, rounded down like the agent's own text.
const minutesOf = (seconds) => group((Math.floor(seconds / 6) / 10).toFixed(1));

const part = (at, options) => new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", ...options }).format(new Date(at));
const clock = (at) => part(at, { hour: "2-digit", minute: "2-digit" });
const dayMonth = (at) => part(at, { day: "numeric", month: "short" });
const dayFull = (at) => part(at, { day: "numeric", month: "long", year: "numeric" });
const weekday = (at) => `${part(at, { weekday: "short" })} ${dayMonth(at)}`;
const monthName = (at) => part(at, { month: "long" });
const stamp = (isoText) => (isoText ? `${dayMonth(ms(isoText))} ${new Date(isoText).getUTCFullYear()}, ${clock(ms(isoText))} UTC` : "");

function periodName(c) {
  if (c.period_kind !== "quarter") return `${monthName(ms(c.period_start))} ${new Date(c.period_start).getUTCFullYear()}`;
  return `${monthName(ms(c.period_start))} to ${monthName(ms(c.period_end) - 1)} ${new Date(c.period_start).getUTCFullYear()}`;
}

const shortPeriod = (label) => {
  // "2026-12" or "2026-Q4", as receipts write it.
  const [year, rest] = String(label).split("-");
  return /^\d\d$/.test(rest || "") ? `${monthName(Date.UTC(Number(year), Number(rest) - 1, 1))} ${year}` : `${rest || ""} ${year}`.trim();
};

// "12:29 to 17:12, 18 Dec" when the stretch runs past midnight.
const fromTo = (a, b) => `${clock(a)} to ${clock(b)}${dayMonth(a) === dayMonth(b) ? "" : `, ${dayMonth(b)}`}`;

const periodShort = (c) => periodName(c).replace(/[A-Z][a-z]+/g, (name) => name.slice(0, 3));

function ago(isoText) {
  const minutes = Math.round((Date.now() - ms(isoText)) / MINUTE);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${plural(minutes, "minute", "minutes")} ago`;
  const hours = Math.round(minutes / 60);
  return hours < 48 ? `${plural(hours, "hour", "hours")} ago` : `${Math.round(hours / 24)} days ago`;
}

function span(from, to) {
  // How long between two moments, in the largest unit that says something.
  const hours = Math.floor((to - from) / 3600000);
  if (hours < 1) return "less than an hour";
  return hours < 48 ? plural(hours, "hour", "hours") : plural(Math.floor(hours / 24), "day", "days");
}

// ---------------------------------------------------------------- files

async function getJson(path) {
  const reply = await fetch(path, { cache: "no-store" });
  if (!reply.ok) throw new Error(`${path} returned ${reply.status}`);
  return reply.json();
}

function saveFile(name, type, text) {
  // Made here, saved here. A blob link needs no permission from the page's security policy.
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = h("a", { href: url, download: name });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

function copyButton(label, text) {
  const el = button(label, async () => {
    try {
      await navigator.clipboard.writeText(typeof text === "function" ? text() : text);
      el.textContent = "Copied";
    } catch (err) {
      el.textContent = "Could not copy. Select the text instead.";
    }
    setTimeout(() => { el.textContent = label; }, 2500);
  });
  return el;
}

// Is motion welcome? Asked each time, because the setting can change while the page is open.
const still = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const goTo = (el, block = "start") => el.scrollIntoView({ behavior: still() ? "auto" : "smooth", block });

// The mark: vendor half above the clock, buyer half below.
function mark(outcome, size, cls) {
  const half = size / 2;
  const box = (props) => s("rect", { x: 1, width: size - 2, ...props });
  const shape = {
    CLAIM_READY: () => [box({ class: "m-both", y: 1, height: size - 2 })],
    EVIDENCE_REQUEST: () => [box({ class: "m-vendor", y: 1, height: half - 1 }),
      box({ class: "m-yours", y: half + 1.5, height: half - 2.5 })],
    REFUSED: () => [box({ class: "m-out", x: 3.5, width: size - 7, y: 1.5, height: size - 3 }),
      s("line", { class: "m-strike", x1: 0, x2: size, y1: half, y2: half })],
  }[outcome];
  return s("svg", { class: `mark ${cls || ""}`, width: size, height: size, viewBox: `0 0 ${size} ${size}`, "aria-hidden": "true" },
    shape ? shape() : []);
}
