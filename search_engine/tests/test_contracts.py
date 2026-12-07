import pytest

from search_engine.contracts import SearchRequest, SearchRequestError, SearchResponse, SearchResult


def test_minimal_request_defaults():
    r = SearchRequest.from_dict({"query": "مطاعم"})
    assert r.top_n == 5 and r.lang is None and r.filters.categories is None


def test_full_request():
    r = SearchRequest.from_dict({
        "query": "x", "top_n": 3, "lang": "en",
        "filters": {"categories": ["مطاعم"], "exclude_categories": ["كافيهات"], "price_level": 2,
                    "area": "عبدون", "open_on": "الجمعة", "near": {"lat": 31.95, "lon": 35.9, "radius_km": 2}},
    })
    assert r.filters.price_level == [2] and r.filters.near["radius_km"] == 2.0


def test_price_list_accepted_and_sorted():
    r = SearchRequest.from_dict({"query": "x", "filters": {"price_level": [3, 1, 1]}})
    assert r.filters.price_level == [1, 3]


@pytest.mark.parametrize("bad", [
    {"query": 5},
    {"query": "x", "top_n": 0},
    {"query": "x", "top_n": 999},
    {"query": "x", "top_n": True},
    {"query": "x", "lang": "fr"},
    {"query": "x", "filters": {"price_level": 4}},
    {"query": "x", "filters": {"price_level": "cheap"}},
    {"query": "x", "filters": {"categories": [1, 2]}},
    {"query": "x", "filters": {"near": {"lat": 1}}},
    {"query": "x", "filters": {"near": {"lat": 100, "lon": 0}}},
    {"query": "x", "filters": {"near": {"lat": 1, "lon": 1, "radius_km": -2}}},
    {"query": "x", "filters": {"area": ""}},
    {"query": "", "filters": {}},
    "not an object",
])
def test_invalid_requests_raise(bad):
    with pytest.raises(SearchRequestError):
        SearchRequest.from_dict(bad)


def test_filter_only_request_is_valid():
    assert SearchRequest.from_dict({"filters": {"categories": ["حدائق"]}}).query == ""


def test_response_serialisation_shape():
    resp = SearchResponse(results=[SearchResult("id1", 0.5, ["keyword"], ["why"])], confident=True)
    d = resp.to_dict()
    assert set(d) == {"results", "confident"} or set(d) == {"results", "confident", "meta"}
    assert d["results"][0] == {"place_id": "id1", "score": 0.5, "matched_by": ["keyword"], "reasons": ["why"]}
