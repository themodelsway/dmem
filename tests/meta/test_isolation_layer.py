"""project-isolation spec: only the scoping layer reads the decision tables, and every read there names its
projects."""
import ast
import re
import unittest

from dmem import ledger
from tests.support import PACKAGE_ROOT

LAYER = {"ledger.py", "search.py", "schema.py"}
TABLES = set(ledger.PROJECT_TABLES) | {"decisions_fts"}
SQL_USE = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE)\s+(" + "|".join(sorted(TABLES)) + r")\b")


def sql_strings(tree: ast.AST) -> list[str]:
    """Every string constant (and f-string part) in a module."""
    found = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    return found


class LayerTests(unittest.TestCase):
    def test_no_module_outside_the_layer_reads_a_decision_table(self):
        for path in sorted(PACKAGE_ROOT.rglob("*.py")):
            if path.name in LAYER and path.parent == PACKAGE_ROOT:
                continue
            with self.subTest(module=str(path.relative_to(PACKAGE_ROOT))):
                hits = [s for s in sql_strings(ast.parse(path.read_text(encoding="utf-8"))) if SQL_USE.search(s)]
                self.assertEqual(hits, [])

    def test_every_ledger_read_names_its_projects(self):
        tree = ast.parse((PACKAGE_ROOT / "ledger.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and not node.name.startswith("_") and node.name not in (
                    "apply", "norm", "words", "clause", "projects"):
                params = [a.arg for a in node.args.args]
                with self.subTest(function=node.name):
                    self.assertTrue({"project_id", "scope"} & set(params), params)

    def test_every_search_names_its_scope(self):
        tree = ast.parse((PACKAGE_ROOT / "search.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and any(SQL_USE.search(s) for s in sql_strings(node)):
                with self.subTest(function=node.name):
                    self.assertIn("scope", [a.arg for a in node.args.args])


if __name__ == "__main__":
    unittest.main()
