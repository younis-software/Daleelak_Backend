import argparse
import csv
import json
import os
import sys
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CSV = next((os.path.join(BASE_DIR, n) for n in ("amman_places_final_v4.csv", "amman_places_final_v3.csv")
                    if os.path.exists(os.path.join(BASE_DIR, n))), os.path.join(BASE_DIR, "amman_places_final_v3.csv"))
DEFAULT_MAX_KM = 5.0
NON_STOP_CATEGORIES = ("نوادي رياضية",)
DEFAULT_CACHE = os.path.join(BASE_DIR, "road_distance_cache.json")
ORS_MATRIX_URLS = (
    "https://api.heigit.org/openrouteservice/v2/matrix/driving-car",
    "https://api.openrouteservice.org/v2/matrix/driving-car",
)
ORS_MATRIX_URL = ORS_MATRIX_URLS[0]
MAX_ROUTES_PER_REQUEST = 3500
NETWORK_RETRY_WAITS = (10, 30, 60)


def key(a, b):
    return f"{a[0]:.5f},{a[1]:.5f}>{b[0]:.5f},{b[1]:.5f}"


def load_points(csv_path, skip_categories=()):
    points, seen = [], set()
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            cats = {c.strip() for c in (row.get("التصنيف") or "").split(",")}
            if skip_categories and cats and cats <= set(skip_categories):
                continue
            try:
                p = (round(float(row["Latitude"]), 5), round(float(row["Longitude"]), 5))
            except (KeyError, TypeError, ValueError):
                continue
            if p not in seen:
                seen.add(p)
                points.append(p)
    return points


def load_cache(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def save_cache(path, cache):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f)
    os.replace(tmp, path)


def pending_origins(points, cache, extra_origins=(), max_km=None):
    return list(pending_pairs(points, cache, extra_origins, max_km))


def _km(a, b):
    import math
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def pending_pairs(points, cache, extra_origins=(), max_km=None, skip=frozenset()):
    point_set = set(points)
    todo = {}
    for o in list(points) + [o for o in extra_origins if o not in point_set]:
        near = max_km is not None and o in point_set
        dests = [d for d in points if d != o and key(o, d) not in cache and key(o, d) not in skip
                 and (not near or _km(o, d) <= max_km)]
        if dests:
            todo[o] = dests
    return todo


def plan_requests(todo, sources_per_request, limit=None):
    limit = limit or MAX_ROUTES_PER_REQUEST
    order = sorted(todo, key=lambda o: (int(o[0] * 50), o[1]))
    planned, group, union = [], [], {}
    for o in order:
        merged = dict(union)
        merged.update((d, None) for d in todo[o])
        if group and (len(group) + 1 > sources_per_request or (len(group) + 1) * len(merged) > limit):
            planned.append((group, list(union)))
            group, merged = [], dict.fromkeys(todo[o])
        group.append(o)
        union = merged
    if group:
        planned.append((group, list(union)))
    return planned


def neighbourhood_centres():
    try:
        sys.path.insert(0, BASE_DIR)
        from smart_features import NEIGHBORHOODS
    except Exception:
        return []
    return [(round(lat, 5), round(lon, 5)) for lat, lon in NEIGHBORHOODS.values()]


def batches(origins, size):
    for i in range(0, len(origins), size):
        yield origins[i:i + size]


def matrix_urls():
    override = os.environ.get("OPENROUTESERVICE_MATRIX_URL")
    return [override] if override else list(ORS_MATRIX_URLS)


def _short(text):
    import re
    m = re.search(r"<title>(.*?)</title>", text or "", re.S | re.I)
    return (m.group(1) if m else (text or "")).strip()[:160]


_working_url = {}


def request_matrix(session, api_key, sources, points, timeout=60):
    locations = [[lon, lat] for lat, lon in sources] + [[lon, lat] for lat, lon in points]
    body = {"locations": locations, "sources": list(range(len(sources))),
            "destinations": list(range(len(sources), len(locations))),
            "metrics": ["distance", "duration"], "units": "km"}
    urls = [_working_url["url"]] if "url" in _working_url else matrix_urls()
    errors = []
    for url in urls:
        resp = session.post(url, json=body, timeout=(15, timeout),
                            headers={"Authorization": api_key, "Content-Type": "application/json"})
        if resp.status_code in (404, 410):
            errors.append(f"{url} -> HTTP {resp.status_code} {_short(resp.text)}")
            continue
        if resp.status_code != 200:
            hint = {401: " (API key rejected)", 403: " (API key not allowed)", 429: " (rate/daily limit; run again later)"}
            raise RuntimeError(f"HTTP {resp.status_code}{hint.get(resp.status_code, '')}: {_short(resp.text)}")
        _working_url["url"] = url
        data = resp.json()
        return data["distances"], data["durations"]
    raise RuntimeError("no OpenRouteService address answered: " + "; ".join(errors)
                       + ". Set OPENROUTESERVICE_MATRIX_URL in .env to the current matrix URL.")


SANITY_RATIO = 0.9
SANITY_SLACK_KM = 0.1


