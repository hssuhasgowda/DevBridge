
import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi.testclient import TestClient

from backend.app.core.database import (
    Base,
    DATABASE_URL,
    get_db,
)

from backend.app.core.config import settings
from backend.app.main import app

# Import models so SQLAlchemy registers their tables
# in the shared Base metadata.
from backend.app.models import Project, ImplementationRecord


@pytest.fixture(scope="session")
def test_engine():
    """Create an engine connected only to the test database."""

    test_database_url = DATABASE_URL.set(
        database="devbridge_test_db"
    )

    engine = create_engine(
        test_database_url,
        pool_pre_ping=True,
    )

    # Create tables in the dedicated test database.
    Base.metadata.create_all(bind=engine)

    yield engine

    # Remove tables only from the test database.
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture
def db_session(test_engine):
    """Provide an isolated database session for each test."""

    connection = test_engine.connect()
    transaction = connection.begin()

    session = Session(
        bind=connection,
        autoflush=False,
        autocommit=False,
        join_transaction_mode="create_savepoint",
    )

    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def test_project(db_session):
    """Create a project for database tests."""

    project = Project(
        name="DevBridge Test Project",
        description="Project used for automated tests",
    )

    db_session.add(project)
    db_session.flush()

    return project


@pytest.fixture
def client(db_session, test_project, monkeypatch):
    """Provide a FastAPI client using the isolated test database."""

    # Use the project created in the current test transaction.
    monkeypatch.setattr(
        settings,
        "DEFAULT_PROJECT_ID",
        test_project.id,
    )

    # Override the application's database dependency.
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
