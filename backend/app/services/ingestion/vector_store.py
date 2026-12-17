import logging
import warnings
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from qdrant_client import QdrantClient, models

from backend.app.core.config import settings
from backend.app.services.ingestion.errors import VectorStoreError
from backend.app.services.retrieval.bm25 import (
    SPARSE_VECTOR_NAME,
    SparseEncoding,
)

logger = logging.getLogger(__name__)

BATCH_SIZE = 256

# Payload fields that are filtered on frequently get an index. Indexes are
# an optimisation, so a failure to create one is logged, not fatal.
PAYLOAD_INDEXES: tuple[tuple[str, models.PayloadSchemaType], ...] = (
    ("document_id", models.PayloadSchemaType.INTEGER),
    ("project_id", models.PayloadSchemaType.INTEGER),
    ("identifiers", models.PayloadSchemaType.KEYWORD),
)

# What a search result needs. Everything else (content hash, occurrence,
# embedding model) stays in Qdrant.
RESULT_PAYLOAD_FIELDS = [
    "project_id",
    "document_id",
    "document_name",
    "document_version",
    "chunk_id",
    "chunk_index",
    "page_start",
    "page_end",
    "heading",
    "text",
    "content_hash",
    "identifiers",
]

# Identifier lookups return every matching chunk up to this many.
IDENTIFIER_SCAN_CAP = 200


@dataclass(frozen=True)
class VectorPoint:
    """One chunk vector. ``id`` is the chunk's stable identity."""

    id: UUID
    vector: list[float]
    payload: dict[str, Any]
    sparse: SparseEncoding | None = None


@dataclass(frozen=True)
class SearchFilter:
    """Which chunks a search may see: one project, optionally some documents."""

    project_id: int
    document_ids: tuple[int, ...] | None = None


@dataclass(frozen=True)
class ChunkHit:
    id: UUID
    score: float
    payload: dict[str, Any]


class VectorStore(Protocol):
    """The small surface ingestion needs from a vector database.

    Every operation is idempotent: repeating it after a failure is safe.
    """

    def ensure_collection(self) -> None: ...

    def upsert(self, points: Sequence[VectorPoint]) -> None: ...

    def set_payloads(self, payloads: Mapping[UUID, dict[str, Any]]) -> None: ...

    def set_sparse_vectors(self, vectors: Mapping[UUID, SparseEncoding]) -> None: ...

    def delete(self, ids: Collection[UUID]) -> None: ...

    def document_point_ids(self, document_id: int) -> set[UUID]: ...


class SearchIndex(Protocol):
    """What hybrid retrieval needs from a vector database."""

    @property
    def sparse_enabled(self) -> bool: ...

    def search_dense(
        self, vector: Sequence[float], flt: SearchFilter, limit: int
    ) -> list[ChunkHit]: ...

    def search_sparse(
        self, encoding: SparseEncoding, flt: SearchFilter, limit: int
    ) -> list[ChunkHit]: ...

    def find_by_identifiers(
        self, identifiers: Sequence[str], flt: SearchFilter, limit: int
    ) -> list[ChunkHit]: ...


def _batches[T](items: Sequence[T]) -> Iterator[Sequence[T]]:
    for start in range(0, len(items), BATCH_SIZE):
        yield items[start : start + BATCH_SIZE]


def _qdrant_filter(flt: SearchFilter, *extra: models.Condition) -> models.Filter:
    must: list[models.Condition] = [
        models.FieldCondition(
            key="project_id", match=models.MatchValue(value=flt.project_id)
        ),
        *extra,
    ]
    if flt.document_ids is not None:
        must.append(
            models.FieldCondition(
                key="document_id",
                match=models.MatchAny(any=list(flt.document_ids)),
            )
        )
    return models.Filter(must=must)


