from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

MAX_TOP_N = 50
VALID_LANGS = ("ar", "en")
VALID_MATCHED_BY = ("keyword", "semantic", "filter")


class SearchRequestError(ValueError):
    pass


@dataclass
class SearchFilters:
    categories: Optional[List[str]] = None
    exclude_categories: Optional[List[str]] = None
    price_level: Optional[List[int]] = None
    area: Optional[str] = None
    open_on: Optional[str] = None
    near: Optional[Dict[str, float]] = None
    place_ids: Optional[List[str]] = None
    city: Optional[str] = None

    @classmethod
    def from_dict(cls, data):
        data = data or {}
        if not isinstance(data, dict):
            raise SearchRequestError("filters must be an object")
        f = cls()
        for key in ("categories", "exclude_categories", "place_ids"):
            v = data.get(key)
            if v is None:
                continue
            if isinstance(v, str):
                v = [v]
            if not isinstance(v, (list, tuple)) or not all(isinstance(x, str) for x in v):
                raise SearchRequestError(f"filters.{key} must be a list of strings")
            setattr(f, key, list(v))
        p = data.get("price_level")
        if p is not None:
            plist = list(p) if isinstance(p, (list, tuple, set)) else [p]
            try:
                plist = [int(x) for x in plist]
            except (TypeError, ValueError):
                raise SearchRequestError("filters.price_level must be 1, 2 or 3")
            if not plist or any(x not in (1, 2, 3) for x in plist):
                raise SearchRequestError("filters.price_level must be 1, 2 or 3")
            f.price_level = sorted(set(plist))
        for key in ("area", "open_on"):
            v = data.get(key)
            if v is not None:
                if not isinstance(v, str) or not v.strip():
                    raise SearchRequestError(f"filters.{key} must be a non-empty string")
                setattr(f, key, v.strip())
        city = data.get("city")
        if city is not None:
            city = str(city).strip().lower().replace("'", "").replace("’", "")
            city = {"عمان": "amman", "عمّان": "amman", "معان": "maan"}.get(city, city)
            if city not in ("amman", "maan"):
                raise SearchRequestError("filters.city must be amman or maan")
            f.city = city
        near = data.get("near")
        if near is not None:
            if not isinstance(near, dict):
                raise SearchRequestError("filters.near must be {lat, lon, radius_km}")
            try:
                lat, lon = float(near["lat"]), float(near["lon"])
                radius = float(near["radius_km"]) if near.get("radius_km") is not None else None
            except (KeyError, TypeError, ValueError):
                raise SearchRequestError("filters.near needs numeric lat and lon (radius_km optional)")
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise SearchRequestError("filters.near coordinates out of range")
            if radius is not None and radius <= 0:
                raise SearchRequestError("filters.near.radius_km must be > 0")
            f.near = {"lat": lat, "lon": lon, "radius_km": radius}
        return f


@dataclass
class SearchRequest:
    query: str = ""
    filters: SearchFilters = field(default_factory=SearchFilters)
    top_n: int = 5
    lang: Optional[str] = None
    include_summary: bool = False

    @classmethod
    def from_dict(cls, data):
        if isinstance(data, SearchRequest):
            return data
        if not isinstance(data, dict):
            raise SearchRequestError("request must be an object")
        query = data.get("query", "")
        if query is None:
            query = ""
        if not isinstance(query, str):
            raise SearchRequestError("query must be a string")
        top_n = data.get("top_n", 5)
        if isinstance(top_n, bool) or not isinstance(top_n, int) or not (1 <= top_n <= MAX_TOP_N):
            raise SearchRequestError(f"top_n must be an integer between 1 and {MAX_TOP_N}")
        lang = data.get("lang")
        if lang is not None and lang not in VALID_LANGS:
            raise SearchRequestError("lang must be 'ar' or 'en'")
        filters = SearchFilters.from_dict(data.get("filters"))
        req = cls(query=query.strip(), filters=filters, top_n=top_n, lang=lang,
                  include_summary=bool(data.get("include_summary", False)))
        if not req.query and not _has_any_filter(filters):
            raise SearchRequestError("a query or at least one filter is required")
        return req


def _has_any_filter(f):
    return any([f.categories, f.exclude_categories, f.price_level, f.area, f.open_on, f.near, f.place_ids])


@dataclass
class SearchResult:
    place_id: str
    score: float
    matched_by: List[str]
    reasons: List[str] = field(default_factory=list)
    place: Optional[Dict[str, Any]] = None

    def to_dict(self):
        d = asdict(self)
        if d["place"] is None:
            d.pop("place")
        return d


@dataclass
class SearchResponse:
    results: List[SearchResult]
    confident: bool
    note: Optional[Dict[str, str]] = None
    meta: Optional[Dict[str, Any]] = None

    def to_dict(self):
        d = {"results": [r.to_dict() for r in self.results], "confident": self.confident}
        if self.note:
            d["note"] = self.note
        if self.meta is not None:
            d["meta"] = self.meta
        return d
