import numpy as np
import pandas as pd
import pytest

from search_engine.engine import HybridSearchEngine
from search_engine.keyword_engine import KeywordEngine
from search_engine.ranker import RankConfig, fuse, proximity, quality_scores
from search_engine.repository import CsvPlacesRepository
from search_engine.text_utils import index_terms
from .conftest import names_of


def idx_of(engine, name):
    return int(engine.df.index[engine.df["الاسم بالعربي"] == name][0])


def test_category_word_boundary_rule(engine):
    assert engine.parser.parse("اماكن مشهوره").explicit_categories == []
    assert engine.parser.parse("ملعب كوره").explicit_categories == ["اماكن كرة قدم (رياضة)"]
    for text in ("سوقه", "مطعمه", "مولهم", "متحفها"):
        assert engine.parser.parse(text).explicit_categories == [], text
    assert engine.parser.parse("سوق").explicit_categories == ["اسواق شعبية"]


def test_unknown_explicit_filter_is_not_ignored_even_when_the_query_is_understood(engine):
    for bad in ({"area": "منطقة وهمية"}, {"categories": ["غير موجود تماما"]}, {"open_on": "يوم خامس"}):
        resp = engine.search({"query": "مطاعم", "filters": bad, "top_n": 5})
        assert resp.results == [] and resp.confident is False and resp.meta["warnings"], bad


def test_hint_only_categories_are_dropped_when_they_leave_nothing(engine):
    museums = list(engine.df.loc[engine.df["categories"].apply(lambda c: "متاحف" in c), "Place ID"])
    resp = engine.search({"query": "مكان هادي", "filters": {"place_ids": museums}, "top_n": 5})
    assert resp.results and resp.meta["flags"]["hint_dropped"] is True
    assert {r.place_id for r in resp.results} <= set(museums)


def test_empty_result_is_never_confident(engine):
    museums = list(engine.df.loc[engine.df["categories"].apply(lambda c: "متاحف" in c), "Place ID"])
    resp = engine.search({"query": "مطاعم", "filters": {"place_ids": museums}})
    assert resp.results == [] and resp.confident is False


def test_rare_terms_outweigh_common_terms(df):
    kw = KeywordEngine(df)
    assert kw._idf["citadel"] > kw._idf["park"]
    scores, _m, _i = kw.score(index_terms("citadel park"))
    best = int(np.argmax(scores))
    assert df.at[best, "الاسم بالعربي"] == "قلعة عمان"


def test_concepts_combine_as_noisy_or_exactly(engine):
    i = idx_of(engine, "ارابيكا")
    res = engine.semantic.score(engine.parser.parse("مكان هادي للدراسة"))
    assert res.scores[i] == pytest.approx(0.98)


def test_tag_affinity_lifts_score_exactly(engine):
    i = idx_of(engine, "وونكالاند")
    res = engine.semantic.score(engine.parser.parse("اماكن للاطفال"))
    assert res.scores[i] == pytest.approx(0.92)


def test_no_candidates_means_no_semantic_signal(engine):
    res = engine.semantic.score(engine.parser.parse("مكان هادي"), allowed=set())
    assert res.has_signal is False


def test_quality_is_a_bayesian_average():
    df = pd.DataFrame({"rating": [4.9, 4.8, 4.0], "rating_count": [5, 5000, 5000]})
    q = quality_scores(df, RankConfig())
    assert q[1] > q[0]
    assert q[1] > q[2] and q.min() == 0 and q.max() == 1


def test_proximity_decreases_with_distance():
    cfg = RankConfig()
    assert proximity(0, cfg) == 1.0 and proximity(1, cfg) > proximity(5, cfg) > 0
    assert proximity(float("inf"), cfg) == 0 and proximity(None, cfg) == 0


def test_fusion_uses_both_signals_and_falls_back_to_one():
    cfg = RankConfig()
    kw, sem = [1.0, 0.0], [0.0, 1.0]
    both = fuse([0, 1], kw, sem, True, True, cfg, False)
    assert both[0] == pytest.approx(0.55) and both[1] == pytest.approx(0.45)
    assert fuse([0, 1], kw, sem, True, False, cfg, False) == {0: 1.0, 1: 0.0}
    assert fuse([0, 1], kw, sem, False, True, cfg, False) == {0: 0.0, 1: 1.0}


def test_fusion_without_signals_uses_filter_floor():
    cfg = RankConfig()
    assert fuse([0, 1], [0, 0], [0, 0], False, False, cfg, True) == {0: cfg.filter_floor, 1: cfg.filter_floor}
    assert fuse([0, 1], [0, 0], [0, 0], False, False, cfg, False) == {0: 0.0, 1: 0.0}


def test_rrf_fusion_values():
    cfg = RankConfig(fusion="rrf")
    rel = fuse([0, 1, 2], [0.9, 0.5, 0.0], [0.0, 0.5, 0.9], True, True, cfg, False)
    top = 2 / (cfg.rrf_k + 1)
    assert rel[1] == pytest.approx(2 / (cfg.rrf_k + 2) / top)
    assert rel[0] == pytest.approx(1 / (cfg.rrf_k + 1) / top)
    assert rel[1] > rel[0] and rel[1] > rel[2]


def test_filter_only_order_is_by_quality(engine):
    resp = engine.search({"query": "", "filters": {"categories": ["مطاعم"]}, "top_n": 50})
    ids = [engine.repo.index_of(r.place_id) for r in resp.results]
    q = [engine.quality[i] for i in ids]
    assert q == sorted(q, reverse=True)


def test_near_ranking_is_distance_driven_when_quality_is_off(repo):
    from search_engine.areas import haversine_km
    eng = HybridSearchEngine(repo, embeddings="off", config=RankConfig(quality_weight_near=0.0))
    resp = eng.search({"query": "مطاعم قريبة من الشميساني", "top_n": 8})
    area = eng.areas.find_area("الشميساني")
    d = [haversine_km(*area["coords"], eng.df.at[eng.repo.index_of(r.place_id), "lat"],
                      eng.df.at[eng.repo.index_of(r.place_id), "lon"]) for r in resp.results]
    assert d == sorted(d)


def test_semantic_mode_never_reports_keyword_matches(engine):
    resp = engine.search({"query": "Oliva pizza hungry", "top_n": 5}, mode="semantic")
    assert resp.results and all("keyword" not in r.matched_by for r in resp.results)
    assert any("keyword" in r.matched_by for r in engine.search({"query": "Oliva pizza hungry", "top_n": 5}).results)


def test_duplicate_place_ids_are_dropped(tmp_path, csv_path):
    raw = pd.read_csv(csv_path)
    pd.concat([raw, raw.iloc[[0]]]).to_csv(tmp_path / "dup.csv", index=False)
    r = CsvPlacesRepository(tmp_path / "dup.csv")
    assert len(r.as_dataframe()) == len(raw) and r.as_dataframe()["Place ID"].is_unique
