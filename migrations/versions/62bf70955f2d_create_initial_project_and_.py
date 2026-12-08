
"""Create initial project and implementation tables.

Revision ID: 62bf70955f2d
Revises:
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# Revision identifiers.
revision: str = "62bf70955f2d"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create the initial DevBridge database schema."""

    # Create the parent table first.
    op.create_table(
        "projects",
        sa.Column(
            "id",
            sa.BigInteger(),
            sa.Identity(always=True),
            primary_key=True,
        ),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "is_deleted",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "deleted_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "deleted_by",
            sa.String(length=150),
            nullable=True,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_projects_name"),
        sa.CheckConstraint(
            """
            (is_deleted = FALSE AND deleted_at IS NULL AND deleted_by IS NULL)
            OR
            (is_deleted = TRUE AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)
            """,
            name="chk_projects_soft_delete",
        ),
    )

    # Create the child table after its parent.
    op.create_table(
        "implementation_records",
        sa.Column(
            "id",
            sa.BigInteger(),
            sa.Identity(always=True),
            primary_key=True,
        ),
        sa.Column("project_id", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(length=150), nullable=False),
        sa.Column("technology", sa.String(length=50), nullable=False),
        sa.Column("module", sa.String(length=100), nullable=False),
        sa.Column("problem", sa.Text(), nullable=False),
        sa.Column("solution", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "is_deleted",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "deleted_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "deleted_by",
            sa.String(length=150),
            nullable=True,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_implementation_records_project",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            """
            (is_deleted = FALSE AND deleted_at IS NULL AND deleted_by IS NULL)
            OR
            (is_deleted = TRUE AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)
            """,
            name="chk_implementation_records_soft_delete",
        ),
    )


def downgrade() -> None:
    """Remove the initial DevBridge database schema."""

    # Drop the child table before the parent.
    op.drop_table("implementation_records")
    op.drop_table("projects")
