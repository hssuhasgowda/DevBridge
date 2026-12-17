from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.core.database_base import Base


class Document(Base):
    """A logical source document within a project.

    A document keeps its identity across uploads. Each distinct upload of
    changed content becomes a ``DocumentVersion``.
    """

    __tablename__ = "documents"

    __table_args__ = (
        CheckConstraint(
            """
            (is_deleted = FALSE AND deleted_at IS NULL AND deleted_by IS NULL)
            OR
            (is_deleted = TRUE AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)
            """,
            name="chk_documents_soft_delete",
        ),
        CheckConstraint(
            "last_version_number >= 0",
            name="chk_documents_last_version_number",
        ),
        CheckConstraint(
            "char_length(source_name) > 0 AND char_length(source_key) > 0",
            name="chk_documents_source_not_empty",
        ),
        # Active documents are unique per project and normalised filename.
        # Soft-deleted rows do not block re-creating the same name.
        Index(
            "uq_documents_project_source_key",
            "project_id",
            "source_key",
            unique=True,
            postgresql_where=text("is_deleted = false"),
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(always=True),
        primary_key=True,
    )

    project_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "projects.id",
            ondelete="RESTRICT",
            name="fk_documents_project",
        ),
        nullable=False,
    )

    # Sanitised display filename and its case-folded matching key.
    source_name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_key: Mapped[str] = mapped_column(String(255), nullable=False)

    # Highest version number allocated. Incremented under a row lock on the
    # document so concurrent uploads cannot allocate the same number.
    last_version_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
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

    is_deleted: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    deleted_by: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )
