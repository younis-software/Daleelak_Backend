import json
import types

import build_road_cache as brc
from trip_planner.road_cache import RoadCache


class FakeSession:
    def __init__(self, fail_after=None):
        self.calls = []
        self.fail_after = fail_after

    def post(self, url, json=None, timeout=None, headers=None):
        self.calls.append(json)
        if self.fail_after is not None and len(self.calls) > self.fail_after:
            return types.SimpleNamespace(status_code=429, text="rate limited", json=lambda: {})
        n_src = len(json["sources"])
        dests = json["destinations"]
        locs = json["locations"]
        dist = [[round(abs(locs[s][0] - locs[d][0]) * 100 + abs(locs[s][1] - locs[d][1]) * 120 + 0.5, 3)
                 for d in dests] for s in range(n_src)]
        dur = [[km * 90 for km in row] for row in dist]
        return types.SimpleNamespace(status_code=200, json=lambda: {"distances": dist, "durations": dur})


def _csv(tmp_path, n=7):
    rows = ["Place ID,الاسم بالعربي,Latitude,Longitude"]
    rows += [f"p{i},مكان {i},{31.90 + i * 0.01:.5f},{35.85 + i * 0.013:.5f}" for i in range(n)]
    p = tmp_path / "places.csv"
    p.write_text("\n".join(rows), encoding="utf-8")
    return p


def test_fills_every_pair_and_trip_planner_reads_it(tmp_path):
    csv_path, cache_path = _csv(tmp_path), tmp_path / "cache.json"
    session = FakeSession()
    code = brc.run(str(csv_path), str(cache_path), "k", 3, 0, False, session=session, out=lambda *a: None)
    assert code == 0
    cache = json.loads(cache_path.read_text(encoding="utf-8"))
    assert len(cache) == 7 * 6
    assert len(session.calls) == 3
    rc = RoadCache.from_file(str(cache_path))
    assert rc.diagnostics()["valid_entries"] == 42


def test_dry_run_sends_nothing(tmp_path):
    session = FakeSession()
    brc.run(str(_csv(tmp_path)), str(tmp_path / "c.json"), "k", 3, 0, True, session=session, out=lambda *a: None)
    assert session.calls == [] and not (tmp_path / "c.json").exists()


def test_resumes_after_failure_and_keeps_existing(tmp_path):
    csv_path, cache_path = _csv(tmp_path), tmp_path / "cache.json"
    cache_path.write_text(json.dumps({"1.00000,2.00000>3.00000,4.00000": {"km": 1, "minutes": 2}}))
    assert brc.run(str(csv_path), str(cache_path), "k", 3, 0, False,
                   session=FakeSession(fail_after=1), out=lambda *a: None) == 1
    partial = json.loads(cache_path.read_text())
    assert 1 < len(partial) < 43
    second = FakeSession()
    assert brc.run(str(csv_path), str(cache_path), "k", 3, 0, False, session=second, out=lambda *a: None) == 0
    assert len(second.calls) == 2
    final = json.loads(cache_path.read_text())
    assert len(final) == 43 and "1.00000,2.00000>3.00000,4.00000" in final


def test_missing_key(tmp_path):
    msgs = []
    assert brc.run(str(_csv(tmp_path)), str(tmp_path / "c.json"), None, 3, 0, False, out=msgs.append) == 2


def test_request_size_respects_ors_limit():
    pts = [(31.9 + i * 0.001, 35.9) for i in range(219)]
    assert 15 * len(pts) <= brc.MAX_ROUTES_PER_REQUEST


class MovedSession(FakeSession):

    def __init__(self, dead):
        super().__init__()
        self.dead = set(dead)
        self.urls = []

    def post(self, url, json=None, timeout=None, headers=None):
        self.urls.append(url)
        if url in self.dead:
            return types.SimpleNamespace(status_code=410, text="<html><title>Deprecated HeiGIT API URL</title></html>",
                                         json=lambda: {})
        return super().post(url, json=json, timeout=timeout, headers=headers)


def test_default_address_is_the_new_heigit_one():
    assert brc.ORS_MATRIX_URLS[0].startswith("https://api.heigit.org/openrouteservice/v2/matrix/")
    import road_distance
    assert "api.heigit.org" in road_distance.ORS_MATRIX_URL


def test_retired_address_falls_through_and_is_remembered(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTESERVICE_MATRIX_URL", raising=False)
    monkeypatch.setattr(brc, "ORS_MATRIX_URLS", ("https://old.example/m", "https://new.example/m"))
    brc._working_url.clear()
    session = MovedSession(dead={"https://old.example/m"})
    code = brc.run(str(_csv(tmp_path)), str(tmp_path / "c.json"), "k", 3, 0, False, session=session, out=lambda *a: None)
    assert code == 0
    assert session.urls[0] == "https://old.example/m"
    assert set(session.urls[1:]) == {"https://new.example/m"}
    brc._working_url.clear()


def test_all_addresses_retired_gives_clear_message(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTESERVICE_MATRIX_URL", "https://old.example/m")
    brc._working_url.clear()
    lines = []
    code = brc.run(str(_csv(tmp_path)), str(tmp_path / "c.json"), "k", 3, 0, False,
                   session=MovedSession(dead={"https://old.example/m"}), out=lines.append)
    assert code == 1
    assert "Deprecated HeiGIT API URL" in lines[-1] and "OPENROUTESERVICE_MATRIX_URL" in lines[-1]
    assert "<html" not in lines[-1]


def test_area_centres_are_extra_origins(tmp_path):
    csv_path, cache_path = _csv(tmp_path, n=4), tmp_path / "c.json"
    centre = (31.95, 35.91)
    session = FakeSession()
    code = brc.run(str(csv_path), str(cache_path), "k", 10, 0, False, session=session, out=lambda *a: None,
                   extra_origins=[centre])
    assert code == 0
    cache = json.loads(cache_path.read_text(encoding="utf-8"))
    points = brc.load_points(str(csv_path))
    assert all(brc.key(centre, p) in cache for p in points)
    assert not any(k.endswith(f">{centre[0]:.5f},{centre[1]:.5f}") for k in cache)
    assert brc.pending_origins(points, cache, [centre]) == []


def test_neighbourhood_centres_come_from_the_chatbot():
    centres = brc.neighbourhood_centres()
    assert len(centres) >= 10 and all(len(c) == 2 for c in centres)


def test_trip_plan_fetches_hotel_legs_once(flask_client, monkeypatch):
    import ai_api
    import road_distance
    calls = []

    def fake(origin, dests, max_per_request=25):
        calls.append((origin, len(dests), max_per_request))
        from trip_planner.geo import haversine_km
        return [{"km": round(1.3 * haversine_km(origin, d) + 0.1, 1), "minutes": 5} for d in dests]

    monkeypatch.setattr(road_distance, "road_distances", fake)
    status, planner = ai_api._load("trip_planner", ai_api._trip_planner)
    start = {"latitude": 31.9539, "longitude": 35.9106, "name": "hotel"}
    r = flask_client.post("/v2/trip-plan", json={"filters": {"categories": ["متاحف"]}, "limit": 2, "start": start})
    assert r.status_code == 200
    assert len(calls) == 1 and calls[0][1] == calls[0][2] == len(planner.dataset)
    first = r.get_json()["days"][0]["stops"][0]["leg_from_previous"]
    assert first["is_road_distance"] and first["duration_minutes"] == 5
