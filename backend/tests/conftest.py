
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.config import settings
from backend.app.core.database import (
    DATABASE_URL,
    Base,
    get_db,
)
from backend.app.main import app

# Import models so SQLAlchemy registers their tables
# in the shared Base metadata.
from backend.app.models import Project
from backend.tests.database_safety import (
    build_integration_test_database_url,
    build_test_database_url,
    create_integration_test_engine,
    create_test_schema,
    drop_test_schema,
    ensure_integration_test_url,
    ensure_integration_tests_may_skip,
    verify_integration_engine,
)


@pytest.fixture(scope="session")
def test_engine():
    """Create an engine connected only to the test database."""

    test_database_url = build_test_database_url(DATABASE_URL)

    engine = create_engine(
        test_database_url,
        pool_pre_ping=True,
    )

    schema_creation_started = False
    try:
        schema_creation_started = True
        create_test_schema(engine, Base.metadata)

        yield engine
    finally:
        try:
            if schema_creation_started:
                drop_test_schema(engine, Base.metadata)
        finally:
            engine.dispose()


@pytest.fixture
def db_connection(test_engine):
    """Provide one connection and rollback boundary per test."""

    connection = test_engine.connect()
    transaction = connection.begin()

    try:
        yield connection
    finally:
        transaction.rollback()
        connection.close()


@pytest.fixture
def db_session(db_connection):
    """Provide an isolated ORM session bound to the test connection."""

    session = Session(
        bind=db_connection,
        autoflush=False,
        autocommit=False,
        join_transaction_mode="create_savepoint",
    )

    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def test_project(db_session):
    """Create a project for database tests."""

    project = Project(
        name=settings.DEFAULT_PROJECT_NAME,
        description="Project used for automated tests",
    )

    db_session.add(project)
    db_session.flush()
    db_session.commit()

    return project


@pytest.fixture
def client(db_connection, test_project):
    """Provide a FastAPI client using the isolated test database."""

    # Override the application's database dependency.
    def override_get_db():
        request_session = Session(
            bind=db_connection,
            autoflush=False,
            autocommit=False,
            join_transaction_mode="create_savepoint",
        )
        try:
            yield request_session
        finally:
            request_session.close()

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture(scope="session")
def integration_session_factory():
    """Provide sessions only for an explicitly configured integration target."""

    configured_url = os.environ.get(
        "DEVBRIDGE_INTEGRATION_TEST_DATABASE_URL"
    )
    permitted_host = os.environ.get(
        "DEVBRIDGE_INTEGRATION_TEST_DB_HOST"
    )
    if not configured_url and not permitted_host:
        ensure_integration_tests_may_skip(
            os.environ.get("DEVBRIDGE_REQUIRE_INTEGRATION_TESTS")
        )
        pytest.skip(
            "Integration database configuration is not present; no "
            "connection was attempted."
        )
    if not configured_url or not permitted_host:
        raise RuntimeError(
            "Both DEVBRIDGE_INTEGRATION_TEST_DATABASE_URL and "
            "DEVBRIDGE_INTEGRATION_TEST_DB_HOST must be configured."
        )

    database_url = build_integration_test_database_url(
        configured_url,
        permitted_host,
    )
    if database_url is None:
        ensure_integration_tests_may_skip(
            os.environ.get("DEVBRIDGE_REQUIRE_INTEGRATION_TESTS")
        )
        pytest.skip(
            "Integration database configuration is not present; no "
            "connection was attempted."
        )
    engine = create_integration_test_engine(database_url, permitted_host)
    # Fails (and disposes the engine) unless the live connection reports
    # exactly devbridge_integration_test_db, before any session is returned.
    verify_integration_engine(engine)
    session_factory = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    def open_session():
        ensure_integration_test_url(
            database_url,
            os.environ.get("DEVBRIDGE_INTEGRATION_TEST_DB_HOST"),
        )
        return session_factory()

    try:
        yield open_session
    finally:
        engine.dispose()
