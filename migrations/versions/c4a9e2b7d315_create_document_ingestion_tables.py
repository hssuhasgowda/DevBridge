"""Create document ingestion tables.

Revision ID: c4a9e2b7d315
Revises: 8d937c4a16b1
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# Revision identifiers.
revision: str = "c4a9e2b7d315"
down_revision: Union[str, Sequence[str], None] = "8d937c4a16b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _timestamp_column(name: str) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.text("CURRENT_TIMESTAMP"),
        nullable=False,
    )


def upgrade() -> None:
    """Create documents, document versions and document chunks."""

    op.create_table(
        "documents",
        sa.Column(
            "id",
            sa.BigInteger(),
            sa.Identity(always=True),
            primary_key=True,
        ),
        sa.Column("project_id", sa.BigInteger(), nullable=False),
        sa.Column("source_name", sa.String(length=255), nullable=False),
        sa.Column("source_key", sa.String(length=255), nullable=False),
        sa.Column(
            "last_version_number",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        _timestamp_column("created_at"),
        _timestamp_column("updated_at"),
        sa.Column(
            "is_deleted",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.String(length=150), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_documents_project",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            """
            (is_deleted = FALSE AND deleted_at IS NULL AND deleted_by IS NULL)
            OR
            (is_deleted = TRUE AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)
            """,
            name="chk_documents_soft_delete",
        ),
        sa.CheckConstraint(
            "last_version_number >= 0",
            name="chk_documents_last_version_number",
        ),
        sa.CheckConstraint(
            "char_length(source_name) > 0 AND char_length(source_key) > 0",
            name="chk_documents_source_not_empty",
        ),
    )
    op.create_index(
        "uq_documents_project_source_key",
        "documents",
        ["project_id", "source_key"],
        unique=True,
        postgresql_where=sa.text("is_deleted = false"),
    )

    op.create_table(
        "document_versions",
        sa.Column(
            "id",
            sa.BigInteger(),
            sa.Identity(always=True),
            primary_key=True,
        ),
        sa.Column("document_id", sa.BigInteger(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("extracted_char_count", sa.Integer(), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("embedding_model", sa.String(length=200), nullable=False),
        sa.Column("embedding_dimension", sa.Integer(), nullable=False),
        sa.Column(
            "extraction_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        _timestamp_column("created_at"),
        _timestamp_column("updated_at"),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_document_versions_document",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "document_id",
            "version_number",
            name="uq_document_versions_document_version",
        ),
        sa.CheckConstraint(
            "version_number >= 1",
            name="chk_document_versions_version_number",
        ),
        sa.CheckConstraint(
            "file_sha256 ~ '^[0-9a-f]{64}$'",
            name="chk_document_versions_file_sha256",
        ),
        sa.CheckConstraint(
            "content_sha256 ~ '^[0-9a-f]{64}$'",
            name="chk_document_versions_content_sha256",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="chk_document_versions_status",
        ),
        sa.CheckConstraint(
            "status <> 'failed' OR error_code IS NOT NULL",
            name="chk_document_versions_failed_error",
        ),
        sa.CheckConstraint(
            "(status = 'completed') = (completed_at IS NOT NULL)",
            name="chk_document_versions_completed_at",
        ),
        sa.CheckConstraint(
            "page_count >= 1 AND extracted_char_count >= 0 "
            "AND chunk_count >= 0 AND embedding_dimension >= 1",
            name="chk_document_versions_counts",
        ),
    )
    op.create_index(
        "ix_document_versions_document_content",
        "document_versions",
        ["document_id", "content_sha256"],
    )
    op.create_index(
        "ix_document_versions_document_file",
        "document_versions",
        ["document_id", "file_sha256"],
    )
    op.create_index(
        "ix_document_versions_status_updated",
        "document_versions",
        ["status", "updated_at"],
    )

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.BigInteger(), nullable=False),
        sa.Column("document_version_id", sa.BigInteger(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("occurrence", sa.Integer(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("page_start", sa.Integer(), nullable=False),
        sa.Column("page_end", sa.Integer(), nullable=False),
        sa.Column("heading", sa.String(length=500), nullable=True),
        sa.Column("embedding_model", sa.String(length=200), nullable=False),
        sa.Column(
            "vector_state",
            sa.String(length=20),
            server_default="pending",
            nullable=False,
        ),
        _timestamp_column("created_at"),
        _timestamp_column("updated_at"),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_document_chunks_document",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["document_version_id"],
            ["document_versions.id"],
            name="fk_document_chunks_version",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "document_id",
            "content_hash",
            "occurrence",
            name="uq_document_chunks_document_hash_occurrence",
        ),
        sa.CheckConstraint(
            "content_hash ~ '^[0-9a-f]{64}$'",
            name="chk_document_chunks_content_hash",
        ),
        sa.CheckConstraint(
            "occurrence >= 0 AND chunk_index >= 0 AND token_count >= 1",
            name="chk_document_chunks_counts",
        ),
        sa.CheckConstraint(
            "page_start >= 1 AND page_end >= page_start",
            name="chk_document_chunks_pages",
        ),
        sa.CheckConstraint(
            "vector_state IN ('pending', 'synced')",
            name="chk_document_chunks_vector_state",
        ),
        sa.CheckConstraint(
            "char_length(text) > 0",
            name="chk_document_chunks_text_not_empty",
        ),
    )
    op.create_index(
        "ix_document_chunks_document_index",
        "document_chunks",
        ["document_id", "chunk_index"],
    )
    op.create_index(
        "ix_document_chunks_pending",
        "document_chunks",
        ["document_id"],
        postgresql_where=sa.text("vector_state = 'pending'"),
    )


def downgrade() -> None:
    """Remove the document ingestion tables and all data in them."""

    # Drop children before their parents. Dropping a table drops its indexes.
    op.drop_table("document_chunks")
    op.drop_table("document_versions")
    op.drop_table("documents")
