import contextlib
import os
from collections.abc import Callable, Iterable
from typing import Any

import pytest
from sqlalchemy import URL, create_engine, event, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sqlalchemy.schema import MetaData

TEST_DATABASE_NAME = "devbridge_test_db"
INTEGRATION_TEST_DATABASE_NAME = "devbridge_integration_test_db"
MIGRATION_TEST_DATABASE_NAME = "devbridge_migration_test_db"
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
INTEGRATION_LOOPBACK_HOSTS = LOOPBACK_HOSTS
# Process-level libpq variables that can redirect a connection even when the
# validated URL names localhost. Their mere presence (even empty) is refused.
UNSAFE_POSTGRES_ENV_VARS = (
    "PGHOSTADDR",
    "PGSERVICE",
    "PGSERVICEFILE",
    "PGSYSCONFDIR",
    "PGOPTIONS",
    "PGHOST",
)


def ensure_no_postgres_routing_environment(environ: Any = None) -> None:
    """Refuse to proceed when a connection-routing variable is present.

    Presence is checked, not truthiness. Only variable names appear in the
    error, never values, and the environment is never modified.
    """

    source = os.environ if environ is None else environ
    present = [name for name in UNSAFE_POSTGRES_ENV_VARS if name in source]
    if present:
        raise RuntimeError(
            "Refusing database operation: the process environment sets "
            f"{', '.join(present)}, which can redirect PostgreSQL "
            "connections. Unset it before running database tests."
        )
PROJECTS_NAME_CONSTRAINT = "uq_projects_name"
UNIQUE_VIOLATION_SQLSTATE = "23505"
TEST_DATABASE_HOST = os.environ.get(
    "DEVBRIDGE_TEST_DB_HOST",
    "localhost",
).strip()


def build_test_database_url(database_url: URL) -> URL:
    """Keep the configured host and credentials while selecting the test DB."""

    return database_url.set(database=TEST_DATABASE_NAME)


def ensure_test_database_target(
    database_name: str | None,
    database_host: str | None,
) -> None:
    """Require the dedicated test database on the explicitly permitted host."""

    if database_name != TEST_DATABASE_NAME:
        raise RuntimeError(
            "Refusing test database schema operations: database name must be "
            f"{TEST_DATABASE_NAME!r}."
        )
    if not TEST_DATABASE_HOST or database_host != TEST_DATABASE_HOST:
        raise RuntimeError(
            "Refusing test database schema operations: database host must "
            "match DEVBRIDGE_TEST_DB_HOST (default: localhost)."
        )
    # Matching operator-supplied values prove consistency, not safety.
    if database_host not in LOOPBACK_HOSTS:
        raise RuntimeError(
            "Refusing test database schema operations: the database host "
            "must be a loopback host (localhost, 127.0.0.1 or ::1)."
        )


def ensure_live_test_database(connection: Any) -> None:
    """Verify the live connection reaches exactly the ordinary test database."""

    url_database = connection.engine.url.database
    try:
        actual_database = connection.execute(
            text("SELECT current_database()")
        ).scalar_one()
    except SQLAlchemyError as error:
        raise RuntimeError(
            "Could not verify the connected test database "
            f"({type(error).__name__})."
        ) from None

    if (
        actual_database != TEST_DATABASE_NAME
        or actual_database != url_database
    ):
        raise RuntimeError(
            "Refusing test database schema operations: connected database "
            "does not match the required test database and configured URL."
        )


def create_test_schema(engine: Engine, metadata: MetaData) -> None:
    """Create the schema on a connection whose identity was just verified."""

    ensure_test_database_target(
        engine.url.database,
        engine.url.host,
    )
    ensure_no_postgres_routing_environment()
    with engine.begin() as connection:
        ensure_live_test_database(connection)
        metadata.create_all(bind=connection)


def drop_test_schema(engine: Engine, metadata: MetaData) -> None:
    """Drop the schema on a connection whose identity was just verified."""

    ensure_test_database_target(
        engine.url.database,
        engine.url.host,
    )
    ensure_no_postgres_routing_environment()
    with engine.begin() as connection:
        ensure_live_test_database(connection)
        metadata.drop_all(bind=connection)


