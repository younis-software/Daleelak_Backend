import math
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .errors import ValidationError
from .explain import format_place
from .feedback import CLEAR, derive_learned, record_feedback, rounded
from .geo import haversine_km
from .i18n import LANGUAGES, tr
from .loader import LoadReport, load_places
from .models import FEE_FREE, FEE_PAID, FEE_UNKNOWN, FEE_USUALLY_NONE, Place
from .profile import (
    Constraints, UserProfile, conflicts_in_profile, effective_stated_interests,
)
from .ranker import Candidate, rerank, target_shares
from .scoring import (
    DatasetStats, ScoringConfig, combine, interest_component, proximity_component,
)
from .taxonomy import Taxonomy

AMMAN_TZ = timezone(timedelta(hours=3))
MAX_TOP_K = 500

_FIELD_LABELS = {
    "entry_fee": {"ar": "رسوم الدخول", "en": "entry fee"},
    "price_level": {"ar": "مستوى السعر", "en": "price level"},
    "hours": {"ar": "ساعات العمل", "en": "opening hours"},
}
_UNKNOWN_CODES = {
    "unknown_entry_fee": "entry_fee",
    "unknown_price_level": "price_level",
    "unknown_hours": "hours",
}


class RecommendationEngine:
    def __init__(
        self,
        dataset_path: Optional[str] = None,
        taxonomy_path: Optional[str] = None,
        config: Optional[ScoringConfig] = None,
    ):
        places, report = load_places(dataset_path)
        self._setup(places, report, Taxonomy.load(taxonomy_path), config)

    @classmethod
    def from_places(
        cls,
        places: Sequence[Place],
        taxonomy: Optional[Taxonomy] = None,
        config: Optional[ScoringConfig] = None,
    ) -> "RecommendationEngine":
        engine = cls.__new__(cls)
        engine._setup(list(places), LoadReport(path="<memory>", total_rows=len(places), loaded=len(places)),
                      taxonomy or Taxonomy.load(), config)
        return engine

    def _setup(self, places, report, taxonomy, config):
        self.config = (config or ScoringConfig()).validate()
        self.taxonomy = taxonomy
        self.places: List[Place] = list(places)
        self.report = report
        self._by_id: Dict[str, Place] = {p.place_id: p for p in self.places}
        self._matches = {p.place_id: taxonomy.match(p) for p in self.places}
        self.stats = DatasetStats(self.places, self.config)

    def create_profile(
        self,
        interests: Any = None,
        avoid_interests: Optional[Iterable[str]] = None,
        avoid_categories: Optional[Iterable[str]] = None,
        constraints: Optional[dict] = None,
        text: Optional[str] = None,
    ) -> dict:
        merged: Dict[str, float] = {}
        if text:
            for interest_id in self.taxonomy.parse_text(text):
                merged[interest_id] = 1.0
        if interests is not None:
            merged.update(self._strict_interest_weights(interests))
        raw = {
            "interests": merged,
            "avoid_interests": self._strict_interest_ids(avoid_interests or []),
            "avoid_categories": list(avoid_categories or []),
            "constraints": constraints,
        }
        profile, _warnings = UserProfile.from_dict(raw, self.taxonomy)
        return self._snapshot(profile)

    def update_preferences(
        self,
        profile: Optional[dict],
        add_interests: Any = None,
        remove_interests: Optional[Iterable[str]] = None,
        add_avoid_interests: Optional[Iterable[str]] = None,
        remove_avoid_interests: Optional[Iterable[str]] = None,
        add_avoid_categories: Optional[Iterable[str]] = None,
        remove_avoid_categories: Optional[Iterable[str]] = None,
        constraints: Optional[dict] = None,
    ) -> dict:
        prof, _ = UserProfile.from_dict(profile, self.taxonomy)
        if remove_interests:
            for interest_id in self._strict_interest_ids(remove_interests):
                prof.interests.pop(interest_id, None)
        if add_interests is not None:
            for interest_id, weight in self._strict_interest_weights(add_interests).items():
                if weight > 0:
                    prof.interests[interest_id] = weight
                    if interest_id in prof.avoid_interests:
                        prof.avoid_interests.remove(interest_id)
                else:
                    prof.interests.pop(interest_id, None)
        if remove_avoid_interests:
            for interest_id in self._strict_interest_ids(remove_avoid_interests):
                if interest_id in prof.avoid_interests:
                    prof.avoid_interests.remove(interest_id)
        if add_avoid_interests:
            for interest_id in self._strict_interest_ids(add_avoid_interests):
                if interest_id not in prof.avoid_interests:
                    prof.avoid_interests.append(interest_id)
                prof.interests.pop(interest_id, None)
        for name in remove_avoid_categories or []:
            category = self.taxonomy.resolve_category(name) or name
            if category in prof.avoid_categories:
                prof.avoid_categories.remove(category)
        for name in add_avoid_categories or []:
            category = self.taxonomy.resolve_category(name)
            if category is None:
                raise ValidationError(f"Unknown category: {name!r}")
            if category not in prof.avoid_categories:
                prof.avoid_categories.append(category)
        if constraints is not None:
            if not isinstance(constraints, dict):
                raise ValidationError("constraints must be an object")
            merged = prof.constraints.to_dict()
            merged.update(constraints)
            prof.constraints = Constraints.from_dict(merged)
        return self._snapshot(prof)

    def apply_feedback(self, profile: Optional[dict], place_id: str, action: str) -> dict:
        prof, _ = UserProfile.from_dict(profile, self.taxonomy)
        if action != CLEAR and place_id not in self._by_id:
            raise ValidationError(f"Unknown place_id: {place_id!r}")
        prof.events = record_feedback(prof.events, place_id, action)
        return self._snapshot(prof)

    def summarize_profile(self, profile: Optional[dict], language: str = "ar") -> dict:
        lang = self._check_language(language)
        prof, warnings = UserProfile.from_dict(profile, self.taxonomy)
        state = self._profile_state(prof)
        return self._summary(prof, state, warnings, lang)

    def recommend(
        self,
        profile: Optional[dict] = None,
        top_k: int = 10,
        location: Any = None,
        radius_km: Optional[float] = None,
        open_at: Any = None,
        language: str = "ar",
        include_liked: bool = False,
        diversity: Optional[float] = None,
    ) -> dict:
        lang = self._check_language(language)
        k = self._check_top_k(top_k)
        loc = self._check_location(location)
        radius = self._check_radius(radius_km, loc)
        when = self._resolve_open_at(open_at)
        cfg = self.config if diversity is None else self.config.with_overrides(diversity=self._check_diversity(diversity))

        prof, profile_warnings = UserProfile.from_dict(profile, self.taxonomy)
        state = self._profile_state(prof)
        for event in prof.events:
            if event["place_id"] not in self._by_id:
                profile_warnings.append({"code": "feedback_unknown_place", "value": event["place_id"]})

        excluded: Counter = Counter()
        pool: List[Tuple[Place, dict, Optional[float]]] = []
        outside_distances: List[float] = []
        in_radius_total = 0

        for place in self.places:
            matches = self._matches[place.place_id]
            distance = None
            if loc is not None and place.has_coordinates:
                distance = haversine_km(loc[0], loc[1], place.latitude, place.longitude)
            in_radius = True
            if radius is not None:
                in_radius = distance is not None and distance <= radius
                if in_radius:
                    in_radius_total += 1
            failure = self._first_failure(place, matches, prof, state, when, include_liked, cfg)
            if failure:
                excluded[failure] += 1
                continue
            if not in_radius:
                if distance is None:
                    excluded["missing_coordinates"] += 1
                else:
                    excluded["outside_radius"] += 1
                    outside_distances.append(distance)
                continue
            pool.append((place, matches, distance))

        candidates = self._score_pool(pool, state, cfg, loc, radius, when)
        focus = state["focus"]
        if focus:
            targets = target_shares(focus)
        else:
            groups = {c.group for c in candidates}
            targets = {g: 1.0 / len(groups) for g in groups} if groups else {}
        selected = rerank(candidates, k, targets, cfg.diversity)

        recommendations = [
            format_place(rank, c.place, c.score, c.details, self.taxonomy, lang, radius)
            for rank, c in enumerate(selected, start=1)
        ]

        messages: List[dict] = []
        cold_start = not focus
        if cold_start:
            messages.append(self._msg("cold_start", lang))
        for code, field_name in _UNKNOWN_CODES.items():
            if excluded.get(code):
                messages.append(self._msg(
                    "unknown_excluded", lang, count=excluded[code],
                    field=_FIELD_LABELS[field_name][lang], field_key=field_name,
                ))
        status = "ok" if recommendations else "no_results"
        if not recommendations:
            if radius is not None and in_radius_total == 0:
                messages.append(self._msg("no_places_in_radius", lang, radius=f"{radius:g}"))
            elif radius is not None:
                messages.append(self._msg("no_match_in_radius", lang, radius=f"{radius:g}"))
                if outside_distances:
                    messages.append(self._msg("nearest_outside_radius", lang, distance=f"{min(outside_distances):.1f}"))
            else:
                messages.append(self._msg("no_match", lang))
        elif len(recommendations) < k:
            messages.append(self._msg("fewer_than_requested", lang, found=len(recommendations), requested=k))

        conflicts = [self._conflict_msg(c, lang) for c in state["conflicts"]]
        if candidates:
            for interest_id in state["stated"]:
                if not any(
                    m.get(interest_id) and m[interest_id].score >= cfg.min_interest_match
                    for _p, m, _d in pool
                ):
                    conflicts.append(self._conflict_msg({"code": "interest_unsatisfied", "interest": interest_id}, lang))

        return {
            "status": status,
            "mode": "cold_start" if cold_start else "personalized",
            "language": lang,
            "requested": k,
            "count": len(recommendations),
            "recommendations": recommendations,
            "messages": messages,
            "conflicts": conflicts,
            "warnings": [self._warning_msg(w, lang) for w in profile_warnings],
            "filters": {
                "location": None if loc is None else {"lat": loc[0], "lon": loc[1]},
                "radius_km": radius,
                "open_at": None if when is None else when.isoformat(timespec="minutes"),
                "constraints": prof.constraints.to_dict(),
                "avoid_interests": list(prof.avoid_interests),
                "avoid_categories": list(prof.avoid_categories),
                "include_liked": include_liked,
            },
            "excluded": dict(excluded),
            "candidates_considered": len(pool),
            "profile_summary": self._summary(prof, state, [], lang),
        }

    def get_place(self, place_id: str, language: str = "ar") -> dict:
        lang = self._check_language(language)
        place = self._by_id.get(place_id)
        if place is None:
            raise ValidationError(f"Unknown place_id: {place_id!r}")
        return format_place(0, place, 0.0, {"matched": [], "breakdown": {}}, self.taxonomy, lang, None)

    def list_interests(self, language: str = "ar") -> List[dict]:
        lang = self._check_language(language)
        return [
            {
                "id": i.interest_id,
                "label": self.taxonomy.label(i.interest_id, lang),
                "categories": [self.taxonomy.category_label(c, lang) for c in i.categories],
                "tags": [self.taxonomy.tag_label(t, lang) for t in i.tags],
            }
            for i in self.taxonomy.interests.values()
        ]

    def dataset_info(self) -> dict:
        categories = Counter(c for p in self.places for c in p.categories)
        info = self.report.to_dict()
        info["categories"] = dict(sorted(categories.items()))
        return info

    def _snapshot(self, prof: UserProfile) -> dict:
        learned_i, learned_c = derive_learned(prof.events, self._by_id, self.taxonomy, self.config)
        return prof.to_dict(learned={"interests": rounded(learned_i), "categories": rounded(learned_c)})

    def _profile_state(self, prof: UserProfile) -> dict:
        cfg = self.config
        learned_i, learned_c = derive_learned(prof.events, self._by_id, self.taxonomy, cfg)
        stated = effective_stated_interests(prof)
        conflicts = conflicts_in_profile(prof, self.taxonomy)
        avoided = set(prof.avoid_interests)
        effective: Dict[str, float] = {}
        roles: Dict[str, str] = {}
        for interest_id in self.taxonomy.interest_ids:
            if interest_id in avoided:
                continue
            learned = learned_i.get(interest_id, 0.0)
            weight = stated.get(interest_id, 0.0)
            if weight > 0:
                effective[interest_id] = max(cfg.stated_floor, weight + cfg.feedback_gain * learned)
                roles[interest_id] = "stated"
                if learned <= -0.5:
                    conflicts.append({"code": "feedback_vs_interest", "interest": interest_id})
            elif learned >= cfg.promote_threshold:
                effective[interest_id], roles[interest_id] = learned, "promoted"
            elif learned > 0:
                effective[interest_id], roles[interest_id] = cfg.feedback_gain * learned, "boost"
            elif learned < 0:
                effective[interest_id], roles[interest_id] = cfg.feedback_gain * learned, "negative"
        focus = {i: e for i, e in effective.items() if roles[i] in ("stated", "promoted")}
        return {
            "stated": stated,
            "learned_interests": learned_i,
            "learned_categories": learned_c,
            "effective": effective,
            "roles": roles,
            "focus": focus,
            "conflicts": conflicts,
            "avoid_interests": avoided,
            "avoid_categories": set(prof.avoid_categories),
            "liked": {e["place_id"] for e in prof.events if e["action"] == "like"},
            "disliked": {e["place_id"] for e in prof.events if e["action"] == "dislike"},
        }

    def _first_failure(self, place, matches, prof, state, when, include_liked, cfg) -> Optional[str]:
        if place.place_id in state["disliked"]:
            return "disliked"
        if place.place_id in state["liked"] and not include_liked:
            return "already_liked"
        if state["avoid_categories"] and any(c in state["avoid_categories"] for c in place.categories):
            return "avoided_category"
        if any(
            i in matches and matches[i].score >= cfg.min_interest_match
            for i in state["avoid_interests"]
        ):
            return "avoided_interest"

        c = prof.constraints
        if c.max_price_level is not None:
            if place.price_level is None:
                if not c.include_unknown:
                    return "unknown_price_level"
            elif place.price_level > c.max_price_level:
                return "price_level"
        if c.free_entry_only or c.max_entry_fee_jd is not None:
            fee = place.entry_fee
            if fee.status == FEE_UNKNOWN:
                if not c.include_unknown:
                    return "unknown_entry_fee"
            elif c.free_entry_only:
                allowed = {FEE_FREE} if c.strict_free_entry else {FEE_FREE, FEE_USUALLY_NONE}
                if fee.status not in allowed:
                    return "entry_fee"
            elif fee.status == FEE_PAID and fee.amount_jd > c.max_entry_fee_jd:
                return "entry_fee"
        if when is not None:
            status = place.hours.is_open_at(when)
            if status is False:
                return "closed"
            if status is None and not c.include_unknown:
                return "unknown_hours"

        focus = state["focus"]
        if focus and not any(
            i in matches and matches[i].score >= cfg.min_interest_match for i in focus
        ):
            return "no_interest_match"
        return None

    def _score_pool(self, pool, state, cfg, loc, radius, when) -> List[Candidate]:
        effective, roles, focus = state["effective"], state["roles"], state["focus"]
        positive = {i: e for i, e in effective.items() if e > 0}
        negative = {i: -e for i, e in effective.items() if e < 0}
        denominator = max(1.0, max(positive.values())) if positive else 1.0
        learned_c = state["learned_categories"]
        candidates: List[Candidate] = []
        for place, matches, distance in pool:
            contributions = {i: positive[i] * m.score for i, m in matches.items() if i in positive}
            interest = interest_component(contributions, denominator, cfg.multi_match_bonus) if positive else None
            proximity = None
            if loc is not None:
                proximity = 0.0 if distance is None else proximity_component(distance, radius)
            quality, popularity = self.stats.quality(place), self.stats.popularity(place)
            blend = combine(cfg, interest, quality, popularity, proximity)

            affinity = 0.0
            values = [learned_c[c] for c in place.categories if c in learned_c]
            if values:
                affinity = cfg.category_affinity_weight * max(values, key=abs)
            penalty = 0.0
            if negative:
                penalty = cfg.negative_penalty_weight * max(
                    (negative[i] * m.score for i, m in matches.items() if i in negative), default=0.0
                )
            score = min(1.0, max(0.0, blend["blend"] + affinity)) * (1.0 - penalty)

            matched = [
                {
                    "interest": i, "match": m.score, "via_type": m.via_type, "via_value": m.via_value,
                    "role": roles[i], "contribution": positive[i] * m.score,
                }
                for i, m in matches.items()
                if i in positive and m.score >= cfg.min_interest_match
            ]
            matched.sort(key=lambda item: (-item["contribution"], item["interest"]))

            if focus:
                focus_hits = {i: focus[i] * matches[i].score for i in focus if i in matches and matches[i].score >= cfg.min_interest_match}
                group = max(sorted(focus_hits), key=lambda i: focus_hits[i])
            else:
                group = place.categories[0] if place.categories else "uncategorized"

            details: Dict[str, Any] = {
                "matched": matched,
                "cold_start": not focus,
                "distance_km": distance,
                "breakdown": {
                    "interest": None if interest is None else round(interest, 4),
                    "quality": round(quality, 4),
                    "popularity": round(popularity, 4),
                    "proximity": None if proximity is None else round(proximity, 4),
                    "feedback_adjustment": round(affinity, 4),
                    "penalty": round(penalty, 4),
                    "weights": {k: round(v, 4) for k, v in blend["weights"].items()},
                },
                "feedback_boost": affinity >= 0.02,
                "feedback_penalty": affinity <= -0.02 or penalty >= 0.02,
            }
            if when is not None:
                details["open_status"] = True if place.hours.is_open_at(when) is True else None
                details["hours_raw"] = place.hours.raw_for(when)
            candidates.append(Candidate(place=place, score=score, group=group, details=details))
        return candidates

    def _summary(self, prof: UserProfile, state: dict, warnings: List[dict], lang: str) -> dict:
        interests = {}
        for interest_id, effective in state["effective"].items():
            interests[interest_id] = {
                "label": self.taxonomy.label(interest_id, lang),
                "role": state["roles"][interest_id],
                "stated": round(state["stated"].get(interest_id, 0.0), 4),
                "learned": round(state["learned_interests"].get(interest_id, 0.0), 4),
                "effective": round(effective, 4),
            }
        return {
            "interests": interests,
            "avoid_interests": list(prof.avoid_interests),
            "avoid_categories": list(prof.avoid_categories),
            "learned_categories": rounded(state["learned_categories"]),
            "liked_count": len(state["liked"]),
            "disliked_count": len(state["disliked"]),
            "conflicts": [self._conflict_msg(c, lang) for c in state["conflicts"]],
            "warnings": [self._warning_msg(w, lang) for w in warnings],
        }

    def _msg(self, code: str, lang: str, **data) -> dict:
        return {"code": code, "text": tr(code, lang, **data), "data": data}

    def _conflict_msg(self, conflict: dict, lang: str) -> dict:
        code = conflict["code"]
        data = {k: v for k, v in conflict.items() if k != "code"}
        fmt = dict(data)
        if "interest" in fmt:
            fmt["interest"] = self.taxonomy.label(fmt["interest"], lang)
        return {"code": code, "text": tr(code, lang, **fmt), "data": data}

    def _warning_msg(self, warning: dict, lang: str) -> dict:
        data = {k: v for k, v in warning.items() if k != "code"}
        return {"code": warning["code"], "text": tr(warning["code"], lang, **data), "data": data}

    @staticmethod
    def _check_language(language: str) -> str:
        if language not in LANGUAGES:
            raise ValidationError(f"language must be one of {list(LANGUAGES)}, got {language!r}")
        return language

    @staticmethod
    def _check_top_k(top_k) -> int:
        if isinstance(top_k, bool) or not isinstance(top_k, int) or not (1 <= top_k <= MAX_TOP_K):
            raise ValidationError(f"top_k must be an integer between 1 and {MAX_TOP_K}")
        return top_k

    @staticmethod
    def _check_diversity(value) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not (0 <= value <= 1):
            raise ValidationError("diversity must be a number between 0 and 1")
        return float(value)

    @staticmethod
    def _check_location(location) -> Optional[Tuple[float, float]]:
        if location is None:
            return None
        if isinstance(location, dict):
            lat = location.get("lat", location.get("latitude"))
            lon = location.get("lon", location.get("lng", location.get("longitude")))
        elif isinstance(location, (list, tuple)) and len(location) == 2:
            lat, lon = location
        else:
            raise ValidationError("location must be {'lat':..,'lon':..} or a (lat, lon) pair")
        for value in (lat, lon):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValidationError("location coordinates must be finite numbers")
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValidationError("location coordinates are out of range")
        return float(lat), float(lon)

    @staticmethod
    def _check_radius(radius_km, loc) -> Optional[float]:
        if radius_km is None:
            return None
        if isinstance(radius_km, bool) or not isinstance(radius_km, (int, float)) or not math.isfinite(radius_km) or radius_km <= 0:
            raise ValidationError("radius_km must be a number greater than 0")
        if loc is None:
            raise ValidationError("radius_km requires a location")
        return float(radius_km)

    @staticmethod
    def _resolve_open_at(open_at) -> Optional[datetime]:
        if open_at is None:
            return None
        if isinstance(open_at, datetime):
            when = open_at
        elif isinstance(open_at, str):
            text = open_at.strip()
            if text.lower() == "now":
                when = datetime.now(AMMAN_TZ)
            else:
                try:
                    when = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)
                except ValueError as exc:
                    raise ValidationError(f"open_at must be 'now' or an ISO datetime, got {open_at!r}") from exc
        else:
            raise ValidationError("open_at must be 'now', an ISO datetime string, or a datetime")
        if when.tzinfo is not None:
            when = when.astimezone(AMMAN_TZ).replace(tzinfo=None)
        return when

    def _strict_interest_ids(self, names: Iterable[str]) -> List[str]:
        if isinstance(names, str):
            names = [names]
        out: List[str] = []
        for name in names:
            interest_id = self.taxonomy.resolve_interest(name)
            if interest_id is None:
                raise ValidationError(f"Unknown interest: {name!r}. Known: {self.taxonomy.interest_ids}")
            if interest_id not in out:
                out.append(interest_id)
        return out

    def _strict_interest_weights(self, interests) -> Dict[str, float]:
        if isinstance(interests, str):
            interests = [interests]
        if isinstance(interests, dict):
            items = list(interests.items())
        elif isinstance(interests, (list, tuple, set)):
            items = [(name, 1.0) for name in interests]
        else:
            raise ValidationError("interests must be a list of names or a {name: weight} dict")
        out: Dict[str, float] = {}
        for name, weight in items:
            interest_id = self.taxonomy.resolve_interest(name)
            if interest_id is None:
                raise ValidationError(f"Unknown interest: {name!r}. Known: {self.taxonomy.interest_ids}")
            if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not math.isfinite(weight):
                raise ValidationError(f"weight for {name!r} must be a finite number")
            out[interest_id] = min(1.0, max(0.0, float(weight)))
        return out
