"""Road (driving) distances via OpenRouteService, with a persistent cache and safe fallback.

- The API key is read from OPENROUTESERVICE_API_KEY and is never logged.
- Results are cached in road_distance_cache.json, so the same pair is never requested twice.
- On auth/quota errors the service is disabled for the rest of the process; callers then
  fall back to straight-line (Haversine) distances, which must be labelled as such.
"""
import json
import logging
import os
import threading
import time

import requests

logger = logging.getLogger(__name__)

ORS_MATRIX_URL = "https://api.openrouteservice.org/v2/matrix/driving-car"
CACHE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "road_distance_cache.json")
REQUEST_TIMEOUT_S = 8
MAX_DESTINATIONS = 25  # keep each matrix request small

_lock = threading.Lock()
_disabled_reason = None
_retry_after = 0.0  # back-off after network failures
NETWORK_BACKOFF_S = 120
try:
    with open(CACHE_PATH, encoding="utf-8") as _f:
        _cache = json.load(_f)
except (FileNotFoundError, json.JSONDecodeError):
    _cache = {}


def _key(origin, dest):
    return f"{origin[0]:.5f},{origin[1]:.5f}>{dest[0]:.5f},{dest[1]:.5f}"


def _save_cache():
    tmp = CACHE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(_cache, f)
    os.replace(tmp, CACHE_PATH)


def is_available():
    return _disabled_reason is None and bool(os.environ.get("OPENROUTESERVICE_API_KEY"))


def road_distances(origin, destinations):
    """origin/destinations are (lat, lon). Returns a list aligned with destinations, each item
    {"km": float, "minutes": float} or None when road routing is unavailable for that pair."""
    global _disabled_reason, _retry_after
    results = [None] * len(destinations)
    missing = []
    with _lock:
        for i, d in enumerate(destinations):
            hit = _cache.get(_key(origin, d))
            if hit:
                results[i] = hit
            else:
                missing.append(i)
    api_key = os.environ.get("OPENROUTESERVICE_API_KEY")
    if not missing or not api_key or _disabled_reason or time.time() < _retry_after:
        return results

    for start in range(0, len(missing), MAX_DESTINATIONS):
        chunk = missing[start:start + MAX_DESTINATIONS]
        locations = [[origin[1], origin[0]]] + [[destinations[i][1], destinations[i][0]] for i in chunk]
        try:
            resp = requests.post(
                ORS_MATRIX_URL,
                json={"locations": locations, "sources": [0],
                      "destinations": list(range(1, len(locations))),
                      "metrics": ["distance", "duration"], "units": "km"},
                headers={"Authorization": api_key, "Content-Type": "application/json"},
                timeout=REQUEST_TIMEOUT_S,
            )
        except requests.RequestException as e:
            logger.warning(f"OpenRouteService request failed: {type(e).__name__}; retrying after {NETWORK_BACKOFF_S}s")
            _retry_after = time.time() + NETWORK_BACKOFF_S
            return results
        if resp.status_code in (401, 403, 429):
            _disabled_reason = f"HTTP {resp.status_code}"
            logger.warning(f"OpenRouteService disabled for this run ({_disabled_reason}); using straight-line distances.")
            return results
        if resp.status_code != 200:
            logger.warning(f"OpenRouteService returned HTTP {resp.status_code}")
            return results
        data = resp.json()
        dists, durs = data.get("distances", [[]])[0], data.get("durations", [[]])[0]
        with _lock:
            for j, i in enumerate(chunk):
                km = dists[j] if j < len(dists) else None
                sec = durs[j] if j < len(durs) else None
                if km is None or sec is None:
                    continue  # no route found (e.g. point off the road network)
                value = {"km": round(km, 1), "minutes": round(sec / 60)}
                _cache[_key(origin, destinations[i])] = value
                results[i] = value
            _save_cache()
    return results


def road_distance(origin, dest):
    return road_distances(origin, [dest])[0]
