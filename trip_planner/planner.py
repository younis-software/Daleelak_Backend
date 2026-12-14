import math
from dataclasses import replace
from typing import Dict, List, Optional, Tuple, Union

from .config import PlannerConfig
from .dataset import Dataset, Place, load_dataset
from .errors import ConfigError, DatasetError, RequestError, TripPlannerError
from .geo import haversine_km
from .hours import WEEKDAYS, WEEKDAY_AR, check_visit, format_clock
from .messages import make
from .ordering import order_stops
from .request import FilterSpec, ScheduleSpec, TripRequest, parse_request
from .resolver import STRAIGHT_LINE, DistanceResolver, Leg
from .road_cache import RoadCache

SCHEMA_VERSION = "1.0"


def error_response(issues: List[dict]) -> dict:
    return {"status": "error", "schema_version": SCHEMA_VERSION, "errors": list(issues)}


def place_to_dict(p: Place) -> dict:
    return {
        "place_id": p.place_id,
        "name_ar": p.name_ar,
        "name_en": p.name_en,
        "categories": list(p.categories),
        "latitude": p.latitude,
        "longitude": p.longitude,
        "rating": p.rating,
        "rating_count": p.rating_count,
        "price_level": p.price_level,
        "tags": list(p.tags),
        "address": p.address,
        "maps_url": p.maps_url,
        "phone": p.phone,
        "website": p.website,
    }


def balanced_sizes(n: int, days: int) -> List[int]:
    base, extra = divmod(n, days)
    return [base + 1 if i < extra else base for i in range(days)]


def _norm(s: str) -> str:
    return s.strip().lower()


def _leg_totals(legs: List[Leg]) -> dict:
    road = [l for l in legs if l.is_road_distance]
    straight = [l for l in legs if not l.is_road_distance]
    known = [l.duration_minutes for l in legs if l.duration_minutes is not None]
    total_min = sum(known)
    return {
        "legs": len(legs),
        "legs_road_cached": len(road),
        "legs_straight_line_fallback": len(straight),
        "road_cached_km": round(float(sum(l.distance_km for l in road)), 2),
        "straight_line_fallback_km": round(float(sum(l.distance_km for l in straight)), 2),
        "travel_minutes_known_total": (round(total_min, 1) if known else None),
        "legs_with_unknown_minutes": len(legs) - len(known),
    }


def _cost_summary(places: List[Place]) -> dict:
    known = [p for p in places if p.entry_fee.status in ("known", "free")]
    usually_none = [p for p in places if p.entry_fee.status == "usually_none"]
    unknown = [p for p in places if p.entry_fee.status in ("unknown", "unparsed")]
    return {
        "entry_fee_known_total_jod": round(sum(p.entry_fee.amount_jod or 0.0 for p in known), 2) if known else None,
        "entry_fee_known_count": len(known),
        "entry_fee_usually_none_count": len(usually_none),
        "entry_fee_unknown_count": len(unknown),
        "entry_fee_total_is_complete": not usually_none and not unknown,
        "note": "Total covers only stops with a known or explicitly free entry fee. "
        "Per-stop estimated_spend values are approximate and are not summed.",
    }



_NOT_VISIT_STOPS = {_norm(c) for c in ("فنادق", "نوادي رياضية")}

