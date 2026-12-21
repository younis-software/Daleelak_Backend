from typing import Callable, List, Optional, Sequence

from .geo import haversine_km


def _path_cost(order, dist, d0):
    if not order:
        return 0.0
    total = d0[order[0]] if d0 is not None else 0.0
    for a, b in zip(order, order[1:]):
        total += dist[a][b]
    return total


def _held_karp(dist, d0) -> List[int]:
    n = len(dist)
    inf = float("inf")
    size = 1 << n
    dp = [[inf] * n for _ in range(size)]
    parent = [[-1] * n for _ in range(size)]
    for j in range(n):
        dp[1 << j][j] = d0[j] if d0 is not None else 0.0
    for mask in range(1, size):
        for j in range(n):
            cur = dp[mask][j]
            if cur == inf:
                continue
            for k in range(n):
                if mask >> k & 1:
                    continue
                nm = mask | (1 << k)
                cand = cur + dist[j][k]
                if cand < dp[nm][k] - 1e-12:
                    dp[nm][k] = cand
                    parent[nm][k] = j
    full = size - 1
    j = min(range(n), key=lambda x: (dp[full][x], x))
    order = []
    mask = full
    while j != -1:
        order.append(j)
        pj = parent[mask][j]
        mask ^= 1 << j
        j = pj
    order.reverse()
    return order


def _nearest_neighbour(dist, d0, first=None) -> List[int]:
    n = len(dist)
    remaining = set(range(n))
    if first is None:
        first = min(remaining, key=lambda i: (d0[i], i))
    order = [first]
    remaining.discard(first)
    while remaining:
        last = order[-1]
        nxt = min(remaining, key=lambda i: (dist[last][i], i))
        order.append(nxt)
        remaining.discard(nxt)
    return order


def _two_opt(order, dist, d0) -> List[int]:
    best = list(order)
    best_cost = _path_cost(best, dist, d0)
    improved = True
    while improved:
        improved = False
        for i in range(len(best) - 1):
            for j in range(i + 1, len(best)):
                cand = best[:i] + best[i : j + 1][::-1] + best[j + 1 :]
                cost = _path_cost(cand, dist, d0)
                if cost < best_cost - 1e-9:
                    best, best_cost, improved = cand, cost, True
    return best


def order_stops(
    coords: Sequence[tuple],
    start: Optional[tuple] = None,
    exact_max: int = 10,
    metric: Optional[Callable[[tuple, tuple], float]] = None,
) -> List[int]:
    n = len(coords)
    if n <= 1:
        return list(range(n))
    m = metric or haversine_km
    dist = [[0.0 if i == j else m(coords[i], coords[j]) for j in range(n)] for i in range(n)]
    d0 = [m(start, c) for c in coords] if start is not None else None
    if n <= exact_max:
        return _held_karp(dist, d0)
    if d0 is not None:
        return _two_opt(_nearest_neighbour(dist, d0), dist, d0)
    best, best_cost = None, float("inf")
    for first in range(n):
        cand = _two_opt(_nearest_neighbour(dist, None, first), dist, d0)
        cost = _path_cost(cand, dist, d0)
        if cost < best_cost - 1e-9:
            best, best_cost = cand, cost
    return best


def path_length_km(coords: Sequence[tuple], order: Sequence[int], start: Optional[tuple] = None) -> float:
    pts = ([start] if start is not None else []) + [coords[i] for i in order]
    return sum(haversine_km(a, b) for a, b in zip(pts, pts[1:]))
