import argparse
import csv
import json
import os
import sys
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CSV = os.path.join(BASE_DIR, "amman_places_final_v3.csv")
DEFAULT_CACHE = os.path.join(BASE_DIR, "road_distance_cache.json")
ORS_MATRIX_URLS = (
    "https://api.heigit.org/openrouteservice/v2/matrix/driving-car",
    "https://api.openrouteservice.org/v2/matrix/driving-car",
)
ORS_MATRIX_URL = ORS_MATRIX_URLS[0]
MAX_ROUTES_PER_REQUEST = 3500


def key(a, b):
    return f"{a[0]:.5f},{a[1]:.5f}>{b[0]:.5f},{b[1]:.5f}"


def load_points(csv_path):
    points, seen = [], set()
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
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


def pending_origins(points, cache, extra_origins=()):
    origins = list(points) + [o for o in extra_origins if o not in set(points)]
    return [o for o in origins if any(o != d and key(o, d) not in cache for d in points)]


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
        resp = session.post(url, json=body, timeout=timeout,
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


def merge(cache, sources, points, distances, durations):
    added = 0
    for i, origin in enumerate(sources):
        for j, dest in enumerate(points):
            if origin == dest:
                continue
            km, sec = distances[i][j], durations[i][j]
            if km is None or sec is None:
                continue
            k = key(origin, dest)
            if k not in cache:
                added += 1
            cache[k] = {"km": round(km, 1), "minutes": round(sec / 60)}
    return added


def run(csv_path, cache_path, api_key, sources_per_request, pause, dry_run, session=None, out=print,
        extra_origins=()):
    points = load_points(csv_path)
    cache = load_cache(cache_path)
    todo = pending_origins(points, cache, extra_origins)
    size = max(1, min(sources_per_request, MAX_ROUTES_PER_REQUEST // max(1, len(points))))
    planned = list(batches(todo, size))
    out(f"places: {len(points)} | extra origins: {len(extra_origins)} | cached pairs: {len(cache)} | origins left: {len(todo)} | "
        f"requests needed: {len(planned)} ({size} origins x {len(points)} destinations each)")
    if dry_run or not planned:
        return 0
    if not api_key:
        out("OPENROUTESERVICE_API_KEY is not set (put it in .env or the environment).")
        return 2
    if session is None:
        import requests
        session = requests.Session()
    for n, sources in enumerate(planned, 1):
        try:
            distances, durations = request_matrix(session, api_key, sources, points)
        except Exception as exc:
            out(f"request {n}/{len(planned)} failed: {exc}. Progress is saved; run again later.")
            return 1
        added = merge(cache, sources, points, distances, durations)
        save_cache(cache_path, cache)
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
    args = parser.parse_args(argv)
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(BASE_DIR, ".env"))
    except ImportError:
        pass
    extra = [] if args.places_only else neighbourhood_centres()
    return run(args.csv, args.cache, os.environ.get("OPENROUTESERVICE_API_KEY"),
               args.sources_per_request, args.pause, args.dry_run, extra_origins=extra)


if __name__ == "__main__":
    sys.exit(main())
