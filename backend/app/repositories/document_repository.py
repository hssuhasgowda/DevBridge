from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, aliased

from backend.app.models import Document, DocumentChunk, DocumentVersion

INCOMPLETE_STATUSES = ("pending", "processing", "failed")


@dataclass(frozen=True)
class StoredChunk:
    """A chunk row as stored, with the number of its owning version."""

    id: UUID
    content_hash: str
    occurrence: int
    chunk_index: int
    text: str
    token_count: int
    page_start: int
    page_end: int
    heading: str | None
    embedding_model: str
    vector_state: str
    version_number: int


class DocumentRepository:
    """Database access for documents, versions and chunks.

    Like every repository it flushes but never commits; the Unit of Work
    owns the transaction.
    """

    def __init__(self, db: Session):
        self.db = db

    def get_active(self, document_id: int) -> Document | None:
        return self.db.scalar(
            select(Document).where(
                Document.id == document_id,
                Document.is_deleted.is_(False),
            )
        )

    def lock_active(self, document_id: int) -> Document | None:
        """Select an active document ``FOR UPDATE``.

        Concurrent claims and completions of the same document queue on
        this row lock until the holder's transaction ends.
        """

        return self.db.scalar(
            select(Document)
            .where(
                Document.id == document_id,
                Document.is_deleted.is_(False),
            )
            .with_for_update()
        )

    def find_active_id_by_source_key(
        self, project_id: int, source_key: str
    ) -> int | None:
        return self.db.scalar(
            select(Document.id).where(
                Document.project_id == project_id,
                Document.source_key == source_key,
                Document.is_deleted.is_(False),
            )
        )

    def add(
        self, project_id: int, source_name: str, source_key: str
    ) -> Document:
        document = Document(
            project_id=project_id,
            source_name=source_name,
            source_key=source_key,
        )
        self.db.add(document)
        self.db.flush()
        return document

    def latest_version(self, document_id: int) -> DocumentVersion | None:
        return self.db.scalar(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document_id)
            .order_by(DocumentVersion.version_number.desc())
            .limit(1)
        )

    def latest_completed_version(
        self, document_id: int
    ) -> DocumentVersion | None:
        return self.db.scalar(
            select(DocumentVersion)
            .where(
                DocumentVersion.document_id == document_id,
                DocumentVersion.status == "completed",
            )
            .order_by(DocumentVersion.version_number.desc())
            .limit(1)
        )

    def get_version(self, version_id: int) -> DocumentVersion | None:
        return self.db.get(DocumentVersion, version_id)

    def add_version(self, **values: Any) -> DocumentVersion:
        version = DocumentVersion(**values)
        self.db.add(version)
        self.db.flush()
        return version

    def stored_chunks(self, document_id: int) -> list[StoredChunk]:
        rows = self.db.execute(
            select(DocumentChunk, DocumentVersion.version_number)
            .join(
                DocumentVersion,
                DocumentVersion.id == DocumentChunk.document_version_id,
            )
            .where(DocumentChunk.document_id == document_id)
            .order_by(DocumentChunk.chunk_index)
        ).all()
        return [
            StoredChunk(
                id=chunk.id,
                content_hash=chunk.content_hash,
                occurrence=chunk.occurrence,
                chunk_index=chunk.chunk_index,
                text=chunk.text,
                token_count=chunk.token_count,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                heading=chunk.heading,
                embedding_model=chunk.embedding_model,
                vector_state=chunk.vector_state,
                version_number=version_number,
            )
            for chunk, version_number in rows
        ]

    def chunk_rows(self, document_id: int) -> dict[UUID, DocumentChunk]:
        rows = self.db.scalars(
            select(DocumentChunk).where(
                DocumentChunk.document_id == document_id
            )
        )
        return {row.id: row for row in rows}

    def add_chunks(self, chunks: Iterable[DocumentChunk]) -> None:
        self.db.add_all(chunks)
        self.db.flush()

    def delete_chunks(self, chunks: Iterable[DocumentChunk]) -> None:
        for chunk in chunks:
            self.db.delete(chunk)
        self.db.flush()

    def mark_chunks_synced(self, chunk_ids: Collection[UUID]) -> None:
        if not chunk_ids:
            return
        self.db.execute(
            update(DocumentChunk)
            .where(DocumentChunk.id.in_(list(chunk_ids)))
            .values(vector_state="synced")
        )

    def eligible_chunk_ids(
        self,
        chunk_ids: Collection[UUID],
        project_id: int,
        document_ids: Collection[int] | None = None,
    ) -> set[UUID]:
        """Which of these chunks may be shown in search results.

        A chunk is eligible when it is ``synced``, its document is active and
        in the project, and the document's newest version is ``completed``.
        A document mid-update (or mid-rebuild) is therefore hidden entirely
        rather than shown half-changed.
        """

        if not chunk_ids:
            return set()
        newest_completed = (
            select(DocumentVersion.id)
            .where(
                DocumentVersion.document_id == Document.id,
                DocumentVersion.version_number == Document.last_version_number,
                DocumentVersion.status == "completed",
            )
            .exists()
        )
        statement = (
            select(DocumentChunk.id)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.id.in_(list(chunk_ids)),
                DocumentChunk.vector_state == "synced",
                Document.is_deleted.is_(False),
                Document.project_id == project_id,
                newest_completed,
            )
        )
        if document_ids is not None:
            statement = statement.where(
                Document.id.in_(list(document_ids))
            )
        return set(self.db.scalars(statement))

    def active_document_ids(self) -> list[int]:
        return list(
            self.db.scalars(
                select(Document.id)
                .where(Document.is_deleted.is_(False))
                .order_by(Document.id)
            )
        )

    def mark_all_chunks_pending(
        self, document_id: int, embedding_model: str
    ) -> None:
        self.db.execute(
            update(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
            .values(vector_state="pending", embedding_model=embedding_model)
        )

    def documents_with_unfinished_versions(
        self, stale_before: datetime
    ) -> list[int]:
        """Documents whose newest version is incomplete and not leased."""

        other = aliased(DocumentVersion)
        newest_number = (
            select(func.max(other.version_number))
            .where(other.document_id == DocumentVersion.document_id)
            .scalar_subquery()
        )
        active_documents = select(Document.id).where(
            Document.is_deleted.is_(False)
        )
        return list(
            self.db.scalars(
                select(DocumentVersion.document_id).where(
                    DocumentVersion.version_number == newest_number,
                    DocumentVersion.status.in_(INCOMPLETE_STATUSES),
                    (DocumentVersion.status == "failed")
                    | (DocumentVersion.updated_at < stale_before),
                    DocumentVersion.document_id.in_(active_documents),
                )
            )
        )