def plausible(origin, dest, km):
    return km is not None and km + SANITY_SLACK_KM >= SANITY_RATIO * _km(origin, dest)


def _parse_key(k):
    a, b = k.split(">")
    return tuple(float(x) for x in a.split(",")), tuple(float(x) for x in b.split(","))


def skip_path(cache_path):
    root, _ = os.path.splitext(cache_path)
    return root + "_unroutable.json"


def load_skip(cache_path):
    data = load_cache(skip_path(cache_path))
    return set(data) if isinstance(data, dict) else set()


def save_skip(cache_path, skip):
    save_cache(skip_path(cache_path), {k: "road distance shorter than straight line" for k in sorted(skip)})


def drop_implausible(cache, skip=None):
    bad = []
    for k, v in cache.items():
        try:
            origin, dest = _parse_key(k)
            ok = isinstance(v, dict) and plausible(origin, dest, v.get("km"))
        except (ValueError, TypeError):
            ok = False
        if not ok:
            bad.append(k)
    for k in bad:
        del cache[k]
        if skip is not None:
            skip.add(k)
    return len(bad)


def merge(cache, sources, points, distances, durations, skip=None):
    added = 0
    for i, origin in enumerate(sources):
        for j, dest in enumerate(points):
            if origin == dest:
                continue
            km, sec = distances[i][j], durations[i][j]
            if km is None or sec is None:
                continue
            if not plausible(origin, dest, km):
                if skip is not None:
                    skip.add(key(origin, dest))
                continue
            k = key(origin, dest)
            if k not in cache:
                added += 1
            cache[k] = {"km": round(km, 1), "minutes": round(sec / 60)}
    return added


def run(csv_path, cache_path, api_key, sources_per_request, pause, dry_run, session=None, out=print,
        extra_origins=(), max_km=None):
    points = load_points(csv_path, NON_STOP_CATEGORIES)
    cache = load_cache(cache_path)
    skip = load_skip(cache_path)
    dropped = drop_implausible(cache, skip)
    if dropped:
        out(f"removed {dropped} cached pairs whose road distance was shorter than the straight line")
        if not dry_run:
            save_cache(cache_path, cache)
            save_skip(cache_path, skip)
    todo = pending_pairs(points, cache, extra_origins, max_km, skip)
    planned = plan_requests(todo, max(1, sources_per_request))
    scope = f"pairs up to {max_km:g} km apart" if max_km is not None else "every pair"
    out(f"places: {len(points)} | extra origins: {len(extra_origins)} | cached pairs: {len(cache)} | "
        f"origins left: {len(todo)} | pairs left: {sum(len(v) for v in todo.values())} | "
        f"requests needed: {len(planned)} ({scope})")
    if dry_run or not planned:
        return 0
    if not api_key:
        out("OPENROUTESERVICE_API_KEY is not set (put it in .env or the environment).")
        return 2
    if session is None:
        import requests
        session = requests.Session()
    for n, (sources, dests) in enumerate(planned, 1):
        for attempt in range(len(NETWORK_RETRY_WAITS) + 1):
            try:
                distances, durations = request_matrix(session, api_key, sources, dests)
                break
            except Exception as exc:
                network = not isinstance(exc, RuntimeError)
                if network and attempt < len(NETWORK_RETRY_WAITS):
                    wait = NETWORK_RETRY_WAITS[attempt]
                    out(f"request {n}/{len(planned)}: network problem ({type(exc).__name__}), retrying in {wait}s...")
                    time.sleep(wait)
                    continue
                hint = " Check the internet connection." if network else ""
                out(f"request {n}/{len(planned)} failed: {exc}.{hint} Progress is saved; run again later.")
                return 1
        before_skip = len(skip)
        added = merge(cache, sources, dests, distances, durations, skip)
        save_cache(cache_path, cache)
        if len(skip) != before_skip:
            save_skip(cache_path, skip)
        out(f"request {n}/{len(planned)}: +{added} pairs (total {len(cache)})")
        if n < len(planned) and pause:
            time.sleep(pause)
    out("done.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Fill road_distance_cache.json from OpenRouteService.")
    parser.add_argument("--csv", default=DEFAULT_CSV)
    parser.add_argument("--cache", default=DEFAULT_CACHE)
    parser.add_argument("--sources-per-request", type=int, default=15)
    parser.add_argument("--pause", type=float, default=2.0, help="seconds between requests (rate limit)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--places-only", action="store_true", help="skip the chatbot's area centres")
    parser.add_argument("--max-km", type=float, default=DEFAULT_MAX_KM,
                        help="only place pairs up to this straight-line distance (0 = every pair)")
    args = parser.parse_args(argv)
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(BASE_DIR, ".env"))
    except ImportError:
        pass
    extra = [] if args.places_only else neighbourhood_centres()
    return run(args.csv, args.cache, os.environ.get("OPENROUTESERVICE_API_KEY"),
               args.sources_per_request, args.pause, args.dry_run, extra_origins=extra,
               max_km=args.max_km if args.max_km and args.max_km > 0 else None)


if __name__ == "__main__":
    sys.exit(main())
