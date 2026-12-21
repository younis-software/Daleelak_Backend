#!/usr/bin/env python3

import argparse
import ast
import atexit
import copy
import datetime as _dt
import hashlib
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

TOOLS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TOOLS_DIR.parent
PACKAGE_DIR = PROJECT_ROOT / "recommendation_engine"
STATE_DIR = TOOLS_DIR / ".mutation_state"
REPORT_MD = TOOLS_DIR / "mutation_report.md"
REPORT_JSON = TOOLS_DIR / "mutation_report.json"
PROGRESS = TOOLS_DIR / ".mutation_progress.jsonl"
DATASET_ENV = "RECOMMENDATION_DATASET_PATH"

sys.path.insert(0, str(TOOLS_DIR))
from mutation_catalog import CATALOG  # noqa: E402  (data only)

RELEVANT_TESTS = {
    "engine.py": ["test_ranking", "test_adjustments", "test_feedback", "test_explain_and_api"],
    "hours.py": ["test_hours", "test_explain_and_api"],
    "loader.py": ["test_loader"],
    "models.py": ["test_loader", "test_ranking"],
    "textutil.py": ["test_loader", "test_taxonomy_and_profile"],
    "taxonomy.py": ["test_taxonomy_and_profile", "test_ranking"],
    "profile.py": ["test_taxonomy_and_profile", "test_feedback"],
    "scoring.py": ["test_ranking", "test_adjustments"],
    "ranker.py": ["test_adjustments", "test_ranking"],
    "feedback.py": ["test_feedback"],
    "explain.py": ["test_explain_and_api", "test_ranking"],
    "i18n.py": ["test_explain_and_api", "test_ranking"],
    "geo.py": ["test_adjustments"],
    "__main__.py": ["test_explain_and_api"],
    "__init__.py": ["test_explain_and_api"],
    "errors.py": ["test_ranking"],
    "interests.json": ["test_taxonomy_and_profile", "test_ranking"],
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def rel(path: Path) -> str:
    return path.relative_to(PROJECT_ROOT).as_posix()


def production_files() -> List[Path]:
    files = sorted(PACKAGE_DIR.glob("*.py"))
    files += sorted((PROJECT_ROOT / "config").glob("*.json"))
    return files


def decode(data: bytes) -> Tuple[str, str]:
    text = data.decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    return text.replace("\r\n", "\n"), newline


def encode(text: str, newline: str) -> bytes:
    return (text.replace("\n", newline) if newline != "\n" else text).encode("utf-8")


def snapshot_project() -> Dict[str, str]:
    ignore_prefixes = (".mutation_state/",)
    ignore_files = {"tools/mutation_report.md", "tools/mutation_report.json", "tools/mutation_report_partial.md",
                    "tools/mutation_report_partial.json", "tools/.mutation_progress.jsonl"}
    result = {}
    for path in sorted(PROJECT_ROOT.rglob("*")):
        if not path.is_file():
            continue
        name = rel(path)
        if name in ignore_files or any(name.startswith("tools/" + p) for p in ignore_prefixes):
            continue
        result[name] = sha256_bytes(path.read_bytes())
    return result


class SourceGuard:
    MANIFEST = STATE_DIR / "pending.json"

    def __init__(self, files: List[Path]):
        self.files = files
        self.original: Dict[Path, bytes] = {}
        self.times: Dict[Path, Tuple[int, int]] = {}
        self.hashes: Dict[Path, str] = {}
        self.installed: Optional[Path] = None
        self.active = False

    def arm(self) -> None:
        backups = STATE_DIR / "backups"
        backups.mkdir(parents=True, exist_ok=True)
        manifest = {"created": _dt.datetime.now().isoformat(), "files": {}}
        for path in self.files:
            data = path.read_bytes()
            stat = path.stat()
            self.original[path] = data
            self.times[path] = (stat.st_atime_ns, stat.st_mtime_ns)
            self.hashes[path] = sha256_bytes(data)
            backup = backups / (rel(path).replace("/", "__"))
            shutil.copy2(path, backup)
            manifest["files"][rel(path)] = {"sha256": self.hashes[path], "backup": backup.name}
        self.MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        self.active = True
        atexit.register(self.restore_all)
        for name in ("SIGINT", "SIGTERM", "SIGBREAK", "SIGHUP"):
            sig = getattr(signal, name, None)
            if sig is not None:
                try:
                    signal.signal(sig, self._on_signal)
                except (ValueError, OSError):
                    pass

    def _on_signal(self, signum, _frame):
        self.restore_all()
        raise KeyboardInterrupt(f"interrupted by signal {signum}")

    def disarm(self) -> None:
        self.active = False
        shutil.rmtree(STATE_DIR, ignore_errors=True)

    def install(self, path: Path, data: bytes) -> None:
        self.installed = path
        path.write_bytes(data)

    def restore(self, path: Path) -> None:
        if path in self.original:
            path.write_bytes(self.original[path])
            os.utime(path, ns=self.times[path])
        if self.installed == path:
            self.installed = None

    def restore_all(self) -> None:
        for path, data in self.original.items():
            try:
                if not path.exists() or path.read_bytes() != data:
                    path.write_bytes(data)
                    os.utime(path, ns=self.times[path])
            except OSError as exc:  # pragma: no cover - last resort message
                print(f"!! could not restore {path}: {exc}", file=sys.stderr)
        self.installed = None

    def mismatches(self) -> List[str]:
        bad = []
        for path, digest in self.hashes.items():
            if not path.exists() or sha256_bytes(path.read_bytes()) != digest:
                bad.append(rel(path))
        return bad

    @classmethod
    def recover(cls) -> List[str]:
        if not cls.MANIFEST.exists():
            shutil.rmtree(STATE_DIR, ignore_errors=True)
            return []
        manifest = json.loads(cls.MANIFEST.read_text(encoding="utf-8"))
        restored = []
        for name, info in manifest["files"].items():
            target = PROJECT_ROOT / name
            backup = STATE_DIR / "backups" / info["backup"]
            if not backup.exists():
                print(f"!! backup missing for {name}; cannot recover it", file=sys.stderr)
                continue
            data = backup.read_bytes()
            if sha256_bytes(data) != info["sha256"]:
                print(f"!! backup of {name} is corrupt; not restoring from it", file=sys.stderr)
                continue
            if not target.exists() or target.read_bytes() != data:
                target.write_bytes(data)
                shutil.copystat(backup, target)
                restored.append(name)
        shutil.rmtree(STATE_DIR, ignore_errors=True)
        return restored


class Mutant:
    def __init__(self, mutant_id, origin, category, path, line, function, description, new_text=None, error=None):
        self.id = mutant_id
        self.origin = origin
        self.category = category
        self.path = path
        self.line = line
        self.function = function
        self.description = description
        self.new_text = new_text
        self.error = error

    @property
    def file(self) -> str:
        return rel(self.path)


def enclosing_names(text: str) -> List[Tuple[int, int, str]]:
    spans: List[Tuple[int, int, str]] = []

    def walk(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}{child.name}"
                spans.append((child.lineno, child.end_lineno or child.lineno, name))
                walk(child, name + ".")
            else:
                walk(child, prefix)

    walk(ast.parse(text), "")
    return spans


def function_at(spans, line: int) -> str:
    best = None
    for start, end, name in spans:
        if start <= line <= end and (best is None or (end - start) < (best[1] - best[0])):
            best = (start, end, name)
    return best[2] if best else "<module>"


def build_curated(selected: Dict[Path, Tuple[str, str]]) -> List[Mutant]:
    mutants: List[Mutant] = []
    for entry in CATALOG:
        path = PROJECT_ROOT / entry["file"]
        mid = f"curated:{entry['id']}"
        if path not in selected:
            mutants.append(Mutant(mid, "curated", entry["category"], path, 0, "?", entry["description"],
                                  error=f"file is not a tracked production file: {entry['file']}"))
            continue
        text, _newline = selected[path]
        old, new = entry["old"], entry["new"]
        count = text.count(old)
        if count != 1:
            reason = "original text not found in file" if count == 0 else f"original text is ambiguous ({count} matches)"
            mutants.append(Mutant(mid, "curated", entry["category"], path, 0, "?", entry["description"], error=reason))
            continue
        if old == new:
            mutants.append(Mutant(mid, "curated", entry["category"], path, 0, "?", entry["description"],
                                  error="mutation does not change the code"))
            continue
        index = text.index(old)
        line = text.count("\n", 0, index) + 1
        mutated = text[:index] + new + text[index + len(old):]
        function = "<config>"
        error = None
        if path.suffix == ".py":
            function = function_at(enclosing_names(text), line)
            try:
                compile(mutated, str(path), "exec")
            except SyntaxError as exc:
                error = f"mutated code does not compile: {exc.msg} (line {exc.lineno})"
        else:
            try:
                json.loads(mutated)
            except ValueError as exc:
                error = f"mutated JSON is invalid: {exc}"
        mutants.append(Mutant(mid, "curated", entry["category"], path, line, function,
                              entry["description"], None if error else mutated, error))
    return mutants


_CMP = {
    ast.Lt: (ast.LtE, "< -> <="), ast.LtE: (ast.Lt, "<= -> <"),
    ast.Gt: (ast.GtE, "> -> >="), ast.GtE: (ast.Gt, ">= -> >"),
    ast.Eq: (ast.NotEq, "== -> !="), ast.NotEq: (ast.Eq, "!= -> =="),
    ast.Is: (ast.IsNot, "is -> is not"), ast.IsNot: (ast.Is, "is not -> is"),
    ast.In: (ast.NotIn, "in -> not in"), ast.NotIn: (ast.In, "not in -> in"),
}
_ARITH = {
    ast.Add: (ast.Sub, "+ -> -"), ast.Sub: (ast.Add, "- -> +"),
    ast.Mult: (ast.Div, "* -> /"), ast.Div: (ast.Mult, "/ -> *"),
    ast.Pow: (ast.Mult, "** -> *"),
}
_ARITH_CATEGORY = "arithmetic"


def _is_stringy(node: ast.AST) -> bool:
    return isinstance(node, ast.JoinedStr) or (isinstance(node, ast.Constant) and isinstance(node.value, str))


class _Walker(ast.NodeTransformer):

    def __init__(self, target: int = -1):
        self.target = target
        self.counter = 0
        self.sites: List[dict] = []
        self.stack: List[str] = []
        self.applied = False

    def _site(self, kind: str, category: str, node: ast.AST, desc: str) -> bool:
        index = self.counter
        self.counter += 1
        self.sites.append({
            "index": index, "kind": kind, "category": category,
            "line": getattr(node, "lineno", 0), "function": ".".join(self.stack) or "<module>",
            "description": desc,
        })
        return index == self.target

    def _scope(self, node, name):
        self.stack.append(name)
        self.generic_visit(node)
        self.stack.pop()
        return node

    def visit_FunctionDef(self, node):
        return self._scope(node, node.name)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        return self._scope(node, node.name)

    def visit_AnnAssign(self, node):
        return node

    def visit_JoinedStr(self, node):
        return node

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name) and node.func.id in {"round", "range", "len"}:
            self.visit(node.func)
            return node
        return self.generic_visit(node)

    def visit_Compare(self, node):
        self.generic_visit(node)
        for i, op in enumerate(node.ops):
            mapped = _CMP.get(type(op))
            if mapped and self._site("cmp", "comparison", node, f"`{ast.unparse(node)[:70]}`: {mapped[1]}"):
                node.ops[i] = mapped[0]()
                self.applied = True
        return node

    def visit_BinOp(self, node):
        self.generic_visit(node)
        mapped = _ARITH.get(type(node.op))
        if mapped and not (_is_stringy(node.left) or _is_stringy(node.right)):
            if self._site("arith", _ARITH_CATEGORY, node, f"`{ast.unparse(node)[:70]}`: {mapped[1]}"):
                node.op = mapped[0]()
                self.applied = True
        return node

    def visit_BoolOp(self, node):
        self.generic_visit(node)
        label = "and -> or" if isinstance(node.op, ast.And) else "or -> and"
        if self._site("bool", "boolean logic", node, f"`{ast.unparse(node)[:70]}`: {label}"):
            node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
            self.applied = True
        return node

    def visit_UnaryOp(self, node):
        self.generic_visit(node)
        if isinstance(node.op, ast.Not):
            if self._site("not", "boolean logic", node, f"`{ast.unparse(node)[:70]}`: remove `not`"):
                self.applied = True
                return node.operand
        return node

    def visit_Constant(self, node):
        value = node.value
        if isinstance(value, bool):
            if self._site("const", "constant", node, f"`{value}` -> `{not value}`"):
                self.applied = True
                return ast.copy_location(ast.Constant(not value), node)
        elif isinstance(value, (int, float)):
            if isinstance(value, int):
                new = 1 if value == 0 else (0 if value == 1 else value + 1)
            else:
                new = 1.0 if value == 0 else (0.0 if value == 1.0 else value * 2)
            if self._site("const", "constant", node, f"`{value!r}` -> `{new!r}`"):
                self.applied = True
                return ast.copy_location(ast.Constant(new), node)
        return node


