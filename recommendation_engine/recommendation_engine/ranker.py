from dataclasses import dataclass, field
from typing import Any, Dict, List, Sequence

from .models import Place


@dataclass
class Candidate:
    place: Place
    score: float
    group: str
    details: Dict[str, Any] = field(default_factory=dict)


def target_shares(groups_with_weight: Dict[str, float]) -> Dict[str, float]:
    total = sum(groups_with_weight.values())
    if total <= 0:
        return {}
    return {g: w / total for g, w in groups_with_weight.items()}


def order_by_score(candidates: Sequence[Candidate]) -> List[Candidate]:
    return sorted(candidates, key=lambda c: (-c.score, c.place.place_id))


def rerank(candidates: Sequence[Candidate], k: int, targets: Dict[str, float], strength: float) -> List[Candidate]:
    ranked = order_by_score(candidates)
    if strength <= 0 or len(ranked) <= 1:
        return ranked[:k]
    remaining = list(ranked)
    selected: List[Candidate] = []
    counts: Dict[str, int] = {}
    while remaining and len(selected) < k:
        best_index, best_value = 0, None
        for index, cand in enumerate(remaining):
            target = targets.get(cand.group, 1.0)
            share = (counts.get(cand.group, 0) + 1) / (len(selected) + 1)
            penalty = strength * max(0.0, share - target)
            value = cand.score - penalty
            if best_value is None or value > best_value + 1e-12:
                best_index, best_value = index, value
        chosen = remaining.pop(best_index)
        counts[chosen.group] = counts.get(chosen.group, 0) + 1
        selected.append(chosen)
    return selected
