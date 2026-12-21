import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .errors import RequestError
from .geo import valid_coordinates
from .hours import normalize_weekday
from .messages import make

ALLOWED_KEYS = ("place_ids", "filters", "limit", "start", "days", "max_stops_per_day", "schedule")
ALLOWED_FILTER_KEYS = ("categories", "tags", "max_price_level", "min_rating", "include_unknown_values")
ALLOWED_SCHEDULE_KEYS = ("start_weekday", "start_time", "visit_minutes", "travel_minutes_overrides")
MAX_DAYS = 14
_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


@dataclass
class FilterSpec:
    categories: List[str] = field(default_factory=list)
    tags: List[str] = field(default_factory=list)
    max_price_level: Optional[int] = None
    min_rating: Optional[float] = None
    include_unknown_values: bool = False


@dataclass
class StartSpec:
    place_id: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    name: Optional[str] = None


@dataclass
class ScheduleSpec:
    start_weekday: Optional[str] = None
    start_minutes: Optional[int] = None
    visit_default: Optional[int] = None
    visit_by_place: Dict[str, int] = field(default_factory=dict)
    travel_overrides: Dict[str, int] = field(default_factory=dict)

    @property
    def timing_enabled(self):
        return self.start_minutes is not None


@dataclass
class TripRequest:
    place_ids: Optional[List[str]] = None
    duplicates_removed: List[str] = field(default_factory=list)
    filters: Optional[FilterSpec] = None
    limit: Optional[int] = None
    start: Optional[StartSpec] = None
    days: Optional[int] = None
    max_stops_per_day: Optional[int] = None
    schedule: Optional[ScheduleSpec] = None


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _str_list(value, field_name, issues):
    if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
        issues.append(make("invalid_value", field=field_name, detail="must be a list of non-empty strings"))
        return []
    return [x.strip() for x in value]


def parse_request(raw, max_places: int) -> TripRequest:
    if not isinstance(raw, dict):
        raise RequestError([make("invalid_request_type")])
    issues: List[dict] = []
    for key in raw:
        if key not in ALLOWED_KEYS:
            issues.append(make("unknown_request_key", key=key, allowed=list(ALLOWED_KEYS)))
    req = TripRequest()

    has_ids, has_filters, has_limit = "place_ids" in raw, "filters" in raw, "limit" in raw
    if has_ids and (has_filters or has_limit):
        issues.append(make("selection_conflict"))
    elif not has_ids and not has_filters:
        issues.append(make("selection_missing"))
    elif has_filters and not has_limit:
        issues.append(make("limit_required"))

    if has_ids:
        ids = raw["place_ids"]
        if not isinstance(ids, list) or not ids:
            issues.append(make("invalid_value", field="place_ids", detail="must be a non-empty list of strings"))
        elif not all(isinstance(x, str) and x.strip() for x in ids):
            issues.append(make("invalid_value", field="place_ids", detail="every ID must be a non-empty string"))
        else:
            seen, unique, dups = set(), [], []
            for x in (i.strip() for i in ids):
                if x in seen:
                    if x not in dups:
                        dups.append(x)
                else:
                    seen.add(x)
                    unique.append(x)
            req.place_ids, req.duplicates_removed = unique, dups
            if len(unique) > max_places:
                issues.append(make("too_many_places", count=len(unique), maximum=max_places))

    if has_filters:
        f = raw["filters"]
        spec = FilterSpec()
        if not isinstance(f, dict):
            issues.append(make("invalid_value", field="filters", detail="must be an object"))
        else:
            for key in f:
                if key not in ALLOWED_FILTER_KEYS:
                    issues.append(make("invalid_value", field=f"filters.{key}", detail=f"unknown filter; allowed: {list(ALLOWED_FILTER_KEYS)}"))
            if "categories" in f:
                spec.categories = _str_list(f["categories"], "filters.categories", issues)
            if "tags" in f:
                spec.tags = _str_list(f["tags"], "filters.tags", issues)
            if "max_price_level" in f:
                if _is_int(f["max_price_level"]) and f["max_price_level"] >= 1:
                    spec.max_price_level = f["max_price_level"]
                else:
                    issues.append(make("invalid_value", field="filters.max_price_level", detail="must be an integer >= 1"))
            if "min_rating" in f:
                if _is_num(f["min_rating"]) and 0 <= f["min_rating"] <= 5:
                    spec.min_rating = float(f["min_rating"])
                else:
                    issues.append(make("invalid_value", field="filters.min_rating", detail="must be a number between 0 and 5"))
            if "include_unknown_values" in f:
                if isinstance(f["include_unknown_values"], bool):
                    spec.include_unknown_values = f["include_unknown_values"]
                else:
                    issues.append(make("invalid_value", field="filters.include_unknown_values", detail="must be true or false"))
        req.filters = spec

    if has_limit and not has_ids:
        lim = raw["limit"]
        if _is_int(lim) and 1 <= lim <= max_places:
            req.limit = lim
        else:
            issues.append(make("invalid_value", field="limit", detail=f"must be an integer between 1 and {max_places}"))

    if "start" in raw:
        s = raw["start"]
        if not isinstance(s, dict):
            issues.append(make("invalid_value", field="start", detail="must be an object"))
        else:
            extra = set(s) - {"place_id", "latitude", "longitude", "name"}
            if extra:
                issues.append(make("invalid_value", field="start", detail=f"unknown keys {sorted(extra)}"))
            spec = StartSpec()
            if "name" in s:
                if isinstance(s["name"], str) and s["name"].strip():
                    spec.name = s["name"].strip()
                else:
                    issues.append(make("invalid_value", field="start.name", detail="must be a non-empty string"))
            if "place_id" in s:
                if "latitude" in s or "longitude" in s:
                    issues.append(make("invalid_value", field="start", detail="use either place_id or latitude/longitude, not both"))
                elif isinstance(s["place_id"], str) and s["place_id"].strip():
                    spec.place_id = s["place_id"].strip()
                else:
                    issues.append(make("invalid_value", field="start.place_id", detail="must be a non-empty string"))
            elif "latitude" in s and "longitude" in s:
                if _is_num(s["latitude"]) and _is_num(s["longitude"]) and valid_coordinates(float(s["latitude"]), float(s["longitude"])):
                    spec.latitude, spec.longitude = float(s["latitude"]), float(s["longitude"])
                else:
                    issues.append(make("invalid_value", field="start", detail="latitude/longitude must be valid numbers"))
            else:
                issues.append(make("invalid_value", field="start", detail="provide place_id, or both latitude and longitude"))
            req.start = spec

    if "days" in raw:
        d = raw["days"]
        if _is_int(d) and 1 <= d <= MAX_DAYS:
            req.days = d
        else:
            issues.append(make("invalid_value", field="days", detail=f"must be an integer between 1 and {MAX_DAYS}"))
    if "max_stops_per_day" in raw:
        m = raw["max_stops_per_day"]
        if _is_int(m) and m >= 1:
            req.max_stops_per_day = m
        else:
            issues.append(make("invalid_value", field="max_stops_per_day", detail="must be an integer >= 1"))

    if "schedule" in raw:
        req.schedule = _parse_schedule(raw["schedule"], issues)

    if issues:
        raise RequestError(issues)
    return req


