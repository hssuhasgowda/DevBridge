from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from uuid import UUID


@dataclass(frozen=True)
class FusedCandidate:
    """One chunk after fusion, with where it came from.

    ``ranks`` maps each ranking that contained the chunk to its 1-based rank
    there, so a result can always be traced back to the lists that produced
    it.
    """

    chunk_id: UUID
    score: float
    ranks: Mapping[str, int] = field(default_factory=dict)

    def best_rank(self, prefix: str) -> int | None:
        """Best rank among rankings whose name starts with ``prefix``."""

        matching = [
            rank for name, rank in self.ranks.items() if name.startswith(prefix)
        ]
        return min(matching) if matching else None


def reciprocal_rank_fusion(
    rankings: Mapping[str, Sequence[UUID]],
    *,
    k: int = 60,
    weights: Mapping[str, float] | None = None,
) -> list[FusedCandidate]:
    """Fuse ranked lists with Reciprocal Rank Fusion.

    ``score(chunk) = sum over rankings of weight / (k + rank)``. Only ranks
    are used, never the raw dense or BM25 scores, which are not comparable.
    A chunk appearing twice in one ranking counts once, at its best rank.
    Ties break on the best single rank, then on the id, so output is stable.
    """

    if k < 1:
        raise ValueError("k must be at least 1.")
    weights = weights or {}
    scores: dict[UUID, float] = {}
    ranks: dict[UUID, dict[str, int]] = {}
    for name, ranking in rankings.items():
        weight = weights.get(name, 1.0)
        seen: set[UUID] = set()
        for position, chunk_id in enumerate(ranking, start=1):
            if chunk_id in seen:
                continue
            seen.add(chunk_id)
            scores[chunk_id] = scores.get(chunk_id, 0.0) + weight / (k + position)
            ranks.setdefault(chunk_id, {})[name] = position

    fused = [
        FusedCandidate(chunk_id, score, ranks[chunk_id])
        for chunk_id, score in scores.items()
    ]
    fused.sort(
        key=lambda item: (
            -item.score,
            min(item.ranks.values()),
            str(item.chunk_id),
        )
    )
    return fused
