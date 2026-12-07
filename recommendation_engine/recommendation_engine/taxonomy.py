import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .errors import ConfigError
from .models import Place
from .textutil import normalize_arabic

DEFAULT_TAXONOMY_PATH = Path(__file__).resolve().parent.parent / "config" / "interests.json"

_AR_PREFIXES = ("وبال", "وال", "بال", "فال", "كال", "لل", "ال", "و", "ب", "ل", "ف", "ك")
_WORD = re.compile(r"[\w'-]+", re.UNICODE)


@dataclass(frozen=True)
class InterestMatch:

    score: float
    via_type: str
    via_value: str


@dataclass(frozen=True)
class Interest:
    interest_id: str
    label_ar: str
    label_en: str
    categories: Dict[str, float]
    tags: Dict[str, float]
    keywords_ar: Tuple[str, ...]
    keywords_en: Tuple[str, ...]


def _validate_weights(owner: str, kind: str, mapping) -> Dict[str, float]:
    if not isinstance(mapping, dict):
        raise ConfigError(f"interest '{owner}': '{kind}' must be an object")
    out = {}
    for key, weight in mapping.items():
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not (0 < weight <= 1):
            raise ConfigError(f"interest '{owner}': weight for '{key}' must be in (0, 1], got {weight!r}")
        out[str(key)] = float(weight)
    return out


class Taxonomy:
    def __init__(self, data: dict):
        if not isinstance(data, dict) or not isinstance(data.get("interests"), dict) or not data["interests"]:
            raise ConfigError("taxonomy must contain a non-empty 'interests' object")
        self.version = data.get("version", 1)
        self._category_labels = self._labels(data.get("category_labels", {}), "category_labels")
        self._tag_labels = self._labels(data.get("tag_labels", {}), "tag_labels")
        self.interests: Dict[str, Interest] = {}
        for interest_id, spec in data["interests"].items():
            if not isinstance(spec, dict):
                raise ConfigError(f"interest '{interest_id}' must be an object")
            label = spec.get("label") or {}
            if not label.get("ar") or not label.get("en"):
                raise ConfigError(f"interest '{interest_id}' needs label.ar and label.en")
            categories = _validate_weights(interest_id, "categories", spec.get("categories", {}))
            tags = _validate_weights(interest_id, "tags", spec.get("tags", {}))
            if not categories and not tags:
                raise ConfigError(f"interest '{interest_id}' maps to no categories or tags")
            keywords = spec.get("keywords") or {}
            self.interests[interest_id] = Interest(
                interest_id=interest_id,
                label_ar=label["ar"],
                label_en=label["en"],
                categories=categories,
                tags=tags,
                keywords_ar=tuple(normalize_arabic(k) for k in keywords.get("ar", [])),
                keywords_en=tuple(k.lower() for k in keywords.get("en", [])),
            )
        self._aliases = self._build_aliases()
        self._category_aliases = self._build_category_aliases()

    @classmethod
    def load(cls, path: Optional[str] = None) -> "Taxonomy":
        target = Path(path) if path else DEFAULT_TAXONOMY_PATH
        try:
            with open(target, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except FileNotFoundError as exc:
            raise ConfigError(f"Taxonomy file not found: {target}") from exc
        except (OSError, json.JSONDecodeError) as exc:
            raise ConfigError(f"Could not read taxonomy {target}: {exc}") from exc
        return cls(data)

    @staticmethod
    def _labels(raw, name: str) -> Dict[str, Dict[str, str]]:
        if not isinstance(raw, dict):
            raise ConfigError(f"'{name}' must be an object")
        return {k: dict(v) for k, v in raw.items() if isinstance(v, dict)}

    def _build_aliases(self) -> Dict[str, str]:
        aliases = {}
        for interest in self.interests.values():
            for alias in (interest.interest_id, interest.label_ar, interest.label_en):
                aliases[self._alias_key(alias)] = interest.interest_id
        return aliases

    def _build_category_aliases(self) -> Dict[str, str]:
        aliases = {}
        for category, labels in self._category_labels.items():
            for alias in (category, labels.get("ar", ""), labels.get("en", "")):
                if alias:
                    aliases[self._alias_key(alias)] = category
        return aliases

    @staticmethod
    def _alias_key(text: str) -> str:
        key = normalize_arabic(text.strip())
        key = re.sub(r"^ال", "", key)
        return re.sub(r"[\s_-]+", " ", key)

    @property
    def interest_ids(self) -> List[str]:
        return list(self.interests)

    def resolve_interest(self, name) -> Optional[str]:
        if not isinstance(name, str):
            return None
        return self._aliases.get(self._alias_key(name))

    def resolve_category(self, name) -> Optional[str]:
        if not isinstance(name, str):
            return None
        return self._category_aliases.get(self._alias_key(name))

    def label(self, interest_id: str, language: str = "ar") -> str:
        interest = self.interests[interest_id]
        return interest.label_ar if language == "ar" else interest.label_en

    def category_label(self, category: str, language: str = "ar") -> str:
        return self._category_labels.get(category, {}).get(language) or category

    def tag_label(self, tag: str, language: str = "ar") -> str:
        return self._tag_labels.get(tag, {}).get(language) or tag

    def match(self, place: Place) -> Dict[str, InterestMatch]:
        result: Dict[str, InterestMatch] = {}
        for interest_id, interest in self.interests.items():
            best: Optional[InterestMatch] = None
            for category in place.categories:
                weight = interest.categories.get(category, 0.0)
                if weight > 0 and (best is None or weight > best.score):
                    best = InterestMatch(weight, "category", category)
            for tag in place.tags:
                weight = interest.tags.get(tag, 0.0)
                if weight > 0 and (best is None or weight > best.score):
                    best = InterestMatch(weight, "tag", tag)
            if best is not None:
                result[interest_id] = best
        return result

    def parse_text(self, text: str) -> List[str]:
        if not isinstance(text, str) or not text.strip():
            return []
        tokens = [normalize_arabic(t) for t in _WORD.findall(text)]
        found: List[str] = []
        for interest_id, interest in self.interests.items():
            if any(self._token_hits(tok, kw) for tok in tokens for kw in interest.keywords_ar + interest.keywords_en):
                found.append(interest_id)
        return found

    @staticmethod
    def _token_hits(token: str, keyword: str) -> bool:
        if not keyword:
            return False
        candidates = {token}
        for prefix in _AR_PREFIXES:
            if token.startswith(prefix) and len(token) > len(prefix) + 1:
                candidates.add(token[len(prefix):])
        forms = {keyword, keyword + "s", keyword + "es", keyword + "ات", keyword + "ين"}
        return bool(candidates & forms)
