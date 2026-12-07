import math
from dataclasses import dataclass

import numpy as np


@dataclass
class RankConfig:
    keyword_weight: float = 0.55
    semantic_weight: float = 0.45
    quality_weight: float = 0.15
    proximity_weight_near: float = 0.60
    quality_weight_near: float = 0.10
    proximity_weight_within: float = 0.08
    fusion: str = "weighted"
    rrf_k: int = 60
    prior_votes: float = 200.0
    distance_scale_km: float = 3.0
    filter_floor: float = 0.5
    name_match_bonus: float = 0.25


def quality_scores(df, cfg):
    rating = df["rating"].fillna(df["rating"].mean() if df["rating"].notna().any() else 0.0).to_numpy(float)
    votes = df["rating_count"].fillna(0).to_numpy(float)
    mean = float(rating.mean()) if len(rating) else 0.0
    bayes = (votes / (votes + cfg.prior_votes)) * rating + (cfg.prior_votes / (votes + cfg.prior_votes)) * mean
    lo, hi = float(bayes.min()), float(bayes.max())
    return (bayes - lo) / (hi - lo) if hi > lo else np.full(len(bayes), 0.5)


def _rank_scores(values, candidates, k):
    order = sorted((i for i in candidates if values[i] > 0), key=lambda i: -values[i])
    out = {}
    for r, i in enumerate(order, start=1):
        out[i] = 1.0 / (k + r)
    return out


def fuse(candidates, kw, sem, kw_signal, sem_signal, cfg, has_filters):
    if not kw_signal and not sem_signal:
        base = cfg.filter_floor if has_filters else 0.0
        return {i: base for i in candidates}
    if cfg.fusion == "rrf":
        parts = []
        if kw_signal:
            parts.append(_rank_scores(kw, candidates, cfg.rrf_k))
        if sem_signal:
            parts.append(_rank_scores(sem, candidates, cfg.rrf_k))
        top = len(parts) / (cfg.rrf_k + 1)
        return {i: min(1.0, sum(p.get(i, 0.0) for p in parts) / top) for i in candidates}
    if kw_signal and sem_signal:
        wk, ws = cfg.keyword_weight, cfg.semantic_weight
        return {i: (wk * kw[i] + ws * sem[i]) / (wk + ws) for i in candidates}
    arr = kw if kw_signal else sem
    return {i: float(arr[i]) for i in candidates}


def proximity(distance, cfg):
    if distance is None or math.isinf(distance):
        return 0.0
    return math.exp(-distance / cfg.distance_scale_km)
