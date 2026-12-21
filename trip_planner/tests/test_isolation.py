import ast
import sys
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
FORBIDDEN_TOP = {
    "requests", "urllib", "urllib3", "http", "socket", "ssl", "ftplib", "smtplib", "xmlrpc", "asyncio",
    "flask", "django", "mysql", "pymysql", "sqlalchemy", "sqlite3", "subprocess", "shutil", "pandas", "numpy",
    "anthropic", "openai", "search_engine", "recommendation_engine", "chatbot", "road_distance", "backend",
}
WRITE_ALLOWED_FILES = {"cli.py"}
FORBIDDEN_ATTRS = {"environ", "getenv", "putenv"}
FORBIDDEN_CALLS = {"replace_file", "remove", "unlink", "rmdir", "rename", "makedirs", "mkdir", "write_text", "write_bytes"}


def source_files(include_tests=False):
    for path in sorted(PKG.rglob("*.py")):
        if "tests" in path.relative_to(PKG).parts and not include_tests:
            continue
        yield path


def parse(path):
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


class Isolation(unittest.TestCase):
    def test_only_stdlib_or_relative_imports_and_none_forbidden(self):
        stdlib = getattr(sys, "stdlib_module_names", None)
        for path in source_files():
            for node in ast.walk(parse(path)):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name.split(".")[0] for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    names = [node.module.split(".")[0]]
                for name in names:
                    self.assertNotIn(name, FORBIDDEN_TOP, f"{path.name} imports {name}")
                    if stdlib is not None:
                        self.assertIn(name, stdlib, f"{path.name} imports non-stdlib module {name}")

    def test_no_environment_or_api_key_access(self):
        for path in source_files():
            tree = parse(path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute):
                    self.assertNotIn(node.attr, FORBIDDEN_ATTRS, f"{path.name}: {node.attr}")
            text = path.read_text(encoding="utf-8").lower()
            for needle in ("api_key", "openrouteservice", "authorization"):
                self.assertNotIn(needle, text, f"{path.name} mentions {needle}")

    def test_no_writes_outside_cli(self):
        for path in source_files():
            if path.name in WRITE_ALLOWED_FILES:
                continue
            for node in ast.walk(parse(path)):
                if isinstance(node, ast.Call):
                    fn = node.func
                    name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else None
                    self.assertNotIn(name, FORBIDDEN_CALLS, f"{path.name} calls {name}")
                    if name == "open":
                        mode = None
                        if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                            mode = node.args[1].value
                        for kw in node.keywords:
                            if kw.arg == "mode" and isinstance(kw.value, ast.Constant):
                                mode = kw.value.value
                        self.assertTrue(mode is None or mode.startswith("r") and "+" not in mode,
                                        f"{path.name}: open() with mode {mode!r}")

    def test_cli_writes_only_via_out_argument(self):
        tree = parse(PKG / "cli.py")
        writes = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "open"
                  and len(n.args) > 1 and isinstance(n.args[1], ast.Constant) and "w" in n.args[1].value]
        self.assertEqual(len(writes), 1)

    def test_no_absolute_self_imports_in_package_modules(self):
        for path in source_files():
            for node in ast.walk(parse(path)):
                if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    self.assertFalse(node.module.startswith("trip_planner"), f"{path.name} uses an absolute self-import")

    def test_no_dataset_or_cache_files_are_bundled(self):
        bundled = [p.name for p in PKG.rglob("*") if p.suffix.lower() in {".csv", ".db", ".sqlite"} or p.name == "road_distance_cache.json"]
        self.assertEqual(bundled, [])


if __name__ == "__main__":
    unittest.main()
