import argparse
import json
import sys

from .engine import MODES, HybridSearchEngine


def main(argv=None):
    ap = argparse.ArgumentParser(prog="search_engine")
    ap.add_argument("query", nargs="?", default="")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--mode", choices=MODES, default="hybrid")
    ap.add_argument("--csv", help="path to the places CSV (default: auto-detected)")
    ap.add_argument("--category", action="append", help="category filter (repeatable)")
    ap.add_argument("--price", type=int, choices=(1, 2, 3))
    ap.add_argument("--area")
    ap.add_argument("--open-on", dest="open_on")
    ap.add_argument("--json", action="store_true", help="print the raw SearchResponse JSON")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    from .repository import CsvPlacesRepository
    eng = HybridSearchEngine(CsvPlacesRepository(args.csv) if args.csv else None)
    filters = {k: v for k, v in {"categories": args.category, "price_level": args.price,
                                 "area": args.area, "open_on": args.open_on}.items() if v}
    resp = eng.search({"query": args.query, "filters": filters, "top_n": args.top, "include_summary": True},
                      mode=args.mode).to_dict()
    if args.json:
        print(json.dumps(resp, ensure_ascii=False, indent=2))
        return 0
    print(f"confident={resp['confident']}" + (f"  note={resp['note']['ar']}" if resp.get("note") else ""))
    for i, r in enumerate(resp["results"], 1):
        p = r["place"]
        print(f"{i}. {p['name_ar']} ({p['name_en']}) | {p['category']} | rating {p['rating']} | score {r['score']}")
        print(f"   by={','.join(r['matched_by'])} | " + " ; ".join(r["reasons"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
