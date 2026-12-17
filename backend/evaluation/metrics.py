"""Ranking metrics. Pure functions; no retrieval or data dependencies."""

import math
from collections.abc import Collection, Sequence


def dedupe(ranking: Sequence[str]) -> list[str]:
    """Keep the first occurrence of each id (several chunks, one document)."""

    seen: set[str] = set()
    result: list[str] = []
    for item in ranking:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def recall_at_k(ranking: Sequence[str], relevant: Collection[str], k: int) -> float:
    if not relevant:
        raise ValueError("A query needs at least one relevant item.")
    found = len(set(dedupe(ranking)[:k]) & set(relevant))
    return found / len(set(relevant))


def reciprocal_rank(ranking: Sequence[str], relevant: Collection[str]) -> float:
    relevant = set(relevant)
    for position, item in enumerate(dedupe(ranking), start=1):
        if item in relevant:
            return 1.0 / position
    return 0.0


def ndcg_at_k(ranking: Sequence[str], relevant: Collection[str], k: int) -> float:
    """Binary-gain nDCG: gain 1 for a relevant item, discounted by log2."""

    relevant = set(relevant)
    if not relevant:
        raise ValueError("A query needs at least one relevant item.")
    gains = [
        1.0 / math.log2(position + 1)
        for position, item in enumerate(dedupe(ranking)[:k], start=1)
        if item in relevant
    ]
    ideal = sum(1.0 / math.log2(p + 1) for p in range(1, min(len(relevant), k) + 1))
    return sum(gains) / ideal


def percentile(values: Sequence[float], fraction: float) -> float:
    """Linear-interpolated percentile (``fraction`` in 0..1)."""

    if not values:
        raise ValueError("No values.")
    if not 0 <= fraction <= 1:
        raise ValueError("fraction must be between 0 and 1.")
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return ordered[low]
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)
