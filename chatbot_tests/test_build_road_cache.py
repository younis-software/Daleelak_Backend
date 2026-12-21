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
    cache_path.write_text(json.dumps({"31.80000,35.80000>31.81000,35.80000": {"km": 1.4, "minutes": 2}}))
    assert brc.run(str(csv_path), str(cache_path), "k", 3, 0, False,
                   session=FakeSession(fail_after=1), out=lambda *a: None) == 1
    partial = json.loads(cache_path.read_text())
    assert 1 < len(partial) < 43
    second = FakeSession()
    assert brc.run(str(csv_path), str(cache_path), "k", 3, 0, False, session=second, out=lambda *a: None) == 0
    assert len(second.calls) == 2
    final = json.loads(cache_path.read_text())
    assert len(final) == 43 and "31.80000,35.80000>31.81000,35.80000" in final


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


def test_max_km_only_fetches_near_pairs_but_centres_get_all(tmp_path):
    csv_path, cache_path = _csv(tmp_path, n=6), tmp_path / "c.json"
    points = brc.load_points(str(csv_path))
    centre = (31.95, 35.91)
    todo = brc.pending_pairs(points, {}, [centre], max_km=2.0)
    assert all(brc._km(o, d) <= 2.0 for o, ds in todo.items() if o != centre for d in ds)
    assert len(todo[centre]) == len(points)
    session = FakeSession()
    assert brc.run(str(csv_path), str(cache_path), "k", 15, 0, False, session=session, out=lambda *a: None,
                   extra_origins=[centre], max_km=2.0) == 0
    cache = json.loads(cache_path.read_text(encoding="utf-8"))
    assert brc.pending_pairs(points, cache, [centre], max_km=2.0) == {}
    assert all(len(c["sources"]) * len(c["destinations"]) <= brc.MAX_ROUTES_PER_REQUEST for c in session.calls)


def test_gyms_are_not_cache_points_but_hotels_are(tmp_path):
    p = tmp_path / "places.csv"
    p.write_text("Place ID,التصنيف,Latitude,Longitude\n"
                 "a,فنادق,31.90000,35.90000\nb,نوادي رياضية,31.91000,35.90000\n"
                 "c,مطاعم,31.92000,35.90000\nd,\"حدائق, شوارع ومناطق سياحية\",31.93000,35.90000\n", encoding="utf-8")
    assert brc.load_points(str(p), brc.NON_STOP_CATEGORIES) == [(31.9, 35.9), (31.92, 35.9), (31.93, 35.9)]
    assert len(brc.load_points(str(p))) == 4


def test_plan_requests_respects_limits():
    todo = {(31.9 + i * 0.001, 35.9): [(31.9, 35.9 + j * 0.001) for j in range(400)] for i in range(30)}
    planned = brc.plan_requests(todo, 15)
    assert sum(len(s) for s, _ in planned) == 30
    assert all(len(s) * len(d) <= brc.MAX_ROUTES_PER_REQUEST and len(s) <= 15 for s, d in planned)


class FlakySession(FakeSession):
    def __init__(self, drops):
        super().__init__()
        self.drops = drops

    def post(self, url, json=None, timeout=None, headers=None):
        if self.drops:
            self.drops -= 1
            raise ConnectionError("connect timeout")
        return super().post(url, json=json, timeout=timeout, headers=headers)


def test_network_drop_is_retried(tmp_path, monkeypatch):
    monkeypatch.setattr(brc, "NETWORK_RETRY_WAITS", (0, 0, 0))
    brc._working_url.clear()
    lines = []
    assert brc.run(str(_csv(tmp_path)), str(tmp_path / "c.json"), "k", 3, 0, False,
                   session=FlakySession(2), out=lines.append) == 0
    assert any("retrying" in l for l in lines)
    brc._working_url.clear()
    lines = []
    assert brc.run(str(_csv(tmp_path)), str(tmp_path / "d.json"), "k", 3, 0, False,
                   session=FlakySession(10), out=lines.append) == 1
    assert "internet" in lines[-1]
    brc._working_url.clear()


def test_road_shorter_than_straight_line_is_never_stored(tmp_path):
    cache = {}
    skip = set()
    a, b = (30.3239, 35.4425), (30.3282, 35.4510)
    brc.merge(cache, [a], [b], [[0.0]], [[0]], skip)
    assert cache == {} and brc.key(a, b) in skip
    brc.merge(cache, [a], [b], [[1.4]], [[180]], skip)
    assert cache[brc.key(a, b)]["km"] == 1.4


def test_run_cleans_bad_pairs_and_does_not_request_them_again(tmp_path):
    csv_path, cache_path = _csv(tmp_path), tmp_path / "cache.json"
    bad = "31.90000,35.85000>31.94000,35.90200"
    cache_path.write_text(json.dumps({bad: {"km": 0.0, "minutes": 0}}))
    msgs = []
    assert brc.run(str(csv_path), str(cache_path), "k", 3, 0, True, out=msgs.append) == 0
    assert any("shorter than the straight line" in m for m in msgs)
    brc.run(str(csv_path), str(cache_path), "k", 3, 0, False, session=FakeSession(), out=lambda *a: None)
    final = json.loads(cache_path.read_text())
    assert final.get(bad, {}).get("km") != 0.0
    assert bad in brc.load_skip(str(cache_path))
    assert brc.pending_pairs(brc.load_points(str(csv_path)), {}, skip=brc.load_skip(str(cache_path)))


def test_chatbot_ignores_implausible_cached_pairs(monkeypatch):
    import road_distance as rd
    a, b = (30.3239, 35.4425), (30.3282, 35.4510)
    monkeypatch.setitem(rd._cache, rd._key(a, b), {"km": 0.0, "minutes": 0})
    monkeypatch.delenv("OPENROUTESERVICE_API_KEY", raising=False)
    assert rd.road_distances(a, [b]) == [None]
