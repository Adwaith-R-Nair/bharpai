"""The third-party files behind the page are the published ones, unchanged, and are credited."""

import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "web" / "vendor"


class VendorFiles(unittest.TestCase):
    def test_files_match_their_recorded_hashes(self):
        listed = dict(reversed(line.split()) for line in (VENDOR / "SHA256SUMS").read_text().splitlines())
        present = {path.name for path in VENDOR.iterdir()} - {"SHA256SUMS"}
        self.assertEqual(present, set(listed))
        for name, wanted in listed.items():
            self.assertEqual(hashlib.sha256((VENDOR / name).read_bytes()).hexdigest(), wanted, name)
        readme = (ROOT / "README.md").read_text()
        self.assertIn("three.js", readme)
        self.assertIn("GSAP", readme)


if __name__ == "__main__":
    unittest.main()