def ensure_integration_tests_may_skip(require_value: str | None) -> None:
    """Fail instead of skipping when integration tests are required (CI)."""

    if require_value == "1":
        pytest.fail(
            "Integration tests are required by "
            "DEVBRIDGE_REQUIRE_INTEGRATION_TESTS=1 but "
            "DEVBRIDGE_INTEGRATION_TEST_DATABASE_URL and "
            "DEVBRIDGE_INTEGRATION_TEST_DB_HOST are not configured.",
            pytrace=False,
        )


def build_integration_test_database_url(
    configured_url: str | None,
    permitted_host: str | None,
) -> URL | None:
    """Parse and validate explicit integration-test configuration.

    Returns ``None`` only when both settings are absent. A partial
    configuration is an error and never falls back to another database.
    """

    if not configured_url and not permitted_host:
        return None
    if not configured_url or not permitted_host:
        raise RuntimeError(
            "Both DEVBRIDGE_INTEGRATION_TEST_DATABASE_URL and "
            "DEVBRIDGE_INTEGRATION_TEST_DB_HOST must be configured."
        )

    try:
        database_url = make_url(configured_url)
    except (ArgumentError, TypeError, ValueError):
        raise RuntimeError(
            "Refusing integration tests: the configured database URL is "
            "invalid."
        ) from None

    ensure_integration_test_url(database_url, permitted_host)
    return database_url


def ensure_integration_test_database_target(
    database_name: str | None,
    database_host: str | None,
    permitted_host: str | None,
) -> None:
    """Require the dedicated integration database on its explicit host."""

    if database_name != INTEGRATION_TEST_DATABASE_NAME:
        raise RuntimeError(
            "Refusing integration tests: database name must be "
            "devbridge_integration_test_db."
        )
    if not permitted_host or database_host != permitted_host:
        raise RuntimeError(
            "Refusing integration tests: database host must match "
            "DEVBRIDGE_INTEGRATION_TEST_DB_HOST."
        )
    # Two matching operator-supplied values prove consistency, not safety, so
    # the integration target must also be a loopback host (including the
    # GitHub Actions service container, which is reached on localhost).
    if database_host not in INTEGRATION_LOOPBACK_HOSTS:
        raise RuntimeError(
            "Refusing integration tests: the database host must be a "
            "loopback host (localhost, 127.0.0.1 or ::1)."
        )


def ensure_integration_test_url(
    database_url: URL,
    permitted_host: str | None,
) -> None:
    """Validate all URL fields that can affect the integration target."""

    ensure_integration_test_database_target(
        database_url.database,
        database_url.host,
        permitted_host,
    )
    if database_url.query:
        raise RuntimeError(
            "Refusing integration tests: query parameters are not permitted "
            "in the database URL."
        )
    if database_url.drivername != "postgresql+psycopg":
        raise RuntimeError(
            "Refusing integration tests: the database driver must be "
            "postgresql+psycopg."
        )


def ensure_new_integration_connection(
    dbapi_connection: Any,
    connection_record: Any = None,
) -> None:
    """Pool ``connect`` hook: verify each new physical connection's database.

    Runs once per newly created DBAPI connection (including reconnects after a
    pool invalidation), never per query or per checkout. A failure closes the
    connection before it can be used and never exposes connection details.
    """

    try:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("SELECT current_database()")
            row = cursor.fetchone()
        finally:
            cursor.close()
        dbapi_connection.rollback()
    except Exception as error:
        _close_quietly(dbapi_connection)
        raise RuntimeError(
            "Could not verify the database of a new integration-test "
            f"connection ({type(error).__name__})."
        ) from None

    actual_database = row[0] if row else None
    if actual_database != INTEGRATION_TEST_DATABASE_NAME:
        _close_quietly(dbapi_connection)
        raise RuntimeError(
            "Refusing integration tests: a new connection reached a database "
            "other than the required integration-test database."
        )


def _close_quietly(dbapi_connection: Any) -> None:
    with contextlib.suppress(Exception):
        dbapi_connection.close()


