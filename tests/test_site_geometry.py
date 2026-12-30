"""The case drawing's arithmetic, run in Node: where time lands, and what a drag is worth."""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"


@unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
class SiteGeometryTest(unittest.TestCase):
    def run_js(self, body: str):
        script = f"const load = (name) => require({json.dumps(str(WEB))} + '/' + name + '.js');\n" \
                 "const T = Date.parse('2026-12-20T00:00:00Z'), M = 60000;\n" \
                 f"const answer = (() => {{ {body} }})();\nconsole.log(JSON.stringify(answer));"
        done = subprocess.run(["node", "-e", script], text=True, capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_near_outages_share_a_panel_and_far_ones_do_not(self):
        got = self.run_js("return load('geometry').panelsFor([[T+300*M,T+310*M],[T,T+10*M],[T+30*M,T+40*M],[T+5*M,T+5*M]])"
                          ".map((p) => [(p.from-T)/M,(p.to-T)/M]);")
        self.assertEqual(got, [[-15, 55], [285, 325]])

    def test_panels_fit_the_width_the_rows_and_keep_one_scale(self):
        got = self.run_js("""
            const g = load('geometry'); const out = [];
            for (const width of [280, 358, 700, 1122]) for (const n of [1, 3, 8, 15]) for (const max of [2, 3]) {
              const panels = g.panelsFor(Array.from({length: n}, (_, i) => [T + i*1440*M, T + (i*1440 + 20 + (i*97)%700)*M]));
              const { rows, scale } = g.packPanels(panels, width, 18, max);
              const flat = rows.flat();
              out.push({ fits: flat.every((p) => p.x >= 0 && p.x + p.w <= width + 0.1), rows: rows.length <= Math.max(max, Math.ceil(n / Math.floor((width + 18) / 52)) + 1), all: flat.length === n,
                same: flat.every((p) => p.squeezed || Math.abs(p.w - (p.to - p.from) * scale) < 0.001) });
            }
            return out;""")
        self.assertTrue(all(all(row.values()) for row in got), got)

    def test_a_point_and_its_time_agree(self):
        got = self.run_js("const g = load('geometry'); const p = { from: T, to: T+100*M, x: 50, w: 400 };"
                          "return [g.xIn(p, T+25*M), (g.timeIn(p, 150)-T)/M, g.xIn(p, T-M), (g.timeIn(p, 9999)-T)/M];")
        self.assertEqual(got, [150, 25, 50, 100])

    def test_the_allowance_is_walked_from_the_start(self):
        got = self.run_js("""
            const u = load('geometry').useAllowance; const s = [[0, 100], [200, 300]];
            return [u(s, 150), u(s, 200), u(s, 500), u(s, 0), u([], 0)];""")
        self.assertEqual(got[0], {"used": [[0, 100], [200, 250]], "doneAt": 250})
        self.assertIsNone(got[1]["doneAt"])   # exactly the allowance is not over it
        self.assertIsNone(got[2]["doneAt"])
        self.assertEqual(got[3], {"used": [], "doneAt": 0})
        self.assertIsNone(got[4]["doneAt"])

    def test_a_dragged_stretch_is_worth_its_own_length_to_the_real_rule(self):
        # The drag is written out as a log and read back by logcheck.js, the rule the agent shares.
        got = self.run_js("""
            const g = load('geometry'), { checkLog } = load('logcheck');
            const iso = (at) => new Date(at).toISOString().replace('.000Z', 'Z');
            const flag = [T + 20*M, T + 80*M];
            const panels = g.panelsFor([flag]);
            const run = (a, b) => checkLog(g.logFromSpans(panels, [[T + a*M, T + b*M]], 'https://your-app.example/health'), [flag.map(iso)]);
            return [run(30, 55), run(10, 25), run(82, 90)].map((r) => [r.failing_s, r.unwatched_s, r.error || '']);""")
        self.assertEqual(got, [[1500, 0, ""], [300, 0, ""], [0, 0, ""]])

    def test_the_calendar_file_is_well_formed(self):
        text = self.run_js("return load('calendar').icsFile([{ uid: 'a@b', at: T, title: 'Ask, then; wait \\u0939\\u093f\\u0928\\u094d\\u0926\\u0940 ' + 'x'.repeat(120),"
                           " note: 'one\\ntwo', url: 'https://x.example/#a' }], T);")
        self.assertTrue(text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n"))
        self.assertNotRegex(text, r"(?<!\r)\n")
        for line in text.split("\r\n"):
            self.assertLessEqual(len(line.encode()), 75)
        whole = text.replace("\r\n ", "")
        self.assertIn("SUMMARY:Ask\\, then\\; wait", whole)
        self.assertIn("DESCRIPTION:one\\ntwo", whole)
        self.assertIn("DTSTART:20261220T000000Z", whole)
        self.assertEqual(len(re.findall("BEGIN:VALARM", whole)), 2)

    def test_the_address_is_read_with_care(self):
        got = self.run_js("""
            globalThis.readBill = load('trial').readBill; const { readAddress } = load('stack');
            return ['#vercel/x/2026-12?stack=vercel,github&bills=vercel:2000,github:12.50', '', '#%zz', '#a?stack=<b>,ok&bills=x:9e9,y:-1,z:0'].map(readAddress);""")
        self.assertEqual(got[0], {"place": "vercel/x/2026-12", "stack": ["vercel", "github"], "bills": {"vercel": 2000, "github": 12.5}})
        self.assertEqual(got[1], {"place": "", "stack": None, "bills": {}})
        self.assertEqual(got[2], {"place": "", "stack": None, "bills": {}})
        self.assertEqual(got[3], {"place": "a", "stack": ["ok"], "bills": {}})


if __name__ == "__main__":
    unittest.main()
