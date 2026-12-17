import logging
import math
from collections.abc import Callable, Sequence
from typing import Any, Protocol

from backend.app.core.config import settings
from backend.app.core.ingestion_config import EmbeddingModelConfig
from backend.app.services.ingestion.errors import EmbeddingFailedError

logger = logging.getLogger(__name__)


class Embedder(Protocol):
    """Turns document passages into vectors of a fixed dimension."""

    model_name: str
    dimension: int

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_queries(self, texts: Sequence[str]) -> list[list[float]]: ...


def validate_embeddings(
    vectors: Sequence[Sequence[float]],
    *,
    count: int,
    dimension: int,
) -> list[list[float]]:
    """Return plain float vectors, or raise if any vector is unusable.

    Checks the vector count, the dimension, that every value is finite and
    that the vector is not all zeros (cosine distance is undefined for it).
    """

    if len(vectors) != count:
        raise EmbeddingFailedError
    checked: list[list[float]] = []
    for vector in vectors:
        if len(vector) != dimension:
            raise EmbeddingFailedError
        values = [float(value) for value in vector]
        if not all(math.isfinite(value) for value in values):
            raise EmbeddingFailedError
        if not any(values):
            raise EmbeddingFailedError
        checked.append(values)
    return checked


class SentenceTransformerEmbedder:
    """Local embeddings with a Sentence Transformers model (no API calls).

    BGE passages are embedded without an instruction prefix; only search
    queries use one, which belongs to the later retrieval milestone.
    Vectors are L2-normalised, matching the model's cosine similarity use.
    """

    def __init__(
        self,
        config: EmbeddingModelConfig,
        *,
        batch_size: int = 32,
        query_instruction: str = settings.EMBEDDING_QUERY_INSTRUCTION,
        model_factory: Callable[[str], Any] | None = None,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1.")
        self.model_name = config.model_name
        self.dimension = config.dimension
        self._batch_size = batch_size
        self._query_instruction = query_instruction

        model = (model_factory or self._load_sentence_transformer)(
            config.model_name
        )
        actual = model.get_embedding_dimension()
        if actual != config.dimension:
            raise ValueError(
                f"Embedding model produces {actual} dimensions but "
                f"{config.dimension} are configured."
            )
        # Never exceed the sequence length the chunker was budgeted for.
        model.max_seq_length = config.max_sequence_length
        self._model = model

    @staticmethod
    def _load_sentence_transformer(model_name: str) -> Any:
        # Imported here: it pulls in PyTorch, which tests must not need.
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(model_name, device="cpu")

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._embed(texts)

    def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed search queries with BGE's retrieval instruction prefix."""

        return self._embed([self._query_instruction + t for t in texts])

    def _embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            matrix = self._model.encode(
                list(texts),
                batch_size=self._batch_size,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
            vectors = matrix.tolist()
        except Exception as error:
            # Only the type is logged; messages may echo document text.
            logger.warning("Embedding failed (%s).", type(error).__name__)
            raise EmbeddingFailedError from None
        return validate_embeddings(
            vectors, count=len(texts), dimension=self.dimension
        )