def create_integration_test_engine(
    database_url: URL,
    permitted_host: str | None,
) -> Engine:
    """Create an engine only after validating the exact test target.

    The identity listener is registered immediately after creation. Engine
    creation is lazy, so it is in place before the first connection exists.
    """

    ensure_integration_test_url(database_url, permitted_host)
    ensure_no_postgres_routing_environment()
    engine = create_engine(database_url, pool_pre_ping=True)
    event.listen(engine, "connect", ensure_new_integration_connection)
    return engine


def ensure_live_integration_test_database(connection: Any) -> None:
    """Verify the live connection reaches exactly the integration database."""

    url_database = connection.engine.url.database
    try:
        actual_database = connection.execute(
            text("SELECT current_database()")
        ).scalar_one()
    except SQLAlchemyError as error:
        raise RuntimeError(
            "Could not verify the connected integration-test database "
            f"({type(error).__name__})."
        ) from None

    if (
        actual_database != INTEGRATION_TEST_DATABASE_NAME
        or actual_database != url_database
    ):
        raise RuntimeError(
            "Refusing integration tests: connected database does not match "
            "the required integration-test database and configured URL."
        )


def verify_integration_engine(engine: Engine) -> None:
    """Check the live identity once; dispose the engine on any failure."""

    try:
        with engine.connect() as connection:
            ensure_live_integration_test_database(connection)
    except RuntimeError:
        engine.dispose()
        raise
    except SQLAlchemyError as error:
        engine.dispose()
        raise RuntimeError(
            "Could not connect to the validated integration-test database "
            f"({type(error).__name__})."
        ) from None
    except BaseException:
        engine.dispose()
        raise


def ensure_projects_name_unique_constraint(inspector: Any) -> None:
    """Require the unique constraint the rollback test relies on."""

    constraints = inspector.get_unique_constraints("projects")
    if not any(
        constraint.get("name") == PROJECTS_NAME_CONSTRAINT
        and list(constraint.get("column_names") or []) == ["name"]
        for constraint in constraints
    ):
        raise RuntimeError(
            "Integration database is missing the unique constraint "
            f"{PROJECTS_NAME_CONSTRAINT} on projects(name); refusing to run "
            "the duplicate-project rollback test. Provision the schema with "
            "Alembic first."
        )


def ensure_unique_violation(error: BaseException, constraint_name: str) -> None:
    """Require that a database error is the expected unique violation."""

    original = getattr(error, "orig", error)
    sqlstate = getattr(original, "sqlstate", None)
    actual_constraint = getattr(
        getattr(original, "diag", None),
        "constraint_name",
        None,
    )
    if sqlstate != UNIQUE_VIOLATION_SQLSTATE or actual_constraint != constraint_name:
        raise AssertionError(
            f"Expected a unique violation of {constraint_name!r}, but got "
            f"SQLSTATE {sqlstate!r} and constraint {actual_constraint!r}."
        )


def build_migration_test_database_url(
    configured_url: str | None,
    permitted_host: str | None,
    *,
    required: bool,
) -> URL | None:
    """Validate an explicit migration-test target without a connection."""

    if not configured_url and not permitted_host:
        if required:
            raise RuntimeError(
                "Migration tests are required but their database URL and "
                "permitted host are not configured."
            )
        return None
    if not configured_url or not permitted_host:
        raise RuntimeError(
            "Both DEVBRIDGE_MIGRATION_TEST_DATABASE_URL and "
            "DEVBRIDGE_MIGRATION_TEST_DB_HOST must be configured."
        )

    try:
        database_url = make_url(configured_url)
    except (ArgumentError, TypeError, ValueError):
        raise RuntimeError(
            "Refusing migration tests: the configured database URL is "
            "invalid."
        ) from None

    ensure_migration_test_url(database_url, permitted_host)
    return database_url


def ensure_migration_test_url(
    database_url: URL,
    permitted_host: str | None,
) -> None:
    """Require the exact migration-test database and unambiguous URL."""

    if database_url.database != MIGRATION_TEST_DATABASE_NAME:
        raise RuntimeError(
            "Refusing migration tests: database name must be "
            "devbridge_migration_test_db."
        )
    if not permitted_host or database_url.host != permitted_host:
        raise RuntimeError(
            "Refusing migration tests: database host must match "
            "DEVBRIDGE_MIGRATION_TEST_DB_HOST."
        )
    # Matching operator-supplied values prove consistency, not safety.
    if database_url.host not in LOOPBACK_HOSTS:
        raise RuntimeError(
            "Refusing migration tests: the database host must be a loopback "
            "host (localhost, 127.0.0.1 or ::1)."
        )
    if database_url.query:
        raise RuntimeError(
            "Refusing migration tests: query parameters are not permitted "
            "in the database URL."
        )
    if database_url.drivername != "postgresql+psycopg":
        raise RuntimeError(
            "Refusing migration tests: the database driver must be "
            "postgresql+psycopg."
        )


def ensure_migration_destructive_permission(value: str | None) -> None:
    if value != "1":
        raise RuntimeError(
            "Migration-chain tests require "
            "DEVBRIDGE_ALLOW_MIGRATION_DESTRUCTIVE_TESTS=1."
        )


def ensure_live_migration_test_database(connection: Any) -> None:
    """Verify the connected database matches the explicitly validated URL."""

    url_database = connection.engine.url.database
    try:
        actual_database = connection.execute(
            text("SELECT current_database()")
        ).scalar_one()
    except SQLAlchemyError as error:
        raise RuntimeError(
            "Could not verify the connected migration-test database "
            f"({type(error).__name__})."
        ) from None

    if (
        actual_database != MIGRATION_TEST_DATABASE_NAME
        or actual_database != url_database
    ):
        raise RuntimeError(
            "Refusing migration tests: connected database does not match the "
            "required migration-test database and configured URL."
        )


def migration_test_execution_enabled(value: str | None) -> bool:
    return value == "1"


def require_migration_test_execution(value: str | None) -> None:
    if not migration_test_execution_enabled(value):
        pytest.skip(
            "Migration-chain tests require "
            "DEVBRIDGE_RUN_MIGRATION_TESTS=1."
        )


def run_validated_migration_downgrade(
    operation: Callable[..., Any],
    database_url: URL,
    permitted_host: str | None,
    destructive_permission: str | None,
    connection: Any,
    *args: Any,
    **kwargs: Any,
) -> Any:
    ensure_migration_test_url(database_url, permitted_host)
    ensure_migration_destructive_permission(destructive_permission)
    ensure_live_migration_test_database(connection)
    return operation(*args, **kwargs)


def _is_system_schema(name: str) -> bool:
    return (
        name in {"information_schema", "pg_catalog", "pg_toast"}
        or (
            name.startswith("pg_temp_")
            and name[len("pg_temp_") :].isdigit()
        )
        or (
            name.startswith("pg_toast_temp_")
            and name[len("pg_toast_temp_") :].isdigit()
        )
        or (
            name.startswith("pg_toast_")
            and name[len("pg_toast_") :].isdigit()
        )
    )


def validate_migration_object_inventory(
    schemas: Iterable[str],
    relation_objects: Iterable[tuple[str, str, str]],
    other_objects: Iterable[tuple[str, str, str]],
    expected_relations: set[tuple[str, str, str]],
) -> None:
    """Reject unrecognized user schemas or database objects.

    Relation tuples contain schema, relation kind, and name. Other-object
    tuples identify catalog objects such as routines, triggers, or policies.
    """

    unexpected_schemas = {
        schema
        for schema in schemas
        if not _is_system_schema(schema) and schema != "public"
    }
    if unexpected_schemas:
        raise RuntimeError(
            "Migration database contains unexpected non-system schemas."
        )

    actual_relations = {
        relation
        for relation in relation_objects
        if not _is_system_schema(relation[0])
    }
    if actual_relations != expected_relations:
        raise RuntimeError(
            "Migration database contains unexpected or missing relations."
        )

    unexpected_objects = {
        item for item in other_objects if not _is_system_schema(item[0])
    }
    if unexpected_objects:
        raise RuntimeError(
            "Migration database contains unexpected user-defined objects."
        )


def create_migration_test_engine(
    database_url: URL,
    permitted_host: str | None,
) -> Engine:
    ensure_migration_test_url(database_url, permitted_host)
    ensure_no_postgres_routing_environment()
    return create_engine(database_url, pool_pre_ping=True)
