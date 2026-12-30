"""The page must have words for every code the agent can write, and must hold together as files."""

import json
import re
import shutil
import subprocess
import unittest
from html.parser import HTMLParser
from pathlib import Path

from bharpai import gate

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
SCRIPTS = sorted(path for path in WEB.glob("*.js"))
DASHES = (chr(0x2013), chr(0x2014))


class Page(HTMLParser):
    """Collects the text, ids and local files of index.html."""

    def __init__(self):
        super().__init__()
        self.text, self.ids, self.files, self.version, self.inline = [], [], [], "", []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "html":
            self.version = attrs.get("data-version", "")
        if "id" in attrs:
            self.ids.append(attrs["id"])
        self.inline += [f"{tag} {name}" for name in attrs if name == "style" or name.startswith("on")]
        link = attrs.get("src") or (attrs.get("href") if tag in ("link", "a") else "")
        if link and not re.match(r"[a-z]+:|#", link):
            self.files.append(link)

    def handle_data(self, data):
        self.text.append(data)


class SiteWordsTest(unittest.TestCase):
    def setUp(self):
        self.html = (WEB / "index.html").read_text(encoding="utf-8")
        self.page = Page()
        self.page.feed(self.html)
        self.scripts = {path.name: path.read_text(encoding="utf-8") for path in SCRIPTS}

    @unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
    def test_every_reason_code_has_words(self):
        done = subprocess.run(["node", "-p", "JSON.stringify(require(process.argv[1]))", str(WEB / "words.js")],
                              text=True, capture_output=True, timeout=30, check=True)
        words = json.loads(done.stdout)
        self.assertEqual(sorted(set(gate.REASONS) - set(words["REASON_WORDS"])), [])
        for text in [*words["REASON_WORDS"].values(), *words["SHORT_WORDS"].values(), *words["REFUSAL_HELP"].values()]:
            self.assertNotRegex(text.lower(), r"prove|breach")

    def test_no_long_dashes_and_no_banned_words(self):
        for path in [*SCRIPTS, *WEB.glob("*.css"), *WEB.glob("*.html"), *WEB.glob("*.json")]:
            text = path.read_text(encoding="utf-8")
            for dash in DASHES:
                self.assertNotIn(dash, text, path.name)
        self.assertNotRegex(" ".join(self.page.text).lower(), r"\b(proves?|breach\w*)\b")

    def test_every_part_carries_the_page_version(self):
        # Old cached files beside new ones are caught by this number, so all of them must agree.
        version = self.page.version
        self.assertTrue(version)
        self.assertIn(f'const VERSION = "{version}";', self.scripts["app.js"])
        parts = json.loads(re.search(r"const PARTS = (\[.*?\]);", self.scripts["app.js"]).group(1))
        for part in parts:
            self.assertIn(f'.{part} = "{version}";', self.scripts[f"{part}.js"], part)
        loaded = [link for link in self.page.files if re.search(r"\.(js|css)\b", link)]
        self.assertEqual([link for link in loaded if not link.endswith(f"?v={version}")], [])
        self.assertEqual({link.split("?")[0] for link in loaded if ".js" in link}, set(self.scripts))
        self.assertEqual(set(parts) | {"app", "logcheck"}, {name[:-3] for name in self.scripts})

    def test_every_file_the_page_names_exists(self):
        for link in self.page.files:
            self.assertTrue((WEB / link.split("?")[0]).is_file(), link)
        self.assertTrue((WEB / "share.png").is_file())
        for css in WEB.glob("*.css"):
            for link in re.findall(r"url\(\"?([^)\"]+)\"?\)", css.read_text(encoding="utf-8")):
                if not link.startswith("#"):
                    self.assertTrue((WEB / link).is_file(), f"{css.name}: {link}")

    def test_the_page_stays_inside_its_own_policy(self):
        self.assertIn("default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'", self.html)
        self.assertNotIn("unsafe-", self.html)
        self.assertEqual(self.page.inline, [])
        for name, text in self.scripts.items():
            self.assertNotRegex(text, r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function", name)

    def test_every_id_the_scripts_ask_for_is_on_the_page_or_made_by_a_script(self):
        made = set(re.findall(r'\bid: "([a-z-]+)"', " ".join(self.scripts.values())))
        for name, text in self.scripts.items():
            for wanted in re.findall(r'\$\("([a-z-]+)"\)', text):
                self.assertIn(wanted, {*self.page.ids, *made}, name)
        self.assertEqual(len(self.page.ids), len(set(self.page.ids)))


if __name__ == "__main__":
    unittest.main()
