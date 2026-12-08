import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import func, select

from backend.app.core.config import settings
from backend.app.models import Project

MIGRATION_PATH = (
    Path(__file__).resolve().parents[2]
    / "migrations"
    / "versions"
    / "8d937c4a16b1_seed_default_project.py"
)
MIGRATION_SPEC = importlib.util.spec_from_file_location(
    "seed_default_project_migration",
    MIGRATION_PATH,
)
assert MIGRATION_SPEC is not None
assert MIGRATION_SPEC.loader is not None
SEED_MIGRATION = importlib.util.module_from_spec(MIGRATION_SPEC)
MIGRATION_SPEC.loader.exec_module(SEED_MIGRATION)


def run_seed_migration(db_session):
    context = MigrationContext.configure(db_session.connection())
    with Operations.context(context):
        SEED_MIGRATION.upgrade()


def test_default_project_bootstrap_is_generated_and_preserves_existing_project(
    db_session,
):
    existing_project = Project(
        name="Existing Development Project",
        description="Existing project data must remain unchanged",
    )
    db_session.add(existing_project)
    db_session.flush()
    existing_project_id = existing_project.id

    run_seed_migration(db_session)

    default_project = db_session.scalar(
        select(Project).where(
            Project.name == settings.DEFAULT_PROJECT_NAME
        )
    )
    assert default_project is not None
    assert default_project.id != existing_project_id
    assert db_session.get(Project, existing_project_id).name == (
        "Existing Development Project"
    )


def test_default_project_bootstrap_is_idempotent(db_session):
    run_seed_migration(db_session)
    run_seed_migration(db_session)

    count = db_session.scalar(
        select(func.count())
        .select_from(Project)
        .where(Project.name == settings.DEFAULT_PROJECT_NAME)
    )
    assert count == 1


def test_seeded_project_name_matches_application_setting():
    assert SEED_MIGRATION.DEFAULT_PROJECT_NAME == settings.DEFAULT_PROJECT_NAME
