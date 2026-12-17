from dataclasses import dataclass

from backend.app.core.config import settings


@dataclass(frozen=True)
class SearchConfig:
    """Candidate limits and fusion parameters for hybrid retrieval."""

    dense_limit: int = settings.SEARCH_DENSE_LIMIT
    sparse_limit: int = settings.SEARCH_SPARSE_LIMIT
    exact_limit: int = settings.SEARCH_EXACT_LIMIT
    rerank_candidates: int = settings.SEARCH_RERANK_CANDIDATES
    default_limit: int = settings.SEARCH_DEFAULT_LIMIT
    max_limit: int = settings.SEARCH_MAX_LIMIT
    rrf_k: int = settings.SEARCH_RRF_K
    exact_weight: float = settings.SEARCH_EXACT_WEIGHT
    timeout_seconds: float = settings.SEARCH_TIMEOUT_SECONDS

    def __post_init__(self) -> None:
        if min(
            self.dense_limit,
            self.sparse_limit,
            self.exact_limit,
            self.rerank_candidates,
            self.default_limit,
            self.max_limit,
            self.rrf_k,
        ) < 1:
            raise ValueError("Search limits and rrf_k must be at least 1.")
        if self.default_limit > self.max_limit:
            raise ValueError("default_limit must not exceed max_limit.")
        if self.exact_weight <= 0 or self.timeout_seconds <= 0:
            raise ValueError("exact_weight and timeout must be positive.")
