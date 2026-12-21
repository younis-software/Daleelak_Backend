import math
from typing import Dict, Iterable, List, Mapping, Tuple

from .errors import ValidationError
from .models import Place
from .profile import ACTIONS, MAX_EVENTS
from .scoring import ScoringConfig
from .taxonomy import Taxonomy

CLEAR = "clear"


def derive_learned(
    events: Iterable[Mapping[str, str]],
    places_by_id: Mapping[str, Place],
    taxonomy: Taxonomy,
    config: ScoringConfig,
) -> Tuple[Dict[str, float], Dict[str, float]]:
    events = list(events)
    count = len(events)
    interest_acc: Dict[str, float] = {}
    category_acc: Dict[str, float] = {}
    for index, event in enumerate(events):
        place = places_by_id.get(event["place_id"])
        if place is None:
            continue
        sign = 1.0 if event["action"] == "like" else -1.0
        weight = config.feedback_decay ** (count - 1 - index)
        for interest_id, match in taxonomy.match(place).items():
            interest_acc[interest_id] = interest_acc.get(interest_id, 0.0) + sign * weight * match.score
        for category in place.categories:
            category_acc[category] = category_acc.get(category, 0.0) + sign * weight
    interests = {k: math.tanh(config.feedback_strength * v) for k, v in interest_acc.items()}
    categories = {k: math.tanh(config.feedback_strength * v) for k, v in category_acc.items()}
    return interests, categories


def record_feedback(events: List[Dict[str, str]], place_id: str, action: str) -> List[Dict[str, str]]:
    if action not in ACTIONS and action != CLEAR:
        raise ValidationError(f"action must be one of {list(ACTIONS) + [CLEAR]}, got {action!r}")
    if not isinstance(place_id, str) or not place_id:
        raise ValidationError("place_id must be a non-empty string")
    updated = [dict(e) for e in events if e["place_id"] != place_id]
    if action != CLEAR:
        updated.append({"place_id": place_id, "action": action})
    return updated[-MAX_EVENTS:]


def rounded(mapping: Mapping[str, float]) -> Dict[str, float]:
    return {k: round(v, 4) for k, v in sorted(mapping.items()) if abs(v) >= 1e-4}
