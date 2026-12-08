"""Seed the default project.

Revision ID: 8d937c4a16b1
Revises: 62bf70955f2d
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8d937c4a16b1"
down_revision: Union[str, Sequence[str], None] = "62bf70955f2d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


DEFAULT_PROJECT_NAME = "DevBridge Default Project"
DEFAULT_PROJECT_DESCRIPTION = "Default project for knowledge records."


def upgrade() -> None:
    """Create the default project once, using its generated identity."""

    op.execute(
        sa.text(
            """
            INSERT INTO projects (name, description)
            VALUES (:name, :description)
            ON CONFLICT (name) DO NOTHING
            """
        ).bindparams(
            name=DEFAULT_PROJECT_NAME,
            description=DEFAULT_PROJECT_DESCRIPTION,
        )
    )


def downgrade() -> None:
    """Keep the seeded project to avoid deleting data or breaking references."""
