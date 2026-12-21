import argparse
import json
import sys
from typing import List, Optional

from .engine import RecommendationEngine
from .errors import RecommendationError
from .loader import ENV_DATASET_PATH


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m recommendation_engine",
        description="Recommend places in Amman from a user's interests.",
    )
    parser.add_argument("--dataset", help=f"path to the places CSV (or set {ENV_DATASET_PATH})")
    parser.add_argument("--taxonomy", help="path to a custom interests.json")
    parser.add_argument("--interests", help="comma-separated interests, e.g. history,cafes")
    parser.add_argument("--text", help="free text; interests are detected by keywords")
    parser.add_argument("--avoid", help="comma-separated interests to avoid")
    parser.add_argument("--avoid-categories", help="comma-separated dataset categories to avoid")
    parser.add_argument("--profile", help="load a profile from this JSON file")
    parser.add_argument("--save-profile", help="write the (updated) profile to this JSON file")
    parser.add_argument("--like", action="append", default=[], metavar="PLACE_ID")
    parser.add_argument("--dislike", action="append", default=[], metavar="PLACE_ID")
    parser.add_argument("--top", type=int, default=5, help="number of recommendations")
    parser.add_argument("--lat", type=float)
    parser.add_argument("--lon", type=float)
    parser.add_argument("--radius", type=float, help="strict radius in km (needs --lat/--lon)")
    parser.add_argument("--open-at", help="'now' or an ISO datetime such as 2026-11-20T18:30")
    parser.add_argument("--max-price-level", type=int, help="dataset price tier (not an entry fee)")
    parser.add_argument("--free-entry", action="store_true", help="entry-fee column says free / usually none")
    parser.add_argument("--strict-free-entry", action="store_true", help="only an explicit free entry")
    parser.add_argument("--max-entry-fee", type=float, help="maximum known entry fee in JD")
    parser.add_argument("--include-unknown", action="store_true", help="keep places whose fee/hours are unknown")
    parser.add_argument("--lang", choices=["ar", "en"], default="ar")
    parser.add_argument("--json", action="store_true", help="print the full JSON result")
    parser.add_argument("--list-interests", action="store_true")
    return parser


def _split(value: Optional[str]) -> List[str]:
    return [part.strip() for part in value.split(",") if part.strip()] if value else []


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = _build_parser().parse_args(argv)
    try:
        engine = RecommendationEngine(dataset_path=args.dataset, taxonomy_path=args.taxonomy)
        if args.list_interests:
            for item in engine.list_interests(args.lang):
                print(f"{item['id']:<14} {item['label']}  <- {', '.join(item['categories'] + item['tags'])}")
            return 0

        if args.profile:
            with open(args.profile, "r", encoding="utf-8") as handle:
                profile = json.load(handle)
        else:
            profile = engine.create_profile()
        if args.interests or args.text:
            profile = engine.update_preferences(profile, add_interests=_split(args.interests) or None)
            if args.text:
                profile = engine.update_preferences(
                    profile, add_interests=engine.taxonomy.parse_text(args.text) or None
                )
        if args.avoid:
            profile = engine.update_preferences(profile, add_avoid_interests=_split(args.avoid))
        if args.avoid_categories:
            profile = engine.update_preferences(profile, add_avoid_categories=_split(args.avoid_categories))
        constraints = {}
        if args.max_price_level is not None:
            constraints["max_price_level"] = args.max_price_level
        if args.free_entry or args.strict_free_entry:
            constraints["free_entry_only"] = True
        if args.strict_free_entry:
            constraints["strict_free_entry"] = True
        if args.max_entry_fee is not None:
            constraints["max_entry_fee_jd"] = args.max_entry_fee
        if args.include_unknown:
            constraints["include_unknown"] = True
        if constraints:
            profile = engine.update_preferences(profile, constraints=constraints)
        for place_id in args.like:
            profile = engine.apply_feedback(profile, place_id, "like")
        for place_id in args.dislike:
            profile = engine.apply_feedback(profile, place_id, "dislike")

        location = None
        if args.lat is not None or args.lon is not None:
            if args.lat is None or args.lon is None:
                print("error: --lat and --lon must be given together", file=sys.stderr)
                return 2
            location = {"lat": args.lat, "lon": args.lon}

        result = engine.recommend(
            profile, top_k=args.top, location=location, radius_km=args.radius,
            open_at=args.open_at, language=args.lang,
        )
        if args.save_profile:
            with open(args.save_profile, "w", encoding="utf-8") as handle:
                json.dump(profile, handle, ensure_ascii=False, indent=2)

        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        for item in result["recommendations"]:
            print(f"{item['rank']}. {item['name']}  [{item['score']:.3f}]  ({', '.join(item['categories'])})")
            print(f"   {item['explanation']}")
        for message in result["messages"] + result["conflicts"] + result["warnings"]:
            print(f"* {message['text']}")
        return 0 if result["status"] == "ok" else 1
    except RecommendationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
