"""Invariant 1: the deciding code cannot reach the model. Checked by reading the imports."""

import ast
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "bharpai"
MODEL_MODULES = {"llm", "reader", "investigator", "casework", "findings"}
DECIDING = ("gate", "sla", "bounds", "ledger", "clauses", "evidence", "cases", "clerk", "netpolicy",
            "feeds", "tenant", "derive", "store", "writeups", "evidence_help", "actions_check",
            "planner", "tools")


def imports_of(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {alias.name.split(".")[-1] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            found.add((node.module or "").split(".")[-1])
            found |= {alias.name for alias in node.names}
    return found


class BoundaryTest(unittest.TestCase):
    def test_deciding_modules_never_import_the_model(self):
        for name in DECIDING:
            path = SRC / f"{name}.py"
            self.assertTrue(path.exists(), name)
            self.assertEqual(imports_of(path) & MODEL_MODULES, set(), name)
        self.assertEqual(imports_of(SRC / "registry" / "__init__.py") & MODEL_MODULES, set())

    def test_only_netpolicy_opens_network_connections(self):
        allowed = {"netpolicy", "llm"}
        for path in SRC.rglob("*.py"):
            if path.stem in allowed:
                continue
            used = imports_of(path) & {"urllib", "request", "urlopen", "socket", "http", "requests", "httpx"}
            self.assertEqual(used, set(), path.name)

    def test_no_dashes_that_the_style_rules_ban(self):
        root = SRC.parents[1]
        for path in list(root.rglob("*.md")) + list(root.rglob("*.py")) + list(root.rglob("*.toml")) \
                + list((root / "web").rglob("*.*")):
            if ".git" in path.parts or "node_modules" in path.parts:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            self.assertNotIn("\u2014", text, path)
            self.assertNotIn("\u2013", text, path)


if __name__ == "__main__":
    unittest.main()