def build_ast_mutants(path: Path, text: str, only_ids: Optional[set] = None) -> List[Mutant]:
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return [Mutant(f"ast:{rel(path)}:unparseable", "ast", "n/a", path, 0, "?", "file could not be parsed",
                       error=f"cannot parse original file: {exc}")]
    walker = _Walker()
    walker.visit(copy.deepcopy(tree))
    baseline_text = ast.unparse(tree)
    mutants: List[Mutant] = []
    for site in walker.sites:
        mid = f"ast:{path.name}:L{site['line']}:{site['kind']}#{site['index']}"
        applier = _Walker(target=site["index"])
        mutated_tree = applier.visit(copy.deepcopy(tree))
        error = None
        new_text = None
        if not applier.applied:
            error = "mutation site could not be re-located"
        else:
            ast.fix_missing_locations(mutated_tree)
            new_text = ast.unparse(mutated_tree) + "\n"
            if new_text.strip() == baseline_text.strip():
                error, new_text = "mutation does not change the code", None
            else:
                try:
                    compile(new_text, str(path), "exec")
                except SyntaxError as exc:
                    error, new_text = f"mutated code does not compile: {exc.msg}", None
        mutants.append(Mutant(mid, "ast", site["category"], path, site["line"], site["function"],
                              site["description"], new_text, error))
    return mutants


