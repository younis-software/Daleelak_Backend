import argparse
import json
import sys

from .config import PlannerConfig
from .errors import TripPlannerError
from .messages import make
from .planner import TripPlanner, error_response, plan_trip


def build_parser():
    p = argparse.ArgumentParser(prog="python -m trip_planner", description="Daleelak trip planner (standalone).")
    p.add_argument("--csv", required=True, help="path to the places CSV (read-only)")
    p.add_argument("--road-cache", default=None, help="optional legacy road-distance cache JSON (read-only)")
    p.add_argument("--request", default=None, help="request JSON file, or '-' for stdin")
    p.add_argument("--validate", action="store_true", help="only validate the CSV/cache and print a report")
    p.add_argument("--out", default=None, help="write the JSON result to this file instead of stdout")
    p.add_argument("--compact", action="store_true", help="compact JSON output")
    return p


def _dump(obj, compact):
    return json.dumps(obj, ensure_ascii=False, indent=None if compact else 2)


def main(argv=None, stdin=None, stdout=None):
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    args = build_parser().parse_args(argv)
    config = {"csv_path": args.csv, "road_cache_path": args.road_cache}

    if args.validate:
        try:
            planner = TripPlanner(config)
        except TripPlannerError as exc:
            result = error_response([make("dataset_error", detail=exc.message)])
            code = 2
        else:
            result = {"status": "ok", "dataset": planner.dataset.report.to_dict(), "road_cache": planner.cache_diagnostics}
            code = 0
    else:
        if not args.request:
            print("error: --request is required unless --validate is used", file=sys.stderr)
            return 2
        try:
            if args.request == "-":
                request = json.load(stdin)
            else:
                with open(args.request, "r", encoding="utf-8") as handle:
                    request = json.load(handle)
        except (OSError, ValueError) as exc:
            print(f"error: could not read request JSON: {exc}", file=sys.stderr)
            return 2
        result = plan_trip(request, config)
        code = 0 if result.get("status") == "ok" else 2

    text = _dump(result, args.compact)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    else:
        stdout.write(text + "\n")
    return code
