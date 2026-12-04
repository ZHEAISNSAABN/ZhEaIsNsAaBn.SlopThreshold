"""The PyPI bundle must carry every sibling module the bundled tools
import: checker scripts run by path (their folder is on sys.path), and
zh.py imports safe_paths after inserting its own folder. A missing
helper only surfaces at runtime in a consumer repo, so pin it here.
Unittest style: the CI tool unit-test step runs unittest without pytest."""

import ast
import pathlib
import unittest

TOOLS = pathlib.Path(__file__).resolve().parent
ROOT = TOOLS.parent


def _bundled_names():
    tree = ast.parse((ROOT / "pypi" / "build_package.py").read_text(encoding="utf-8"))
    names = {}
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id in ("BUNDLED_TOOLS", "ROOT_HELPERS")):
            names[node.targets[0].id] = [elt.value for elt in node.value.elts]
    return names


def _local_imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    siblings = {p.stem for p in TOOLS.glob("*.py") if not p.name.startswith("test_")}
    return found & siblings


class BundleCompletenessTests(unittest.TestCase):
    def test_checker_helpers_are_bundled(self):
        names = _bundled_names()
        bundled = {pathlib.Path(n).stem for n in names["BUNDLED_TOOLS"]}
        for tool in names["BUNDLED_TOOLS"]:
            for dep in _local_imports(TOOLS / tool):
                self.assertIn(dep, bundled, f"{tool} imports {dep}, missing from BUNDLED_TOOLS")

    def test_zh_helpers_are_bundled(self):
        # zh.py reaches safe_paths via its own folder (package root) and
        # codeql_report via find_tool (tools/); both must ship.
        names = _bundled_names()
        root_helpers = {pathlib.Path(n).stem for n in names["ROOT_HELPERS"]}
        bundled = {pathlib.Path(n).stem for n in names["BUNDLED_TOOLS"]}
        self.assertIn("safe_paths", root_helpers)
        for dep in _local_imports(TOOLS / "zh.py"):
            self.assertIn(dep, root_helpers | bundled, f"zh.py imports {dep}, not bundled")


if __name__ == "__main__":
    unittest.main()
