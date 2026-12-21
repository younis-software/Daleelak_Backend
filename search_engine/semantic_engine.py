import hashlib
import os
from pathlib import Path

import numpy as np

from .repository import COL_ADDRESS, COL_NAME_AR, COL_NAME_EN, COL_TAGS
from .text_utils import normalize_ar

DEFAULT_EMBEDDING_MODEL = "intfloat/multilingual-e5-small"


class SemanticResult:
    def __init__(self, scores, reasons, has_signal, backends):
        self.scores = scores
        self.reasons = reasons
        self.has_signal = has_signal
        self.backends = backends


class ConceptBackend:
    name = "concept"

    def __init__(self, df):
        self.df = df
        self.n = len(df)
        self._cats = [set(c) for c in df["categories"]]
        self._tags = [set(t) for t in df["tag_list"]]
        self._name_norm = [normalize_ar(f"{a} {e}") for a, e in zip(df[COL_NAME_AR].astype(str), df[COL_NAME_EN].astype(str))]

    def score(self, concepts, lang="ar", allowed=None):
        scores = np.zeros(self.n)
        reasons = {}
        if not concepts:
            return scores, reasons, False
        miss = np.ones(self.n)
        for concept in concepts:
            label = concept["label"][0 if lang == "ar" else 1]
            for i in range(self.n):
                if allowed is not None and i not in allowed:
                    continue
                best, why = 0.0, None
                for cat, w in concept["categories"].items():
                    if cat in self._cats[i] and w > best:
                        best, why = w, ("تصنيف" if lang == "ar" else "category") + f": {cat}"
                tag_bonus = 0.0
                for tag, w in concept["tags"].items():
                    if tag in self._tags[i]:
                        tag_bonus = max(tag_bonus, w)
                name_bonus = 0.0
                for word, w in concept["names"].items():
                    if normalize_ar(word) in self._name_norm[i]:
                        name_bonus = max(name_bonus, w)
                aff = 1 - (1 - min(best, 0.9)) * (1 - 0.5 * tag_bonus) * (1 - name_bonus)
                if aff <= 0:
                    continue
                miss[i] *= (1 - min(aff, 0.99))
                parts = [why] if why else []
                if tag_bonus:
                    parts.append(("وسم" if lang == "ar" else "tag") + " ✓")
                if name_bonus:
                    parts.append(("الاسم يدل" if lang == "ar" else "name hint") + " ✓")
                reasons.setdefault(i, []).append(
                    (f"يناسب «{label}»" if lang == "ar" else f"fits “{label}”") + " (" + ", ".join(parts) + ")")
        scores = 1 - miss
        return scores, reasons, bool(scores.max() > 0)


class EmbeddingBackend:
    name = "embedding"

    def __init__(self, df, version, encoder=None, model_name=None, cache_dir=None,
                 query_prefix="query: ", doc_prefix="passage: "):
        self.df, self.version = df, version
        self.model_name = model_name or os.environ.get("HYBRID_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
        self.query_prefix, self.doc_prefix = query_prefix, doc_prefix
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self._encoder = encoder
        self._matrix = None

    @staticmethod
    def available():
        try:
            import sentence_transformers  # noqa: F401
            return True
        except Exception:
            return False

    def _get_encoder(self):
        if self._encoder is None:
            from sentence_transformers import SentenceTransformer
            model = SentenceTransformer(self.model_name)
            self._encoder = lambda texts: model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return self._encoder

    def doc_texts(self):
        out = []
        for _, r in self.df.iterrows():
            out.append(self.doc_prefix + " | ".join(
                str(x) for x in (r[COL_NAME_AR], r[COL_NAME_EN], r["التصنيف"], r[COL_TAGS], r[COL_ADDRESS]) if x))
        return out

    def _cache_path(self):
        if not self.cache_dir:
            return None
        key = hashlib.sha1(f"{self.model_name}|{self.version}".encode()).hexdigest()[:12]
        return self.cache_dir / f"embeddings_{key}.npy"

    def build(self):
        path = self._cache_path()
        if path and path.exists():
            self._matrix = np.load(path)
            return
        mat = np.asarray(self._get_encoder()(self.doc_texts()), dtype=float)
        mat /= np.linalg.norm(mat, axis=1, keepdims=True) + 1e-9
        self._matrix = mat
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            np.save(path, mat)

    def score(self, query, lang="ar"):
        if self._matrix is None:
            self.build()
        q = np.asarray(self._get_encoder()([self.query_prefix + query]), dtype=float)[0]
        q /= np.linalg.norm(q) + 1e-9
        sims = self._matrix @ q
        lo, hi = float(sims.min()), float(sims.max())
        scaled = (sims - lo) / (hi - lo) if hi > lo else np.zeros_like(sims)
        reasons = {i: [("تشابه دلالي مع الطلب" if lang == "ar" else "semantic similarity to the request")]
                   for i in np.argsort(-scaled)[:20]}
        return scaled, reasons


class SemanticEngine:

    def __init__(self, df, concept_backend=None, embedding_backend=None, concept_weight=0.6):
        self.concepts = concept_backend or ConceptBackend(df)
        self.embeddings = embedding_backend
        self.concept_weight = concept_weight

    def score(self, parsed, allowed=None):
        lang = parsed.lang
        c_scores, c_reasons, c_signal = self.concepts.score(parsed.concepts, lang, allowed)
        backends = ["concept"] if c_signal else []
        scores, reasons, signal = c_scores, {k: list(v) for k, v in c_reasons.items()}, c_signal
        text = parsed.cleaned.strip()
        if self.embeddings is not None and text:
            e_scores, e_reasons = self.embeddings.score(text, lang)
            backends.append("embedding")
            if c_signal:
                scores = self.concept_weight * c_scores + (1 - self.concept_weight) * e_scores
            else:
                scores = e_scores
            for k, v in e_reasons.items():
                reasons.setdefault(k, []).extend(v)
            signal = True
        return SemanticResult(scores, reasons, signal, backends)
