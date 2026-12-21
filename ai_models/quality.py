import math
from collections import defaultdict
from statistics import median

from .data import place_label, primary_category

TOURIST_CATEGORIES = frozenset({
    "متاحف", "اماكن أثرية", "شوارع ومناطق سياحية", "اسواق شعبية", "حدائق", "كافيهات", "مطاعم",
    "مزارع", "ملاهي", "الأماكن المائية",
})
GEM_MIN_REVIEWS = 15
GEM_MARGIN = 0.15
GEM_MAX_POPULARITY = 0.40
FAVOURITE_MIN_POPULARITY = 0.80
BELOW_MARGIN = 0.25


def _percentile_ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        r = (i + j) / 2 / max(1, len(values) - 1)
        for k in range(i, j + 1):
            ranks[order[k]] = r
        i = j + 1
    return ranks


class QualityScorer:
    def __init__(self, places):
        rated = [p for p in places if p.rating is not None and p.rating_count]
        by_cat = defaultdict(list)
        for p in rated:
            by_cat[primary_category(p) or "other"].append(p)
        all_sum = sum(p.rating * p.rating_count for p in rated)
        all_n = sum(p.rating_count for p in rated)
        self.global_mean = all_sum / all_n if all_n else 0.0
        self.categories = {}
        self.scores = {}
        for cat, items in by_cat.items():
            n_total = sum(p.rating_count for p in items)
            mean = sum(p.rating * p.rating_count for p in items) / n_total
            m = float(median(p.rating_count for p in items))
            pop = _percentile_ranks([math.log1p(p.rating_count) for p in items])
            self.categories[cat] = {"mean_rating": round(mean, 3), "prior_weight": m, "places": len(items)}
            for p, pr in zip(items, pop):
                fair = (p.rating_count * p.rating + m * mean) / (p.rating_count + m)
                self.scores[p.place_id] = self._entry(p, cat, mean, m, fair, pr)
        self._places = {p.place_id: p for p in places}

    @staticmethod
    def _entry(p, cat, mean, m, fair, pop):
        labels = []
        if p.rating_count >= GEM_MIN_REVIEWS and p.rating >= mean + GEM_MARGIN and pop <= GEM_MAX_POPULARITY:
            labels.append("hidden_gem")
        if pop >= FAVOURITE_MIN_POPULARITY and fair >= mean:
            labels.append("crowd_favourite")
        if fair <= mean - BELOW_MARGIN:
            labels.append("below_category")
        confidence = p.rating_count / (p.rating_count + m)
        return {
            "place_id": p.place_id,
            "name": place_label(p),
            "name_en": p.name_en,
            "category": cat,
            "rating": p.rating,
            "rating_count": p.rating_count,
            "fair_score": round(fair, 3),
            "score_100": round((fair - 1) / 4 * 100, 1),
            "category_mean": round(mean, 3),
            "vs_category": round(p.rating - mean, 3),
            "popularity_percentile": round(pop, 3),
            "evidence_confidence": round(confidence, 3),
            "labels": labels,
        }

    def score(self, place_id):
        return self.scores.get(place_id)

    def ranking(self, category=None, top_k=10):
        items = [s for s in self.scores.values() if category in (None, s["category"])]
        items.sort(key=lambda s: (-s["fair_score"], -s["rating_count"], s["place_id"]))
        return items[: max(1, int(top_k))]

    def by_label(self, label, category=None, top_k=10):
        items = [s for s in self.scores.values() if label in s["labels"] and category in (None, s["category"])]
        key = (lambda s: (-s["vs_category"], s["place_id"])) if label == "hidden_gem" else \
              (lambda s: (-s["fair_score"], s["place_id"]))
        return sorted(items, key=key)[: max(1, int(top_k))]

    def hidden_gems(self, category=None, top_k=10, tourist_only=True):
        items = self.by_label("hidden_gem", category, 10 ** 6)
        if tourist_only and category is None:
            items = [s for s in items if s["category"] in TOURIST_CATEGORIES]
        return items[: max(1, int(top_k))]
