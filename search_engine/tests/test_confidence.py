import numpy as np
import pytest

from search_engine.engine import HybridSearchEngine

CONFIDENT = {
    "typed category": {"query": "مطاعم"},
    "english category": {"query": "parks"},
    "typed price only": {"query": "cheap"},
    "discriminating keyword": {"query": "قلعة"},
    "english place name": {"query": "Roman Theater"},
    "concept only (swim)": {"query": "بدي اسبح"},
    "concept only (prayer)": {"query": "مكان للصلاة"},
    "dish rule": {"query": "Where can I get authentic Jordanian mansaf?"},
    "category filter": {"query": "", "filters": {"categories": ["حدائق"]}},
    "price filter": {"query": "", "filters": {"price_level": 1}},
    "area filter": {"query": "", "filters": {"area": "عبدون"}},
    "near filter": {"query": "", "filters": {"near": {"lat": 31.954, "lon": 35.916, "radius_km": 1.5}}},
    "typed area": {"query": "في عبدون"},
}

NOT_CONFIDENT = {
    "opening day filter only": {"query": "", "filters": {"open_on": "الجمعة"}},
    "opening day typed only": {"query": "مفتوح يوم الجمعة"},
    "exclusion filter only": {"query": "", "filters": {"exclude_categories": ["مطاعم"]}},
    "negation typed only": {"query": "بدون مطاعم"},
    "candidate whitelist only": None,
}


@pytest.mark.parametrize("name", list(CONFIDENT))
def test_confident_cases(engine, name):
    resp = engine.search(dict(CONFIDENT[name], top_n=5))
    assert resp.results, f"{name}: expected results"
    assert resp.confident is True, name


@pytest.mark.parametrize("name", [n for n, v in NOT_CONFIDENT.items() if v is not None])
def test_constraint_only_requests_return_results_but_are_not_confident(engine, name):
    resp = engine.search(dict(NOT_CONFIDENT[name], top_n=5))
    assert resp.results, f"{name}: expected results"
    assert resp.confident is False, name


def test_candidate_whitelist_only_is_not_confident(engine):
    ids = list(engine.df["Place ID"][:5])
    resp = engine.search({"query": "", "filters": {"place_ids": ids}, "top_n": 5})
    assert resp.results and resp.confident is False


def test_nothing_understood_is_empty_and_not_confident(engine):
    for q in ("xqzv plmn", "ما هو الطقس اليوم"):
        resp = engine.search({"query": q})
        assert resp.results == [] and resp.confident is False


def test_confidence_does_not_depend_on_top_n(engine):
    for req in (CONFIDENT["typed category"], NOT_CONFIDENT["opening day typed only"]):
        assert len({engine.search(dict(req, top_n=n)).confident for n in (1, 3, 20)}) == 1


class _FakeEncoder:
    def __call__(self, texts):
        import zlib
        out = np.zeros((len(texts), 128))
        for k, t in enumerate(texts):
            t = t.lower()
            for a in range(len(t) - 2):
                out[k, zlib.crc32(t[a:a + 3].encode()) % 128] += 1
        return out


def test_embedding_score_alone_never_makes_a_request_confident(repo):
    eng = HybridSearchEngine(repo, embeddings="on", embedding_encoder=_FakeEncoder())
    assert "embedding" in eng.semantic_backends
    resp = eng.search({"query": "xqzv plmn", "top_n": 5})
    assert resp.results and "semantic" in resp.results[0].matched_by
    assert resp.confident is False
    assert eng.search({"query": "مطاعم", "top_n": 5}).confident is True


def test_recognised_dish_is_confident_even_when_its_fallback_category_is_excluded(engine):
    resp = engine.search({"query": "mansaf", "filters": {"exclude_categories": ["مطاعم"]}, "top_n": 5})
    assert resp.results and resp.meta["filters"]["include_categories"] == []
    assert resp.meta["parsed"]["cuisine_rule"] is True
    assert resp.confident is True


def test_dish_rule_without_fallback_category_is_confident(engine, monkeypatch):
    from search_engine import resources as R
    rule = {"terms": ["zzzdish"], "name_keywords": [], "fallback": [], "note": ("ملاحظة", "note")}
    monkeypatch.setattr(R, "CUISINE_RULES", list(R.CUISINE_RULES) + [rule])
    resp = engine.search({"query": "zzzdish", "top_n": 3})
    assert resp.results and resp.meta["filters"]["include_categories"] == [] and resp.note
    assert resp.confident is True


def test_concept_without_categories_is_confident_when_it_matches_places(engine, monkeypatch):
    from search_engine import resources as R
    concept = {"id": "tags-only", "label": ("وسوم", "tags only"), "terms": ["zzzterm"],
               "categories": {}, "tags": {"طبيعة": 0.9}, "names": {}}
    monkeypatch.setattr(R, "CONCEPTS", list(R.CONCEPTS) + [concept])
    resp = engine.search({"query": "zzzterm", "top_n": 3})
    assert resp.meta["filters"]["include_categories"] == [] and resp.meta["parsed"]["keyword_terms"] == []
    assert resp.results and "semantic" in resp.results[0].matched_by
    assert resp.confident is True


def test_concept_that_scores_nothing_is_not_confident(engine, monkeypatch):
    from search_engine import resources as R
    concept = {"id": "ghost", "label": ("شبح", "ghost"), "terms": ["zzzghost"],
               "categories": {}, "tags": {"وسم-غير-موجود": 0.9}, "names": {}}
    monkeypatch.setattr(R, "CONCEPTS", list(R.CONCEPTS) + [concept])
    resp = engine.search({"query": "zzzghost", "top_n": 3})
    assert resp.results == [] and resp.confident is False