def _parse_schedule(s, issues) -> Optional[ScheduleSpec]:
    if not isinstance(s, dict):
        issues.append(make("invalid_value", field="schedule", detail="must be an object"))
        return None
    for key in s:
        if key not in ALLOWED_SCHEDULE_KEYS:
            issues.append(make("invalid_value", field=f"schedule.{key}", detail=f"unknown key; allowed: {list(ALLOWED_SCHEDULE_KEYS)}"))
    spec = ScheduleSpec()
    if "start_weekday" in s:
        wd = normalize_weekday(s["start_weekday"])
        if wd is None:
            issues.append(make("invalid_value", field="schedule.start_weekday", detail="must be an English or Arabic weekday name"))
        spec.start_weekday = wd
    if "start_time" in s:
        m = _TIME_RE.match(s["start_time"]) if isinstance(s["start_time"], str) else None
        if m:
            spec.start_minutes = int(m.group(1)) * 60 + int(m.group(2))
        else:
            issues.append(make("invalid_value", field="schedule.start_time", detail="must be 'HH:MM' (24-hour)"))
    if "visit_minutes" in s:
        v = s["visit_minutes"]
        if _is_int(v) and 1 <= v <= 1440:
            spec.visit_default = v
        elif isinstance(v, dict) and v and all(isinstance(k, str) and _is_int(x) and 1 <= x <= 1440 for k, x in v.items()):
            spec.visit_by_place = dict(v)
        else:
            issues.append(make("invalid_value", field="schedule.visit_minutes", detail="must be an integer 1..1440 or an object {place_id: minutes}"))
    if "travel_minutes_overrides" in s:
        t = s["travel_minutes_overrides"]
        ok = isinstance(t, dict) and all(
            isinstance(k, str) and k.count(">") == 1 and all(k.split(">")) and _is_int(x) and 0 <= x <= 1440
            for k, x in t.items()
        )
        if ok:
            spec.travel_overrides = dict(t)
        else:
            issues.append(make("invalid_value", field="schedule.travel_minutes_overrides", detail="must be an object {'<from_id>><to_id>': minutes}; use 'start' for the start point"))
    has_time = "start_time" in s
    has_visit = "visit_minutes" in s
    if has_time != has_visit:
        issues.append(make("schedule_incomplete", missing="visit_minutes" if has_time else "start_time"))
    elif "travel_minutes_overrides" in s and not has_time:
        issues.append(make("schedule_incomplete", missing="start_time and visit_minutes"))
    return spec
