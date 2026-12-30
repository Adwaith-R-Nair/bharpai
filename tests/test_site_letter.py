"""The letter the page writes from a trial must be the letter the agent would write.

web/letter.js repeats the sentences of clerk.py and the order of the checks in gate.py, so a
visitor can see a draft fill in while they try a log. Two copies drift apart, so this test makes
real case files with the agent, gives the page the case without a log plus the log's text, gives
the agent the same log as evidence, and compares the two drafts word for word.
"""

import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from bharpai import feeds, ledger, registry
from tests.helpers import at, raw_incident
from tests.test_registry_clauses import GOOD
from tests.test_review import PER_INCIDENT, WITH_LOGS
from tests.test_review3 import FINE, FakeReader, RunHarness, api_outage
from tests.test_site_tiers import WEB
from tests.test_run import SLA_PAGE

FILES = ("dom", "words", "geometry", "logcheck", "drawing", "trial", "letter")
RUNNER = """
const fs = require("fs"), vm = require("vm");
const page = vm.createContext({ Intl, Date, URL, URLSearchParams, console });
for (const name of %s) vm.runInContext(fs.readFileSync(process.argv[1] + "/" + name + ".js", "utf8"), page);
page.given = JSON.parse(fs.readFileSync(0, "utf8"));
console.log(vm.runInContext(`JSON.stringify(given.map(({ c, log, decision, tiers, tenant, modelOn }) => {
  const account = readTrial(c, panelsFor(caseSpans(c).all), { text: log, spans: [] });
  const out = trialLetter(c, account, { doubts: doubtsOf(c, decision), tiers, tenant, modelOn });
  return { reason: out.reason, draft: out.lines ? plainLetter(out.lines) : "", checks: out.checks || [], missing: out.missing || "", afterFix: AFTER_FIX };
}))`, page));
""" % json.dumps(FILES)

NOTICE = '''  [[vendor.quote]]
  key = "notice"
  text = "tell us within five business days"
  must_contain = ["five"]
  [[vendor.quote]]
  key = "cause_exclusion"
  text = "excluding third-party faults"
  must_contain = ["third-party"]
  [[vendor.scope]]'''
RICH = WITH_LOGS.replace("  [[vendor.scope]]", NOTICE)
RICH_PAGE = SLA_PAGE + b"<p>tell us within five business days</p><p>excluding third-party faults</p>"
GAP = WITH_LOGS.replace('hi = "99.9"\n', 'hi = "95"\n').replace("below 99.9%: 10% credit", "below 95%: 10% credit") \
    .replace('must_contain = ["10%"]', 'must_contain = ["10%", "95"]')
FORMULA = WITH_LOGS.replace('credit_model = "tiers"', 'credit_model = "formula"') \
    .replace('''  [[vendor.tier]]
  hi = "99.9"
  hi_inclusive = false
  credit_pct = 10
  quote = "tier"
''', "").replace('key = "tier"', 'key = "formula"')
THIRD_PARTY = {**FINE, "cause": "third_party", "cause_quote": "Errors."}


def probe(*stretches, step=1, watch=60):
    """A log that checks each day from 09:50 for `watch` minutes and fails inside the stretches."""
    failed = [(at(a), at(b)) for a, b in stretches]
    lines = []
    for day in sorted({a.date() for a, _ in failed}):
        first = at(f"{day}T09:50:00Z")
        for minute in range(0, watch + 1, step):
            when = first + timedelta(minutes=minute)
            lines.append(f"{feeds.iso(when)},https://t.example/health,{'fail' if any(a <= when <= b for a, b in failed) else 'ok'}")
    return "\n".join(lines)


def day(number, start, end):
    return f"2026-12-{number:02d}T{start}:00Z", f"2026-12-{number:02d}T{end}:00Z"


@unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
class SiteLetterTest(RunHarness):
    def one(self, name, toml, incidents, log, page=SLA_PAGE, reader=None):
        """The case with no log, for the page, and the same case with the log, from the agent."""
        self.vendors = registry.parse(toml)
        self.world.sla, self.world.incidents = page, incidents
        base = 'name = "T"\n[[subscription]]\nvendor = "acme"\nplan = "Enterprise"\nuses = ["API"]\n'
        got = []
        for tenant in (base, base + 'evidence = "probe.csv"\nevidence_for = ["API"]\n'):
            with tempfile.TemporaryDirectory() as folder:
                self.root, self.tenant = Path(folder), Path(folder) / "tenant.toml"
                (self.root / "probe.csv").write_text(log + "\n")
                self.tenant.write_text(tenant)
                self.go(reader() if reader else None)
                receipts = [r.body() for r in ledger.read(self.root / "data" / "ledger.jsonl")]
                got.append((self.case(), [r for r in receipts if r["kind"] == "DECISION"][-1]))
        (bare, decision), (known, _) = got
        vendor = self.vendors[0]
        tiers = [{"lo": t.lo, "hi": t.hi, "lo_inclusive": t.lo_inclusive, "hi_inclusive": t.hi_inclusive, "credit_pct": t.credit_pct}
                 for t in vendor.tiers] if vendor.credit_model == "tiers" else None
        return name, {"c": bare, "log": log, "decision": decision, "tiers": tiers, "tenant": "T", "modelOn": reader is not None}, known

    def test_a_vendor_that_asks_for_logs_has_the_sentence_that_says_so(self):
        # The page learns from that sentence whether the letter says "our log files are attached".
        for vendor in registry.load():
            if not vendor.unpinned:
                self.assertEqual(vendor.quote("evidence") is not None, vendor.customer_logs_required, vendor.id)

    def test_the_page_writes_the_agents_letter(self):
        whole = lambda n: probe(*[day(i, "10:00", "10:45") for i in range(1, n + 1)], watch=80)  # noqa: E731
        fix = raw_incident(components=("API",), updates=[
            ("2026-12-10T10:00:00Z", "investigating", "Errors.", [("API", "operational", "major_outage")]),
            ("2026-12-10T10:10:00Z", "monitoring", "A fix is out.", []),
            ("2026-12-10T11:00:00Z", "resolved", "Resolved.", [("API", "major_outage", "operational")])])
        fine = lambda: FakeReader({"a": FINE}, stored=[])  # noqa: E731
        blamed = lambda: FakeReader({"a": THIRD_PARTY}, stored=[])  # noqa: E731
        silent = lambda: FakeReader({}, stored=[])  # noqa: E731
        one = [api_outage("a", 10)]
        enough = probe(day(10, "10:00", "10:50"), watch=80)
        given = [
            self.one("enough", WITH_LOGS, one, enough),
            self.one("the vendor needs no log, so none is attached", GOOD, one, enough),
            self.one("notice and exclusion", RICH, one, enough, RICH_PAGE),
            self.one("a hole in the credit table", GAP, one, enough, SLA_PAGE.replace(b"below 99.9%", b"below 95%")),
            self.one("a formula", FORMULA, one, enough),
            self.one("more than twelve windows", WITH_LOGS, [api_outage(f"i{n}", n) for n in range(1, 15)], whole(14)),
            self.one("an incident past its own day", PER_INCIDENT,
                     [api_outage("old", 1, created="2026-11-29T10:00:00Z"), api_outage("new", 20)],
                     probe(day(1, "10:00", "10:50"), day(20, "10:00", "10:50"), watch=80),
                     SLA_PAGE + b"<p>by the end of the billing month following</p>"),
            self.one("after a fix", WITH_LOGS, [fix], enough),
            self.one("read by the model", RICH, one, enough, RICH_PAGE, fine),
            self.one("an outside cause", RICH, one, enough, RICH_PAGE, blamed),
            self.one("a write-up nobody read", WITH_LOGS, one, enough, SLA_PAGE, silent),
            self.one("too little", WITH_LOGS, one, probe(day(10, "10:00", "10:20"), watch=80)),
            self.one("not watching", WITH_LOGS, one, probe(day(10, "10:00", "10:20"), watch=35)),
            self.one("just over the allowance", WITH_LOGS, one, probe(day(10, "10:00", "10:45"), watch=80)),
            self.one("just under the allowance", WITH_LOGS, one, probe(day(10, "10:00", "10:44"), watch=80)),
        ]
        done = subprocess.run(["node", "-e", RUNNER, str(WEB)], input=json.dumps([item for _, item, _ in given]),
                              text=True, capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        drafts = 0
        for (name, _item, known), page in zip(given, json.loads(done.stdout)):
            with self.subTest(name):
                self.assertEqual(page["reason"], known["reasons"][0]["code"])
                self.assertEqual(page["draft"], known["claim_draft"])
                self.assertEqual(bool(page["missing"]), known["claim_draft"] == "")
                self.assertNotRegex(page["missing"].lower(), r"\bsend\b|breach|prove")
                # The page cannot see when each update was posted. It always says so, and the
                # agent's own line about it is the only one the page may lack.
                self.assertEqual([line for line in page["checks"] if line != page["afterFix"]],
                                 [line for line in known["before_filing"] if "a fix was in place" not in line])
                self.assertEqual(page["afterFix"] in page["checks"], known["claim_draft"] != "")
                drafts += known["claim_draft"] != ""
        self.assertEqual(drafts, 10)


if __name__ == "__main__":
    unittest.main()
