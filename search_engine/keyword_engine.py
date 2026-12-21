import difflib
import math
from collections import Counter, defaultdict

import numpy as np

from . import resources as R
from .repository import COL_ADDRESS, COL_NAME_AR, COL_NAME_EN, COL_TAGS
from .text_utils import index_terms, normalize_ar

FIELD_WEIGHTS = {"name_ar": 3.0, "name_en": 3.0, "category": 1.5, "tags": 1.0, "address": 0.8}
K1, B = 1.4, 0.5
INFORMATIVE_DF_RATIO = 0.5


class KeywordEngine:
    def __init__(self, df, field_weights=None, index_description=False):
        self.df = df
        self.weights = dict(field_weights or FIELD_WEIGHTS)
        self.n = len(df)
        cat_synonyms = {c: " ".join(s) for c, s in R.CATEGORY_SYNONYMS.items()}
        self._postings = defaultdict(dict)
        self._doclen = np.zeros(self.n)
        self._name_terms = []
        for i, (_, row) in enumerate(df.iterrows()):
            fields = {
                "name_ar": row[COL_NAME_AR],
                "name_en": row[COL_NAME_EN],
                "category": " ".join([row["categories"][j] + " " + cat_synonyms.get(row["categories"][j], "") for j in range(len(row["categories"]))]),
                "tags": row[COL_TAGS],
                "address": row[COL_ADDRESS],
            }
            if index_description and "Description" in df.columns:
                fields["description"] = row["Description"]
                self.weights.setdefault("description", 0.3)
            weighted = Counter()
            for fname, text in fields.items():
                terms = index_terms(text) if isinstance(text, str) else []
                for t in terms:
                    weighted[t] += self.weights.get(fname, 1.0)
            for t, w in weighted.items():
                self._postings[t][i] = w
            self._doclen[i] = sum(weighted.values())
            self._name_terms.append((set(index_terms(str(row[COL_NAME_AR]))), set(index_terms(str(row[COL_NAME_EN])))))
        self._avgdl = float(self._doclen.mean()) if self.n else 1.0
        self._idf = {t: math.log(1 + (self.n - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self._postings.items()}
        self._vocab_ascii = [t for t in self._postings if t.isascii() and len(t) >= 5]

    def resolve_terms(self, terms):
        out = {}
        for t in terms:
            if t in self._postings:
                out[t] = max(out.get(t, 0), 1.0)
            elif len(t) >= 6 and t.isascii() and t.isalpha():
                for m in difflib.get_close_matches(t, self._vocab_ascii, n=2, cutoff=0.85):
                    out[m] = max(out.get(m, 0), 0.8)
        return out

    def score(self, terms):
        resolved = self.resolve_terms(terms)
        scores = np.zeros(self.n)
        matched = defaultdict(set)
        informative = False
        for term, qw in resolved.items():
            post = self._postings[term]
            if len(post) / max(self.n, 1) <= INFORMATIVE_DF_RATIO:
                informative = True
            idf = self._idf[term]
            for doc, tf in post.items():
                denom = tf + K1 * (1 - B + B * self._doclen[doc] / self._avgdl)
                scores[doc] += qw * idf * tf * (K1 + 1) / denom
                matched[doc].add(term)
        return scores, matched, informative

    def name_hits(self, terms):
        tset = set(terms)
        hits = {}
        generic = self._generic_name_terms()
        for i, name_sets in enumerate(self._name_terms):
            for nt in name_sets:
                meaningful = nt - generic
                if meaningful and meaningful <= tset:
                    hits[i] = max(hits.get(i, 0.0), len(nt & tset) / len(nt))
        return hits

    _generic_cache = None

    def _generic_name_terms(self):
        if self._generic_cache is None:
            generic = set()
            for syns in R.CATEGORY_SYNONYMS.values():
                for s in syns:
                    generic.update(index_terms(s))
            generic.update(index_terms("عمان amman club academy city the of and al"))
            self._generic_cache = generic
        return self._generic_cache

    def find_by_names(self, names):
        return [self.df.index[self.df[COL_NAME_AR] == n][0] for n in names if (self.df[COL_NAME_AR] == n).any()]
