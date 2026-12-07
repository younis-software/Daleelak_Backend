import copy
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .errors import ValidationError
from .taxonomy import Taxonomy

PROFILE_VERSION = 1
MAX_EVENTS = 200
ACTIONS = ("like", "dislike")


@dataclass
class Constraints:
    max_price_level: Optional[int] = None
    free_entry_only: bool = False
    strict_free_entry: bool = False
    max_entry_fee_jd: Optional[float] = None
    include_unknown: bool = False

    def to_dict(self) -> dict:
        return {
            "max_price_level": self.max_price_level,
            "free_entry_only": self.free_entry_only,
            "strict_free_entry": self.strict_free_entry,
            "max_entry_fee_jd": self.max_entry_fee_jd,
            "include_unknown": self.include_unknown,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "Constraints":
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValidationError("'constraints' must be an object")
        known = {"max_price_level", "free_entry_only", "strict_free_entry", "max_entry_fee_jd", "include_unknown"}
        unknown = set(data) - known
        if unknown:
            raise ValidationError(f"Unknown constraint(s): {sorted(unknown)}")
        out = cls()
        level = data.get("max_price_level")
        if level is not None:
            if isinstance(level, bool) or not isinstance(level, int) or level < 1:
                raise ValidationError("max_price_level must be a positive integer or null")
            out.max_price_level = level
        fee = data.get("max_entry_fee_jd")
        if fee is not None:
            if isinstance(fee, bool) or not isinstance(fee, (int, float)) or not math.isfinite(fee) or fee < 0:
                raise ValidationError("max_entry_fee_jd must be a number >= 0 or null")
            out.max_entry_fee_jd = float(fee)
        for key in ("free_entry_only", "strict_free_entry", "include_unknown"):
            value = data.get(key, False)
            if not isinstance(value, bool):
                raise ValidationError(f"{key} must be true or false")
            setattr(out, key, value)
        if out.strict_free_entry:
            out.free_entry_only = True
        return out


@dataclass
class UserProfile:
    interests: Dict[str, float] = field(default_factory=dict)
    avoid_interests: List[str] = field(default_factory=list)
    avoid_categories: List[str] = field(default_factory=list)
    constraints: Constraints = field(default_factory=Constraints)
    events: List[Dict[str, str]] = field(default_factory=list)

    def to_dict(self, learned: Optional[dict] = None) -> dict:
        data = {
            "version": PROFILE_VERSION,
            "interests": {k: round(v, 4) for k, v in self.interests.items()},
            "avoid_interests": list(self.avoid_interests),
            "avoid_categories": list(self.avoid_categories),
            "constraints": self.constraints.to_dict(),
            "feedback": {"events": [dict(e) for e in self.events]},
        }
        if learned is not None:
            data["learned"] = learned
        return data

    @classmethod
    def from_dict(cls, data: Any, taxonomy: Taxonomy) -> Tuple["UserProfile", List[dict]]:
        if data is None:
            data = {}
        if not isinstance(data, dict):
            raise ValidationError("profile must be an object (dict)")
        data = copy.deepcopy(data)
        version = data.get("version", PROFILE_VERSION)
        if not isinstance(version, int) or isinstance(version, bool) or version < 1 or version > PROFILE_VERSION:
            raise ValidationError(f"Unsupported profile version: {version!r}")
        warnings: List[dict] = []
        profile = cls()

        profile.interests = cls._parse_interests(data.get("interests"), taxonomy, warnings)
        profile.avoid_interests = cls._parse_avoid_interests(data.get("avoid_interests"), taxonomy, warnings)
        profile.avoid_categories = cls._parse_avoid_categories(data.get("avoid_categories"), taxonomy, warnings)
        profile.constraints = Constraints.from_dict(data.get("constraints"))
        profile.events = cls._parse_events(data.get("feedback"))
        return profile, warnings

    @staticmethod
    def _parse_interests(raw, taxonomy: Taxonomy, warnings: List[dict]) -> Dict[str, float]:
        if raw is None:
            return {}
        if isinstance(raw, (list, tuple)):
            items = [(name, 1.0) for name in raw]
        elif isinstance(raw, dict):
            items = list(raw.items())
        else:
            raise ValidationError("'interests' must be a list of names or a {name: weight} object")
        out: Dict[str, float] = {}
        for name, weight in items:
            if not isinstance(name, str):
                raise ValidationError("interest names must be strings")
            if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not math.isfinite(weight):
                raise ValidationError(f"weight for interest '{name}' must be a finite number")
            interest_id = taxonomy.resolve_interest(name)
            if interest_id is None:
                warnings.append({"code": "unknown_interest", "value": name})
                continue
            clipped = min(1.0, max(0.0, float(weight)))
            if clipped != weight:
                warnings.append({"code": "weight_clipped", "value": name})
            if clipped > 0:
                out[interest_id] = max(clipped, out.get(interest_id, 0.0))
        return out

    @staticmethod
    def _parse_avoid_interests(raw, taxonomy: Taxonomy, warnings: List[dict]) -> List[str]:
        if raw is None:
            return []
        if not isinstance(raw, (list, tuple)):
            raise ValidationError("'avoid_interests' must be a list")
        out: List[str] = []
        for name in raw:
            if not isinstance(name, str):
                raise ValidationError("avoid_interests entries must be strings")
            interest_id = taxonomy.resolve_interest(name)
            if interest_id is None:
                warnings.append({"code": "unknown_interest", "value": name})
            elif interest_id not in out:
                out.append(interest_id)
        return out

    @staticmethod
    def _parse_avoid_categories(raw, taxonomy: Taxonomy, warnings: List[dict]) -> List[str]:
        if raw is None:
            return []
        if not isinstance(raw, (list, tuple)):
            raise ValidationError("'avoid_categories' must be a list")
        out: List[str] = []
        for name in raw:
            if not isinstance(name, str):
                raise ValidationError("avoid_categories entries must be strings")
            category = taxonomy.resolve_category(name) or (name.strip() if name.strip() else None)
            if category is None:
                warnings.append({"code": "unknown_category", "value": name})
            elif category not in out:
                out.append(category)
        return out

    @staticmethod
    def _parse_events(raw) -> List[Dict[str, str]]:
        if raw is None:
            return []
        if not isinstance(raw, dict):
            raise ValidationError("'feedback' must be an object with an 'events' list")
        events = raw.get("events", [])
        if not isinstance(events, list):
            raise ValidationError("'feedback.events' must be a list")
        latest: Dict[str, Dict[str, str]] = {}
        order: List[str] = []
        for event in events:
            if (
                not isinstance(event, dict)
                or not isinstance(event.get("place_id"), str)
                or not event["place_id"]
                or event.get("action") not in ACTIONS
            ):
                raise ValidationError(f"Invalid feedback event: {event!r}")
            place_id = event["place_id"]
            if place_id in latest:
                order.remove(place_id)
            order.append(place_id)
            latest[place_id] = {"place_id": place_id, "action": event["action"]}
        return [latest[pid] for pid in order][-MAX_EVENTS:]


def conflicts_in_profile(profile: UserProfile, taxonomy: Taxonomy) -> List[dict]:
    conflicts: List[dict] = []
    for interest_id in list(profile.interests):
        if interest_id in profile.avoid_interests:
            conflicts.append({"code": "avoid_wins", "interest": interest_id})
    c = profile.constraints
    if c.free_entry_only and c.max_entry_fee_jd is not None:
        conflicts.append({"code": "free_overrides_max_fee"})
    return conflicts


def effective_stated_interests(profile: UserProfile) -> Dict[str, float]:
    return {k: v for k, v in profile.interests.items() if k not in profile.avoid_interests}
