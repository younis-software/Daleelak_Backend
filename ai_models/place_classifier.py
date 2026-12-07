import re
from collections import Counter, defaultdict

from .data import primary_category

_AR_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", "ؤ": "و", "ئ": "ي", "ـ": ""})
_DIACRITICS = re.compile(r"[ً-ْ]")


def normalise_name(text):
    text = _DIACRITICS.sub("", str(text or "")).translate(_AR_MAP).lower()
    return re.sub(r"[^\w\s]", " ", text).strip()


def _doc(name_ar, name_en):
    return f"{normalise_name(name_ar)} | {normalise_name(name_en)}"


class PlaceCategoryClassifier:
    MIN_CONFIDENCE = 0.35

    def __init__(self, places, C=8.0, seed=0):
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import make_pipeline

        rows = [(p, primary_category(p)) for p in places if primary_category(p) and (p.name_ar or p.name_en)]
        if len({c for _, c in rows}) < 2:
            raise ValueError("need at least two categories to train")
        self._docs = [_doc(p.name_ar, p.name_en) for p, _ in rows]
        self._labels = [c for _, c in rows]
        self._make = lambda: make_pipeline(
            TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=1),
            LogisticRegression(C=C, max_iter=3000, class_weight="balanced", random_state=seed),
        )
        self.model = self._make().fit(self._docs, self._labels)
        tags = defaultdict(Counter)
        for p, c in rows:
            tags[c].update(p.tags)
        self.tags_by_category = {c: [t for t, _ in cnt.most_common(5)] for c, cnt in tags.items()}
        self.classes = list(self.model.classes_)
        self._metrics = None

    def predict(self, name_ar=None, name_en=None, top_k=3):
        if not (name_ar or name_en) or not normalise_name(f"{name_ar or ''}{name_en or ''}"):
            raise ValueError("name_ar or name_en is required")
        probs = self.model.predict_proba([_doc(name_ar, name_en)])[0]
        ranked = sorted(zip(self.classes, probs), key=lambda x: (-x[1], x[0]))[: max(1, int(top_k))]
        best, conf = ranked[0]
        return {
            "category": best,
            "confidence": round(float(conf), 3),
            "low_confidence": bool(conf < self.MIN_CONFIDENCE),
            "alternatives": [{"category": c, "probability": round(float(p), 3)} for c, p in ranked],
            "suggested_tags": self.tags_by_category.get(best, []),
            "note_ar": "اقتراح آلي؛ يُفضّل أن يراجعه المسؤول قبل الحفظ." if conf < self.MIN_CONFIDENCE else "اقتراح آلي بثقة جيدة.",
        }

    def evaluate(self, folds=5, seed=0):
        if self._metrics is None:
            from sklearn.metrics import accuracy_score, f1_score
            from sklearn.model_selection import StratifiedKFold, cross_val_predict

            counts = Counter(self._labels)
            keep = [i for i, c in enumerate(self._labels) if counts[c] >= folds]
            docs = [self._docs[i] for i in keep]
            labels = [self._labels[i] for i in keep]
            cv = StratifiedKFold(n_splits=folds, shuffle=True, random_state=seed)
            pred = cross_val_predict(self._make(), docs, labels, cv=cv)
            majority = Counter(labels).most_common(1)[0][1] / len(labels)
            per_class = f1_score(labels, pred, average=None, labels=sorted(set(labels)), zero_division=0)
            self._metrics = {
                "method": f"stratified {folds}-fold cross-validation (names only, no leakage from tags)",
                "samples": len(labels),
                "classes": len(set(labels)),
                "excluded_rare_classes": sorted(c for c, n in counts.items() if n < folds),
                "accuracy": round(float(accuracy_score(labels, pred)), 3),
                "macro_f1": round(float(f1_score(labels, pred, average="macro", zero_division=0)), 3),
                "majority_baseline_accuracy": round(majority, 3),
                "per_class_f1": {c: round(float(f), 3) for c, f in zip(sorted(set(labels)), per_class)},
            }
        return self._metrics
