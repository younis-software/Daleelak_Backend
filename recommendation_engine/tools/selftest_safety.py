#!/usr/bin/env python3

import hashlib
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import mutation_test as mt  # noqa: E402

FILES = mt.production_files()
ORIGINAL = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in FILES}
CMD = [sys.executable, "-B", str(TOOLS / "mutation_test.py"), "--origin", "ast", "--limit", "400",
       "--skip-final-baseline"]


def mutated_files():
    return [mt.rel(p) for p in FILES if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != ORIGINAL[p]]


def wait_until_mutated(proc, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline and proc.poll() is None:
        if mutated_files():
            return True
        time.sleep(0.01)
    return False


def start(extra):
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0
    return subprocess.Popen(CMD + ["--report-dir", tempfile.mkdtemp(prefix="mut_selftest_")] + extra,
                            cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)


def check(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
    return ok


def scenario_exception():
    real = mt.run_pytest
    calls = {"n": 0}

    def exploding(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            return real(*a, **k)
        raise RuntimeError("simulated crash while a mutant is installed")

    mt.run_pytest = exploding
    raised = False
    try:
        mt.main(["--origin", "curated", "--limit", "3", "--skip-final-baseline",
                 "--report-dir", tempfile.mkdtemp(prefix="mut_selftest_")])
    except RuntimeError:
        raised = True
    finally:
        mt.run_pytest = real
    return check("A. exception during a mutant -> restored", raised and not mutated_files(),
                 f"(raised={raised}, still mutated={mutated_files()})")


def scenario_interrupt():
    proc = start([])
    caught = wait_until_mutated(proc)
    if caught:
        if os.name == "nt":
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            proc.send_signal(signal.SIGINT)
    try:
        code = proc.wait(timeout=120)
    except subprocess.TimeoutExpired:
        proc.kill()
        code = None
    ok = caught and not mutated_files() and code == 130
    return check("B. interrupt while mutated -> restored", ok, f"(caught={caught}, exit={code}, still mutated={mutated_files()})")


def scenario_hard_kill_and_recover():
    proc = start([])
    caught = wait_until_mutated(proc)
    proc.kill()
    proc.wait()
    time.sleep(2.5)
    left = mutated_files()
    check("C1. hard kill really left a mutated file (precondition)", caught and bool(left), f"({left})")
    state_exists = (TOOLS / ".mutation_state" / "pending.json").exists()
    check("C2. recovery manifest exists after the crash", state_exists)
    result = subprocess.run([sys.executable, "-B", str(TOOLS / "mutation_test.py"), "--recover"],
                            cwd=str(ROOT), capture_output=True, text=True)
    ok = not mutated_files() and not (TOOLS / ".mutation_state").exists()
    return check("C3. --recover restores byte-for-byte and cleans state", ok,
                 f"(exit={result.returncode}, still mutated={mutated_files()})")


def scenario_auto_recover():
    proc = start([])
    caught = wait_until_mutated(proc)
    proc.kill()
    proc.wait()
    time.sleep(2.5)
    precondition = caught and bool(mutated_files())
    run = subprocess.run(CMD[:-3] + ["--dry-run"], cwd=str(ROOT), capture_output=True, text=True)
    ok = precondition and not mutated_files() and "recovered" in run.stdout
    return check("D. next start auto-recovers a crashed run", ok, f"(still mutated={mutated_files()})")


def main():
    results = [scenario_exception(), scenario_interrupt(), scenario_hard_kill_and_recover(), scenario_auto_recover()]
    mt.PROGRESS.unlink(missing_ok=True)
    final_ok = all(results) and not mutated_files()
    stray = [p for p in ROOT.rglob("*") if p.name in ("__pycache__", ".pytest_cache") or p.suffix == ".pyc"]
    check("no cache/bytecode files left in the project", not stray, f"({[str(s) for s in stray]})")
    print("ALL SAFETY CHECKS PASSED" if final_ok and not stray else "SAFETY CHECKS FAILED")
    return 0 if final_ok and not stray else 1


if __name__ == "__main__":
    sys.exit(main())
