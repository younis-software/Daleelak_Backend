import math

import pytest

from search_engine.areas import haversine_km
from search_engine.engine import HybridSearchEngine
from .conftest import cats_of


def run(engine, query="", top_n=50, **filters):
    return engine.search({"query": query, "filters": filters, "top_n": top_n})


def row(engine, r):
    return engine.df.loc[engine.repo.index_of(r.place_id)]


def test_category_filter_is_hard(engine):
    resp = run(engine, categories=["حدائق"])
    assert resp.results and all("حدائق" in c for c in cats_of(engine, resp))
    assert len(resp.results) == int(engine.df["categories"].apply(lambda c: "حدائق" in c).sum()) or len(resp.results) == 50


def test_multi_category_is_or(engine):
    resp = run(engine, categories=["حدائق", "متاحف"])
    cats = cats_of(engine, resp)
    assert any("حدائق" in c for c in cats) and any("متاحف" in c for c in cats)
    assert all(c & {"حدائق", "متاحف"} for c in cats)


def test_exclude_categories(engine):
    resp = run(engine, categories=["اماكن أثرية"], exclude_categories=["متاحف"])
    assert resp.results and all("متاحف" not in c for c in cats_of(engine, resp))


def test_category_given_as_synonym(engine):
    assert [r.place_id for r in run(engine, categories=["restaurants"]).results] == \
           [r.place_id for r in run(engine, categories=["مطاعم"]).results]


def test_price_filter_and_relaxation(engine):
    ok = run(engine, categories=["حدائق"], price_level=1)
    assert ok.results and not ok.meta["flags"]["relaxed_price"]
    assert all(row(engine, r)["price"] == 1 for r in ok.results)
    relaxed = run(engine, categories=["مطاعم"], price_level=1)
    assert relaxed.results and relaxed.meta["flags"]["relaxed_price"] and relaxed.note
    assert "السعر" in relaxed.note["ar"] and "price" in relaxed.note["en"]


def test_price_list(engine):
    resp = run(engine, price_level=[1, 3])
    assert {int(row(engine, r)["price"]) for r in resp.results} <= {1, 3}


def test_area_within_returns_only_places_inside(engine):
    resp = run(engine, categories=["مطاعم"], area="عبدون")
    assert resp.results and not resp.meta["flags"]["outside_area"]
    area = engine.areas.find_area("عبدون")
    for r in resp.results:
        i = engine.repo.index_of(r.place_id)
        d = haversine_km(*area["coords"], engine.df.at[i, "lat"], engine.df.at[i, "lon"])
        assert engine.areas.row_in_area(i, area, d)


def test_area_with_nothing_inside_falls_back_and_says_so(engine):
    resp = run(engine, categories=["مطاعم"], area="مرج الحمام", top_n=5)
    assert resp.meta["flags"]["outside_area"] and resp.results
    assert resp.note and "مرج الحمام" in resp.note["ar"]


def test_near_mode_ranks_by_distance(engine):
    resp = engine.search({"query": "مطاعم قريبة من الشميساني", "top_n": 5, "include_summary": True})
    area = engine.areas.find_area("الشميساني")
    dist = [haversine_km(*area["coords"], r.place["latitude"], r.place["longitude"]) for r in resp.results]
    all_d = sorted(haversine_km(*area["coords"], engine.df.at[i, "lat"], engine.df.at[i, "lon"])
                   for i in engine.df.index if "مطاعم" in engine.df.at[i, "categories"])
    assert dist[0] <= all_d[4]
    assert all(r.place["category"] and "مطاعم" in r.place["category"] for r in resp.results)
    assert any("كم" in why for why in resp.results[0].reasons)


def test_explicit_near_point_with_radius(engine):
    lat, lon = 31.9540, 35.9160
    resp = run(engine, near={"lat": lat, "lon": lon, "radius_km": 1.5})
    assert resp.results
    for r in resp.results:
        i = engine.repo.index_of(r.place_id)
        assert haversine_km(lat, lon, engine.df.at[i, "lat"], engine.df.at[i, "lon"]) <= 1.5 + 1e-9


def test_open_on_excludes_closed_days(engine):
    df = engine.df
    closed_tuesday = set(df.index[df["الثلاثاء"].astype(str).str.contains("مغلق")])
    assert closed_tuesday
    resp = run(engine, open_on="الثلاثاء")
    got = {engine.repo.index_of(r.place_id) for r in resp.results}
    assert got and not (got & closed_tuesday)
    assert all(df.at[i, "الثلاثاء"] is not None and isinstance(df.at[i, "الثلاثاء"], str) for i in got)


def test_unknown_hours_policy(engine, repo):
    df = engine.df
    unknown = set(df.index[df["الأحد"].isna()])
    assert unknown
    excl = {engine.repo.index_of(r.place_id) for r in run(engine, open_on="الأحد").results}
    assert not (excl & unknown)
    incl_engine = HybridSearchEngine(repo, embeddings="off", unknown_hours="include")
    incl = {incl_engine.repo.index_of(r.place_id) for r in incl_engine.search(
        {"query": "", "filters": {"open_on": "الأحد"}, "top_n": 50}).results}
    assert len(incl) >= len(excl)


def test_place_ids_whitelist(engine):
    ids = list(engine.df["Place ID"].iloc[:10])
    resp = run(engine, categories=["حدائق", "مطاعم", "كافيهات", "متاحف", "مولات"], place_ids=ids)
    assert {r.place_id for r in resp.results} <= set(ids)


@pytest.mark.parametrize("bad", [{"categories": ["غير موجود تماما"]}, {"area": "منطقة وهمية"}, {"open_on": "يوم خامس"}])
def test_unrecognised_explicit_filter_returns_nothing_and_explains(engine, bad):
    resp = run(engine, **bad)
    assert resp.results == [] and resp.confident is False and resp.note and resp.meta["warnings"]


def test_request_filters_override_text(engine):
    resp = engine.search({"query": "كافيهات", "filters": {"categories": ["حدائق"]}, "top_n": 5})
    assert all("حدائق" in c for c in cats_of(engine, resp))
