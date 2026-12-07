import math
import statistics
from dataclasses import dataclass, replace
from typing import Dict, Optional, Sequence

from .errors import ValidationError
from .models import Place


@dataclass(frozen=True)
class ScoringConfig:
    weight_interest: float = 0.55
    weight_quality: float = 0.25
    weight_popularity: float = 0.10
    weight_proximity: float = 0.10
    min_interest_match: float = 0.5
    bayes_prior_reviews: float = 100.0
    multi_match_bonus: float = 0.15
    feedback_strength: float = 0.6
    feedback_decay: float = 0.9
    feedback_gain: float = 0.5
    promote_threshold: float = 0.7
    stated_floor: float = 0.1
    category_affinity_weight: float = 0.10
    negative_penalty_weight: float = 0.5
    diversity: float = 0.35

    def validate(self) -> "ScoringConfig":
        for name in ("weight_interest", "weight_quality", "weight_popularity", "weight_proximity"):
            if getattr(self, name) < 0:
                raise ValidationError(f"{name} must be >= 0")
        if not (0 < self.min_interest_match <= 1):
            raise ValidationError("min_interest_match must be in (0, 1]")
        if not (0 <= self.diversity <= 1):
            raise ValidationError("diversity must be in [0, 1]")
        if self.bayes_prior_reviews <= 0:
            raise ValidationError("bayes_prior_reviews must be > 0")
        return self

    def with_overrides(self, **changes) -> "ScoringConfig":
        return replace(self, **changes).validate()


class DatasetStats:

    def __init__(self, places: Sequence[Place], config: ScoringConfig):
        self.config = config
        rated = [p.rating for p in places if p.rating is not None]
        self.mean_rating = statistics.fmean(rated) if rated else 0.0
        self._bayes: Dict[str, float] = {p.place_id: self._bayes_rating(p) for p in places}
        values = list(self._bayes.values())
        self._bayes_lo = min(values) if values else 0.0
        self._bayes_hi = max(values) if values else 0.0
        counts = [p.review_count for p in places if p.review_count is not None]
        self._log_max = math.log1p(max(counts)) if counts else 0.0
        pops = [math.log1p(c) / self._log_max for c in counts] if self._log_max > 0 else []
        self._median_pop = statistics.median(pops) if pops else 0.0

    def _bayes_rating(self, place: Place) -> float:
        m = self.config.bayes_prior_reviews
        if place.rating is None:
            return self.mean_rating
        votes = place.review_count if place.review_count is not None else m
        return (votes * place.rating + m * self.mean_rating) / (votes + m)

    def quality(self, place: Place) -> float:
        span = self._bayes_hi - self._bayes_lo
        if span <= 0:
            return 0.5
        return min(1.0, max(0.0, (self._bayes[place.place_id] - self._bayes_lo) / span))

    def popularity(self, place: Place) -> float:
        if self._log_max <= 0:
            return 0.0
        if place.review_count is None:
            return self._median_pop
        return math.log1p(place.review_count) / self._log_max


def interest_component(contributions: Dict[str, float], denominator: float, bonus: float) -> float:
    if not contributions:
        return 0.0
    ordered = sorted(contributions.values(), reverse=True)
    top, rest = ordered[0], sum(ordered[1:])
    return min(1.0, (top + bonus * min(rest, denominator)) / denominator)


def proximity_component(distance_km: float, radius_km: Optional[float]) -> float:
    if radius_km:
        return max(0.0, 1.0 - distance_km / radius_km)
    return 1.0 / (1.0 + distance_km / 5.0)


def combine(
    config: ScoringConfig,
    interest: Optional[float],
    quality: float,
    popularity: float,
    proximity: Optional[float],
) -> Dict[str, float]:
    weights = {
        "quality": config.weight_quality,
        "popularity": config.weight_popularity,
    }
    values = {"quality": quality, "popularity": popularity}
    if interest is not None:
        weights["interest"] = config.weight_interest
        values["interest"] = interest
    if proximity is not None:
        weights["proximity"] = config.weight_proximity
        values["proximity"] = proximity
    total = sum(weights.values()) or 1.0
    norm = {k: w / total for k, w in weights.items()}
    blend = sum(norm[k] * values[k] for k in norm)
    return {"blend": blend, "weights": norm}
