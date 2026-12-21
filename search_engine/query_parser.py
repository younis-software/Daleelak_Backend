import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from . import resources as R
from .text_utils import core_text, detect_lang, index_terms, normalize_ar, term_in, tokens

_DAY_PHRASE_RE = re.compile(r"\bيوم\s+\S+")
_OPEN_WORDS = [normalize_ar(w) for w in ["مفتوح", "مفتوحه", "دوام", "يفتح", "بيفتح", "open", "opened"]]
_DAY_ALIAS_NORM = {normalize_ar(k): v for k, v in R.DAY_ALIASES.items()}
_STOP_NORM = {normalize_ar(w) for w in R.STOP_WORDS}
_STOP_CORE = {core_text(w) for w in _STOP_NORM}
_NEARBY_NORM = [normalize_ar(w) for w in R.NEARBY_TRIGGERS]


def _dish_in(norm_query, term):
    nt = normalize_ar(term)
    if re.match(r"^[a-z0-9 ]+$", nt):
        return term_in(norm_query, term)
    pattern = r"(?<!\w)(?:وال|بال|فال|لل|ال|و|ب|ل|ف)?" + re.escape(nt) + r"(?:ات|ه|يات)?(?!\w)"
    return re.search(pattern, norm_query) is not None


def match_categories(norm_query):
    norm_query_core = core_text(norm_query)
    matched = {}
    for official, synonyms in R.CATEGORY_SYNONYMS.items():
        for syn in synonyms:
            syn_norm = normalize_ar(syn)
            syn_core = core_text(syn_norm)
            if syn_norm[:len(syn_norm) - len(syn_core)] not in ("", "بال", "كال", "فال", "وال", "لل", "ال"):
                syn_core = syn_norm
            pattern = r"(?<!\w)(?:" + re.escape(syn_norm) + "|" + re.escape(syn_core) + r")(?!ه)"
            prefixed = r"(?<!\w)(?:بال|كال|فال|وال|لل|ال|و|ف|ب|ك|ل)?(?:" + re.escape(syn_norm) + "|" + re.escape(syn_core) + r")(?!ه)"
            if re.search(pattern, norm_query_core) or re.search(prefixed, norm_query):
                matched[official] = syn
                break
    return matched


def find_all_category_matches(norm_query):
    return list(match_categories(norm_query))


def find_price_levels(text):
    norm = normalize_ar(text)
    for level, words in R.PRICE_WORDS.items():
        for w in words:
            if normalize_ar(w) in norm:
                return level
    return None


def find_day(text, require_open_word=True):
    norm = normalize_ar(text)
    explicit = bool(re.search(r"(?<!\w)يوم\s", norm)) or bool(re.search(r"\bon\s+(?:sun|mon|tues|wednes|thurs|fri|satur)day", norm))
    if require_open_word and not explicit and not any(w in norm for w in _OPEN_WORDS):
        return None
    for alias, col in _DAY_ALIAS_NORM.items():
        if alias.isascii():
            if re.search(r"\b" + alias + r"\b", norm):
                return col
        elif alias in norm:
            return col
    return None


@dataclass
class ParsedQuery:
    raw: str
    lang: str
    cleaned: str = ""
    keyword_terms: List[str] = field(default_factory=list)
    name_terms: List[str] = field(default_factory=list)
    explicit_categories: List[str] = field(default_factory=list)
    excluded_categories: List[str] = field(default_factory=list)
    concepts: List[dict] = field(default_factory=list)
    hint_categories: List[str] = field(default_factory=list)
    price_levels: Optional[List[int]] = None
    day: Optional[str] = None
    area: Optional[dict] = None
    nearby: bool = False
    cuisine: Optional[dict] = None
    sources: Dict[str, str] = field(default_factory=dict)

    def to_meta(self):
        return {
            "lang": self.lang,
            "keyword_terms": self.keyword_terms,
            "categories": self.explicit_categories,
            "exclude_categories": self.excluded_categories,
            "concepts": [c["id"] for c in self.concepts],
            "hint_categories": self.hint_categories,
            "price_levels": self.price_levels,
            "open_on": self.day,
            "area": self.area["name"] if self.area else None,
            "nearby": self.nearby,
            "cuisine_rule": bool(self.cuisine),
            "filter_sources": self.sources,
        }


class QueryParser:
    def __init__(self, area_index, present_categories=None):
        self.areas = area_index
        self.present = set(present_categories) if present_categories is not None else None

    def parse(self, query, lang=None):
        query = query or ""
        p = ParsedQuery(raw=query, lang=lang or detect_lang(query))
        norm_query = normalize_ar(query)

        for rule in R.CUISINE_RULES:
            if any(_dish_in(norm_query, t) for t in rule["terms"]):
                p.cuisine = rule
                break

        excluded = set()
        for m in R.NEGATION_RE.finditer(query):
            excluded.update(find_all_category_matches(normalize_ar(m.group(1))))
        cleaned = R.NEGATION_RE.sub(" ", query)
        cleaned = _DAY_PHRASE_RE.sub(" ", cleaned)
        p.cleaned = cleaned.strip()
        norm_cleaned = normalize_ar(cleaned)
        p.excluded_categories = sorted(excluded)

        cat_matches = match_categories(norm_cleaned)
        if self.present is not None:
            cat_matches = {c: t for c, t in cat_matches.items() if c in self.present}
        p.explicit_categories = [c for c in cat_matches if c not in excluded]
        consumed = set()
        for c in p.explicit_categories:
            consumed.update(index_terms(cat_matches[c]))
        hint = []
        for concept in R.CONCEPTS:
            hit = [t for t in concept["terms"] if term_in(norm_cleaned, t)]
            if hit:
                for t in hit:
                    consumed.update(index_terms(t))
                p.concepts.append(concept)
                for cat in concept["categories"]:
                    if cat not in hint and cat not in excluded:
                        hint.append(cat)
        p.hint_categories = hint
        price = find_price_levels(cleaned)
        p.price_levels = [price] if price else None
        p.day = find_day(query)
        p.nearby = any(w in norm_query for w in _NEARBY_NORM if (w.isascii() and re.search(r"\b" + re.escape(w) + r"\b", norm_query)) or (not w.isascii() and w in norm_query))
        p.area = self.areas.find_area(cleaned)

        drop = set(_STOP_NORM) | {"يوم"}
        drop |= {normalize_ar(k) for k in R.DAY_ALIASES}
        drop |= {normalize_ar(w) for w in R.NEARBY_TRIGGERS if " " not in w}
        drop |= set(_OPEN_WORDS)
        drop |= {t for words in R.PRICE_WORDS.values() for w in words for t in tokens(w)}
        if p.area:
            drop |= set(tokens(p.area["name"])) | set(p.area["match"].split())
            lowered = cleaned.lower()
            for alias in R.NEIGHBORHOOD_ALIASES_EN:
                if alias in lowered:
                    drop |= set(tokens(alias))
        kept, all_terms = [], []
        for tok in tokens(cleaned):
            if tok in drop or core_text(tok) in _STOP_CORE:
                continue
            terms = index_terms(tok)
            all_terms.extend(terms)
            kept.extend(t for t in terms if t not in consumed)
        p.keyword_terms = kept
        p.name_terms = all_terms
        return p
