// Deadlines as a calendar file, made in the browser. RFC 5545: CRLF, folded lines, escapes.
"use strict";
(globalThis.BHARPAI = globalThis.BHARPAI || {}).calendar = "3.0";

const icsText = (text) => String(text).replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\r?\n/g, "\\n");
const icsTime = (at) => new Date(at).toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");

function icsFold(line) {
  // At most 75 bytes a line. Count bytes, not letters, and never cut a letter in half.
  const bytes = (text) => new TextEncoder().encode(text).length;
  const out = [];
  let now = "";
  for (const letter of line) {
    if (bytes(now + letter) > (out.length ? 74 : 75)) { out.push(now); now = ""; }
    now += letter;
  }
  out.push(now);
  return out.join("\r\n ");
}

// events: [{ uid, at, title, note, url }]. Each is a moment, with reminders 7 days and 1 day before.
function icsFile(events, madeAt) {
  const alarm = (days, title) => ["BEGIN:VALARM", "ACTION:DISPLAY", `DESCRIPTION:${icsText(title)}`, `TRIGGER:-P${days}D`, "END:VALARM"];
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Bharpai//Deadlines//EN", "CALSCALE:GREGORIAN",
    ...events.flatMap((e) => ["BEGIN:VEVENT", `UID:${icsText(e.uid)}`, `DTSTAMP:${icsTime(madeAt)}`,
      `DTSTART:${icsTime(e.at)}`, `DTEND:${icsTime(e.at)}`, `SUMMARY:${icsText(e.title)}`,
      `DESCRIPTION:${icsText(e.note)}`, ...(e.url ? [`URL:${e.url}`] : []), "TRANSP:TRANSPARENT",
      ...alarm(7, e.title), ...alarm(1, e.title), "END:VEVENT"]),
    "END:VCALENDAR"];
  return `${lines.map(icsFold).join("\r\n")}\r\n`;
}

if (typeof module !== "undefined") module.exports = { icsFile };
