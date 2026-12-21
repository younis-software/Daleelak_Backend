import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import numpy as np

from . import resources as R
from .areas import haversine_km
from .query_parser import find_all_category_matches
from .repository import COL_NAME_AR
from .text_utils import normalize_ar

_DAY_NORM = {normalize_ar(k): v for k, v in R.DAY_ALIASES.items()}


def normalize_day(text):
    norm = normalize_ar(text)
    if norm in _DAY_NORM:
        return _DAY_NORM[norm]
    for alias, col in _DAY_NORM.items():
        if alias in norm:
            return col
    return None


@dataclass
class ResolvedFilters:
    include_categories: List[str] = field(default_factory=list)
    include_source: str = "none"
    exclude_categories: List[str] = field(default_factory=list)
    price_levels: Optional[List[int]] = None
    price_source: str = "none"
    open_on: Optional[str] = None
    area: Optional[dict] = None
    area_mode: str = "within"
    near: Optional[dict] = None
    place_ids: Optional[List[str]] = None
    city: Optional[str] = None
    warnings: List[str] = field(default_factory=list)
    impossible: bool = False

    @property
    def has_structured(self):
        return bool(self.include_categories or self.exclude_categories or self.price_levels
                    or self.open_on or self.area or self.near or self.place_ids)

    @property
    def has_confident_filter(self):
        return bool(self.include_categories or self.price_levels or self.area or self.near)


MAAN_LAT_MAX = 31.0


def _city_of(lat):
    try:
        return "maan" if float(lat) < MAAN_LAT_MAX else "amman"
    except (TypeError, ValueError):
        return None


@dataclass
class FilterOutcome:
    indices: List[int]
    distance: Dict[int, float]
    flags: Dict[str, object]
    matched: Dict[int, List[str]]


class FilterEngine:
    def __init__(self, df, area_index, unknown_hours="exclude"):
        self.df = df
        self.areas = area_index
        self.unknown_hours = unknown_hours
        self._all_categories = sorted({c for cats in df["categories"] for c in cats})

    def resolve(self, parsed, req_filters):
        rf = ResolvedFilters()
        if req_filters.categories:
            cats = []
            for c in req_filters.categories:
                if c in self._all_categories:
                    cats.append(c)
                    continue
                found = find_all_category_matches(normalize_ar(c))
                if found:
                    cats.extend(found)
                else:
                    rf.warnings.append(f"unknown category: {c}")
                    rf.impossible = True
            rf.include_categories, rf.include_source = list(dict.fromkeys(cats)), "request"
        elif parsed.explicit_categories:
            rf.include_categories, rf.include_source = list(parsed.explicit_categories), "text"
        elif parsed.hint_categories:
            rf.include_categories, rf.include_source = list(parsed.hint_categories), "hint"
        elif parsed.cuisine:
            rf.include_categories, rf.include_source = list(parsed.cuisine["fallback"]), "hint"
        ex = list(parsed.excluded_categories)
        for c in req_filters.exclude_categories or []:
            ex.extend([c] if c in self._all_categories else (find_all_category_matches(normalize_ar(c)) or [c]))
        rf.exclude_categories = sorted(set(ex))
        rf.include_categories = [c for c in rf.include_categories if c not in rf.exclude_categories]
        if req_filters.price_level:
            rf.price_levels, rf.price_source = list(req_filters.price_level), "request"
        elif parsed.price_levels:
            rf.price_levels, rf.price_source = list(parsed.price_levels), "text"
        if req_filters.open_on:
            day = normalize_day(req_filters.open_on)
            if day is None:
                rf.warnings.append(f"unknown day: {req_filters.open_on}")
                rf.impossible = True
            rf.open_on = day
        else:
            rf.open_on = parsed.day
        if req_filters.area:
            area = self.areas.find_area(req_filters.area)
            if area is None:
                rf.warnings.append(f"unknown area: {req_filters.area}")
                rf.impossible = True
            rf.area = area
        else:
            rf.area = parsed.area
        rf.area_mode = "near" if parsed.nearby else "within"
        rf.near = req_filters.near
        rf.place_ids = req_filters.place_ids
        rf.city = getattr(req_filters, "city", None)
        if rf.near:
            rf.city = _city_of(rf.near["lat"])
        elif rf.area and rf.area.get("coords"):
            rf.city = _city_of(rf.area["coords"][0])
        return rf

    def apply(self, rf):
        df = self.df
        flags = {"relaxed_price": False, "hint_dropped": False, "outside_area": False,
                 "area_name": rf.area["name"] if rf.area else None, "area_unresolved_coords": False}
        matched = {i: [] for i in df.index}
        if rf.impossible:
            return FilterOutcome([], {}, flags, matched)

        def cat_mask(cats):
            s = set(cats)
            return df["categories"].apply(lambda c: bool(s & set(c))).to_numpy()

        base = np.ones(len(df), dtype=bool)
        if rf.place_ids is not None:
            base &= df["Place ID"].isin(rf.place_ids).to_numpy()
        if rf.exclude_categories:
            base &= ~cat_mask(rf.exclude_categories)
        if rf.open_on:
            base &= self._open_mask(rf.open_on)
        if rf.city:
            lat = df["lat"].astype(float).to_numpy()
            south = lat < MAAN_LAT_MAX
            base &= south if rf.city == "maan" else ~south

        mask = base.copy()
        if rf.include_categories:
            with_cats = mask & cat_mask(rf.include_categories)
            if with_cats.any() or rf.include_source != "hint":
                mask = with_cats
            else:
                flags["hint_dropped"] = True
        price_mask = None
        if rf.price_levels:
            price_mask = df["price"].isin(rf.price_levels).to_numpy()
            if (mask & price_mask).any():
                mask &= price_mask
            else:
                flags["relaxed_price"] = True
                price_mask = None

        idx = [i for i in df.index[mask]]
        distance: Dict[int, float] = {}
        origin = None
        if rf.near:
            origin = (rf.near["lat"], rf.near["lon"])
        elif rf.area and rf.area.get("coords"):
            origin = tuple(rf.area["coords"])
        elif rf.area:
            flags["area_unresolved_coords"] = True
        if origin:
            for i in idx:
                lat, lon = df.at[i, "lat"], df.at[i, "lon"]
                distance[i] = float("inf") if (lat is None or math.isnan(lat) or math.isnan(lon)) else haversine_km(origin[0], origin[1], lat, lon)
        if rf.near and rf.near.get("radius_km"):
            idx = [i for i in idx if distance.get(i, float("inf")) <= rf.near["radius_km"]]
        elif rf.area and not rf.near:
            if rf.area_mode == "within":
                inside = [i for i in idx if self.areas.row_in_area(i, rf.area, distance.get(i))]
                if inside:
                    idx = inside
                elif origin:
                    flags["outside_area"] = True
                    idx = [i for i in idx if distance[i] != float("inf")]
                else:
                    idx = []
            elif not origin:
                idx = []
        for i in idx:
            m = matched[i]
            if rf.include_categories and rf.include_source in ("request", "text"):
                m.append("category")
            if rf.price_levels and price_mask is not None:
                m.append("price")
            if rf.open_on:
                m.append("open_on")
            if rf.area or rf.near:
                m.append("area")
            if rf.exclude_categories:
                m.append("exclude")
        return FilterOutcome(idx, distance, flags, matched)

    def _open_mask(self, day):
        def ok(v):
            if isinstance(v, str):
                return "مغلق" not in v
            return self.unknown_hours == "include"
        if day not in self.df.columns:
            return np.ones(len(self.df), dtype=bool)
        return self.df[day].apply(ok).to_numpy()
