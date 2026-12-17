import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from backend.app.core.config import settings
from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.models import Document, DocumentChunk, DocumentVersion
from backend.app.repositories.document_repository import StoredChunk
from backend.app.services.exceptions import DefaultProjectNotFoundError
from backend.app.services.ingestion.chunk_diff import (
    ChunkPlan,
    desired_chunks,
    plan_chunks,
)
from backend.app.services.ingestion.duplicates import (
    CurrentVersion,
    UploadDecision,
    decide_upload,
)
from backend.app.services.ingestion.embedding import Embedder
from backend.app.services.ingestion.errors import (
    AmbiguousDocumentError,
    ConcurrentIngestionError,
    DocumentNameMismatchError,
    DocumentNotFoundError,
    IngestionBusyError,
    IngestionError,
)
from backend.app.services.ingestion.filenames import SanitisedFilename
from backend.app.services.ingestion.preparation import PreparedDocument
from backend.app.services.ingestion.upload import ValidatedUpload
from backend.app.services.ingestion.vector_store import (
    VectorPoint,
    VectorStore,
)
from backend.app.services.retrieval.bm25 import encode_document
from backend.app.services.retrieval.identifiers import extract_identifiers

logger = logging.getLogger(__name__)


class IngestionGate:
    """Limits how many requests run at once in this process.

    Extraction, embedding and reranking are CPU-heavy, so excess requests
    fail fast with ``busy_error`` instead of queueing without bound.
    """

    def __init__(
        self,
        max_concurrent: int,
        busy_error: type[Exception] = IngestionBusyError,
    ) -> None:
        if max_concurrent < 1:
            raise ValueError("max_concurrent must be at least 1.")
        self._slots = threading.BoundedSemaphore(max_concurrent)
        self._busy_error = busy_error

    @contextmanager
    def slot(self) -> Iterator[None]:
        if not self._slots.acquire(blocking=False):
            raise self._busy_error
        try:
            yield
        finally:
            self._slots.release()


@dataclass(frozen=True)
class IngestionOutcome:
    """What an ingestion or reconciliation did.

    ``status`` is ``completed`` (vectors and metadata agree) or
    ``unchanged`` (nothing needed doing). ``embedded`` counts chunks that
    were embedded in this call; ``reused`` counts chunks whose existing
    vectors were kept; ``deleted`` counts obsolete vectors removed.
    """

    document_id: int
    version_number: int | None
    status: str
    decision: UploadDecision | None
    chunk_count: int
    embedded: int
    reused: int
    deleted: int


@dataclass(frozen=True)
class _Claim:
    document_id: int
    version_id: int | None
    version_number: int | None
    decision: UploadDecision
    unchanged: bool
    chunk_count: int


@dataclass(frozen=True)
class _SyncStats:
    live: int
    embedded: int
    deleted: int
    version_number: int


