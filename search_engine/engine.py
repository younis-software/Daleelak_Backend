import re
from typing import Optional

import numpy as np

from . import resources as R
from .areas import AreaIndex, haversine_km
from .contracts import SearchRequest, SearchResponse, SearchResult
from .filters import FilterEngine
from .keyword_engine import KeywordEngine
from .query_parser import QueryParser
from .ranker import RankConfig, fuse, proximity, quality_scores
from .repository import COL_NAME_AR, COL_NAME_EN, CsvPlacesRepository
from .semantic_engine import EmbeddingBackend, SemanticEngine
from .text_utils import core_text, normalize_ar

MODES = ("hybrid", "keyword", "semantic")


def _day_hours(df, i, day):
    v = df.at[i, day] if day in df.columns else None
    return v if isinstance(v, str) else None


class HybridSearchEngine:
    def __init__(self, repository=None, embeddings="auto", config: Optional[RankConfig] = None,
                 unknown_hours="exclude", embedding_encoder=None, cache_dir=None):
        self.repo = repository or CsvPlacesRepository()
        self.cfg = config or RankConfig()
        self.unknown_hours = unknown_hours
        self._embeddings_mode = embeddings
        self._encoder = embedding_encoder
        self._cache_dir = cache_dir
        self._build()

    def _build(self):
        self.df = self.repo.as_dataframe()
        self.built_version = self.repo.version()
        self.areas = AreaIndex(self.df, extra_stop_words=self._stop_words_for_areas())
        present = {c for cats in self.df["categories"] for c in cats}
        self.parser = QueryParser(self.areas, present_categories=present)
        self.filters = FilterEngine(self.df, self.areas, unknown_hours=self.unknown_hours)
        self.keyword = KeywordEngine(self.df)
        emb = self._make_embedding_backend()
        self.semantic = SemanticEngine(self.df, embedding_backend=emb)
        self.quality = quality_scores(self.df, self.cfg)

    @staticmethod
    def _stop_words_for_areas():
        words = {"عمان", "amman", "موقع", "مواقع", "جبل"}
        for syns in R.CATEGORY_SYNONYMS.values():
            words.update(syns)
        return words

    def _make_embedding_backend(self):
        import os
        mode = self._embeddings_mode
        if mode == "off":
            return None
        if mode == "auto" and os.environ.get("HYBRID_SEARCH_EMBEDDINGS", "off").lower() not in ("on", "1", "true"):
            return None
        if self._encoder is None and not EmbeddingBackend.available():
            if mode == "on":
                raise RuntimeError("embeddings requested but sentence-transformers is not installed")
            return None
        return EmbeddingBackend(self.df, self.repo.version(), encoder=self._encoder, cache_dir=self._cache_dir)

    def ensure_fresh(self):
        if self.repo.version() != self.built_version:
            self._build()
            return True
        return False

    def reload(self):
        self.repo.reload()
        self._build()

    @property
    def semantic_backends(self):
        return ["concept"] + (["embedding"] if self.semantic.embeddings is not None else [])

    def search(self, request, mode="hybrid") -> SearchResponse:
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        req = SearchRequest.from_dict(request)
        self.ensure_fresh()
        df, cfg = self.df, self.cfg
        parsed = self.parser.parse(req.query, req.lang)
        lang = parsed.lang
        ar = lang == "ar"

        rf = self.filters.resolve(parsed, req.filters)
        cuisine_names = None
        if parsed.cuisine and parsed.cuisine["name_keywords"]:
            keys = [k.lower() for k in parsed.cuisine["name_keywords"]]
            cuisine_names = [i for i in df.index
                             if any(k in f"{df.at[i, COL_NAME_AR]} {df.at[i, COL_NAME_EN]}".lower() for k in keys)]
        outcome = self.filters.apply(rf)
        idx = outcome.indices
        if cuisine_names:
            allowed = set(cuisine_names)
            inside = [i for i in idx if i in allowed]
            if not inside and rf.area:
                outcome.flags["cuisine_outside_area"] = True
            idx = inside or [i for i in cuisine_names]
            if not inside and rf.area and rf.area.get("coords") and len(idx) > req.top_n:
                lat0, lon0 = rf.area["coords"]
                idx = sorted(idx, key=lambda i: haversine_km(lat0, lon0, df.at[i, "lat"], df.at[i, "lon"])
                             if df.at[i, "lat"] == df.at[i, "lat"] else 1e9)[:max(req.top_n, 5)]
        cand = idx

        kw_raw, kw_matched, informative = self.keyword.score(parsed.keyword_terms)
        name_hits = self.keyword.name_hits(parsed.name_terms)
        cmax = max((kw_raw[i] for i in cand), default=0.0)
        kw = np.zeros(len(df))
        if cmax > 0:
            kw = kw_raw / cmax
        for i, v in name_hits.items():
            kw[i] = max(kw[i], v)
        kw_signal = (cmax > 0 or any(i in name_hits for i in cand)) and mode != "semantic"
        sem_res = self.semantic.score(parsed, allowed=set(cand))
        sem = sem_res.scores
        sem_signal = sem_res.has_signal and mode != "keyword"
        confident = bool(
            rf.has_confident_filter or informative or parsed.cuisine
            or (sem_res.has_signal and "concept" in sem_res.backends)
        )
        no_understanding = not (kw_signal or sem_signal or rf.has_structured or parsed.cuisine)

        has_filters = rf.has_structured or bool(parsed.cuisine)
        rel = fuse(cand, kw, sem, kw_signal, sem_signal, cfg, has_filters) if not no_understanding else {}
        prox_w = 0.0
        if outcome.distance:
            prox_w = cfg.proximity_weight_near if (rf.area_mode == "near" or rf.near) else cfg.proximity_weight_within
        near_mode = bool(outcome.distance) and (rf.area_mode == "near" or bool(rf.near))
        qw = cfg.quality_weight_near if near_mode else cfg.quality_weight
        scored = []
        for i in (cand if not no_understanding else []):
            if kw_signal and not sem_signal and kw[i] <= 0 and not (rf.has_structured or parsed.cuisine):
                continue
            if sem_signal and not kw_signal and sem[i] <= 0 and not (rf.has_structured or parsed.cuisine):
                continue
            prox = proximity(outcome.distance.get(i), cfg) if prox_w else 0.0
            final = (1 - qw - prox_w) * rel[i] + qw * self.quality[i] + prox_w * prox
            if i in name_hits and mode != "semantic":
                final += cfg.name_match_bonus * name_hits[i]
            scored.append((final, self.quality[i], i))
        scored.sort(key=lambda t: (-round(t[0], 6), -t[1], t[2]))
        top = scored[:req.top_n]

        results = []
        for final, _q, i in top:
            matched_by = []
            if kw_signal and (i in kw_matched or i in name_hits):
                matched_by.append("keyword")
            if sem_signal and sem[i] > 0:
                matched_by.append("semantic")
            if outcome.matched.get(i) or rf.has_structured or parsed.cuisine:
                matched_by.append("filter")
            reasons = self._reasons(i, lang, rf, outcome, kw_matched, name_hits, sem_res, parsed, kw_signal)
            r = SearchResult(place_id=df.at[i, "Place ID"], score=round(float(min(1.0, max(0.0, final))), 4),
                             matched_by=matched_by, reasons=reasons)
            if req.include_summary:
                r.place = self.repo.summary(int(i))
            results.append(r)

        note = self._note(parsed, rf, outcome, cuisine_names, len(results))
        if not results:
            confident = False
        meta = {"mode": mode, "parsed": parsed.to_meta(), "candidates": len(cand),
                "semantic_backends": sem_res.backends, "flags": outcome.flags,
                "filters": {"include_categories": rf.include_categories, "include_source": rf.include_source,
                            "exclude_categories": rf.exclude_categories, "price_levels": rf.price_levels,
                            "open_on": rf.open_on, "area": rf.area["name"] if rf.area else None,
                            "area_mode": rf.area_mode if rf.area else None},
                "warnings": rf.warnings, "repository_version": self.built_version}
        return SearchResponse(results=results, confident=confident, note=note, meta=meta)

    def _reasons(self, i, lang, rf, outcome, kw_matched, name_hits, sem_res, parsed, kw_signal):
        ar = lang == "ar"
        df = self.df
        out = []
        if i in name_hits:
            out.append("الاسم يطابق الطلب" if ar else "name matches the request")
        elif kw_signal and kw_matched.get(i):
            out.append(("تطابق كلمات: " if ar else "matched terms: ") + ", ".join(sorted(kw_matched[i])))
        out.extend(sem_res.reasons.get(i, []))
        m = outcome.matched.get(i, [])
        if "category" in m:
            out.append(("التصنيف: " if ar else "category: ") + str(df.at[i, "التصنيف"]))
        if "price" in m:
            lvl = int(df.at[i, "price"])
            out.append(("مستوى السعر: " if ar else "price level: ") + R.PRICE_LABEL[lvl][0 if ar else 1])
        if "open_on" in m and rf.open_on:
            h = _day_hours(df, i, rf.open_on)
            out.append((f"مفتوح يوم {rf.open_on}" if ar else f"open on {rf.open_on}") + (f" ({h})" if h else ""))
        d = outcome.distance.get(i)
        if d is not None and d != float("inf"):
            where = rf.area["name"] if rf.area else ("الموقع المحدد" if ar else "the given point")
            out.append((f"يبعد {d:.1f} كم عن {where} (خط مستقيم)" if ar else f"{d:.1f} km from {where} (straight line)"))
        if not out:
            out.append("ترتيب حسب التقييم" if ar else "ranked by rating")
        return out

    def _note(self, parsed, rf, outcome, cuisine_names, n_results):
        ar_parts, en_parts = [], []
        if parsed.cuisine and not cuisine_names:
            ar_parts.append(parsed.cuisine["note"][0])
            en_parts.append(parsed.cuisine["note"][1])
        fl = outcome.flags
        if fl.get("cuisine_outside_area") and rf.area:
            ar_parts.append(f"لا يوجد ضمن «{rf.area['name']}» مكان مسجل بهذا النوع، وفيما يلي الأماكن المسجلة منه خارجها:")
            en_parts.append(f"No place of this kind is registered inside “{rf.area['name']}”; here are the registered ones outside it:")
        if fl.get("relaxed_price"):
            ar_parts.append("لا توجد نتائج بمستوى السعر المطلوب، وفيما يلي نتائج بمستويات سعر أخرى.")
            en_parts.append("Nothing matches the requested price level; showing options at other price levels.")
        if fl.get("outside_area") and rf.area:
            ar_parts.append(f"لا توجد أماكن مسجلة داخل «{rf.area['name']}»، وفيما يلي الأقرب إليها.")
            en_parts.append(f"No registered places inside “{rf.area['name']}”; showing the closest ones.")
        for w in rf.warnings:
            if w.startswith("unknown area"):
                ar_parts.append("لم أتعرف على المنطقة المطلوبة.")
                en_parts.append("The requested area was not recognised.")
            elif w.startswith("unknown category"):
                ar_parts.append("لم أتعرف على التصنيف المطلوب.")
                en_parts.append("The requested category was not recognised.")
            elif w.startswith("unknown day"):
                ar_parts.append("لم أتعرف على اليوم المطلوب.")
                en_parts.append("The requested day was not recognised.")
        if not ar_parts:
            return None
        return {"ar": " ".join(ar_parts), "en": " ".join(en_parts)}