def pytest_env(dataset: Optional[str]) -> Dict[str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPYCACHEPREFIX"] = str(STATE_DIR / "pycache_unused")
    env["PYTHONHASHSEED"] = "0"
    env["PYTHONIOENCODING"] = "utf-8"
    if dataset:
        env[DATASET_ENV] = dataset
    return env


def run_pytest(env: Dict[str, str], timeout: float, fail_fast: bool, first: List[str], include_rest: bool = True) -> dict:
    junit = STATE_DIR / "junit.xml"
    if junit.exists():
        junit.unlink()
    command = [sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", f"--junitxml={junit}"]
    if fail_fast:
        command.append("-x")
    command += first
    if include_rest or not first:
        command.append("tests")
    started = time.time()
    result = {"exit_code": None, "timed_out": False, "tests": 0, "failures": 0, "errors": 0, "skipped": 0,
              "passed": 0, "failed_ids": [], "duration": 0.0, "output_tail": ""}
    try:
        proc = subprocess.run(command, cwd=str(PROJECT_ROOT), env=env, capture_output=True, timeout=timeout)
        result["exit_code"] = proc.returncode
        result["output_tail"] = (proc.stdout + proc.stderr).decode("utf-8", "replace")[-1500:]
    except subprocess.TimeoutExpired:
        result["timed_out"] = True
    result["duration"] = round(time.time() - started, 2)
    if junit.exists():
        try:
            root = ET.parse(junit).getroot()
            suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
            for suite in suites:
                for key in ("tests", "failures", "errors", "skipped"):
                    result[key] += int(suite.get(key, 0))
            for case in root.iter("testcase"):
                if case.find("failure") is not None or case.find("error") is not None:
                    result["failed_ids"].append(f"{case.get('classname', '')}::{case.get('name', '')}")
            result["passed"] = result["tests"] - result["failures"] - result["errors"] - result["skipped"]
        except ET.ParseError:
            pass
    return result


def relevant_args(path: Path) -> List[str]:
    return [f"tests/{name}.py" for name in RELEVANT_TESTS.get(path.name, [])]


def classify(res: dict, baseline: dict) -> Tuple[str, str, str]:
    if res["timed_out"]:
        return "KILLED", "timeout", "test run exceeded the time limit (mutation likely caused a hang)"
    code = res["exit_code"]
    if code == 0:
        if res["tests"] != baseline["tests"]:
            return "INVALID", "", f"suite passed but ran {res['tests']} tests instead of {baseline['tests']}"
        return "SURVIVED", "", "all tests passed"
    if code == 1:
        kind = "test_failure" if res["failures"] > 0 else "error"
        return "KILLED", kind, ""
    if code == 2 and res["errors"] > 0:
        return "KILLED", "collection_or_import_error", "tests could not be collected/imported with the mutant"
    return "INVALID", "", f"pytest exit code {code} could not be attributed to the mutant"


def score_of(killed: int, survived: int) -> Optional[float]:
    total = killed + survived
    return None if total == 0 else round(100.0 * killed / total, 2)


def fmt_score(value: Optional[float]) -> str:
    return "n/a" if value is None else f"{value:.2f}%"


def write_reports(data: dict) -> None:
    REPORT_JSON.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    b, s = data["baseline"], data["summary"]
    lines = []
    add = lines.append
    add("# Mutation testing report")
    add("")
    add(f"- Run status: **{data['status']}**")
    add(f"- Generated: {data['generated']}  |  Python {data['python']}  |  {data['platform']}")
    add(f"- Real dataset tests: {'enabled (' + DATASET_ENV + ' set)' if data['dataset_configured'] else 'DISABLED (no dataset path)'}")
    add(f"- Mutants executed with `-x` (stop at first failing test); relevant test files run first, then the whole suite.")
    add("")
    add("## Baseline (unmodified code)")
    add("")
    add("| Passed | Failed | Errors | Skipped | Total | Duration |")
    add("|---:|---:|---:|---:|---:|---:|")
    add(f"| {b['passed']} | {b['failures']} | {b['errors']} | {b['skipped']} | {b['tests']} | {b['duration']}s |")
    if data.get("final_baseline"):
        f = data["final_baseline"]
        add("")
        add(f"Re-run after all mutations: {f['passed']} passed, {f['failures']} failed, {f['errors']} errors, "
            f"{f['skipped']} skipped, {f['tests']} total.")
    add("")
    add("## Summary")
    add("")
    add("| Total mutations | Killed | Survived | Invalid | Mutation score (excl. invalid) |")
    add("|---:|---:|---:|---:|---:|")
    add(f"| {s['total']} | {s['killed']} | {s['survived']} | {s['invalid']} | **{fmt_score(s['score'])}** |")
    add("")
    add(f"Mutation score = killed / (killed + survived) = {s['killed']} / {s['killed'] + s['survived']}. "
        "Invalid mutants are excluded. "
        + ("A score of 100% means every evaluated mutant was killed." if s["score"] == 100.0
           else "Surviving mutants are listed below; some may be equivalent mutants (no observable behaviour change)."))
    add("")
    add("Kill types: " + ", ".join(f"{k}: {v}" for k, v in sorted(s["kill_types"].items())) if s["kill_types"] else "Kill types: none")
    add("")
    add("By origin / category:")
    add("")
    add("| Group | Total | Killed | Survived | Invalid | Score |")
    add("|---|---:|---:|---:|---:|---:|")
    for name, g in sorted(data["by_group"].items()):
        add(f"| {name} | {g['total']} | {g['killed']} | {g['survived']} | {g['invalid']} | {fmt_score(g['score'])} |")
    add("")
    add("By file:")
    add("")
    add("| File | Total | Killed | Survived | Invalid | Score |")
    add("|---|---:|---:|---:|---:|---:|")
    for name, g in sorted(data["by_file"].items()):
        add(f"| {name} | {g['total']} | {g['killed']} | {g['survived']} | {g['invalid']} | {fmt_score(g['score'])} |")
    add("")
    add("## Integrity checks")
    add("")
    for key, value in data["integrity"].items():
        add(f"- {key}: {value}")
    add("")
    add(f"## Surviving mutations ({len(data['survivors'])})")
    add("")
    if data["survivors"]:
        add("| ID | Category | File | Function | Line | Mutation |")
        add("|---|---|---|---|---:|---|")
        for m in data["survivors"]:
            desc = m["description"].replace("|", "/")
            add(f"| `{m['id']}` | {m['category']} | {m['file']} | `{m['function']}` | {m['line']} | {desc} |")
    else:
        add("None.")
    add("")
    add(f"## Invalid mutations ({len(data['invalid'])})")
    add("")
    if data["invalid"]:
        add("| ID | File | Reason |")
        add("|---|---|---|")
        for m in data["invalid"]:
            add(f"| `{m['id']}` | {m['file']} | {m['note']} |")
    else:
        add("None.")
    add("")
    add(f"## Killed mutations ({len(data['killed'])})")
    add("")
    add("| ID | File | Function | Line | Kill type | First failing test |")
    add("|---|---|---|---:|---|---|")
    for m in data["killed"]:
        first = m["killed_by"][0] if m["killed_by"] else "-"
        add(f"| `{m['id']}` | {m['file']} | `{m['function']}` | {m['line']} | {m['kill_type']} | {first} |")
    add("")
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")


def summarise(results: List[dict]) -> Tuple[dict, dict, dict]:
    def tally(rows):
        killed = sum(r["status"] == "KILLED" for r in rows)
        survived = sum(r["status"] == "SURVIVED" for r in rows)
        invalid = sum(r["status"] == "INVALID" for r in rows)
        return {"total": len(rows), "killed": killed, "survived": survived, "invalid": invalid,
                "score": score_of(killed, survived)}

    summary = tally(results)
    kinds: Dict[str, int] = {}
    for r in results:
        if r["status"] == "KILLED":
            kinds[r["kill_type"]] = kinds.get(r["kill_type"], 0) + 1
    summary["kill_types"] = kinds
    by_group: Dict[str, List[dict]] = {}
    by_file: Dict[str, List[dict]] = {}
    for r in results:
        by_group.setdefault(f"{r['origin']} / {r['category']}", []).append(r)
        by_file.setdefault(r["file"], []).append(r)
    return summary, {k: tally(v) for k, v in by_group.items()}, {k: tally(v) for k, v in by_file.items()}


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Mutation testing for recommendation_engine (standard library only).")
    p.add_argument("--dataset", help=f"path to the real CSV; sets {DATASET_ENV} for the test runs (read-only)")
    p.add_argument("--origin", choices=["all", "curated", "ast"], default="all")
    p.add_argument("--file", help="only mutate files whose path contains this text, e.g. engine.py")
    p.add_argument("--id", help="only run mutants whose id contains this text")
    p.add_argument("--limit", type=int, help="run at most N mutants (for quick trials)")
    p.add_argument("--timeout-factor", type=float, default=6.0, help="per-mutant timeout = factor x baseline duration (min 10s)")
    p.add_argument("--resume", action="store_true", help="continue a previous (paused/interrupted) run using .mutation_progress.jsonl")
    p.add_argument("--max-seconds", type=float, help="pause cleanly after this many seconds of mutant execution (resume later)")
    p.add_argument("--only-relevant", action="store_true", help="run only the relevant test files for each mutant (faster, may miss kills)")
    p.add_argument("--dry-run", action="store_true", help="generate and validate mutants but do not run any tests or change any file")
    p.add_argument("--recover", action="store_true", help="restore files left mutated by an earlier crashed run, then exit")
    p.add_argument("--skip-final-baseline", action="store_true")
    p.add_argument("--report-dir", help="write mutation_report.md/.json here instead of tools/ (used by the self-test)")
    p.add_argument("--fail-under", type=float, help="exit with code 4 if the mutation score is below this percentage")
    return p.parse_args(argv)


def main(argv=None) -> int:
    global REPORT_MD, REPORT_JSON
    args = parse_args(argv)
    filtered = bool(args.limit or args.id or args.file or args.origin != "all")
    stem = "mutation_report_partial" if filtered else "mutation_report"
    report_dir = Path(args.report_dir) if args.report_dir else TOOLS_DIR
    report_dir.mkdir(parents=True, exist_ok=True)
    REPORT_MD, REPORT_JSON = report_dir / f"{stem}.md", report_dir / f"{stem}.json"
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    restored = SourceGuard.recover()
    if restored:
        print(f"!! recovered {len(restored)} file(s) left mutated by an earlier run: {', '.join(restored)}")
    if args.recover:
        print("recovery finished" if restored else "nothing to recover")
        return 0

    dataset = args.dataset or os.environ.get(DATASET_ENV)
    if dataset and not Path(dataset).is_file():
        print(f"error: dataset file not found: {dataset}", file=sys.stderr)
        return 2

    files = production_files()
    originals = {p: decode(p.read_bytes()) for p in files}

    mutants: List[Mutant] = []
    if args.origin in ("all", "curated"):
        mutants += build_curated(originals)
    if args.origin in ("all", "ast"):
        for path in files:
            if path.suffix == ".py":
                mutants += build_ast_mutants(path, originals[path][0])
    if args.file:
        mutants = [m for m in mutants if args.file in m.file]
    if args.id:
        mutants = [m for m in mutants if args.id in m.id]
    if args.limit:
        valid_first = [m for m in mutants if not m.error][: args.limit]
        mutants = valid_first
    print(f"generated {len(mutants)} mutants ({sum(1 for m in mutants if m.error)} cannot be applied)")

    if args.dry_run:
        for m in mutants:
            if m.error:
                print(f"INVALID  {m.id}: {m.error}")
        by_origin: Dict[str, int] = {}
        for m in mutants:
            by_origin[m.origin] = by_origin.get(m.origin, 0) + 1
        print("dry run only: no tests were run and no file was changed;", by_origin)
        return 0

    pre_snapshot = snapshot_project()
    env = pytest_env(dataset)
    STATE_DIR.mkdir(parents=True, exist_ok=True)

    print("running baseline (unmodified code) ...")
    baseline = run_pytest(env, timeout=900, fail_fast=False, first=[])
    print(f"baseline: {baseline['passed']} passed, {baseline['failures']} failed, "
          f"{baseline['errors']} errors, {baseline['skipped']} skipped ({baseline['duration']}s)")
    if baseline["exit_code"] != 0 or baseline["failures"] or baseline["errors"] or baseline["tests"] == 0:
        print("error: the baseline is not green; mutation testing needs a passing suite.\n" + baseline["output_tail"],
              file=sys.stderr)
        shutil.rmtree(STATE_DIR, ignore_errors=True)
        return 2
    timeout = max(10.0, baseline["duration"] * args.timeout_factor)

    fingerprint = sha256_bytes(("|".join(sorted(f"{rel(p)}={sha256_bytes(p.read_bytes())}" for p in files))
                                + "|" + sha256_bytes((TOOLS_DIR / "mutation_catalog.py").read_bytes())
                                + f"|{baseline['tests']}|{args.origin}|{args.file}|{args.id}|{args.limit}").encode("utf-8"))
    done: Dict[str, dict] = {}
    if args.resume and PROGRESS.exists():
        lines = PROGRESS.read_text(encoding="utf-8").splitlines()
        if lines and json.loads(lines[0]).get("fingerprint") == fingerprint:
            done = {r["id"]: r for r in (json.loads(x) for x in lines[1:] if x.strip())}
            print(f"resuming: {len(done)} mutants already evaluated")
        else:
            print("progress file belongs to a different code/catalog state; starting fresh")
    if not done:
        PROGRESS.write_text(json.dumps({"fingerprint": fingerprint}) + "\n", encoding="utf-8")

    guard = SourceGuard(files)
    guard.arm()
    results: List[dict] = []
    status = "COMPLETED"
    started_at = time.time()
    try:
        for number, m in enumerate(mutants, start=1):
            if m.id in done:
                results.append(done[m.id])
                continue
            if args.max_seconds and time.time() - started_at >= args.max_seconds:
                status = "PAUSED"
                break
            record = {"id": m.id, "origin": m.origin, "category": m.category, "file": m.file,
                      "function": m.function, "line": m.line, "description": m.description,
                      "status": "", "kill_type": "", "killed_by": [], "note": "", "duration": 0.0}
            if m.error:
                record.update(status="INVALID", note=m.error)
            else:
                _, newline = originals[m.path]
                try:
                    guard.install(m.path, encode(m.new_text, newline))
                    res = run_pytest(env, timeout=timeout, fail_fast=True, first=relevant_args(m.path),
                                     include_rest=not args.only_relevant)
                finally:
                    guard.restore(m.path)
                if sha256_bytes(m.path.read_bytes()) != guard.hashes[m.path]:
                    raise RuntimeError(f"restore verification failed for {m.file}")
                state, kind, note = classify(res, baseline)
                record.update(status=state, kill_type=kind, note=note, killed_by=res["failed_ids"][:3],
                              duration=res["duration"])
            results.append(record)
            with open(PROGRESS, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            print(f"[{number:>4}/{len(mutants)}] {record['status']:<8} {m.origin:<7} {m.file}::{m.function} "
                  f"L{m.line}  {m.id.split(':', 1)[1] if ':' in m.id else m.id}", flush=True)
    except KeyboardInterrupt:
        status = "INTERRUPTED"
        print("\ninterrupted: restoring source files ...", file=sys.stderr)
    except BaseException:
        guard.restore_all()
        if not guard.mismatches():
            guard.disarm()
        raise
    finally:
        guard.restore_all()

    bad = guard.mismatches()
    post_snapshot = snapshot_project()
    changed = sorted(k for k in set(pre_snapshot) | set(post_snapshot) if pre_snapshot.get(k) != post_snapshot.get(k))
    leftovers = [rel(p) for p in PROJECT_ROOT.rglob("*") if p.name in ("__pycache__", ".pytest_cache") or p.suffix == ".pyc"]
    final_baseline = None
    if not args.skip_final_baseline and not bad:
        final_baseline = run_pytest(env, timeout=900, fail_fast=False, first=[])
    guard.disarm()

    integrity = {
        "production files checked": f"{len(guard.hashes)} ({', '.join(sorted(rel(p) for p in guard.hashes)[:3])}, ...)",
        "production files restored byte-for-byte (SHA-256)": "YES" if not bad else f"NO - differs: {bad}",
        "other project files unchanged": "YES" if not changed else f"NO - changed: {changed}",
        "cache/bytecode files left in project": "none" if not leftovers else ", ".join(leftovers),
        "baseline re-run after mutations": "not run" if final_baseline is None else
        f"{final_baseline['passed']} passed, {final_baseline['failures']} failed, {final_baseline['errors']} errors, "
        f"{final_baseline['skipped']} skipped",
    }
    if status == "COMPLETED" and len(results) == len(mutants):
        PROGRESS.unlink(missing_ok=True)
    elif status == "COMPLETED":
        status = "INTERRUPTED"
    if status in ("PAUSED", "INTERRUPTED"):
        status = f"{status} - PARTIAL: {len(results)} of {len(mutants)} mutants evaluated (rerun with --resume)"
    summary, by_group, by_file = summarise(results)
    data = {
        "status": status,
        "generated": _dt.datetime.now().isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "dataset_configured": bool(dataset),
        "baseline": {k: baseline[k] for k in ("passed", "failures", "errors", "skipped", "tests", "duration")},
        "final_baseline": None if final_baseline is None else
        {k: final_baseline[k] for k in ("passed", "failures", "errors", "skipped", "tests", "duration")},
        "summary": summary, "by_group": by_group, "by_file": by_file, "integrity": integrity,
        "survivors": [r for r in results if r["status"] == "SURVIVED"],
        "invalid": [r for r in results if r["status"] == "INVALID"],
        "killed": [r for r in results if r["status"] == "KILLED"],
    }
    write_reports(data)

    print("\n================ MUTATION TESTING SUMMARY ================")
    print(f"status   : {status}")
    print(f"baseline : {baseline['passed']} passed / {baseline['failures']} failed / {baseline['skipped']} skipped")
    print(f"mutants  : {summary['total']} total, {summary['killed']} killed, {summary['survived']} survived, "
          f"{summary['invalid']} invalid")
    print(f"score    : {fmt_score(summary['score'])}  (killed / (killed + survived), invalid excluded)")
    print(f"restored : {integrity['production files restored byte-for-byte (SHA-256)']}")
    print(f"report   : {REPORT_MD}")
    if data["survivors"]:
        print("\nsurviving mutations:")
        for r in data["survivors"]:
            print(f"  - {r['id']}  [{r['file']}::{r['function']} L{r['line']}]  {r['description']}")
    if bad or changed:
        print("\n!! INTEGRITY PROBLEM: see report", file=sys.stderr)
        return 1
    if status.startswith("INTERRUPTED"):
        return 130
    if status.startswith("PAUSED"):
        return 10
    if args.fail_under is not None and summary["score"] is not None and summary["score"] < args.fail_under:
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
