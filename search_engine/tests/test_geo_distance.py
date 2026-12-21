import math
import random
import re

import pytest

from search_engine.areas import haversine_km

R_KM = 6371.0


def ref_km(lat1, lon1, lat2, lon2):
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    c = math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dl)
    return R_KM * math.acos(max(-1.0, min(1.0, c)))


def test_identical_points_are_zero_apart():
    assert haversine_km(31.95, 35.91, 31.95, 35.91) == 0.0


def test_one_degree_of_latitude_is_exact():
    assert haversine_km(31.0, 35.9, 32.0, 35.9) == pytest.approx(R_KM * math.pi / 180, rel=1e-12)


def test_quarter_and_half_circle_on_the_equator():
    assert haversine_km(0, 0, 0, 90) == pytest.approx(R_KM * math.pi / 2, rel=1e-12)
    assert haversine_km(0, 0, 0, 180) == pytest.approx(R_KM * math.pi, rel=1e-12)
    assert haversine_km(90, 0, -90, 0) == pytest.approx(R_KM * math.pi, rel=1e-12)


def test_east_west_distance_shrinks_with_latitude():
    lat = 31.95
    ns = haversine_km(lat, 35.9, lat + 0.01, 35.9)
    ew = haversine_km(lat, 35.9, lat, 35.91)
    assert ew / ns == pytest.approx(math.cos(math.radians(lat)), rel=1e-4)
    assert ew == pytest.approx(R_KM * math.cos(math.radians(lat)) * math.radians(0.01), rel=1e-4)


def test_equator_east_west_has_no_shrinkage():
    assert haversine_km(0, 10, 0, 10.01) == pytest.approx(R_KM * math.radians(0.01), rel=1e-9)


def test_symmetric_and_triangle_inequality():
    a, b, c = (31.95, 35.91), (32.02, 35.85), (31.90, 35.80)
    assert haversine_km(*a, *b) == pytest.approx(haversine_km(*b, *a), rel=1e-12)
    assert haversine_km(*a, *c) <= haversine_km(*a, *b) + haversine_km(*b, *c) + 1e-9


def test_longitude_must_be_in_degrees_not_radians():
    assert haversine_km(31.95, 35.0, 31.95, 36.0) == pytest.approx(94.4, abs=0.1)


def test_matches_independent_formula_on_real_place_pairs(df):
    rng = random.Random(2026)
    idx = list(df.index)
    checked = 0
    while checked < 300:
        i, j = rng.sample(idx, 2)
        a, b = (df.at[i, "lat"], df.at[i, "lon"]), (df.at[j, "lat"], df.at[j, "lon"])
        expected = ref_km(*a, *b)
        if expected < 0.5:
            continue
        assert haversine_km(*a, *b) == pytest.approx(expected, rel=1e-6), (i, j)
        checked += 1


def row_xy(engine, result):
    i = engine.repo.index_of(result.place_id)
    return engine.df.at[i, "lat"], engine.df.at[i, "lon"]


@pytest.mark.parametrize("radius", [1.0, 1.5])
def test_near_radius_returns_exactly_the_places_within_radius(engine, radius):
    lat, lon = 31.9540, 35.9160
    resp = engine.search({"query": "", "top_n": 50,
                          "filters": {"near": {"lat": lat, "lon": lon, "radius_km": radius}}})
    got = {r.place_id for r in resp.results}
    expected = {engine.df.at[i, "Place ID"] for i in engine.df.index
                if ref_km(lat, lon, engine.df.at[i, "lat"], engine.df.at[i, "lon"]) <= radius}
    assert 0 < len(expected) < 50
    assert got == expected


def test_reported_distances_match_the_independent_formula(engine):
    lat, lon = 31.9540, 35.9160
    resp = engine.search({"query": "", "lang": "ar", "top_n": 10,
                          "filters": {"near": {"lat": lat, "lon": lon, "radius_km": 2}}})
    assert resp.results
    for r in resp.results:
        shown = float(re.search(r"(\d+\.\d+)", next(x for x in r.reasons if "كم" in x)).group(1))
        assert shown == pytest.approx(ref_km(lat, lon, *row_xy(engine, r)), abs=0.051)


def test_named_area_distances_use_the_area_centre(engine):
    area = engine.areas.find_area("الشميساني")
    resp = engine.search({"query": "مطاعم قريبة من الشميساني", "top_n": 10})
    for r in resp.results:
        shown = float(re.search(r"(\d+\.\d+)", next(x for x in r.reasons if "كم" in x)).group(1))
        assert shown == pytest.approx(ref_km(*area["coords"], *row_xy(engine, r)), abs=0.051)


def test_near_ranking_order_follows_independent_distances(repo):
    from search_engine.engine import HybridSearchEngine
    from search_engine.ranker import RankConfig
    eng = HybridSearchEngine(repo, embeddings="off", config=RankConfig(quality_weight_near=0.0))
    area = eng.areas.find_area("الشميساني")
    resp = eng.search({"query": "مطاعم قريبة من الشميساني", "top_n": 8})
    d = [ref_km(*area["coords"], *row_xy(eng, r)) for r in resp.results]
    assert d == sorted(d)
    nearest = sorted((ref_km(*area["coords"], eng.df.at[i, "lat"], eng.df.at[i, "lon"]), eng.df.at[i, "Place ID"])
                     for i in eng.df.index if "مطاعم" in eng.df.at[i, "categories"])[:8]
    assert {r.place_id for r in resp.results} == {pid for _d, pid in nearest}


@pytest.mark.parametrize("hood, category", [("عبدون", None), ("دابوق", None), ("الشميساني", "مطاعم"), ("الشميساني", "كافيهات")])
def test_inside_area_decision_is_distance_correct(engine, hood, category):
    area = engine.areas.find_area(hood)
    filters = {"area": hood, **({"categories": [category]} if category else {})}
    resp = engine.search({"query": "", "top_n": 50, "filters": filters})
    got = {engine.repo.index_of(r.place_id) for r in resp.results}
    assert not resp.meta["flags"]["outside_area"] and 0 < len(got) < 50

    def in_scope(i):
        return category is None or category in engine.df.at[i, "categories"]

    def inside(i):
        by_address = any(area["address_core"] in c for c in engine.areas.row_cores.get(i, ()))
        by_name = area["address_core"] in engine.df.at[i, "name_norm"]
        by_distance = ref_km(*area["coords"], engine.df.at[i, "lat"], engine.df.at[i, "lon"]) <= area["radius_km"]
        return by_address or by_name or by_distance
    wrongly_included = [i for i in got if not inside(i)]
    wrongly_dropped = [i for i in engine.df.index if in_scope(i) and i not in got and
                       ref_km(*area["coords"], engine.df.at[i, "lat"], engine.df.at[i, "lon"]) <= area["radius_km"]]
    assert wrongly_included == [] and wrongly_dropped == []
