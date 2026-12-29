import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CSV = ROOT / "amman_places_final_v3.csv"
CSV_V4 = ROOT / "amman_places_final_v4.csv"
ROAD_CACHE = ROOT / "road_distance_cache.json"


def suites(quick):
    real_data = {
        "DALEELAK_PLACES_CSV": str(CSV),
        "RECOMMENDATION_DATASET_PATH": str(CSV),
        "TRIP_PLANNER_CSV": str(CSV),
        "TRIP_PLANNER_ROAD_CACHE": str(ROAD_CACHE),
    }
    yield "Search engine", ROOT, ["search_engine/tests"], real_data
    yield "Recommendation engine", ROOT / "recommendation_engine", [], real_data
    yield "Trip planner", ROOT, ["trip_planner/tests"], real_data
    live = CSV_V4 if CSV_V4.exists() else CSV
    yield "AI models", ROOT, ["ai_models/tests"], {"DALEELAK_PLACES_CSV": str(live)}
    yield "Chatbot + AI API", ROOT, ["chatbot_tests"], {"DALEELAK_PLACES_CSV": str(live)}
    if not quick:
        yield "Recommendation engine (no dataset)", ROOT / "recommendation_engine", [], {}


SUMMARY_RE = re.compile(r"(\d+) (passed|failed|skipped|errors?|xfailed|xpassed)")


def run(name, cwd, args, extra_env):
    env = dict(os.environ)
    for key in ("GROQ_API_KEY", "OPENROUTESERVICE_API_KEY", "GOOGLE_PLACES_API_KEY", "PIXABAY_API_KEY",
                "RECOMMENDATION_DATASET_PATH", "TRIP_PLANNER_CSV", "TRIP_PLANNER_ROAD_CACHE"):
        env.pop(key, None)
    env.update(extra_env)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["DALEELAK_LOG_DIR"] = tempfile.mkdtemp(prefix="daleelak_logs_")
    cmd = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "addopts=", *args]
    start = time.time()
    proc = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    elapsed = time.time() - start
    last = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else ""
    counts = {kind.rstrip("s") if kind.startswith("error") else kind: int(n) for n, kind in SUMMARY_RE.findall(last)}
    return proc.returncode, counts, elapsed, proc.stdout + proc.stderr


def main():
    parser = argparse.ArgumentParser(description="Run every Python test suite of the project.")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true", help="print the full pytest output")
    args = parser.parse_args()
    if not CSV.exists():
        print(f"missing dataset: {CSV}")
        return 2

    rows, ok = [], True
    for name, cwd, test_args, extra in suites(args.quick):
        code, counts, elapsed, output = run(name, cwd, test_args, extra)
        ok &= code == 0
        rows.append((name, code, counts, elapsed))
        if code != 0 or args.verbose:
            print(f"\n===== {name} =====\n{output}")

    print(f"\n{'suite':38s}{'result':8s}{'passed':>8s}{'failed':>8s}{'errors':>8s}{'skipped':>9s}{'xfail':>7s}{'time':>8s}")
    for name, code, c, elapsed in rows:
        print(f"{name:38s}{'OK' if code == 0 else 'FAIL':8s}{c.get('passed', 0):8d}{c.get('failed', 0):8d}"
              f"{c.get('error', 0):8d}{c.get('skipped', 0):9d}{c.get('xfailed', 0):7d}{elapsed:7.1f}s")
    print("\nALL SUITES PASSED" if ok else "\nSOME SUITES FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
