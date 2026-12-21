import os
import threading

from .contracts import SearchRequest, SearchRequestError, SearchResponse  # noqa: F401  (re-exported)
from .engine import HybridSearchEngine

_ENGINE = None
_LOCK = threading.Lock()


def get_engine():
    global _ENGINE
    if _ENGINE is None:
        with _LOCK:
            if _ENGINE is None:
                _ENGINE = HybridSearchEngine()
    return _ENGINE


def set_engine(engine):
    global _ENGINE
    with _LOCK:
        _ENGINE = engine


def reload():
    get_engine().reload()


def _mode():
    return "keyword" if os.environ.get("HYBRID_SEARCH", "on").lower() == "off" else "hybrid"


def search(request, as_dict=True):
    resp = get_engine().search(request, mode=_mode())
    return resp.to_dict() if as_dict else resp


def place_summary(place_id):
    eng = get_engine()
    idx = eng.repo.index_of(place_id)
    return None if idx is None else eng.repo.summary(idx)


def _current_city():
    try:
        from city_context import get_city
        return get_city()
    except ImportError:
        return None


def smart_search(user_query, top_n=5, city=None):
    eng = get_engine()
    req = {"query": user_query, "top_n": top_n}
    city = city or _current_city()
    if city:
        req["filters"] = {"city": city}
    resp = eng.search(req, mode=_mode())
    names = [eng.df.at[eng.repo.index_of(r.place_id), "الاسم بالعربي"] for r in resp.results]
    note = (resp.note["ar"], resp.note["en"]) if resp.note else None
    return {"names": names, "note": note, "confident": resp.confident}