class DocumentIngestionService:
    """Embeds prepared chunks and keeps PostgreSQL and Qdrant in step.

    PostgreSQL and Qdrant share no transaction, so an ingestion runs in
    three steps:

    1. Claim (one transaction, document row locked). Record the new version
       as ``processing`` and bring the chunk rows up to date: new chunks are
       inserted as ``pending``, unchanged ones keep their ``synced`` state,
       removed ones are deleted. Then commit.
    2. Synchronise (no lock held). Embed the ``pending`` chunks, upsert
       them, refresh every live point's metadata and delete the document's
       points that no live chunk owns. All of this is idempotent.
    3. Complete (one transaction, document row locked). Mark the chunks
       ``synced`` and the version ``completed``.

    A failure leaves the version ``processing`` or ``failed`` and the
    chunks ``pending``, so repeating the upload or calling ``reconcile``
    finishes the work from the stored chunk text. A version is never
    ``completed`` while step 2 is unfinished.
    """

    def __init__(
        self,
        uow: SqlAlchemyUnitOfWork,
        embedder: Embedder,
        store: VectorStore,
        *,
        prepare: Callable[[ValidatedUpload], PreparedDocument] | None = None,
        gate: IngestionGate | None = None,
        lease_seconds: int = settings.INGEST_LEASE_SECONDS,
    ) -> None:
        self.uow = uow
        self._embedder = embedder
        self._store = store
        self._prepare = prepare
        self._gate = gate or IngestionGate(settings.INGEST_MAX_CONCURRENT)
        self._lease = timedelta(seconds=lease_seconds)

    # -- public API ---------------------------------------------------

    def ingest(
        self, upload: ValidatedUpload, document_id: int | None = None
    ) -> IngestionOutcome:
        """Run the full pipeline for one validated PDF upload."""

        if self._prepare is None:
            raise RuntimeError("No document preparation step configured.")
        with self._gate.slot():
            prepared = self._prepare(upload)
            return self.ingest_prepared(
                upload.filename, prepared, document_id=document_id
            )

    def ingest_prepared(
        self,
        filename: SanitisedFilename,
        prepared: PreparedDocument,
        *,
        document_id: int | None = None,
        project_id: int | None = None,
    ) -> IngestionOutcome:
        """Store an already prepared document (everything after chunking)."""

        try:
            claim = self._claim(filename, prepared, document_id, project_id)
        except IntegrityError:
            # Two uploads created the same new document at once.
            raise ConcurrentIngestionError from None
        if claim.unchanged:
            return IngestionOutcome(
                document_id=claim.document_id,
                version_number=claim.version_number,
                status="unchanged",
                decision=claim.decision,
                chunk_count=claim.chunk_count,
                embedded=0,
                reused=claim.chunk_count,
                deleted=0,
            )
        if claim.version_id is None:
            raise RuntimeError("A changed document must have a version.")
        stats = self._run(claim.document_id, claim.version_id, finalise=True)
        return IngestionOutcome(
            document_id=claim.document_id,
            version_number=stats.version_number,
            status="completed",
            decision=claim.decision,
            chunk_count=stats.live,
            embedded=stats.embedded,
            reused=stats.live - stats.embedded,
            deleted=stats.deleted,
        )

    def reconcile(self, document_id: int) -> IngestionOutcome:
        """Finish or verify a document's synchronisation from stored state.

        An unfinished newest version is resumed (embedding only the chunks
        that are still ``pending``). For a completed version it re-checks
        the vector store: it repairs payloads and removes stray points.
        """

        with self._gate.slot():
            with self.uow.transaction():
                document = self.uow.documents.lock_active(document_id)
                if document is None:
                    raise DocumentNotFoundError
                latest = self.uow.documents.latest_version(document_id)
                if latest is None:
                    raise DocumentNotFoundError
                finalise = latest.status != "completed"
                if finalise:
                    if latest.status in ("pending", "processing"):
                        self._require_expired_lease(latest)
                    latest.status = "processing"
                    latest.error_code = None
                    latest.updated_at = func.current_timestamp()
                version_id = latest.id
            stats = self._run(document_id, version_id, finalise=finalise)
        return IngestionOutcome(
            document_id=document_id,
            version_number=stats.version_number,
            status="completed",
            decision=None,
            chunk_count=stats.live,
            embedded=stats.embedded,
            reused=stats.live - stats.embedded,
            deleted=stats.deleted,
        )

    def rebuild_vectors(self, document_id: int) -> IngestionOutcome:
        """Re-embed and re-store every chunk of a document from stored text.

        Use after pointing ``QDRANT_COLLECTION`` at a new collection (for
        example one created with a BM25 vector) or after changing the
        embedding model. The document is hidden from search until it
        finishes, because its newest version is ``processing`` meanwhile; a
        failure leaves it resumable with ``reconcile``.
        """

        with self._gate.slot():
            with self.uow.transaction():
                document = self.uow.documents.lock_active(document_id)
                latest = (
                    self.uow.documents.latest_version(document_id)
                    if document is not None
                    else None
                )
                if document is None or latest is None:
                    raise DocumentNotFoundError
                if latest.status in ("pending", "processing"):
                    self._require_expired_lease(latest)
                self.uow.documents.mark_all_chunks_pending(
                    document_id, self._embedder.model_name
                )
                latest.status = "processing"
                latest.error_code = None
                latest.completed_at = None
                latest.embedding_model = self._embedder.model_name
                latest.embedding_dimension = self._embedder.dimension
                latest.updated_at = func.current_timestamp()
                version_id = latest.id
            stats = self._run(document_id, version_id, finalise=True)
        return IngestionOutcome(
            document_id=document_id,
            version_number=stats.version_number,
            status="completed",
            decision=None,
            chunk_count=stats.live,
            embedded=stats.embedded,
            reused=stats.live - stats.embedded,
            deleted=stats.deleted,
        )

    def rebuild_all_vectors(self) -> dict[int, str]:
        """``rebuild_vectors`` for every active document; per-document result."""

        with self.uow.transaction():
            document_ids = self.uow.documents.active_document_ids()
        results: dict[int, str] = {}
        for document_id in document_ids:
            try:
                results[document_id] = self.rebuild_vectors(document_id).status
            except IngestionError as error:
                results[document_id] = error.code
        return results

    def reconcile_unfinished(self) -> dict[int, str]:
        """Reconcile every document whose newest version is unfinished.

        Returns each document's resulting status or the failure code.
        """

        stale_before = datetime.now(UTC) - self._lease
        with self.uow.transaction():
            document_ids = self.uow.documents.documents_with_unfinished_versions(
                stale_before
            )
        results: dict[int, str] = {}
        for document_id in document_ids:
            try:
                results[document_id] = self.reconcile(document_id).status
            except IngestionError as error:
                results[document_id] = error.code
        return results

    # -- step 1: claim ------------------------------------------------

    def _claim(
        self,
        filename: SanitisedFilename,
        prepared: PreparedDocument,
        document_id: int | None,
        project_id: int | None,
    ) -> _Claim:
        documents = self.uow.documents
        with self.uow.transaction():
            if project_id is None:
                project_id = self.uow.projects.get_active_id_by_name(
                    settings.DEFAULT_PROJECT_NAME
                )
                if project_id is None:
                    raise DefaultProjectNotFoundError
            document = self._resolve_document(
                project_id, filename, document_id
            )

            latest = documents.latest_version(document.id)
            if latest is not None and latest.status in ("pending", "processing"):
                self._require_expired_lease(latest)

            completed = documents.latest_completed_version(document.id)
            decision = decide_upload(
                (
                    CurrentVersion(
                        completed.version_number,
                        completed.file_sha256,
                        completed.content_sha256,
                    )
                    if completed
                    else None
                ),
                file_sha256=prepared.file_sha256,
                content_sha256=prepared.content_sha256,
            )

            if (
                latest is not None
                and latest.status == "completed"
                and not decision.creates_version
            ):
                return _Claim(
                    document_id=document.id,
                    version_id=None,
                    version_number=latest.version_number,
                    decision=decision,
                    unchanged=True,
                    chunk_count=latest.chunk_count,
                )

            # Unfinished older versions may have left chunk rows behind, so
            # the diff below runs against whatever is stored.
            resumed = (
                latest
                if latest is not None
                and latest.status != "completed"
                and latest.content_sha256 == prepared.content_sha256
                else None
            )
            if (
                latest is not None
                and latest.status in ("pending", "processing")
                and resumed is None
            ):
                latest.status = "failed"
                latest.error_code = "superseded"
            if not decision.creates_version:
                decision = UploadDecision.NEW_VERSION

            version = (
                self._resume_version(resumed, prepared)
                if resumed is not None
                else self._new_version(document, prepared)
            )
            self._apply_plan(document, version, prepared)
            return _Claim(
                document_id=document.id,
                version_id=version.id,
                version_number=version.version_number,
                decision=decision,
                unchanged=False,
                chunk_count=len(prepared.chunks),
            )

    def _resolve_document(
        self,
        project_id: int,
        filename: SanitisedFilename,
        document_id: int | None,
    ) -> Document:
        documents = self.uow.documents
        if document_id is not None:
            document = documents.lock_active(document_id)
            if document is None or document.project_id != project_id:
                raise DocumentNotFoundError
            if document.source_key != filename.source_key:
                raise DocumentNameMismatchError
            return document

        existing_id = documents.find_active_id_by_source_key(
            project_id, filename.source_key
        )
        if existing_id is None:
            return documents.add(
                project_id, filename.display_name, filename.source_key
            )
        document = documents.lock_active(existing_id)
        if document is None:
            raise ConcurrentIngestionError
        if document.source_name != filename.display_name:
            # Same key only after casefolding or Unicode normalisation: never
            # update a document the caller did not name exactly.
            raise AmbiguousDocumentError
        return document

    def _require_expired_lease(self, version: DocumentVersion) -> None:
        if datetime.now(UTC) - version.updated_at < self._lease:
            raise ConcurrentIngestionError

    def _new_version(
        self, document: Document, prepared: PreparedDocument
    ) -> DocumentVersion:
        document.last_version_number += 1
        return self.uow.documents.add_version(
            document_id=document.id,
            version_number=document.last_version_number,
            status="processing",
            **self._version_values(prepared),
        )

    def _resume_version(
        self, version: DocumentVersion, prepared: PreparedDocument
    ) -> DocumentVersion:
        for name, value in self._version_values(prepared).items():
            setattr(version, name, value)
        version.status = "processing"
        version.error_code = None
        version.updated_at = func.current_timestamp()
        self.uow.session.flush()
        return version

    def _version_values(self, prepared: PreparedDocument) -> dict[str, Any]:
        return {
            "file_sha256": prepared.file_sha256,
            "content_sha256": prepared.content_sha256,
            "page_count": prepared.page_count,
            "extracted_char_count": prepared.extracted_char_count,
            "chunk_count": len(prepared.chunks),
            "embedding_model": self._embedder.model_name,
            "embedding_dimension": self._embedder.dimension,
            "extraction_metadata": prepared.extraction_metadata,
        }

    def _apply_plan(
        self,
        document: Document,
        version: DocumentVersion,
        prepared: PreparedDocument,
    ) -> ChunkPlan:
        documents = self.uow.documents
        rows = documents.chunk_rows(document.id)
        stored = {
            row_id: StoredChunk(
                id=row_id,
                content_hash=row.content_hash,
                occurrence=row.occurrence,
                chunk_index=row.chunk_index,
                text=row.text,
                token_count=row.token_count,
                page_start=row.page_start,
                page_end=row.page_end,
                heading=row.heading,
                embedding_model=row.embedding_model,
                vector_state=row.vector_state,
                version_number=0,
            )
            for row_id, row in rows.items()
        }
        model = self._embedder.model_name
        plan = plan_chunks(
            desired_chunks(document.id, prepared.chunks), stored, model
        )

        documents.delete_chunks(rows[chunk_id] for chunk_id in plan.remove)
        for item in plan.keep:
            row = rows[item.id]
            row.document_version_id = version.id
            row.chunk_index = item.chunk.chunk_index
            row.page_start = item.chunk.page_start
            row.page_end = item.chunk.page_end
            row.heading = item.chunk.heading
            if item.id in plan.stale:
                row.embedding_model = model
                row.vector_state = "pending"
        documents.add_chunks(
            DocumentChunk(
                id=item.id,
                document_id=document.id,
                document_version_id=version.id,
                content_hash=item.chunk.content_hash,
                occurrence=item.chunk.occurrence,
                chunk_index=item.chunk.chunk_index,
                text=item.chunk.text,
                token_count=item.chunk.token_count,
                page_start=item.chunk.page_start,
                page_end=item.chunk.page_end,
                heading=item.chunk.heading,
                embedding_model=model,
                vector_state="pending",
            )
            for item in plan.add
        )
        return plan

    # -- steps 2 and 3: synchronise and complete ----------------------

    def _run(
        self, document_id: int, version_id: int, *, finalise: bool
    ) -> _SyncStats:
        try:
            return self._synchronise(document_id, version_id, finalise)
        except ConcurrentIngestionError:
            raise
        except IngestionError as error:
            self._mark_failed(version_id, error.code)
            raise
        except Exception:
            self._mark_failed(version_id, "internal_error")
            raise

    def _synchronise(
        self, document_id: int, version_id: int, finalise: bool
    ) -> _SyncStats:
        with self.uow.transaction():
            document = self.uow.documents.get_active(document_id)
            if document is None:
                raise DocumentNotFoundError
            chunks = self.uow.documents.stored_chunks(document_id)
            project_id = document.project_id
            document_name = document.source_name
            version = self.uow.documents.get_version(version_id)
            if version is None:
                raise DocumentNotFoundError
            version_number = version.version_number

        def payload(chunk: StoredChunk) -> dict[str, Any]:
            return {
                "project_id": project_id,
                "document_id": document_id,
                "document_name": document_name,
                "chunk_id": str(chunk.id),
                "document_version": version_number,
                "content_hash": chunk.content_hash,
                "occurrence": chunk.occurrence,
                "chunk_index": chunk.chunk_index,
                "page_start": chunk.page_start,
                "page_end": chunk.page_end,
                "heading": chunk.heading,
                "text": chunk.text,
                "embedding_model": chunk.embedding_model,
                # Exact-match keys for ticket lookup: those in the chunk
                # text plus those in the document's name.
                "identifiers": sorted(
                    set(extract_identifiers(chunk.text))
                    | set(extract_identifiers(document_name))
                ),
            }

        def sparse(chunk: StoredChunk):
            # The document name joins the BM25 text so title words match.
            return encode_document(f"{document_name}\n{chunk.text}")

        self._store.ensure_collection()

        pending = [c for c in chunks if c.vector_state == "pending"]
        if pending:
            vectors = self._embedder.embed_documents([c.text for c in pending])
            self._store.upsert(
                [
                    VectorPoint(chunk.id, vector, payload(chunk), sparse(chunk))
                    for chunk, vector in zip(pending, vectors, strict=True)
                ]
            )
        synced = [c for c in chunks if c.vector_state == "synced"]
        self._store.set_payloads({c.id: payload(c) for c in synced})
        # Also (re)writes BM25 vectors, so reconcile backfills points that
        # were stored before hybrid search existed.
        self._store.set_sparse_vectors({c.id: sparse(c) for c in synced})

        live_ids = {c.id for c in chunks}
        orphans = self._store.document_point_ids(document_id) - live_ids
        if orphans:
            self._store.delete(orphans)

        if finalise:
            self._complete(document_id, version_id, pending, len(chunks))
        return _SyncStats(
            live=len(chunks),
            embedded=len(pending),
            deleted=len(orphans),
            version_number=version_number,
        )

    def _complete(
        self,
        document_id: int,
        version_id: int,
        synced: list[StoredChunk],
        chunk_count: int,
    ) -> None:
        with self.uow.transaction():
            if self.uow.documents.lock_active(document_id) is None:
                raise DocumentNotFoundError
            version = self.uow.documents.get_version(version_id)
            if version is None or version.status != "processing":
                # Another request took the lease over (it was marked
                # ``failed`` as superseded): leave the newer work alone.
                raise ConcurrentIngestionError
            self.uow.documents.mark_chunks_synced(
                {chunk.id for chunk in synced}
            )
            version.status = "completed"
            version.completed_at = datetime.now(UTC)
            version.chunk_count = chunk_count

    def _mark_failed(self, version_id: int, error_code: str) -> None:
        try:
            with self.uow.transaction():
                version = self.uow.documents.get_version(version_id)
                if version is not None and version.status == "processing":
                    version.status = "failed"
                    version.error_code = error_code[:64]
        except Exception as error:
            # The original failure is what the caller needs to see.
            logger.error(
                "Could not record a failed ingestion (%s).",
                type(error).__name__,
            )
