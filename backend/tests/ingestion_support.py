"""Fakes and builders for embedding, vector-store and ingestion-flow tests."""

import hashlib
from collections.abc import Callable, Sequence
from typing import Any

from qdrant_client import QdrantClient

from backend.app.services.ingestion.errors import (
    EmbeddingFailedError,
    VectorStoreError,
)
from backend.app.services.ingestion.hashing import content_hash, sha256_text
from backend.app.services.ingestion.preparation import PreparedDocument
from backend.app.services.ingestion.structure import Block
from backend.app.services.ingestion.vector_store import (
    QdrantVectorStore,
    VectorPoint,
)
from backend.tests.ingestion_fakes import make_chunker, sentence

DIMENSION = 8
COLLECTION = "test_chunks"


class FakeEmbedder:
    """Deterministic embeddings derived from the text, and a call record."""

    def __init__(
        self,
        model_name: str = "fake-model",
        dimension: int = DIMENSION,
    ) -> None:
        self.model_name = model_name
        self.dimension = dimension
        self.embedded_texts: list[str] = []
        self.embedded_queries: list[str] = []
        self.fail_with: BaseException | None = None

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if self.fail_with is not None:
            raise self.fail_with
        self.embedded_texts.extend(texts)
        return [self.vector_for(text) for text in texts]

    def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        if self.fail_with is not None:
            raise self.fail_with
        self.embedded_queries.extend(texts)
        return [self.vector_for(text) for text in texts]

    def vector_for(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        return [digest[i] / 255 + 0.01 for i in range(self.dimension)]


class FlakyStore:
    """Delegates to a real store; named operations can fail or crash.

    ``fail_on`` makes the next call of an operation raise
    ``VectorStoreError`` once. ``crash_on`` raises ``BaseException``, which
    the service does not catch, modelling a killed process.
    """

    def __init__(self, store: QdrantVectorStore) -> None:
        self._store = store
        self.fail_on: set[str] = set()
        self.crash_on: set[str] = set()
        self.calls: list[str] = []

    def _gate(self, name: str) -> None:
        self.calls.append(name)
        if name in self.crash_on:
            self.crash_on.discard(name)
            raise SimulatedCrash
        if name in self.fail_on:
            self.fail_on.discard(name)
            raise VectorStoreError

    def ensure_collection(self) -> None:
        self._gate("ensure_collection")
        self._store.ensure_collection()

    def upsert(self, points: Sequence[VectorPoint]) -> None:
        self._gate("upsert")
        self._store.upsert(points)

    def set_payloads(self, payloads: Any) -> None:
        self._gate("set_payloads")
        self._store.set_payloads(payloads)

    def set_sparse_vectors(self, vectors: Any) -> None:
        self._gate("set_sparse_vectors")
        self._store.set_sparse_vectors(vectors)

    def delete(self, ids: Any) -> None:
        self._gate("delete")
        self._store.delete(ids)

    def document_point_ids(self, document_id: int) -> set:
        self._gate("document_point_ids")
        return self._store.document_point_ids(document_id)


class SimulatedCrash(BaseException):  # noqa: N818 - models a killed process
    """Not an ``Exception``, so no ``except Exception`` handler sees it."""


def make_client_and_store() -> tuple[QdrantClient, QdrantVectorStore]:
    client = QdrantClient(":memory:")
    return client, QdrantVectorStore(client, COLLECTION, DIMENSION)


def stored_points(
    client: QdrantClient, *, with_vectors: bool = False
) -> dict[str, Any]:
    """Every point in the test collection, keyed by id string."""

    if not client.collection_exists(COLLECTION):
        return {}
    records, _ = client.scroll(
        COLLECTION, limit=10_000, with_payload=True, with_vectors=with_vectors
    )
    return {str(record.id): record for record in records}


def dense_vector(record: Any) -> list[float]:
    """The dense vector of a stored point (named when BM25 is present)."""

    vector = record.vector
    return vector[""] if isinstance(vector, dict) else vector


def section_blocks(name: str, paragraphs: int = 4, page: int = 1) -> list[Block]:
    """One heading with several 30-word paragraphs (about two chunks)."""

    return [
        Block("heading", f"Section {name}", page),
        *[
            Block("paragraph", sentence(f"{name}p{n}", 30), page)
            for n in range(paragraphs)
        ],
    ]


def make_prepared(
    blocks: list[Block],
    *,
    file_salt: str = "",
    chunker_factory: Callable[[], Any] = make_chunker,
) -> PreparedDocument:
    chunks = chunker_factory().chunk(blocks)
    content = content_hash(blocks)
    return PreparedDocument(
        file_sha256=sha256_text(content + file_salt),
        content_sha256=content,
        page_count=max((block.page_number for block in blocks), default=1),
        extracted_char_count=sum(len(block.text) for block in blocks),
        empty_page_numbers=(),
        blocks=tuple(blocks),
        chunks=tuple(chunks),
        extraction_metadata={"extractor": "test"},
    )


def doc_a() -> list[Block]:
    return [block for name in ("A", "B", "C", "D") for block in section_blocks(name)]


def raising_embedder_error() -> EmbeddingFailedError:
    return EmbeddingFailedError()
