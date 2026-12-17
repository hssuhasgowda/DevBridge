import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.core.database_base import Base

VECTOR_STATES = ("pending", "synced")


class DocumentChunk(Base):
    """A chunk of a document and the identity of its vector point.

    The primary key is the stable chunk identity. It is derived from the
    document, the chunk content hash and the occurrence number (see
    ``chunk_identity``) and is also used as the vector point identifier, so a
    retry always addresses the same point.
    """

    __tablename__ = "document_chunks"

    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "content_hash",
            "occurrence",
            name="uq_document_chunks_document_hash_occurrence",
        ),
        CheckConstraint(
            "content_hash ~ '^[0-9a-f]{64}$'",
            name="chk_document_chunks_content_hash",
        ),
        CheckConstraint(
            "occurrence >= 0 AND chunk_index >= 0 AND token_count >= 1",
            name="chk_document_chunks_counts",
        ),
        CheckConstraint(
            "page_start >= 1 AND page_end >= page_start",
            name="chk_document_chunks_pages",
        ),
        CheckConstraint(
            "vector_state IN ('pending', 'synced')",
            name="chk_document_chunks_vector_state",
        ),
        CheckConstraint(
            "char_length(text) > 0",
            name="chk_document_chunks_text_not_empty",
        ),
        Index(
            "ix_document_chunks_document_index",
            "document_id",
            "chunk_index",
        ),
        # Chunks whose vector has not been confirmed; used by reconciliation.
        Index(
            "ix_document_chunks_pending",
            "document_id",
            postgresql_where=sql_text("vector_state = 'pending'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)

    document_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "documents.id",
            ondelete="RESTRICT",
            name="fk_document_chunks_document",
        ),
        nullable=False,
    )

    # The version that created or last rewrote this chunk row.
    document_version_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "document_versions.id",
            ondelete="RESTRICT",
            name="fk_document_chunks_version",
        ),
        nullable=False,
    )

    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    occurrence: Mapped[int] = mapped_column(Integer, nullable=False)

    # Position in the latest version. Not an identifier: it shifts when
    # content is inserted earlier in the document.
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)

    text: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)

    page_start: Mapped[int] = mapped_column(Integer, nullable=False)
    page_end: Mapped[int] = mapped_column(Integer, nullable=False)
    heading: Mapped[str | None] = mapped_column(String(500), nullable=True)

    embedding_model: Mapped[str] = mapped_column(String(200), nullable=False)

    vector_state: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
    )
