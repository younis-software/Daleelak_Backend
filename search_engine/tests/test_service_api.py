import pytest

from search_engine import service
from search_engine.contracts import SearchRequestError


@pytest.fixture(autouse=True)
def _inject_engine(engine):
    service.set_engine(engine)
    yield
    service.set_engine(None)


def test_search_returns_plain_json_dict():
    out = service.search({"query": "مطاعم", "top_n": 3})
    assert isinstance(out, dict) and len(out["results"]) == 3
    import json
    json.dumps(out, ensure_ascii=False)


def test_search_validates_requests():
    with pytest.raises(SearchRequestError):
        service.search({"query": "x", "top_n": 0})


def test_smart_search_has_the_old_shape():
    out = service.smart_search("مطعم مندي")
    assert set(out) == {"names", "note", "confident"}
    assert isinstance(out["names"], list) and all(isinstance(n, str) for n in out["names"])
    assert out["confident"] is True and isinstance(out["note"], tuple) and len(out["note"]) == 2
    assert service.smart_search("مطاعم")["note"] is None
    assert service.smart_search("xqzv plmn") == {"names": [], "note": None, "confident": False}


def test_place_summary(engine):
    pid = engine.df.at[3, "Place ID"]
    s = service.place_summary(pid)
    assert s["place_id"] == pid and s["name_ar"] == engine.df.at[3, "الاسم بالعربي"]
    assert service.place_summary("nope") is None


def test_hybrid_search_off_switch(monkeypatch):
    monkeypatch.setenv("HYBRID_SEARCH", "off")
    r = service.search({"query": "بدي مكان هادي للدراسة"}, as_dict=False)
    assert r.meta["mode"] == "keyword"
    assert all("semantic" not in x.matched_by for x in r.results)
    monkeypatch.setenv("HYBRID_SEARCH", "on")
    assert service.search({"query": "بدي مكان هادي للدراسة"}, as_dict=False).meta["mode"] == "hybrid"


def test_http_endpoint():
    from search_engine.api import create_app
    c = create_app().test_client()
    ok = c.post("/v2/search", json={"query": "حدائق", "top_n": 2})
    assert ok.status_code == 200 and len(ok.get_json()["results"]) == 2
    assert c.post("/v2/search", json={"query": "x", "top_n": 0}).status_code == 400
    assert c.post("/v2/search", data="not json", content_type="text/plain").status_code == 400
    h = c.get("/v2/search/health").get_json()
    assert h["status"] == "ok" and h["places"] == 219
    body = c.post("/v2/search", json={"query": "حدائق", "top_n": 1, "include_summary": True}).get_data(as_text=True)
    assert "حدائق" in body and "\\u062d" not in body
