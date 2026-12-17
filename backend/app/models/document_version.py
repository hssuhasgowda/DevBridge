from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.core.database_base import Base

DOCUMENT_VERSION_STATUSES = ("pending", "processing", "completed", "failed")


class DocumentVersion(Base):
    """One ingested state of a document.

    ``completed`` means every PostgreSQL and vector-store change for the
    version has been applied. Only the ingestion service may set it.
    """

    __tablename__ = "document_versions"

    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "version_number",
            name="uq_document_versions_document_version",
        ),
        CheckConstraint(
            "version_number >= 1",
            name="chk_document_versions_version_number",
        ),
        CheckConstraint(
            "file_sha256 ~ '^[0-9a-f]{64}$'",
            name="chk_document_versions_file_sha256",
        ),
        CheckConstraint(
            "content_sha256 ~ '^[0-9a-f]{64}$'",
            name="chk_document_versions_content_sha256",
        ),
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="chk_document_versions_status",
        ),
        CheckConstraint(
            "status <> 'failed' OR error_code IS NOT NULL",
            name="chk_document_versions_failed_error",
        ),
        CheckConstraint(
            "(status = 'completed') = (completed_at IS NOT NULL)",
            name="chk_document_versions_completed_at",
        ),
        CheckConstraint(
            "page_count >= 1 AND extracted_char_count >= 0 "
            "AND chunk_count >= 0 AND embedding_dimension >= 1",
            name="chk_document_versions_counts",
        ),
        # Not unique: a document may return to earlier content (A, B, A), so
        # history keeps repeated hashes. Duplicate detection compares an upload
        # with the latest completed version only (see ``duplicates.py``).
        Index(
            "ix_document_versions_document_content",
            "document_id",
            "content_sha256",
        ),
        Index(
            "ix_document_versions_document_file",
            "document_id",
            "file_sha256",
        ),
        Index(
            "ix_document_versions_status_updated",
            "status",
            "updated_at",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(always=True),
        primary_key=True,
    )

    document_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "documents.id",
            ondelete="RESTRICT",
            name="fk_document_versions_document",
        ),
        nullable=False,
    )

    version_number: Mapped[int] = mapped_column(Integer, nullable=False)

    # SHA-256 of the uploaded bytes: detects byte-identical uploads.
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)

    # SHA-256 of the normalised extracted content: detects unchanged
    # content even when PDF metadata or representation changes.
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )

    # Stable machine-readable failure code; never an exception message.
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)

    page_count: Mapped[int] = mapped_column(Integer, nullable=False)
    extracted_char_count: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False)

    embedding_model: Mapped[str] = mapped_column(String(200), nullable=False)
    embedding_dimension: Mapped[int] = mapped_column(Integer, nullable=False)

    # Extractor name and version, pages without text and chunking settings.
    extraction_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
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

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