class TripPlanner:
    def __init__(self, config: Union[PlannerConfig, dict]):
        if isinstance(config, dict):
            config = PlannerConfig.from_dict(config)
        self.config = config
        self.dataset: Dataset = load_dataset(config)
        self.road_cache = RoadCache.from_file(config.road_cache_path) if config.road_cache_path else RoadCache.empty()
        self.resolver = DistanceResolver(self.road_cache)
        self.cache_diagnostics = self.road_cache.diagnostics(self.dataset.coordinate_keys(), len(self.dataset))
        self.cache_diagnostics["configured"] = bool(config.road_cache_path)

    def plan(self, request) -> dict:
        try:
            req = parse_request(request, self.config.max_places_per_trip)
            warnings: List[dict] = []
            places, selection = self._select(req, warnings)
            start = self._resolve_start(req, places)
            return self._build(req, places, selection, start, warnings)
        except RequestError as exc:
            return error_response(exc.issues)

    def _select(self, req: TripRequest, warnings: List[dict]) -> Tuple[List[Place], dict]:
        if req.place_ids is not None:
            missing = [pid for pid in req.place_ids if self.dataset.get(pid) is None]
            if missing:
                raise RequestError([make("unknown_place_id", place_id=pid) for pid in missing])
            if req.duplicates_removed:
                warnings.append(make("duplicate_place_ids_removed", place_ids=req.duplicates_removed))
            places = [self.dataset.get(pid) for pid in req.place_ids]
            return places, {"mode": "place_ids", "selected_count": len(places)}

        spec = req.filters
        matched: List[Place] = []
        excluded: Dict[str, int] = {}
        for p in self.dataset:
            reason = self._filter_reason(p, spec)
            if reason:
                excluded[reason] = excluded.get(reason, 0) + 1
            else:
                matched.append(p)
        if not matched:
            raise RequestError([make("no_places_matched")])
        matched.sort(
            key=lambda p: (p.rating is None, -(p.rating or 0.0), -(p.rating_count or 0), p.place_id)
        )
        chosen = matched[: req.limit]
        if len(matched) < req.limit:
            warnings.append(make("fewer_places_than_limit", matched=len(matched), limit=req.limit))
        return chosen, {
            "mode": "filters",
            "limit": req.limit,
            "matched_count": len(matched),
            "selected_count": len(chosen),
            "excluded_counts": dict(sorted(excluded.items())),
            "ranking": "rating (desc, unknown last), rating_count (desc), place_id",
        }

    @staticmethod
    def _filter_reason(p: Place, f: FilterSpec) -> Optional[str]:
        unknown_ok = f.include_unknown_values
        if not f.categories and p.categories and _norm(p.categories[0]) in _NOT_VISIT_STOPS:
            return "not_a_visit_stop"
        if f.categories:
            if not p.categories:
                if not unknown_ok:
                    return "unknown_category"
            elif not {_norm(c) for c in p.categories} & {_norm(c) for c in f.categories}:
                return "category_mismatch"
        if f.tags:
            if not p.tags:
                if not unknown_ok:
                    return "unknown_tags"
            elif not {_norm(t) for t in p.tags} & {_norm(t) for t in f.tags}:
                return "tag_mismatch"
        if f.max_price_level is not None:
            if p.price_level is None:
                if not unknown_ok:
                    return "unknown_price_level"
            elif p.price_level > f.max_price_level:
                return "price_level_above_max"
        if f.min_rating is not None:
            if p.rating is None:
                if not unknown_ok:
                    return "unknown_rating"
            elif p.rating < f.min_rating:
                return "rating_below_min"
        return None

    def _resolve_start(self, req: TripRequest, places: List[Place]) -> Optional[dict]:
        s = req.start
        if s is None:
            return None
        if s.place_id is not None:
            place = self.dataset.get(s.place_id)
            if place is None:
                raise RequestError([make("start_place_unknown", place_id=s.place_id)])
            if any(p.place_id == s.place_id for p in places):
                raise RequestError([make("start_place_also_stop", place_id=s.place_id)])
            return {
                "type": "place",
                "place_id": place.place_id,
                "name": s.name or place.display_name(),
                "latitude": place.latitude,
                "longitude": place.longitude,
            }
        return {"type": "coordinates", "place_id": None, "name": s.name, "latitude": s.latitude, "longitude": s.longitude}

    def _build(self, req, places, selection, start, warnings) -> dict:
        n = len(places)
        days = req.days
        if req.max_stops_per_day is not None:
            if days is None:
                days = math.ceil(n / req.max_stops_per_day)
            elif n > days * req.max_stops_per_day:
                raise RequestError(
                    [make("capacity_exceeded", count=n, days=days, max_per_day=req.max_stops_per_day)]
                )
        days = days or 1
        if days > n:
            warnings.append(make("days_reduced", requested=days, places=n, used=n))
            days = n

        start_xy = (start["latitude"], start["longitude"]) if start else None
        exact_max = self.config.exact_ordering_max_stops
        metric = self._road_metric([p.coords for p in places], start_xy)
        metric_name = "road_km" if metric else "straight_line_km"
        global_order = order_stops([p.coords for p in places], start_xy, exact_max, metric)
        ordered = [places[i] for i in global_order]
        chunks, pos = [], 0
        for size in balanced_sizes(n, days):
            chunk = ordered[pos : pos + size]
            pos += size
            idx = order_stops([p.coords for p in chunk], start_xy, exact_max, metric)
            chunks.append([chunk[i] for i in idx])

        sched: Optional[ScheduleSpec] = req.schedule
        if sched and sched.start_weekday:
            if len(chunks) > 1:
                chunks = self._avoid_closed_days(chunks, sched.start_weekday, start_xy, exact_max, metric)
            if sched.timing_enabled:
                chunks = self._fit_opening_hours(chunks, sched, start_xy, metric)
        used_overrides = set()
        all_legs: List[Leg] = []
        days_out = []
        stops_without_time = 0
        for d_index, chunk in enumerate(chunks):
            weekday = None
            if sched and sched.start_weekday:
                weekday = WEEKDAYS[(WEEKDAYS.index(sched.start_weekday) + d_index) % 7]
            day_out, day_legs, unknown_time = self._build_day(
                d_index + 1, weekday, chunk, start, start_xy, sched, used_overrides, warnings
            )
            stops_without_time += unknown_time
            all_legs.extend(day_legs)
            days_out.append(day_out)

        if sched:
            stop_ids = {p.place_id for p in places}
            for pid in sorted(sched.visit_by_place):
                if pid not in stop_ids:
                    warnings.append(make("schedule_entry_unused", entry=pid))
            for key in sorted(set(sched.travel_overrides) - used_overrides):
                warnings.append(make("schedule_entry_unused", entry=key))
            if sched.timing_enabled and stops_without_time:
                warnings.append(make("schedule_partially_unknown", count=stops_without_time))

        straight = sum(1 for l in all_legs if not l.is_road_distance)
        if straight:
            warnings.append(make("straight_line_legs_present", count=straight, total=len(all_legs)))
        diag = self.cache_diagnostics
        if self.config.road_cache_path and diag.get("load_error"):
            warnings.append(make("road_cache_unavailable", reason=diag["load_error"]))
        elif diag.get("invalid_entries"):
            warnings.append(make("road_cache_invalid_entries", count=diag["invalid_entries"]))

        assumptions = [
            make("ordering_metric_road" if metric else "ordering_metric_straight_line"),
            make("no_travel_time_estimates"),
            make("dataset_hours_unverified"),
        ]
        if self.config.road_cache_path:
            assumptions.insert(1, make("cache_semantics"))

        return {
            "status": "ok",
            "schema_version": SCHEMA_VERSION,
            "selection": selection,
            "summary": {
                "num_places": n,
                "num_days": len(days_out),
                "ordering_metric": metric_name,
                "distance": _leg_totals(all_legs),
                "cost": _cost_summary(places),
            },
            "days": days_out,
            "warnings": warnings,
            "assumptions": assumptions,
            "sources": {"dataset": self.dataset.report.to_dict(), "road_cache": dict(self.cache_diagnostics)},
        }

    def add_road_legs(self, mapping: dict) -> int:
        return self.road_cache.add_mapping(mapping)

    @staticmethod
    def _closed(place, weekday):
        day = place.hours.days.get(weekday)
        return day is not None and day.status == "closed"

    def _avoid_closed_days(self, chunks, start_weekday, start_xy, exact_max, metric):
        first = WEEKDAYS.index(start_weekday)
        day_of = [WEEKDAYS[(first + i) % 7] for i in range(len(chunks))]
        chunks = [list(c) for c in chunks]
        changed = set()
        for d, chunk in enumerate(chunks):
            for i, place in enumerate(chunk):
                if not self._closed(place, day_of[d]):
                    continue
                for e, other_chunk in enumerate(chunks):
                    if e == d or self._closed(place, day_of[e]):
                        continue
                    rest = [p for p in chunk if p is not place] or chunk
                    cy = sum(p.latitude for p in rest) / len(rest)
                    cx = sum(p.longitude for p in rest) / len(rest)
                    valid = [k for k, other in enumerate(other_chunk)
                             if not self._closed(other, day_of[d]) and not self._closed(other, day_of[e])]
                    k = min(valid, key=lambda k: haversine_km((cy, cx), other_chunk[k].coords)) if valid else None
                    if k is not None:
                        chunk[i], other_chunk[k] = other_chunk[k], place
                        changed |= {d, e}
                        break
        for d in changed:
            idx = order_stops([p.coords for p in chunks[d]], start_xy, exact_max, metric)
            chunks[d] = [chunks[d][i] for i in idx]
        return chunks

    MAX_PERMUTATION_STOPS = 7

    def _day_cost(self, chunk, weekday, sched, start_xy, metric):
        clock, prev, bad, km = sched.start_minutes, start_xy, 0, 0.0
        for place in chunk:
            if prev is not None:
                leg = self.resolver.leg(prev, place.coords)
                km += metric(prev, place.coords) if metric else leg.distance_km
                clock = clock + leg.duration_minutes if (clock is not None and leg.duration_minutes is not None) else None
            day = place.hours.days.get(weekday)
            visit = sched.visit_by_place.get(place.place_id, sched.visit_default)
            if day is not None and day.status == "closed":
                bad += 1
            elif clock is not None and visit is not None and check_visit(place.hours, weekday, clock, clock + visit) == "closed":
                bad += 1
            clock = clock + visit if (clock is not None and visit is not None) else None
            prev = place.coords
        return bad, round(km, 3)

    def _best_order(self, chunk, weekday, sched, start_xy, metric):
        from itertools import permutations
        current = (self._day_cost(chunk, weekday, sched, start_xy, metric), chunk)
        if current[0][0] == 0 or len(chunk) > self.MAX_PERMUTATION_STOPS:
            return current
        best = current
        for perm in permutations(chunk):
            cost = self._day_cost(list(perm), weekday, sched, start_xy, metric)
            if cost < best[0]:
                best = (cost, list(perm))
        return best

    def _fit_opening_hours(self, chunks, sched, start_xy, metric):
        first = WEEKDAYS.index(sched.start_weekday)
        day_of = [WEEKDAYS[(first + i) % 7] for i in range(len(chunks))]
        best = [self._best_order(c, day_of[d], sched, start_xy, metric) for d, c in enumerate(chunks)]
        for d in range(len(best)):
            for e in range(len(best)):
                if d == e or best[d][0][0] == 0:
                    continue
                for i in range(len(best[d][1])):
                    for k in range(len(best[e][1])):
                        a, b = list(best[d][1]), list(best[e][1])
                        a[i], b[k] = b[k], a[i]
                        na = self._best_order(a, day_of[d], sched, start_xy, metric)
                        nb = self._best_order(b, day_of[e], sched, start_xy, metric)
                        if na[0][0] + nb[0][0] < best[d][0][0] + best[e][0][0]:
                            best[d], best[e] = na, nb
                            break
                    else:
                        continue
                    break
        return [order for _, order in best]

    def _road_metric(self, coords, start_xy):
        cache = self.resolver.road_cache
        if not len(cache):
            return None
        pts = list(coords) + ([start_xy] if start_xy is not None else [])
        table = {}
        for a in pts:
            for b in coords:
                if a == b:
                    continue
                entry = cache.get(a, b)
                if entry is None:
                    return None
                table[(a, b)] = entry.km
        return lambda a, b: 0.0 if a == b else table[(a, b)]

    def _build_day(self, day_index, weekday, chunk, start, start_xy, sched, used_overrides, warnings):
        timing = bool(sched and sched.timing_enabled)
        clock = sched.start_minutes if timing else None
        prev_xy, prev_id = start_xy, ("start" if start else None)
        legs: List[Leg] = []
        stops_out = []
        unknown_time = 0
        for k, place in enumerate(chunk):
            leg = None
            if prev_xy is not None:
                leg = self.resolver.leg(prev_xy, place.coords)
                key = f"{prev_id}>{place.place_id}"
                if sched and key in sched.travel_overrides:
                    leg = replace(leg, duration_minutes=sched.travel_overrides[key], duration_source="user_supplied")
                    used_overrides.add(key)
                legs.append(leg)
                if leg.distance_type == STRAIGHT_LINE and leg.distance_km > self.config.long_leg_warning_km:
                    warnings.append(
                        make("long_leg", place_id=place.place_id, place_name=place.name_ar or place.name_en, km=round(leg.distance_km, 2),
                             threshold_km=self.config.long_leg_warning_km)
                    )

            schedule = {"status": "not_requested"}
            arrival = departure = visit = None
            if timing:
                visit = sched.visit_by_place.get(place.place_id, sched.visit_default)
                reason = None
                if leg is None:
                    arrival = clock
                elif clock is None:
                    reason = "previous_time_unknown"
                elif leg.duration_minutes is None:
                    reason = "travel_time_unknown"
                else:
                    arrival = clock + leg.duration_minutes
                if arrival is not None and visit is not None:
                    departure = arrival + visit
                    clock = departure
                else:
                    if arrival is not None and visit is None:
                        reason = "visit_duration_unknown"
                    clock = None
                if arrival is not None and departure is not None:
                    schedule = {"status": "computed", "arrival": format_clock(arrival),
                                "departure": format_clock(departure), "visit_minutes": visit, "reason": None}
                else:
                    unknown_time += 1
                    schedule = {"status": "unknown", "arrival": format_clock(arrival) if arrival is not None else None,
                                "departure": None, "visit_minutes": visit, "reason": reason}

            hours = {"overall_status": place.hours.overall_status(), "weekday": weekday, "day": None,
                     "open_on_weekday": None, "visit_fits_opening_hours": None}
            if weekday:
                day_hours = place.hours.days[weekday]
                hours["day"] = day_hours.to_dict()
                if day_hours.status in ("open", "open_24h"):
                    hours["open_on_weekday"] = True
                elif day_hours.status == "closed":
                    hours["open_on_weekday"] = False
                    warnings.append(make("closed_on_day", place_id=place.place_id, place_name=place.name_ar or place.name_en, weekday=weekday))
                else:
                    warnings.append(make("hours_unknown", place_id=place.place_id, place_name=place.name_ar or place.name_en, weekday=weekday))
                if arrival is not None and visit is not None:
                    verdict = check_visit(place.hours, weekday, arrival, arrival + visit)
                    if verdict == "open":
                        hours["visit_fits_opening_hours"] = True
                    elif verdict == "closed":
                        hours["visit_fits_opening_hours"] = False
                        if day_hours.status != "closed":
                            warnings.append(make("visit_outside_hours", place_id=place.place_id, place_name=place.name_ar or place.name_en, weekday=weekday))

            leg_out = None
            if leg is not None:
                leg_out = {"from": prev_id, **leg.to_dict()}
            stops_out.append(
                {
                    "order": k + 1,
                    "place": place_to_dict(place),
                    "leg_from_previous": leg_out,
                    "hours": hours,
                    "cost": {
                        "price_level": place.price_level,
                        "entry_fee": place.entry_fee.to_dict(),
                        "estimated_spend": place.spend.to_dict(),
                        "price_notes": place.price_notes,
                    },
                    "schedule": schedule,
                    "unknown_fields": place.unknown_fields(),
                }
            )
            prev_xy, prev_id = place.coords, place.place_id

        day_out = {
            "day_index": day_index,
            "weekday": weekday,
            "weekday_ar": WEEKDAY_AR.get(weekday) if weekday else None,
            "start_point": dict(start) if start else None,
            "stops": stops_out,
            "totals": _leg_totals(legs),
        }
        return day_out, legs, unknown_time


def plan_trip(request, config: Union[PlannerConfig, dict]) -> dict:
    try:
        planner = TripPlanner(config)
    except DatasetError as exc:
        return error_response([make("dataset_error", detail=exc.message)])
    except ConfigError as exc:
        return error_response([make("config_error", detail=exc.message)])
    return planner.plan(request)
