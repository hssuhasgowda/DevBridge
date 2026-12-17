import logging
import math
from collections.abc import Callable, Sequence
from typing import Any, Protocol

from backend.app.core.config import settings
from backend.app.services.retrieval.errors import RerankFailedError

logger = logging.getLogger(__name__)


class Reranker(Protocol):
    """Scores how well each passage answers a query (higher is better)."""

    model_name: str

    def score(self, query: str, passages: Sequence[str]) -> list[float]: ...


class CrossEncoderReranker:
    """Local cross-encoder reranking (no API calls).

    A cross-encoder reads the query and a passage together, so it judges
    relevance more precisely than the embedding comparison used for
    retrieval, but costs one model pass per pair. It therefore only ever sees
    the small fused candidate set. Scores are raw logits: comparable within
    one query, not across queries.
    """

    def __init__(
        self,
        model_name: str = settings.RERANKER_MODEL_NAME,
        *,
        batch_size: int = settings.RERANKER_BATCH_SIZE,
        model_factory: Callable[[str], Any] | None = None,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1.")
        self.model_name = model_name
        self._batch_size = batch_size
        self._model = (model_factory or self._load_cross_encoder)(model_name)

    @staticmethod
    def _load_cross_encoder(model_name: str) -> Any:
        # Imported here: it pulls in PyTorch, which tests must not need.
        from sentence_transformers import CrossEncoder

        return CrossEncoder(model_name, device="cpu")

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        try:
            raw = self._model.predict(
                [(query, passage) for passage in passages],
                batch_size=self._batch_size,
                show_progress_bar=False,
            )
            scores = [float(value) for value in raw]
        except Exception as error:
            # Only the type is logged; messages can echo the passages.
            logger.warning("Reranking failed (%s).", type(error).__name__)
            raise RerankFailedError from None
        if len(scores) != len(passages) or not all(
            math.isfinite(value) for value in scores
        ):
            raise RerankFailedError
        return scores
