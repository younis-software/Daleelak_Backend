import pytest

from search_engine.engine import HybridSearchEngine
from search_engine.ranker import RankConfig
from .conftest import cats_of, names_of

SHAPE_KEYS = {"place_id", "score", "matched_by", "reasons"}


def search(engine, query, top_n=5, mode="hybrid", **filters):
    return engine.search({"query": query, "filters": filters, "top_n": top_n}, mode=mode)


def test_response_shape_and_ranges(engine):
    d = search(engine, "بدي مكان هادي للدراسة").to_dict()
    assert set(d) >= {"results", "confident"} and isinstance(d["confident"], bool)
    assert 0 < len(d["results"]) <= 5
    scores = [r["score"] for r in d["results"]]
    assert scores == sorted(scores, reverse=True) and all(0 <= s <= 1 for s in scores)
    for r in d["results"]:
        assert SHAPE_KEYS <= set(r)
        assert set(r["matched_by"]) <= {"keyword", "semantic", "filter"}
        assert r["reasons"] and all(isinstance(x, str) for x in r["reasons"])
    assert len({r["place_id"] for r in d["results"]}) == len(d["results"])


def test_top_n_respected_and_summary_optional(engine):
    assert len(search(engine, "مطاعم", top_n=3).results) == 3
    with_summary = engine.search({"query": "مطاعم", "top_n": 2, "include_summary": True})
    assert "place" in with_summary.to_dict()["results"][0] and "place" not in search(engine, "مطاعم", 2).to_dict()["results"][0]


def test_every_returned_id_exists_in_the_data(engine):
    ids = set(engine.df["Place ID"])
    for q in ["مطاعم", "بدي مكان هادي", "roman", "قلعة", "حدائق قريبة من عبدون"]:
        assert {r.place_id for r in search(engine, q, 10).results} <= ids


def test_exact_name_wins(engine):
    assert names_of(engine, search(engine, "قلعة عمان"))[0] == "قلعة عمان"
    assert names_of(engine, search(engine, "Roman Theater"))[0] == "المدرج الروماني"
    assert names_of(engine, search(engine, "متحف الأردن"))[0] == "متحف الأردن"


def test_english_and_arabic_find_same_place(engine):
    assert search(engine, "Amman Citadel").results[0].place_id == search(engine, "قلعة عمان").results[0].place_id


def test_dish_in_name_is_found(engine):
    assert names_of(engine, search(engine, "بيتزا")) == ["أوليفا بيتزا وباستا - الشميساني"]


def test_meaning_without_shared_words(engine):
    resp = search(engine, "بدي مكان هادي للدراسة")
    assert resp.confident
    assert all(c & {"كافيهات", "حدائق"} for c in cats_of(engine, resp))
    assert "semantic" in resp.results[0].matched_by


def test_same_meaning_in_english(engine):
    en = search(engine, "a quiet place to study with my laptop", 10)
    ar = search(engine, "بدي مكان هادي للدراسة", 10)
    assert en.confident
    assert {frozenset(c) for c in cats_of(engine, en)} & {frozenset(c) for c in cats_of(engine, ar)}


def test_kids_query_prefers_amusement_and_parks(engine):
    resp = search(engine, "something fun to do with kids")
    assert all(c & {"ملاهي", "حدائق", "مسابح", "الأماكن المائية", "اماكن كرة قدم (رياضة)"} for c in cats_of(engine, resp))


def test_new_concepts_not_handled_by_old_chatbot(engine):
    swim = search(engine, "بدي اسبح")
    assert swim.confident and all(c & {"مسابح", "الأماكن المائية"} for c in cats_of(engine, swim))
    pray = search(engine, "مكان للصلاة")
    assert pray.confident and all("مساجد و اماكن دينية" in c for c in cats_of(engine, pray))


def test_modes_differ_and_are_consistent(engine):
    q = "Roman Theater"
    kw = search(engine, q, mode="keyword")
    hy = search(engine, q, mode="hybrid")
    sem = search(engine, "بدي مكان هادي", mode="semantic")
    assert names_of(engine, kw)[0] == names_of(engine, hy)[0] == "المدرج الروماني"
    assert sem.results and all("keyword" not in r.matched_by for r in sem.results)
    with pytest.raises(ValueError):
        engine.search({"query": "x"}, mode="nope")


def test_semantic_mode_has_no_keyword_signal_and_keyword_mode_no_semantic(engine):
    for r in search(engine, "مكان هادي للدراسة", mode="keyword").results:
        assert "semantic" not in r.matched_by


def test_rrf_fusion_runs_and_keeps_name_match_on_top(repo):
    e = HybridSearchEngine(repo, embeddings="off", config=RankConfig(fusion="rrf"))
    assert names_of(e, e.search({"query": "قلعة عمان", "top_n": 3}))[0] == "قلعة عمان"
    resp = e.search({"query": "بدي مكان هادي للدراسة", "top_n": 5})
    assert resp.results and all(0 <= r.score <= 1 for r in resp.results)


def test_quality_orders_filter_only_results(engine):
    resp = engine.search({"query": "", "filters": {"categories": ["مطاعم"]}, "top_n": 20, "include_summary": True})
    ratings = [r.place["rating"] for r in resp.results]
    best = engine.df[engine.df["categories"].apply(lambda c: "مطاعم" in c)]["rating"].max()
    assert best in ratings[:5]


def test_multiple_conditions_together(engine):
    resp = engine.search({"query": "كافيهات متوسطة السعر في الشميساني بدون روف", "top_n": 10, "include_summary": True})
    for r in resp.results:
        assert "كافيهات" in r.place["category"] and r.place["price_level"] == 2


def test_negation_is_respected(engine):
    resp = search(engine, "اماكن اثرية بدون متاحف", 20)
    assert resp.results and all("متاحف" not in c for c in cats_of(engine, resp))


@pytest.mark.parametrize("q", ["xqzv plmn", "ما هو الطقس اليوم", "asdkjh qweoiu"])
def test_gibberish_is_not_confident_and_returns_nothing(engine, q):
    resp = search(engine, q)
    assert resp.confident is False and resp.results == []


def test_confident_when_category_or_price_or_informative_term(engine):
    assert search(engine, "مطاعم").confident
    assert search(engine, "cheap").confident
    assert search(engine, "قلعة").confident


def test_cuisine_without_data_gives_note_but_results(engine):
    resp = search(engine, "Where can I get authentic Jordanian mansaf?")
    assert resp.note and "dishes" in resp.note["en"] and resp.confident
    assert all("مطاعم" in c for c in cats_of(engine, resp))


def test_indexes_rebuild_when_data_changes(tmp_path, csv_path):
    import shutil
    import pandas as pd
    from search_engine.repository import CsvPlacesRepository
    p = tmp_path / "places.csv"
    shutil.copy(csv_path, p)
    e = HybridSearchEngine(CsvPlacesRepository(p), embeddings="off")
    assert names_of(e, e.search({"query": "قلعة عمان", "top_n": 1})) == ["قلعة عمان"]
    d = pd.read_csv(p)
    d[d["الاسم بالعربي"] != "قلعة عمان"].to_csv(p, index=False)
    e.repo.reload()
    assert "قلعة عمان" not in names_of(e, e.search({"query": "قلعة عمان", "top_n": 5}))