class QdrantVectorStore:
    """One shared Qdrant collection for every document chunk.

    Each point has the dense BGE vector (unnamed, cosine, HNSW, full
    precision) and, when the collection supports it, a named ``bm25`` sparse
    vector with Qdrant's IDF modifier. Points use the chunk identity as id, so
    re-upserting replaces instead of duplicating. Every Qdrant failure
    surfaces as ``VectorStoreError`` without server text.

    A collection created before hybrid search has no sparse vector, and
    Qdrant cannot always add one afterwards. Such a collection keeps working
    for ingestion and dense search; ``sparse_enabled`` is False and sparse
    search reports itself unavailable until the collection is rebuilt.
    """

    def __init__(
        self,
        client: QdrantClient,
        collection: str,
        dimension: int,
        *,
        hnsw_m: int = settings.QDRANT_HNSW_M,
        hnsw_ef_construct: int = settings.QDRANT_HNSW_EF_CONSTRUCT,
        hnsw_ef: int = settings.QDRANT_HNSW_EF,
    ) -> None:
        self._client = client
        self._collection = collection
        self._dimension = dimension
        self._hnsw_m = hnsw_m
        self._hnsw_ef_construct = hnsw_ef_construct
        self._hnsw_ef = hnsw_ef
        self._sparse_enabled = False
        self._checked = False

    @property
    def sparse_enabled(self) -> bool:
        return self._sparse_enabled

    # -- collection ---------------------------------------------------

    def ensure_collection(self) -> None:
        try:
            if not self._client.collection_exists(self._collection):
                self._create_collection()
                self._sparse_enabled = True
            else:
                info = self._client.get_collection(self._collection)
                vectors = info.config.params.vectors
                self._check_dense_config(vectors)
                sparse = info.config.params.sparse_vectors or {}
                self._sparse_enabled = (
                    SPARSE_VECTOR_NAME in sparse or self._try_add_sparse()
                )
            self._ensure_payload_indexes()
        except VectorStoreError:
            raise
        except Exception as error:
            self._fail(error)
        self._checked = True

    def _create_collection(self) -> None:
        self._client.create_collection(
            self._collection,
            vectors_config=models.VectorParams(
                size=self._dimension,
                distance=models.Distance.COSINE,
                hnsw_config=models.HnswConfigDiff(
                    m=self._hnsw_m,
                    ef_construct=self._hnsw_ef_construct,
                ),
                on_disk=False,
            ),
            sparse_vectors_config={
                SPARSE_VECTOR_NAME: models.SparseVectorParams(
                    modifier=models.Modifier.IDF
                )
            },
        )

    def _check_dense_config(self, vectors: Any) -> None:
        if (
            not isinstance(vectors, models.VectorParams)
            or vectors.size != self._dimension
            or vectors.distance != models.Distance.COSINE
        ):
            logger.error("Qdrant collection configuration does not match.")
            raise VectorStoreError

    def _try_add_sparse(self) -> bool:
        try:
            self._client.update_collection(
                self._collection,
                sparse_vectors_config={
                    SPARSE_VECTOR_NAME: models.SparseVectorParams(
                        modifier=models.Modifier.IDF
                    )
                },
            )
            info = self._client.get_collection(self._collection)
            return SPARSE_VECTOR_NAME in (info.config.params.sparse_vectors or {})
        except Exception as error:
            logger.warning(
                "Collection has no BM25 vector and could not be upgraded "
                "(%s); sparse search is disabled until it is rebuilt.",
                type(error).__name__,
            )
            return False

    def _ensure_payload_indexes(self) -> None:
        for field, schema in PAYLOAD_INDEXES:
            try:
                with warnings.catch_warnings():
                    # Local mode ignores payload indexes and says so.
                    warnings.simplefilter("ignore")
                    self._client.create_payload_index(self._collection, field, schema)
            except Exception as error:
                logger.warning(
                    "Payload index %s not created (%s).",
                    field,
                    type(error).__name__,
                )

    # -- writes -------------------------------------------------------

    def upsert(self, points: Sequence[VectorPoint]) -> None:
        try:
            for batch in _batches(points):
                self._client.upsert(
                    self._collection,
                    points=[self._struct(point) for point in batch],
                    wait=True,
                )
        except Exception as error:
            self._fail(error)

    def _struct(self, point: VectorPoint) -> models.PointStruct:
        vector: Any = point.vector
        if self._sparse_enabled and point.sparse:
            vector = {
                "": point.vector,
                SPARSE_VECTOR_NAME: models.SparseVector(
                    indices=list(point.sparse.indices),
                    values=list(point.sparse.values),
                ),
            }
        return models.PointStruct(
            id=str(point.id), vector=vector, payload=point.payload
        )

    def set_payloads(self, payloads: Mapping[UUID, dict[str, Any]]) -> None:
        items = list(payloads.items())
        try:
            for batch in _batches(items):
                self._client.batch_update_points(
                    self._collection,
                    update_operations=[
                        models.SetPayloadOperation(
                            set_payload=models.SetPayload(
                                payload=payload,
                                points=[str(point_id)],
                            )
                        )
                        for point_id, payload in batch
                    ],
                    wait=True,
                )
        except Exception as error:
            self._fail(error)

    def set_sparse_vectors(self, vectors: Mapping[UUID, SparseEncoding]) -> None:
        """Write BM25 vectors for existing points (a no-op without support)."""

        if not self._sparse_enabled:
            return
        items = [(i, v) for i, v in vectors.items() if v]
        try:
            for batch in _batches(items):
                self._client.update_vectors(
                    self._collection,
                    points=[
                        models.PointVectors(
                            id=str(point_id),
                            vector={
                                SPARSE_VECTOR_NAME: models.SparseVector(
                                    indices=list(encoding.indices),
                                    values=list(encoding.values),
                                )
                            },
                        )
                        for point_id, encoding in batch
                    ],
                    wait=True,
                )
        except Exception as error:
            self._fail(error)

    def delete(self, ids: Collection[UUID]) -> None:
        identifiers = [str(point_id) for point_id in ids]
        try:
            for batch in _batches(identifiers):
                self._client.delete(
                    self._collection,
                    points_selector=models.PointIdsList(points=list(batch)),
                    wait=True,
                )
        except Exception as error:
            self._fail(error)

    def document_point_ids(self, document_id: int) -> set[UUID]:
        condition = models.Filter(
            must=[
                models.FieldCondition(
                    key="document_id",
                    match=models.MatchValue(value=document_id),
                )
            ]
        )
        found: set[UUID] = set()
        offset = None
        try:
            while True:
                points, offset = self._client.scroll(
                    self._collection,
                    scroll_filter=condition,
                    limit=BATCH_SIZE,
                    offset=offset,
                    with_payload=False,
                    with_vectors=False,
                )
                found.update(UUID(str(point.id)) for point in points)
                if offset is None:
                    return found
        except Exception as error:
            self._fail(error)
        return found  # Unreachable: _fail always raises.

    # -- searches -----------------------------------------------------

    def search_dense(
        self, vector: Sequence[float], flt: SearchFilter, limit: int
    ) -> list[ChunkHit]:
        return self._query(
            list(vector),
            using=None,
            flt=_qdrant_filter(flt),
            limit=limit,
            params=models.SearchParams(hnsw_ef=self._hnsw_ef, exact=False),
        )

    def search_sparse(
        self, encoding: SparseEncoding, flt: SearchFilter, limit: int
    ) -> list[ChunkHit]:
        if not self._checked:
            self.ensure_collection()
        if not self._sparse_enabled:
            raise VectorStoreError
        if not encoding:
            return []
        return self._query(
            models.SparseVector(
                indices=list(encoding.indices),
                values=list(encoding.values),
            ),
            using=SPARSE_VECTOR_NAME,
            flt=_qdrant_filter(flt),
            limit=limit,
            params=None,
        )

    def find_by_identifiers(
        self, identifiers: Sequence[str], flt: SearchFilter, limit: int
    ) -> list[ChunkHit]:
        """Chunks whose ``identifiers`` payload contains any of the keys.

        This is an exact keyword match on normalised identifiers, so
        ``ERSL-104`` never matches ``ERSL-1045``. Results are ordered by
        document and position for a stable ranking.
        """

        if not identifiers:
            return []
        condition = models.FieldCondition(
            key="identifiers", match=models.MatchAny(any=list(identifiers))
        )
        try:
            records, _ = self._client.scroll(
                self._collection,
                scroll_filter=_qdrant_filter(flt, condition),
                limit=IDENTIFIER_SCAN_CAP,
                with_payload=models.PayloadSelectorInclude(
                    include=RESULT_PAYLOAD_FIELDS
                ),
                with_vectors=False,
            )
        except Exception as error:
            self._fail(error)
        hits = [
            ChunkHit(UUID(str(record.id)), 1.0, dict(record.payload or {}))
            for record in records
        ]
        hits.sort(
            key=lambda hit: (
                hit.payload.get("document_id", 0),
                hit.payload.get("chunk_index", 0),
            )
        )
        return hits[:limit]

    def _query(
        self,
        query: Any,
        *,
        using: str | None,
        flt: models.Filter,
        limit: int,
        params: models.SearchParams | None,
    ) -> list[ChunkHit]:
        try:
            response = self._client.query_points(
                self._collection,
                query=query,
                using=using,
                query_filter=flt,
                limit=limit,
                search_params=params,
                with_payload=models.PayloadSelectorInclude(
                    include=RESULT_PAYLOAD_FIELDS
                ),
                with_vectors=False,
            )
        except Exception as error:
            self._fail(error)
        return [
            ChunkHit(UUID(str(point.id)), float(point.score), dict(point.payload or {}))
            for point in response.points
        ]

    @staticmethod
    def _fail(error: Exception) -> None:
        logger.warning("Qdrant request failed (%s).", type(error).__name__)
        raise VectorStoreError from None
